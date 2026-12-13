"""Spécification par applicatif : contexte tiré de la fiche et des étapes, prompt sans invention, Word à la charte."""
import io

from docx import Document

from sfd.data_transformer import build_tool_context
from sfd.generation import _build_prompt
from sfd.schema import SFDDocument
from sfd import word_pro_renderer
from sfd.word_pro_renderer import render_docx_pro

DETAIL = {
    "tool": {"id": "t1", "name": "SWIFT", "description": "Messagerie interbancaire", "vendor": "", "criticality": "haute"},
    "screens": [{"id": "s1", "name": "Messages reçus", "description": "Réception", "fields": [
        {"name": "Type de message", "field_type": "liste", "required": True, "example_value": "MT103"}]}],
    "codes": [{"code_type": "transaction", "code": "MT103", "description": "Virement client"}],
    "business_rules": [{"rule_type": "controle", "rule": "Refus motivé", "description": "Motif obligatoire"}],
    "data_entities": [],
}
PROC = {
    "title": "Virement import", "procedure_metadata_json": {"nom": "Virement import", "ref": "PR-01",
                                                            "regles_gestion": ["Le message SWIFT part après validation.", "Sans rapport."]},
    "workflow_json": [
        {"id": "1", "étape": "Saisir", "typeBpmn": "Task", "acteur": "Agence", "outil": "TI+", "outputs": [{"targetId": "2"}]},
        {"id": "2", "étape": "Émettre le MT103", "typeBpmn": "Task", "acteur": "BOI", "département": "International",
         "outil": "SWIFT", "outputs": [{"targetId": "3"}]},
        {"id": "3", "étape": "Notifier", "typeBpmn": "Task", "acteur": "BOI", "outil": "", "outputs": []},
    ],
    "enrichments_json": {"2": {"descriptif": "Émission vers le correspondant", "ecrans": ["s1"], "duree_estimee": "5 min"}},
}


def test_contexte_applicatif():
    ctx = build_tool_context(DETAIL, [PROC])
    assert "Nom : SWIFT" in ctx and "Criticité : haute" in ctx and "Éditeur" not in ctx
    assert "champ Type de message (liste, obligatoire, ex. MT103)" in ctx
    assert "[transaction] MT103 : Virement client" in ctx
    assert "PROCÉDURE « Virement import » (réf. PR-01)" in ctx
    assert "Le message SWIFT part après validation." in ctx and "Sans rapport." not in ctx
    assert "2. Émettre le MT103 [acteur : BOI (International)]" in ctx and "1. Saisir [" not in ctx
    assert "Écrans utilisés : Messages reçus" in ctx and "Durée : 5 min" in ctx
    assert "Juste avant : 1. Saisir (dans TI+)" in ctx and "Juste après : 3. Notifier (sans applicatif)" in ctx


def test_prompt_applicatif_sans_invention():
    prompt = _build_prompt("ctx", "applicatif", "SWIFT", "Spécification fonctionnelle de SWIFT", 1)
    assert "SPÉCIFICATION FONCTIONNELLE DE L'APPLICATIF \"SWIFT\"" in prompt
    assert "AUCUNE INVENTION" in prompt and "UNIQUEMENT les écrans connus" in prompt


def test_word_a_la_charte():
    sfd = SFDDocument(**{
        "meta": {"nom_projet": "Spécification fonctionnelle de SWIFT", "statut": "draft", "date": "12/12/2026"},
        "acteurs": [{"id": "ACT001", "nom": "BOI"}],
        "cas_utilisation": [{"id": "UC001", "nom": "Émettre", "acteur_principal": "ACT001",
                             "flux_nominal": [{"numero": 1, "description": "Valide le message"}]}],
        "modules": [{"id": "MOD001", "nom": "Émission", "fonctions": [
            {"id": "F001", "nom": "Émettre un MT103", "priorite": "haute", "regles_gestion_ids": ["RG001"]}]}],
        "regles_gestion": [{"id": "RG001", "description": "Motif obligatoire", "type": "controle"}],
        "schemas_conceptuels": [{"id": "SCH001", "titre": "Flux", "type": "sequence", "mermaid_code": "sequenceDiagram\n A->>B: x"}],
        "glossaire": {"MT103": "Virement client"},
    })
    doc = Document(io.BytesIO(render_docx_pro(sfd, "Applicatif SWIFT, 1 procédure")))
    text = "\n".join(p.text for p in doc.paragraphs)
    cells = " ".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    assert "Spécification fonctionnelle détaillée" in text and "Applicatif SWIFT, 1 procédure" in text
    assert "4.1 UC001 Émettre" in text and "F001 Émettre un MT103" in text
    assert "Brouillon" in cells and "BOI" in cells and "RG001 Motif obligatoire" in cells and "Contrôle" in cells
    assert "Client" not in cells  # rubriques vides absentes de la page de garde
    # schéma dessiné sur le serveur (Graphviz) ; sans le binaire, le document le dit au lieu de laisser un trou
    assert "Figure" in text or "n'a pas pu être dessiné" in text
    assert "1. Synthèse" in text and "2. Cadre" in text and "3. Points à trancher en atelier" in text
    assert "—" not in text


def test_variante_en_objet_rendue_lisible():
    uc = {"id": "UC001", "nom": "X", "acteur_principal": "A",
          "flux_alternatifs": [{"condition": "Documents non conformes", "etapes": [{"numero": "2a", "description": "Saisir le motif."}]},
                               "{'condition': 'Montant élevé', 'etapes': [{'numero': '3a', 'description': 'Visa.'}]}"]}
    sfd = SFDDocument(meta={"nom_projet": "P"}, cas_utilisation=[uc])
    assert sfd.cas_utilisation[0].flux_alternatifs == ["Si Documents non conformes : 2a Saisir le motif",
                                                        "Si Montant élevé : 3a Visa"]


def test_prototype_ecrans_et_cas():
    import json, re
    from sfd.prototype_renderer import build_model, render_prototype
    sfd = SFDDocument(**{
        "meta": {"nom_projet": "Spécification fonctionnelle de SWIFT"},
        "acteurs": [{"id": "ACT001", "nom": "BOI"}],
        "cas_utilisation": [{"id": "UC001", "nom": "Émettre un MT103", "acteur_principal": "ACT001", "flux_nominal": [
            {"numero": 1, "description": "Le gestionnaire accède à l'écran de validation et d'émission du message."},
            {"numero": 2, "description": "Le gestionnaire renseigne la banque correspondante."},
            {"numero": 3, "description": "Le valideur contrôle et valide le message."},
            {"numero": 4, "description": "Le système transmet le message au réseau."},
            {"numero": 5, "description": "Le client est prévenu par courrier."}]}],
        "regles_gestion": [{"id": "RG001", "description": "La banque correspondante doit être connue du référentiel."}],
        "interfaces": {"interfaces_ui": [{"id": "IHM001", "nom_ecran": "Validation et émission du message", "acteur": "ACT001",
                                          "elements": [{"nom": "Type de message", "type": "liste", "description": "ex. MT103, MT202", "obligatoire": True},
                                                       {"nom": "Banque correspondante", "type": "texte", "obligatoire": True}]}]},
    })
    m = build_model(sfd)
    assert [s["ecran"] for s in m["cas"][0]["etapes"]] == [0, 0, 0, None, None]
    assert m["cas"][0]["etapes"][3]["systeme"] and not m["cas"][0]["etapes"][4]["systeme"]
    assert m["ecrans"][0]["champs"][0]["options"] == ["MT103", "MT202"]
    assert [r["id"] for r in m["ecrans"][0]["regles"]] == ["RG001"]
    page = render_prototype(sfd, "Applicatif SWIFT")
    data = json.loads(re.search(r'<script type="application/json" id="model">(.*?)</script>', page, re.S).group(1))
    assert data["titre"] == "Spécification fonctionnelle de SWIFT" and "http" not in page.split("<script>")[0]


def _sfd_ti():
    return SFDDocument(**{
        "meta": {"nom_projet": "Spécification fonctionnelle de SWIFT"},
        "perimetre": {"hypotheses": ["Écrans à identifier pour : Virement import (PR-01, étape 1 'Saisir')", "Autre hypothèse"]},
        "modules": [{"id": "MOD001", "nom": "Émission", "fonctions": [
            {"id": "F001", "nom": "Émettre", "description": "Tel que décrit dans 'Virement import' étape 2.", "regles_gestion_ids": ["RG009"]}]}],
        "regles_gestion": [{"id": "RG001", "description": "Au-delà de 100 000 MAD, cours négocié ; réponse en moins de 2 s."}],
        "interfaces": {"interfaces_ui": [
            {"id": "IHM001", "nom_ecran": "Messages reçus", "elements": [
                {"nom": "Type de message", "type": "champ", "obligatoire": False},
                {"nom": "Commentaire", "type": "champ"}]},
            {"id": "IHM002", "nom_ecran": "Tableau de bord", "elements": []}]},
    })


def test_controle_signale_sans_couper():
    from sfd.sources import faits_applicatif
    from sfd.controle import controler, A_TRANCHER, ECART
    f = faits_applicatif(DETAIL, [PROC])
    assert [e.id for p in f.procedures for e in p.etapes] == ["2"]
    sfd, r = controler(_sfd_ti(), f)
    ui = {s.nom_ecran: s for s in sfd.interfaces.interfaces_ui}
    champ = ui["Messages reçus"].elements[0]
    # la fiche fait foi pour ce qu'elle renseigne : type, obligatoire, valeurs
    assert (champ.type, champ.obligatoire, champ.options, champ.origine) == ("Liste", True, ["MT103"], "fiche")
    # ce que la rédaction propose reste, marqué et listé
    assert ui["Messages reçus"].elements[1].origine == "proposé" and ui["Tableau de bord"].origine == "proposé"
    textes = [p.texte for p in r.points]
    assert any("Commentaire" in t for t in textes) and any("Tableau de bord" in t for t in textes)
    assert any(p.nature == ECART and "RG009" in p.texte for p in r.points)
    # chiffres absents des procédures et de la fiche : signalés, pas retirés
    assert any("« 2 s »" in t for t in textes) and any("« 100 000 MAD »" in t for t in textes)
    assert "100 000 MAD" in sfd.regles_gestion[0].description
    assert r.couverture == 100   # l'étape 2 est citée par F001
    assert sfd.perimetre.hypotheses == ["Autre hypothèse"]
    assert any(p.texte == "Écran à identifier : étape 1 'Saisir'" and p.source == "Virement import (PR-01)" for p in r.a_trancher)


def test_obligatoire_non_renseigne_dans_la_fiche():
    from sfd.sources import faits_applicatif
    from sfd.controle import controler
    detail = {**DETAIL, "screens": [{**DETAIL["screens"][0], "fields": [{**DETAIL["screens"][0]["fields"][0], "required": False}]}]}
    sfd, r = controler(_sfd_ti(), faits_applicatif(detail, [PROC]))
    # aucune case cochée dans la fiche : l'information manque, la rédaction propose, un seul point le dit
    assert sfd.interfaces.interfaces_ui[0].elements[0].obligatoire is False
    assert sum("Caractère obligatoire inconnu" in p.texte for p in r.points) == 1


def test_apercu_et_word_identiques():
    from sfd.sources import faits_applicatif
    from sfd.word_pro_renderer import render_html_pro
    f = faits_applicatif(DETAIL, [PROC])
    page = render_html_pro(_sfd_ti(), "Applicatif SWIFT", f)
    doc = Document(io.BytesIO(render_docx_pro(_sfd_ti(), "Applicatif SWIFT", f)))
    text = "\n".join(p.text for p in doc.paragraphs)
    for titre in ("1. Synthèse", "Points à trancher en atelier", "Interfaces", "Traçabilité"):
        assert titre in page and titre in text
    assert 'name="viewport"' in page and "http" not in page.replace("http-equiv", "")


def test_schemas_graphviz():
    from sfd.diagrams import mermaid_dot
    seq = mermaid_dot("sequenceDiagram\nparticipant A as Agence\nA->>B: Saisit\nB-->>A: Confirme")
    assert "Agence" in seq and "1. Saisit" in seq and "2. Confirme" in seq
    flow = mermaid_dot('flowchart TD\nA["Début"] --> B{"Montant ?"}\nB -->|"Oui"| C["Négocier"]')
    assert "shape=diamond" in flow and 'label="Oui"' in flow and "Négocier" in flow
