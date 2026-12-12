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


def test_word_a_la_charte(monkeypatch):
    monkeypatch.setattr(word_pro_renderer, "_mermaid_to_png", lambda code: None)  # pas d'appel réseau en test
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
    assert "Schéma non dessiné" in text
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
