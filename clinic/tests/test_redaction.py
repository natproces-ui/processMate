"""Rédaction en deux passes : le code assemble la spécification à partir des réponses structurées et des faits."""
import asyncio
import io

import pytest
from docx import Document

from sfd import redaction
from sfd.controle import controler
from sfd.redaction import Passe1, Passe2, rediger_applicatif
from sfd.sources import faits_applicatif
from sfd.word_pro_renderer import render_docx_pro
from tests.test_spec_applicatif import DETAIL, PROC

P1 = {
    "acteurs": [{"id": "ACT001", "nom": "BOI", "type": "interne", "role": "Émet les messages", "description": "Back-office"}],
    "regles": [
        {"id": "RG001", "enonce": "Un refus est motivé.", "nature": "controle", "sources": ["Fiche : Refus motivé"],
         "origine": "source", "condition": {"champ": "Motif", "operateur": "vide", "valeur": "", "unite": "",
                                            "effet": "Refus bloqué", "champ_cible": "Motif"}},
        {"id": "RG002", "enonce": "Le message part après validation.", "nature": "enchainement", "sources": ["P01 RG"],
         "origine": "source", "condition": {"champ": "", "operateur": "", "valeur": "", "unite": "", "effet": "", "champ_cible": ""}},
    ],
    "modules": [{"id": "MOD001", "nom": "Émission", "description": "Émission des messages", "fonctions": [
        {"id": "F001", "nom": "Émettre un MT103", "description": "Émet le message vers le correspondant", "priorite": "Haute",
         "etapes": ["P01-2"], "entrees": ["Ordre validé"], "sorties": ["MT103"], "regles": ["RG001", "RG002"], "origine": "source"}]}],
}
P2 = {
    "contexte": {"organisation": "Banque", "contexte_projet": "Reprise de SWIFT", "objectifs": ["Relire les usages"]},
    "perimetre": {"inclus": ["Émission"], "exclus": [], "hypotheses": [], "contraintes": []},
    "cas": [{"id": "UC001", "nom": "Émettre un virement", "acteur": "ACT001", "autres_acteurs": [], "preconditions": ["Ordre validé"],
             "resultat": ["MT103 émis"], "etapes": [{"numero": 1, "action": "Le BOI émet le MT103", "ecran": "Messages reçus",
                                                    "source": "P01-2"}],
             "variantes": [{"condition": "le correspondant est inconnu", "actions": ["Le BOI le crée"]}], "erreurs": []}],
    "ecrans_proposes": [
        {"nom": "Messages reçus", "description": "doublon de la fiche", "etapes": [], "champs": []},
        {"nom": "Suivi des émissions", "description": "Liste des MT103 émis.", "etapes": ["P01-2"],
         "champs": [{"nom": "Statut", "type": "Liste", "obligatoire": False, "description": "Émis, acquitté"}]},
    ],
    "echanges": [{"applicatif": "TI+", "description": "Reçoit l'ordre saisi", "sens": "entrant", "format": "", "etapes": ["P01-2"]}],
    "donnees": [{"entite": "Message", "description": "Message SWIFT", "attributs": ["Type"], "fonctions": ["F001"]}],
    "exigences": [{"domaine": "Performance", "enonce": "Émission en moins de 5 min", "source": "P01-2 Durée", "origine": "source"},
                  {"domaine": "Exploitation", "enonce": "Journal des émissions conservé", "source": "", "origine": "propose"}],
    "schemas": [
        {"titre": "Émission d'un virement", "type": "sequence", "description": "Flux principal",
         "participants": ["BOI", "SWIFT", "Correspondant"],
         "messages": [{"de": "BOI", "vers": "SWIFT", "texte": "Émet le MT103", "retour": False},
                      {"de": "SWIFT", "vers": "Correspondant", "texte": "Transmet", "retour": False}],
         "noeuds": [], "liens": []},
        {"titre": "Décision d'émission", "type": "decision", "description": "Validation",
         "participants": [], "messages": [],
         "noeuds": [{"id": "D", "libelle": "Début", "forme": "debut"}, {"id": "Q", "libelle": "Ordre validé ?", "forme": "decision"},
                    {"id": "E", "libelle": "Émettre", "forme": "action"}, {"id": "F", "libelle": "Fin", "forme": "fin"}],
         "liens": [{"de": "D", "vers": "Q", "libelle": ""}, {"de": "Q", "vers": "E", "libelle": "Oui"},
                   {"de": "Q", "vers": "F", "libelle": "Non"}, {"de": "E", "vers": "F", "libelle": ""}]},
    ],
    "glossaire": [{"terme": "BOI", "definition": "Back-office international"}],
}


def _rediger(monkeypatch, echecs=0):
    appels = []

    def faux_appel(prompt, schema, images=None):
        appels.append((schema, prompt))
        if len(appels) <= echecs:
            raise ValueError("réponse tronquée")
        return schema.model_validate(P1 if schema is Passe1 else P2)

    monkeypatch.setattr(redaction, "_appel", faux_appel)
    faits = faits_applicatif(DETAIL, [PROC])
    etapes = []
    sfd = asyncio.run(rediger_applicatif(DETAIL, [PROC], faits, "Spécification fonctionnelle de SWIFT", avancer=etapes.append))
    return sfd, faits, appels, etapes


def test_assemblage_depuis_les_faits(monkeypatch):
    sfd, faits, appels, etapes = _rediger(monkeypatch)
    assert [a[0] for a in appels] == [Passe1, Passe2]
    assert "P01-2. Émettre le MT103" in appels[0][1] and "F001 Émettre un MT103 (étapes P01-2)" in appels[1][1]
    assert etapes[-1] == "Assemblage et contrôle"
    # règles ↔ fonctions calculées par le code, condition gardée seulement quand elle existe
    rg = {r.id: r for r in sfd.regles_gestion}
    assert rg["RG001"].fonctions_concernees == ["F001"] and rg["RG001"].condition.champ == "Motif"
    assert rg["RG002"].condition is None
    # écrans : celui de la fiche d'abord, le doublon proposé écarté, le nouvel écran marqué proposé
    ui = sfd.interfaces.interfaces_ui
    assert [(e.nom_ecran, e.origine) for e in ui] == [("Messages reçus", "fiche"), ("Suivi des émissions", "proposé")]
    assert sfd.matrice_tracabilite[0].id_besoin_source == "Virement import, étape 2"
    assert sfd.sources[0].code == "P01" and sfd.cas_utilisation[0].flux_nominal[0].source == "P01-2"
    assert [x.origine for x in sfd.exigences] == ["source", "proposé"]
    assert sfd.schemas_conceptuels[0].participants == ["BOI", "SWIFT", "Correspondant"]


def test_controle_et_word(monkeypatch):
    sfd, faits, _, _ = _rediger(monkeypatch)
    sfd2, rapport = controler(sfd, faits)
    assert rapport.couverture == 100
    textes = [p.texte for p in rapport.points]
    assert any("Suivi des émissions" in t for t in textes)          # l'écran proposé est à trancher en atelier
    doc = Document(io.BytesIO(render_docx_pro(sfd2, "Applicatif SWIFT", faits=faits, rapport=rapport)))
    corps = "\n".join(p.text for p in doc.paragraphs)
    tables = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    assert "Décision d'émission" in corps and "Émission d'un virement" in corps   # accents gardés
    assert "P01-2" in tables and "Journal des émissions conservé" in tables


def test_une_reprise_puis_echec_clair(monkeypatch):
    sfd, _, appels, _ = _rediger(monkeypatch, echecs=1)
    assert len(appels) == 3 and sfd.modules[0].fonctions[0].id == "F001"
    with pytest.raises(RuntimeError, match="a échoué deux fois"):
        _rediger(monkeypatch, echecs=2)


def test_generation_en_arriere_plan(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from database import org_scope
    from routers import specifications_router as r

    async def faux_generer(*args):
        args[-1]("Rédaction des fonctions et des règles de gestion")
        return {"id": "s1", "title": "Spécification fonctionnelle de SWIFT", "scope_type": "applicatif",
                "procedure_ids": ["p1"], "status": "draft", "_procedure_count": 1}

    monkeypatch.setattr(r, "_generer", faux_generer)
    app = FastAPI()
    app.include_router(r.router)
    org = {"id": "org-a"}

    @app.middleware("http")
    async def organisation(request, call_next):
        with org_scope.org_scope(org["id"]):
            return await call_next(request)

    with TestClient(app) as client:
        job = client.post(f"{r.router.prefix}/generate/start", data={"scope_type": "applicatif", "scope_id": "t1"},
                          files=[("source_files", ("note.txt", b"contenu", "text/plain"))]).json()["job_id"]
        etat = client.get(f"{r.router.prefix}/generate/jobs/{job}").json()["job"]
        assert etat["etat"] == "termine" and etat["specification"]["id"] == "s1" and "org" not in etat
        org["id"] = "org-b"                               # une autre organisation ne voit pas la tâche
        assert client.get(f"{r.router.prefix}/generate/jobs/{job}").status_code == 404


def test_nom_ecran_sans_prefixe_et_chiffres_ecrits_autrement(monkeypatch):
    from sfd.controle import controler as ctrl
    p2 = {**P2, "ecrans_proposes": [{**P2["ecrans_proposes"][1], "nom": "Écran proposé : Suivi des émissions"}]}
    monkeypatch.setattr(redaction, "_appel", lambda prompt, schema, images=None:
                        schema.model_validate(P1 if schema is Passe1 else p2))
    faits = faits_applicatif(DETAIL, [PROC])
    faits.texte += "\nRèglement par RTGS à partir de 10M MAD. Taux de succès > 99.9%."
    sfd = asyncio.run(rediger_applicatif(DETAIL, [PROC], faits, "Spécification fonctionnelle de SWIFT"))
    assert sfd.interfaces.interfaces_ui[-1].nom_ecran == "Suivi des émissions"
    sfd.regles_gestion[0].description = "RTGS à partir de 10 000 000 MAD ; disponibilité de 99,9 % ; plafond de 25 000 MAD."
    textes = [p.texte for p in ctrl(sfd, faits)[1].points]
    assert not any("10 000 000" in t or "99,9" in t for t in textes)
    assert any("25 000 MAD" in t for t in textes)          # un chiffre vraiment absent des sources reste signalé


def test_variante_redigee():
    from sfd.redaction import _variante
    assert (_variante("Le montant est supérieur ou égal à 100 000 MAD (RG003).", ["L'opérateur négocie le cours", "Le gestionnaire le saisit."])
            == "Si le montant est supérieur ou égal à 100 000 MAD (RG003) : L'opérateur négocie le cours. Le gestionnaire le saisit.")
    assert _variante("si BOI absent", ["Escalade"]) == "Si BOI absent : Escalade."


def test_prototype_sur_maquette_de_la_fiche(monkeypatch):
    from sfd.prototype_renderer import build_model, render_prototype
    sfd, faits, _, _ = _rediger(monkeypatch)
    faits.ecrans[0].html = '<div class="f"><label class="r">Type de message</label><div class="in">MT103</div></div>'
    faits.design_css = ":root{--a:#123}\nhtml,body{background:#eee}\nbody{width:1100px}\n.in{border:1px solid}"
    sfd2, _ = controler(sfd, faits)
    m = build_model(sfd2, faits)
    ecran = next(s for s in m["ecrans"] if s["nom"] == "Messages reçus")
    assert ecran["maquette"].startswith('<div class="f">') and m["largeur"] == 1100
    assert ":host{--a:#123}" in m["css"] and "html" not in m["css"] and "body" not in m["css"]
    # la règle à condition est animée sur l'écran dont la maquette montre le champ ; l'autre reste affichée sans condition
    sfd2.regles_gestion[0].condition.champ = "Type de message"
    sfd2.regles_gestion[0].condition.operateur = "renseigné"
    regles = {r["id"]: r for r in build_model(sfd2, faits)["ecrans"][0]["regles"]}
    assert regles["RG001"]["cond"]["operateur"] == "renseigné"
    assert all(r["cond"] is None for r in build_model(sfd2, faits)["regles"] if r["id"] == "RG002")
    page = render_prototype(sfd2, "Applicatif SWIFT", faits)
    assert "Mode atelier" in page and "Télécharger les remarques" in page and "attachShadow" in page
    assert "maquette" not in build_model(sfd2)["ecrans"][0] or build_model(sfd2)["ecrans"][0]["maquette"] == ""
