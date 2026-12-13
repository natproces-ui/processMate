"""
schema.py — Modèles Pydantic pour le SFD (Spécification Fonctionnelle Détaillée).
Structure conforme aux standards MOA/MOE français.
Copié depuis sfd/schemas/schema.py — identique.
"""

import re

from pydantic import BaseModel, Field
from pydantic.functional_validators import BeforeValidator
from typing import List, Dict, Optional, Annotated


# ─── Mermaid label sanitizer ──────────────────────────────────────────────────

_NEEDS_QUOTING = re.compile(r"[()'À-ɏ]")  # parens, apostrophes, lettres accentuées


def _sanitize_mermaid(code) -> str:
    if not isinstance(code, str):
        return str(code) if code is not None else ""

    def _quote_if_needed(m: re.Match) -> str:
        open_b, content, close_b = m.group(1), m.group(2), m.group(3)
        if content.startswith('"') and content.endswith('"'):
            return m.group(0)
        if _NEEDS_QUOTING.search(content):
            safe = content.replace('"', "'")
            return f'{open_b}"{safe}"{close_b}'
        return m.group(0)

    code = re.sub(r'(\[)([^\[\]"\n]+?)(\])', _quote_if_needed, code)
    code = re.sub(r'(\{)([^{}"' r'\n]+?)(\})', _quote_if_needed, code)
    return code


def _coerce_str(v) -> str:
    if isinstance(v, dict):
        if 'condition' in v and isinstance(v.get('etapes'), list):
            # variante rendue en objet par le modèle : « Si <condition> : 3a <action> ; 3b <action> »
            etapes = " ; ".join(
                f"{e.get('numero', '')} {str(e.get('description', '')).rstrip('.')}".strip() if isinstance(e, dict) else str(e)
                for e in v['etapes'])
            return f"Si {str(v['condition']).rstrip('.')} : {etapes}" if etapes else f"Si {v['condition']}"
        return v.get('description', v.get('text', v.get('nom', str(v))))
    return str(v) if v is not None else ""


def _from_repr(s: str):
    """Les spécifications déjà enregistrées gardent parfois ces objets sous leur forme texte Python « {'condition': … } »."""
    if s.startswith("{'") and s.endswith("}"):
        import ast
        try:
            v = ast.literal_eval(s)
            if isinstance(v, dict):
                return _coerce_str(v)
        except (ValueError, SyntaxError):
            pass
    return s


def _coerce_str_list(v):
    if isinstance(v, list):
        return [_from_repr(item) if isinstance(item, str) else _coerce_str(item) for item in v]
    return v


CoercedStrList = Annotated[List[str], BeforeValidator(_coerce_str_list)]


class RevisionHistorique(BaseModel):
    version: str
    date: str
    auteur: str
    description: str


class DocumentReference(BaseModel):
    nom: str
    type: str = ""
    version: str = ""
    description: str = ""


class SFDMeta(BaseModel):
    nom_projet: str
    client: str = ""
    version: str = "1.0"
    date: str = ""
    statut: str = "Draft"
    auteurs: CoercedStrList = Field(default_factory=list)
    historique_revisions: List[RevisionHistorique] = Field(default_factory=list)


class Contexte(BaseModel):
    presentation_client: str = ""
    contexte_projet: str = ""
    objectifs_metier: CoercedStrList = Field(default_factory=list)


class Perimetre(BaseModel):
    inclus: CoercedStrList = Field(default_factory=list)
    exclus: CoercedStrList = Field(default_factory=list)
    hypotheses: CoercedStrList = Field(default_factory=list)
    contraintes_generales: CoercedStrList = Field(default_factory=list)


class Acteur(BaseModel):
    id: str
    nom: str
    type: str = "interne"
    role: str = ""
    description: str = ""


class FluxEtape(BaseModel):
    numero: int
    description: str
    ecran: str = ""          # nom exact d'un écran de la spécification, s'il y en a un
    source: str = ""         # étape de procédure d'origine (« P07-12 »)


class CasUtilisation(BaseModel):
    id: str
    nom: str
    acteur_principal: str
    acteurs_secondaires: CoercedStrList = Field(default_factory=list)
    preconditions: CoercedStrList = Field(default_factory=list)
    flux_nominal: List[FluxEtape] = Field(default_factory=list)
    flux_alternatifs: CoercedStrList = Field(default_factory=list)
    flux_erreur: CoercedStrList = Field(default_factory=list)
    postconditions: CoercedStrList = Field(default_factory=list)


class Fonction(BaseModel):
    id: str
    nom: str
    priorite: str = "Moyenne"
    description: str = ""
    etapes_sources: CoercedStrList = Field(default_factory=list)   # « P07-12 » : procédure P07, étape 12
    origine: str = ""
    donnees_entree: CoercedStrList = Field(default_factory=list)
    donnees_sortie: CoercedStrList = Field(default_factory=list)
    regles_gestion_ids: CoercedStrList = Field(default_factory=list)
    contraintes: CoercedStrList = Field(default_factory=list)


class Module(BaseModel):
    id: str
    nom: str
    description: str = ""
    fonctions: List[Fonction] = Field(default_factory=list)


class ConditionRegle(BaseModel):
    """Forme exécutable d'une règle, pour le prototype : « si Montant >= 100000 MAD alors Cours négocié obligatoire »."""
    champ: str = ""
    operateur: str = ""      # >=, >, <=, <, =, ≠, renseigné, vide
    valeur: str = ""
    unite: str = ""
    effet: str = ""          # ce qui s'applique alors, en clair
    champ_cible: str = ""    # champ concerné par l'effet, s'il y en a un


class RegleGestion(BaseModel):
    id: str
    description: str
    type: str = "validation"
    fonctions_concernees: CoercedStrList = Field(default_factory=list)
    sources: CoercedStrList = Field(default_factory=list)   # étapes, règle de la fiche, règle de procédure
    origine: str = ""
    condition: Optional[ConditionRegle] = None


class SpecificationDonnee(BaseModel):
    entite: str
    attributs: CoercedStrList = Field(default_factory=list)
    description: str = ""
    flux_associes: CoercedStrList = Field(default_factory=list)


class ElementUI(BaseModel):
    nom: str
    type: str = ""
    description: str = ""
    obligatoire: bool = False
    obligatoire_inconnu: bool = False   # ni la fiche ni sa maquette ne le disent : « À confirmer »
    options: CoercedStrList = Field(default_factory=list)   # valeurs d'une liste
    origine: str = ""       # « fiche » : repris de la fiche de l'applicatif ; « proposé » : à confirmer en atelier


class InterfaceUI(BaseModel):
    id: str
    nom_ecran: str
    description: str = ""
    acteur: str = ""
    elements: List[ElementUI] = Field(default_factory=list)
    origine: str = ""


class InterfaceExterne(BaseModel):
    id: str
    nom: str
    type: str = "externe"
    systeme_tiers: str = ""
    description: str = ""
    format_echange: str = ""
    sens: str = ""           # entrant | sortant | deux sens (anciennes spécifications : mention en fin de description)


class Interfaces(BaseModel):
    interfaces_ui: List[InterfaceUI] = Field(default_factory=list)
    interfaces_externes: List[InterfaceExterne] = Field(default_factory=list)


class ExigencesNF(BaseModel):
    performance: CoercedStrList = Field(default_factory=list)
    securite: CoercedStrList = Field(default_factory=list)
    disponibilite: CoercedStrList = Field(default_factory=list)
    ergonomie: CoercedStrList = Field(default_factory=list)
    maintenabilite: CoercedStrList = Field(default_factory=list)


class MatriceTracabilite(BaseModel):
    id_besoin_source: str
    description_besoin: str
    fonctions_couvrant: CoercedStrList = Field(default_factory=list)


SanitizedMermaid = Annotated[str, BeforeValidator(_sanitize_mermaid)]


class MessageSequence(BaseModel):
    de: str
    vers: str
    texte: str
    retour: bool = False


class NoeudSchema(BaseModel):
    id: str
    libelle: str
    forme: str = "action"    # action | decision | debut | fin


class LienSchema(BaseModel):
    de: str
    vers: str
    libelle: str = ""


class SchemaConceptuel(BaseModel):
    id: str
    titre: str
    type: str = "flux"       # sequence | decision | flux
    mermaid_code: SanitizedMermaid = ""   # anciennes spécifications ; les nouvelles sont structurées
    description: str = ""
    participants: CoercedStrList = Field(default_factory=list)
    messages: List[MessageSequence] = Field(default_factory=list)
    noeuds: List[NoeudSchema] = Field(default_factory=list)
    liens: List[LienSchema] = Field(default_factory=list)


class Exigence(BaseModel):
    domaine: str
    enonce: str
    source: str = ""
    origine: str = ""


class SourceProcedure(BaseModel):
    """Correspondance des codes cités (« P07 ») avec les procédures, figée à la génération."""
    code: str
    titre: str
    ref: str = ""
    workflow_id: str = ""


class SFDDocument(BaseModel):
    meta: SFDMeta
    documents_reference: List[DocumentReference] = Field(default_factory=list)
    contexte: Contexte = Field(default_factory=Contexte)
    perimetre: Perimetre = Field(default_factory=Perimetre)
    acteurs: List[Acteur] = Field(default_factory=list)
    cas_utilisation: List[CasUtilisation] = Field(default_factory=list)
    modules: List[Module] = Field(default_factory=list)
    regles_gestion: List[RegleGestion] = Field(default_factory=list)
    specifications_donnees: List[SpecificationDonnee] = Field(default_factory=list)
    interfaces: Interfaces = Field(default_factory=Interfaces)
    exigences_non_fonctionnelles: ExigencesNF = Field(default_factory=ExigencesNF)
    matrice_tracabilite: List[MatriceTracabilite] = Field(default_factory=list)
    schemas_conceptuels: List[SchemaConceptuel] = Field(default_factory=list)
    glossaire: Dict[str, str] = Field(default_factory=dict)
    exigences: List[Exigence] = Field(default_factory=list)
    sources: List[SourceProcedure] = Field(default_factory=list)
