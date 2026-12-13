"""Livrables sans IA (recette, adéquation, Jira) et suivi d'une spécification d'applicatif (fraîcheur, rattachements)."""
import csv
import io

from openpyxl import load_workbook

from sfd.controle import controler
from sfd.livrables import _bornes, _nombre, adequation_xlsx, cas_de_test, jira_csv, recette_xlsx
from sfd.suivi import appliquer_rattachements, fraicheur, rattachements
from tests.test_redaction import _rediger
from tests.test_spec_applicatif import DETAIL, PROC


def _spec(monkeypatch):
    sfd, faits, _, _ = _rediger(monkeypatch)
    rg = sfd.regles_gestion[0]
    rg.condition.champ, rg.condition.operateur, rg.condition.valeur, rg.condition.unite = "Montant", ">=", "100 000", "MAD"
    return sfd, faits


def test_nombres_et_bornes():
    assert _nombre("100 000") == 100000 and _nombre("10 M") == 1e7 and _nombre("99,9") == 99.9 and _nombre("abc") is None
    assert _bornes(">=", 100000) == [(100000, True), (99999, False)]
    assert _bornes("<", 0.5) == [(0.49, True), (0.5, False)]


def test_cas_de_test(monkeypatch):
    sfd, _ = _spec(monkeypatch)
    tests = cas_de_test(sfd)
    types = [t.type for t in tests]
    assert types.count("Nominal") == 1 and types.count("Variante") == 1 and types.count("Règle (borne)") == 2
    nominal = tests[0]
    assert "1. Le BOI émet le MT103 (écran Messages reçus)" in nominal.etapes and nominal.attendu == "MT103 émis"
    variante = next(t for t in tests if t.type == "Variante")
    assert variante.objet == "UC001 variante : le correspondant est inconnu" and variante.attendu == "Le BOI le crée."
    bornes = [t for t in tests if t.type == "Règle (borne)"]
    assert bornes[0].donnees == "Montant = 100 000 MAD" and bornes[0].attendu.startswith("RG001 s'applique : Refus bloqué.")
    assert bornes[1].donnees == "Montant = 99 999 MAD" and bornes[1].attendu == "RG001 ne s'applique pas."
    assert next(t for t in tests if t.regles == ["RG002"]).type == "Règle"   # sans condition : données à préparer


def test_classeurs(monkeypatch):
    sfd, _ = _spec(monkeypatch)
    wb = load_workbook(io.BytesIO(recette_xlsx(sfd, "Applicatif SWIFT")))
    ws = wb["Cas de test"]
    assert ws["A4"].value == "CT001" and ws["J4"].value == "À exécuter" and ws.data_validations.dataValidation
    assert wb["Synthèse"]["B4"].value.startswith("=COUNTIF('Cas de test'!J4:J")
    wb = load_workbook(io.BytesIO(adequation_xlsx(sfd, "Applicatif SWIFT")))
    assert wb.sheetnames == ["Synthèse", "Fonctions", "Règles", "Écrans", "Échanges"]
    f = wb["Fonctions"]
    assert [c.value for c in f[3]][:3] == ["Module", "N°", "Fonction"] and f["B4"].value == "F001" and f["F4"].value == "P01-2"
    assert '"Standard"' in wb["Synthèse"]["B4"].value


def test_jira(monkeypatch):
    sfd, _ = _spec(monkeypatch)
    rows = list(csv.reader(io.StringIO(jira_csv(sfd, "SWIFT").decode("utf-8"))))
    assert rows[0][:4] == ["Issue ID", "Parent", "Issue Type", "Summary"]
    epic, story = rows[1], rows[2]
    assert epic[2] == "Epic" and story[1] == epic[0] and story[2] == "Story" and story[5] == "High"
    assert "Étapes des procédures reprises : P01-2" in story[4] and "Critères d'acceptation" in story[4] and "RG001" in story[4]


def test_fraicheur():
    detail = {"tool": {"name": "SWIFT", "updated_at": "2026-12-10T08:00:00+00:00"},
              "screens": [{"name": "Messages reçus", "created_at": "2026-12-01T00:00:00", "updated_at": "2026-12-01T00:00:00",
                           "fields": [{"created_at": "2026-12-11T00:00:00"}]}]}
    p_modifiee = {"id": "a", "procedure_metadata_json": {"nom": "Virement import", "last_modified_at": "2026-12-12T09:00:00"}}
    p_nouvelle = {"id": "b", "title": "Virement export", "procedure_metadata_json": {}}
    f = fraicheur("2026-12-05T00:00:00+00:00", detail, [p_modifiee, p_nouvelle], ["a", "c"])
    assert not f["a_jour"] and f["depuis"] == "05/12/2026"
    assert f["changements"] == [
        "La fiche de SWIFT a été modifiée le 10/12/2026.",
        "1 élément ajouté à la fiche (champs, codes, règles ou données).",
        "1 procédure modifiée depuis : Virement import.",
        "1 procédure utilise désormais SWIFT : Virement export.",
        "1 procédure de la spécification n'utilise plus SWIFT ou n'existe plus."]
    assert fraicheur("2026-12-20T00:00:00+00:00", detail, [p_modifiee], ["a"]) == {"a_jour": True, "changements": [], "depuis": "20/12/2026"}


def test_rattachements(monkeypatch):
    sfd, faits = _spec(monkeypatch)
    for p in faits.procedures:
        p.id = "wf1"
    sfd.sources[0].workflow_id = "wf1"
    sfd2, _ = controler(sfd, faits)
    liens = rattachements(sfd2, faits)
    # l'étape 2 de la procédure de test est déjà reliée à s1 dans ses enrichissements : rien à proposer
    assert PROC["enrichments_json"]["2"]["ecrans"] == ["s1"] and liens == []
    faits.procedures[0].etapes[0].ecrans = []
    liens = rattachements(sfd2, faits)
    assert [(l["code"], l["etape_id"], l["ecran_id"]) for l in liens] == [("P01", "2", "s1")]
    enr = appliquer_rattachements({"2": {"descriptif": "x"}}, liens + liens)
    assert enr == {"2": {"descriptif": "x", "ecrans": ["s1"]}}
    # un ajout de procédure depuis la génération ne décale pas les codes : la procédure est retrouvée par son identifiant
    from sfd.sources import Procedure
    faits.procedures.insert(0, Procedure(titre="Autre", ref="", id="wf0", code="P01", version=""))
    faits.procedures[1].code = "P02"
    assert [(l["workflow_id"], l["etape_id"]) for l in rattachements(sfd2, faits)] == [("wf1", "2")]


def test_route_rattachements_n_ecrit_que_les_liens_proposes(monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    from manager import save_targets, version_store
    from routers import specifications_router as r

    sfd, faits = _spec(monkeypatch)
    for p in faits.procedures:
        p.id = "wf1"
        p.etapes[0].ecrans = []
    sfd.sources[0].workflow_id = "wf1"
    sfd2, rapport = controler(sfd, faits)
    ecrits, versions = [], []

    class Q:
        def __init__(self, t): self.t, self.op = t, None
        def select(self, *a): return self
        def eq(self, *a): return self
        def update(self, v): self.op = v; return self
        def execute(self):
            if self.op is not None:
                ecrits.append(self.op)
            return type("R", (), {"data": [{"id": "wf1", "title": "Virement import", "workflow_json": [],
                                            "enrichments_json": {"2": {"descriptif": "x"}}, "procedure_metadata_json": {}}]})()

    monkeypatch.setattr(r, "_row", lambda *a, **k: {"scope_type": "applicatif", "scope_id": "t1"})
    monkeypatch.setattr(r, "_prepare", lambda row: (sfd2, faits, rapport))
    monkeypatch.setattr(r, "get_supabase", lambda: type("DB", (), {"table": lambda self, t: Q(t)})())
    monkeypatch.setattr(version_store, "record_save", lambda *a, **k: versions.append(a[3]))
    droit = {"ok": True}

    def enforce(request, wf_id):
        if not droit["ok"]:
            raise HTTPException(403, "R ou A seulement")
    monkeypatch.setattr(save_targets, "enforce_write", enforce)
    app = FastAPI()
    app.include_router(r.router)
    url = f"{r.router.prefix}/s1/rattachements"
    with TestClient(app) as c:
        assert c.post(url, json={"liens": [{"workflow_id": "wf1", "etape_id": "2", "ecran_id": "autre"}]}).status_code == 400
        assert ecrits == []
        res = c.post(url, json={"liens": [{"workflow_id": "wf1", "etape_id": "2", "ecran_id": "s1"}]}).json()
        assert res["enregistres"] == 1 and ecrits[0]["enrichments_json"]["2"] == {"descriptif": "x", "ecrans": ["s1"]}
        assert versions == ["spécification"] and set(ecrits[0]) == {"enrichments_json"}
        droit["ok"] = False
        res = c.post(url, json={"liens": [{"workflow_id": "wf1", "etape_id": "2", "ecran_id": "s1"}]}).json()
        assert res["enregistres"] == 0 and res["procedures_refusees"] == ["Virement import"] and len(ecrits) == 1
