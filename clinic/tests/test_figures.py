"""Figures des spécifications : construites depuis la spécification et les faits, texte échappé, sens des échanges
respecté, maquettes rendues sans script ni réseau, repli quand le navigateur manque."""
import io

import pytest
from docx import Document

from sfd import figures as F
from sfd.schema import SFDDocument
from sfd.sources import faits_applicatif

DETAIL = {
    "tool": {"id": "t1", "name": "TI+", "design_css": "body{font:13px Arial}"},
    "screens": [
        {"id": "s1", "name": "Saisie", "html": "<div class='app'>Saisie</div>", "fields": []},
        {"id": "s2", "name": "Validation", "html": "<div>Validation</div>", "fields": []},
    ],
}
PROC = {
    "id": "w1", "title": "Transfert", "procedure_metadata_json": {"nom": "Transfert", "ref": "PR-01"},
    "workflow_json": [
        {"id": "0", "étape": "Début", "typeBpmn": "StartEvent", "outil": ""},
        {"id": "1", "étape": "Saisir", "typeBpmn": "Task", "outil": "TI+"},
        {"id": "2", "étape": "Montant ?", "typeBpmn": "ExclusiveGateway", "outil": ""},
        {"id": "3", "étape": "Valider", "typeBpmn": "Task", "outil": "TI+, Nova"},
        {"id": "4", "étape": "Fin", "typeBpmn": "EndEvent", "outil": ""},
    ],
}


def _sfd(**interfaces):
    return SFDDocument(**{
        "meta": {"nom_projet": "Spécification de TI+"},
        "acteurs": [{"id": "ACT001", "nom": "Gestionnaire <b>BOI</b>", "type": "interne"},
                    {"id": "ACT002", "nom": "Nova", "type": "externe"}],
        "modules": [{"id": "MOD001", "nom": "Transferts", "fonctions": [
            {"id": "F001", "nom": "Saisir", "priorite": "Critique"}, {"id": "F002", "nom": "Contrôler", "origine": "proposé"}]}],
        "cas_utilisation": [{"id": "UC001", "nom": "Transfert", "acteur_principal": "ACT001", "acteurs_secondaires": ["ACT002"],
                             "flux_nominal": [{"numero": 1, "description": "Saisit", "ecran": "Saisie"},
                                              {"numero": 2, "description": "Complète", "ecran": "Saisie"},
                                              {"numero": 3, "description": "Valide", "ecran": "Validation"},
                                              {"numero": 4, "description": "Archive", "ecran": "Archives"}]},
                            {"id": "UC002", "nom": "Un écran", "acteur_principal": "ACT001",
                             "flux_nominal": [{"numero": 1, "description": "Saisit", "ecran": "Saisie"}]}],
        "interfaces": {"interfaces_ui": [{"id": "IHM001", "nom_ecran": "Saisie"}],
                       "interfaces_externes": interfaces.get("ext", [
                           {"id": "INT001", "nom": "Nova", "systeme_tiers": "Nova", "description": "Blocage de provision (sortant)"},
                           {"id": "INT002", "nom": "SWIFT", "systeme_tiers": "SWIFT", "description": "Messages", "sens": "entrant"},
                           {"id": "INT003", "nom": "EDI", "systeme_tiers": "EDI", "description": "Titres"}])},
        "schemas_conceptuels": [{"id": "SCH001", "titre": "Séquence", "participants": ["Gestionnaire (ACT001)", "TI+"],
                                 "messages": [{"de": "Gestionnaire (ACT001)", "vers": "TI+", "texte": "Montant >= 100 000"},
                                              {"de": "TI+", "vers": "Gestionnaire (ACT001)", "texte": "Accusé", "retour": True}]}],
    })


def test_sens_des_echanges():
    x = _sfd().interfaces.interfaces_externes
    assert [F.sens_echange(i) for i in x] == ["sortant", "entrant", ""]
    assert F.sans_sens(x[0].description) == "Blocage de provision"


def test_contexte_sens_inconnu_sans_fleche_et_texte_echappe():
    html = F.contexte(_sfd(), "TI+").html
    assert "Gestionnaire &lt;b&gt;BOI&lt;/b&gt;" in html and "<b>BOI" not in html
    # Nova est un applicatif : il n'est pas repris parmi les utilisateurs
    assert html.count('class="act"') == 1
    assert "Envoient à TI+" in html and "Reçoivent de TI+" in html and "Sens de l'échange non précisé" in html
    # EDI (sens inconnu) : relié sans flèche
    assert '{"a": "app", "sa": "b", "b": "s2", "sb": "t", "curve": "v"}' in html


def test_deroule_et_place_dans_les_procedures():
    f = faits_applicatif(DETAIL, [PROC])
    assert f.procedures[0].deroule == [("tache", True), ("decision", False), ("tache", True)]
    pages = F.participation(f)
    assert len(pages) == 1 and "<b>2</b> / 3" in pages[0].html


def test_ecrans_parcourus_et_cas_utilisation():
    f = faits_applicatif(DETAIL, [PROC])
    sfd = _sfd()
    uc0 = sfd.cas_utilisation[0]
    premier = uc0.flux_nominal[0].ecran
    pg = F.ecrans_parcourus(uc0, f, lambda nom: b"\x89PNG" if nom == premier else None)
    assert "Étapes 1 et 2" in pg.html and "Écran proposé" in pg.html and "data:image/png;base64" in pg.html
    assert F.ecrans_parcourus(sfd.cas_utilisation[1], f, lambda nom: None) is None   # un seul écran
    assert F.ecrans_parcourus(uc0, f, lambda nom: None) is None   # aucun visuel : pas de cases vides
    uc = F.cas_utilisation(sfd, "TI+").html
    assert "avec Nova" in uc and "UC001" in uc
    assert "Fonction proposée" in F.carte_fonctionnelle(sfd).html
    assert "≥ 100 000" in F.sequence(sfd.schemas_conceptuels[0], "TI+").html


def test_maquette_sans_script():
    pg = F.maquette("<div>x</div><script>alert(1)</script>", "body{}")
    assert pg.js is False and pg.selecteur is None
    assert F.maquette("  ", "") is None


def test_largeur_impression():
    import struct, zlib
    def png(w):
        raw = b"".join(b"\x00" + b"\xff" * 3 * w for _ in range(1))
        chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, 1, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    assert F.largeur_cm(png(1660)) == 17.0       # 830 px de mise en page
    assert F.largeur_cm(png(830)) == 8.5
    assert F.largeur_cm(b"rien") == 17.0


def test_repli_sans_navigateur():
    from sfd.word_pro_renderer import dessiner, render_docx_pro
    f = faits_applicatif(DETAIL, [PROC])
    figs = dessiner(_sfd(), f)          # SFD_FIGURES=0 (conftest) : aucune figure, le document garde ses replis
    assert not figs.get("contexte")
    doc = Document(io.BytesIO(render_docx_pro(_sfd(), "Applicatif TI+", f)))
    assert any("Procédures sources" in p.text for p in doc.paragraphs)


def _navigateur():
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _navigateur(), reason="Chromium (Playwright) non installé")
def test_rendu_reel(monkeypatch):
    monkeypatch.setenv("SFD_FIGURES", "1")
    from sfd.word_pro_renderer import dessiner, render_docx_pro
    f = faits_applicatif(DETAIL, [PROC])
    figs = dessiner(_sfd(), f)
    nb_f = sum(len(m.fonctions) for m in _sfd().modules)
    assert figs["contexte"][:4] == b"\x89PNG" and figs["uc"] and figs["schemas"]["SCH001"]
    assert bool(figs["carte"]) == (nb_f > 2)   # une carte n'apprend rien sous trois fonctions
    assert figs["maquettes"]["IHM001"][:2] == b"\xff\xd8" and figs["parcours"]["UC001"]

    def isolement(s):
        # maquette : aucun script ; page générée : aucun accès au réseau
        pg = s._ctx_nojs.new_page()
        pg.set_content("<div id=x>avant</div><script>document.getElementById('x').textContent='après'</script>")
        texte = pg.evaluate("document.getElementById('x').textContent")
        pg2 = s._ctx_js.new_page()
        pg2.set_content("<p></p>")
        reseau = pg2.evaluate("fetch('http://example.com/', {mode: 'no-cors'}).then(()=>'ouvert').catch(()=>'fermé')")
        return texte, reseau

    assert F.executer(isolement) == ("avant", "fermé")
    doc = Document(io.BytesIO(render_docx_pro(_sfd(), "Applicatif TI+", f)))
    assert len(doc.inline_shapes) >= 5


def test_sequence_message_vers_soi_tient_dans_la_figure():
    from sfd.schema import SchemaConceptuel, MessageSequence as M
    a, s = "ACT001: Gestionnaire BOI", "ACT002: Système BO Main"
    sch = SchemaConceptuel(id="S", titre="t", type="sequence", participants=[a, s], messages=[
        M(de=a, vers=s, texte="Demande de blocage de provision"),
        M(de=s, vers=s, texte="Contrôle d'éligibilité du compte et suffisance de la provision (RG003)")])
    pg = F.sequence(sch, "BO Main")
    import re as _re
    largeur = float(_re.search(r"\.seq\{position:relative;width:([\d.]+)px", pg.html).group(1))
    soi = _re.search(r'class="msg soi" style="left:([\d.]+)px;width:([\d.]+)px', pg.html)
    assert float(soi.group(1)) + float(soi.group(2)) <= largeur
    assert 'class="pb app"' in pg.html and "Système BO Main" in pg.html   # le système n'est pas une personne
    assert "ACT001" not in pg.html and "Gestionnaire BOI" in pg.html


def test_esquisse_et_modele_de_donnees():
    from sfd.schema import InterfaceUI, ElementUI, SpecificationDonnee
    ui = InterfaceUI(id="IHM1", nom_ecran="Écran <x>", origine="proposé", elements=[
        ElementUI(nom="Montant", type="Montant", obligatoire=True), ElementUI(nom="Devise", type="Liste", options=["EUR"]),
        ElementUI(nom="Valider", type="Bouton")])
    pg = F.ecran_esquisse(ui)
    assert "&lt;x&gt;" in pg.html and "à valider en atelier" in pg.html and 'class="btn"' in pg.html and "EUR" in pg.html
    assert F.ecran_esquisse(InterfaceUI(id="I", nom_ecran="v", elements=[ElementUI(nom="a")])) is None
    sfd = _sfd()
    sfd.specifications_donnees = [SpecificationDonnee(entite="Compte", attributs=["numero_compte", "solde"]),
                                  SpecificationDonnee(entite="Blocage", attributs=["id", "numero_compte"])]
    pg = F.modele_donnees(sfd)
    assert '"a": "a0_0"' in pg.html and '"b": "a1_1"' in pg.html and pg.html.count('class="at lk"') == 2


def test_arbre_libelles_en_donnees_et_cas_degeneres():
    from sfd.schema import SchemaConceptuel
    sch = SchemaConceptuel(id="SCH002", titre="Décision", type="decision",
                           noeuds=[{"id": "a", "libelle": "Début", "forme": "debut"},
                                   {"id": "b", "libelle": "Montant >= 10 000 </script><b>x</b> ?", "forme": "decision"},
                                   {"id": "c", "libelle": "Valider", "forme": "action"},
                                   {"id": "d", "libelle": "Fin", "forme": "fin"}],
                           liens=[{"de": "a", "vers": "b"}, {"de": "b", "vers": "c", "libelle": "Oui"},
                                  {"de": "b", "vers": "d", "libelle": "Non"}, {"de": "c", "vers": "d"}])
    page = F.arbre(sch)
    assert page is not None and page.js
    data = page.html.split('id="data">', 1)[1].split("</script>", 1)[0]
    assert "<\\/script>" in data and "≥" in data and "<b>" not in page.html.split("<body>", 1)[1].split('id="data"')[0]
    assert F.arbre(SchemaConceptuel(id="S", titre="t", noeuds=[{"id": "a", "libelle": "x"}])) is None


def _png(w, h):
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (w, h), "white").save(b, "PNG"); return b.getvalue()


def test_figure_trop_large_passe_en_paysage_puis_retour_au_portrait():
    from docx.enum.section import WD_ORIENT
    from processor.word_pro import ProDoc
    d = ProDoc("Spécification", "TI+")
    d.toc(); d.h1("Schémas")
    d.figure(_png(2400, 1000), "Large", max_width_cm=17, paysage=True)      # 1200 px de mise en page
    d.figure(_png(2400, 1000), "Large (suite)", max_width_cm=17, paysage=True)
    d.para("Texte")
    d.figure(_png(1200, 800), "Étroite", max_width_cm=12, paysage=True)     # tient en portrait
    sens = [s.orientation for s in d.doc.sections]
    assert sens.count(WD_ORIENT.LANDSCAPE) == 1 and sens[-1] == WD_ORIENT.PORTRAIT
    Document(io.BytesIO(d.bytes()))


def test_apercu_agrandit_les_grandes_figures():
    from sfd.doc_html import HtmlDoc
    d = HtmlDoc("Spécification", "TI+")
    d.figure(_png(2400, 1000), "Large", paysage=True)
    d.figure(_png(1200, 800), "Étroite", paysage=True)
    html = d.bytes().decode()
    assert html.count('class="zoom"') == 1 and 'data-w="1200"' in html and 'id="loupe"' in html
