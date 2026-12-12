"""Applicatifs du référentiel : renommer, fusionner, supprimer, sans casser le lien avec les étapes."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import HTTPException  # noqa: E402

from manager import tool_references as tr  # noqa: E402
from routers import tools_router as r  # noqa: E402
from tests.fake_db import FakeDB  # noqa: E402

XML = ('<bpmn:definitions><bpmn:process>'
       '<bpmn:task id="T1" name="Saisir" />'
       '<bpmn:serviceTask id="Tool_T1" name="Share  point" />'
       '<bpmn:serviceTask id="Svc_9" name="Share point" />'
       '</bpmn:process></bpmn:definitions>')


def procedure(outil="Share point"):
    return (
        [{"id": "1", "étape": "Saisir", "outil": outil}, {"id": "2", "étape": "Valider", "outil": "Amplitude"}],
        {"1": {"applicatif": outil, "descriptif": "x"}, "__bpmn_xml__": XML},
    )


class NormTest(unittest.TestCase):
    def test_majuscules_et_espaces(self):
        self.assertEqual(tr.norm("  Share   POINT "), "share point")
        self.assertEqual(tr.norm(None), "")


class RenameTest(unittest.TestCase):
    def test_reecrit_tableau_enrichissements_et_logigramme(self):
        rows, enr = procedure()
        new_rows, new_enr, changed = tr.rename_in_procedure(rows, enr, ["share point"], "SharePoint")
        self.assertTrue(changed)
        self.assertEqual([x["outil"] for x in new_rows], ["SharePoint", "Amplitude"])
        self.assertEqual(new_enr["1"], {"applicatif": "SharePoint", "descriptif": "x"})
        self.assertIn('id="Tool_T1" name="SharePoint"', new_enr["__bpmn_xml__"])
        # une forme qui n'est pas un applicatif (id sans Tool_) ne bouge pas
        self.assertIn('id="Svc_9" name="Share point"', new_enr["__bpmn_xml__"])
        self.assertEqual(rows[0]["outil"], "Share point")  # l'original n'est pas modifié

    def test_rien_a_changer(self):
        rows, enr = procedure("Amplitude")
        _, _, changed = tr.rename_in_procedure(rows, {"1": enr["1"]}, ["share point"], "SharePoint")
        self.assertFalse(changed)

    def test_nom_echappe_dans_le_xml(self):
        xml = tr.rename_in_xml('<serviceTask id="Tool_1" name="A" />', {"a"}, 'R&D "outil"')
        self.assertIn('name="R&amp;D &quot;outil&quot;"', xml)

    def test_plusieurs_applicatifs_dans_une_etape(self):
        o = {tr.norm("DOCFLOW")}
        self.assertTrue(tr.mentions("DOCFLOW, E-trade", o))
        self.assertEqual(tr.rename_value("DOCFLOW, E-trade", o, "Docflow GED"), "Docflow GED, E-trade")
        self.assertEqual(tr.rename_value("E-trade / docflow", o, "E-trade"), "E-trade")  # fusion : pas de doublon
        # un nom du référentiel qui contient « / » reste entier
        self.assertTrue(tr.mentions("Outil gel des avoirs / PPE", {tr.norm("Outil gel des avoirs / PPE")}))
        self.assertFalse(tr.mentions("Signature électronique / eIDAS", o))
        self.assertIn('name="Docflow, E-trade"', tr.rename_in_xml('<serviceTask id="Tool_3" name="DOCFLOW, E-trade"/>', o, "Docflow"))
        rows = [{"id": "3", "étape": "Transmettre", "outil": "DOCFLOW, E-trade"}]
        self.assertEqual(tr.steps_using(rows, "e-trade"), [{"id": "3", "name": "Transmettre"}])

    def test_etapes_qui_utilisent(self):
        rows, _ = procedure()
        self.assertEqual(tr.steps_using(rows, "SHARE POINT"), [{"id": "1", "name": "Saisir"}])

    def test_partout_compte_les_procedures(self):
        rows, enr = procedure()
        db = FakeDB({"workflows": [
            {"id": "w1", "session_id": "s1", "workflow_json": rows, "enrichments_json": enr},
            {"id": "w2", "session_id": "s1", "workflow_json": rows, "enrichments_json": enr},  # TO BE, même procédure
            {"id": "w3", "session_id": "s2", "workflow_json": procedure("Amplitude")[0], "enrichments_json": {}},
        ]})
        self.assertEqual(tr.rename_everywhere(db, ["Share point"], "SharePoint"), 1)
        self.assertEqual(db.rows("workflows")[1]["workflow_json"][0]["outil"], "SharePoint")


def req():
    return SimpleNamespace()


class RoutesTest(unittest.TestCase):
    def setUp(self):
        rows, enr = procedure()
        self.db = FakeDB({
            "tools": [{"id": "t1", "name": "Share point", "color": "#111"},
                      {"id": "t2", "name": "SharePoint", "color": "#0B6E80"},
                      {"id": "t3", "name": "Inutilisé", "color": None}],
            "tool_screens": [{"id": "e1", "tool_id": "t1", "name": "Accueil"}, {"id": "e3", "tool_id": "t3", "name": "X"}],
            "tool_screen_fields": [{"id": "f3", "screen_id": "e3", "name": "Champ"}],
            "tool_codes": [], "tool_business_rules": [], "tool_data_entities": [],
            "workflows": [{"id": "w1", "session_id": "s1", "title": "Ouverture", "workflow_json": rows, "enrichments_json": enr}],
        })
        latest = lambda: [{**w} for w in self.db.rows("workflows")]  # noqa: E731
        self.audits = []
        self.patches = [
            mock.patch.object(r, "get_supabase", return_value=self.db),
            mock.patch.object(r, "_require_steward", return_value=SimpleNamespace(user="u-admin")),
            mock.patch("routers.orchestration_router._get_latest_workflows", side_effect=latest),
            mock.patch("manager.access_control.audit", side_effect=lambda *a, **k: self.audits.append(a[0])),
            mock.patch("manager.access_control.current_org", return_value="org-1"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def names(self):
        return sorted(t["name"] for t in self.db.rows("tools"))

    def test_creer_ne_double_pas(self):
        res = r.create_tool(r.ToolCreate(name="  sharepoint "))
        self.assertFalse(res["created"])
        self.assertEqual(res["tool"]["id"], "t2")

    def test_renommer_propage(self):
        res = r.update_tool("t3", r.ToolUpdate(name="Outil  neuf"), req())
        self.assertEqual(res["tool"]["name"], "Outil neuf")
        self.assertEqual(self.audits, ["applicatif.renomme"])

    def test_identite(self):
        res = r.update_tool("t3", r.ToolUpdate(business_owner="  Direction   des opérations ", lifecycle="en_service", vendor=""), req())
        self.assertEqual(res["tool"]["business_owner"], "Direction des opérations")
        self.assertEqual(res["tool"]["lifecycle"], "en_service")
        self.assertIsNone(res["tool"]["vendor"])
        with self.assertRaises(HTTPException) as e:
            r.update_tool("t3", r.ToolUpdate(criticality="extreme"), req())
        self.assertEqual(e.exception.status_code, 400)

    def test_renommer_vers_un_nom_pris(self):
        with self.assertRaises(HTTPException) as e:
            r.update_tool("t1", r.ToolUpdate(name="sharepoint"), req())
        self.assertEqual(e.exception.status_code, 409)

    def test_renommer_reserve_au_pilotage(self):
        with mock.patch.object(r, "_require_steward", side_effect=HTTPException(403, "non")):
            with self.assertRaises(HTTPException):
                r.update_tool("t1", r.ToolUpdate(name="Autre"), req())
            r.update_tool("t1", r.ToolUpdate(color="#222"), req())  # la couleur reste libre
        self.assertEqual(self.db.rows("tools")[0]["name"], "Share point")

    def test_usages(self):
        usages = r.get_tool_usages("t1")["usages"]
        self.assertEqual(usages, [{"workflow_id": "w1", "procedure_title": "Ouverture", "tobe": False,
                                   "steps": [{"id": "1", "name": "Saisir"}]}])

    def test_inventaire(self):
        self.db.rows("workflows")[0]["workflow_json"].append({"id": "6", "étape": "Envoyer", "outil": "E-mail, SHAREPOINT"})
        inv = r.tools_inventory()
        by = {t["name"]: t for t in inv["tools"]}
        self.assertEqual((by["Share point"]["etapes"], by["Share point"]["screens"]), (1, 1))
        self.assertEqual(by["SharePoint"]["etapes"], 1)  # « SHAREPOINT » dans une valeur à deux applicatifs
        self.assertEqual(inv["unreferenced"], [{"name": "Amplitude", "etapes": 1, "procedures": 1}, {"name": "E-mail", "etapes": 1, "procedures": 1}])
        # « Share point » et « SharePoint » : même écriture à la ponctuation près, proposés ensemble
        self.assertEqual([[x["name"] for x in g] for g in inv["variants"]], [["Share point", "SharePoint"]])

    def test_rattacher(self):
        res = r.attach_names("t2", r.ToolAttach(names=["Share point"]), req())
        self.assertEqual(res["procedures_updated"], 1)
        self.assertEqual(self.db.rows("workflows")[0]["workflow_json"][0]["outil"], "SharePoint")
        self.assertEqual(self.audits, ["applicatif.rattache"])

    def test_fusionner(self):
        res = r.merge_tool("t1", r.ToolMerge(into_id="t2"), req())
        self.assertEqual(res["procedures_updated"], 1)
        self.assertEqual(self.names(), ["Inutilisé", "SharePoint"])
        self.assertEqual(self.db.rows("tool_screens")[0]["tool_id"], "t2")  # l'écran suit
        wf = self.db.rows("workflows")[0]
        self.assertEqual(wf["workflow_json"][0]["outil"], "SharePoint")
        self.assertEqual(wf["enrichments_json"]["1"]["applicatif"], "SharePoint")

    def test_fusionner_avec_soi_meme(self):
        with self.assertRaises(HTTPException) as e:
            r.merge_tool("t1", r.ToolMerge(into_id="t1"), req())
        self.assertEqual(e.exception.status_code, 400)

    def test_supprimer_utilise_refuse(self):
        with self.assertRaises(HTTPException) as e:
            r.delete_tool("t1", req())
        self.assertEqual(e.exception.status_code, 409)
        self.assertIn("Ouverture", e.exception.detail)
        self.assertEqual(len(self.db.rows("tools")), 3)

    def test_supprimer_inutilise(self):
        r.delete_tool("t3", req())
        self.assertEqual(self.names(), ["Share point", "SharePoint"])
        self.assertEqual([s["id"] for s in self.db.rows("tool_screens")], ["e1"])
        self.assertEqual(self.db.rows("tool_screen_fields"), [])


class PromptTest(unittest.TestCase):
    def test_le_chat_recoit_les_noms(self):
        from prompts.revision_prompt import get_revision_prompt
        p = get_revision_prompt([{"id": "1"}], "change", "", "- Applicatifs du référentiel : SharePoint.")
        self.assertIn("RÉFÉRENTIEL D'APPLICATIFS", p)
        self.assertIn("SharePoint", p)
        self.assertNotIn("RÉFÉRENTIEL D'APPLICATIFS", get_revision_prompt([], "x"))


if __name__ == "__main__":
    unittest.main()


class DossierWordTest(unittest.TestCase):
    def test_document_produit(self):
        import base64, io
        from docx import Document
        from PIL import Image
        buf = io.BytesIO(); Image.new("RGB", (400, 200), "white").save(buf, "PNG")
        png = base64.b64encode(buf.getvalue()).decode()
        body = r.DossierBody(tool="Nova Décision", procedures=[r.DossierProcedure(
            title="Crédit documentaire import", ref="SP07-01", image="data:image/png;base64," + png,
            steps=[r.DossierStep(id="2", etape="Saisir le crédit", acteur="Back-office", applicatifs="TI+, Swift Alliance",
                                 description="Saisie dans TI+.", ecrans=["Saisie LC"])],
            regles=["Toute ouverture est saisie dans TI+."])],
            echanges=[r.DossierEchange(applicatif="SWIFT", meme_etape=1, sortants=2, entrants=0, procedures=1,
                                       details=[r.DossierEchangeDetail(nature="Même étape", procedure="Crédit documentaire import", etape="Saisir le crédit")])],
            fiche=r.DossierFiche(ecrans=[r.DossierEcran(name="Événement Ouverture", description="Création.", image="data:image/png;base64," + png,
                                                         fields=[r.DossierChamp(name="Montant", field_type="nombre", required=True)])],
                                 codes=[r.DossierLigne(type="transaction", name="MT700", description="Ouverture")],
                                 description="Gère les engagements par signature.", editeur="Éditeur X",
                                 responsable_metier="Direction des opérations", cycle_de_vie="En service"))
        res = r.dossier_word(body)
        self.assertIn("Dossier Nova D cision.docx", res.headers["content-disposition"])
        text = "\n".join(p.text for p in Document(io.BytesIO(res.body)).paragraphs)
        self.assertIn("Dossier applicatif\nNova Décision", text)
        self.assertIn("Règles de gestion qui citent Nova Décision", text)
        for part in ("1. Rôle de l'applicatif", "2. Fonctions et écrans", "3. Référentiel de l'applicatif",
                     "4. Interfaces avec les autres applicatifs", "5. Parcours dans les procédures"):
            self.assertIn(part, text)
        self.assertIn("Figure 1. écran « Événement Ouverture »", text)
        self.assertEqual(len(Document(io.BytesIO(res.body)).inline_shapes), 2)  # l'écran et le sous-logigramme
        cells = [c.text for t in Document(io.BytesIO(res.body)).tables for row in t.rows for c in row.cells]
        self.assertIn("SWIFT", cells)
        # identité : rôle en tête de la partie 1, responsables et cycle de vie en fiche et en page de garde
        self.assertIn("Gère les engagements par signature.", text)
        for v in ("Responsable métier", "Direction des opérations", "Cycle de vie", "En service", "Éditeur X"):
            self.assertIn(v, cells)
        # annexe : inventaire de reprise, une référence par élément, couverture cible à remplir
        self.assertIn("Annexe. Inventaire de reprise", text)
        for v in ("E01", "Événement Ouverture", "1 champ, dont 1 obligatoire\nMontant", "C01", "MT700",
                  "G01", "Toute ouverture est saisie dans TI+.", "I01", "Couverture cible"):
            self.assertIn(v, cells)
