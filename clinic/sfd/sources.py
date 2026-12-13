"""
sources.py : le socle de faits d'une spécification d'applicatif, lu dans ProcessMate et non rédigé par le modèle.

La fiche de l'applicatif (écrans et champs typés, codes, règles, données) et les procédures qui l'utilisent
(références, étapes, acteurs) sont des faits établis : la spécification les reprend tels quels et le contrôle
(controle.py) s'y réfère pour signaler ce qui en diverge ou ce qui reste à trancher.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from manager.tool_references import mentions, norm

from .regles_ecrans import champs_maquette

TYPES_CHAMP = {"nombre": "Nombre", "montant": "Montant", "date": "Date", "texte": "Texte", "liste": "Liste",
               "affichage": "Affichage", "case": "Case à cocher", "booleen": "Case à cocher"}


@dataclass
class Champ:
    nom: str
    type: str = ""          # libellé lisible : Nombre, Date, Liste…
    obligatoire: Optional[bool] = None   # None : la fiche ne renseigne pas le caractère obligatoire
    exemple: str = ""

    @property
    def options(self) -> List[str]:
        """Valeurs d'une liste : celles données en exemple dans la fiche (« MT103, MT202 »)."""
        if self.type != "Liste" or not self.exemple:
            return []
        return [v.strip() for v in re.split(r"[,;/]", self.exemple) if v.strip()]


@dataclass
class Ecran:
    id: str
    nom: str
    description: str = ""
    champs: List[Champ] = field(default_factory=list)
    html: str = ""          # maquette de la fiche (charte de l'applicatif), si elle existe


@dataclass
class Etape:
    id: str
    numero: str
    libelle: str
    acteur: str = ""
    condition: str = ""
    ecrans: List[str] = field(default_factory=list)   # ids des écrans de la fiche reliés à l'étape


@dataclass
class Procedure:
    titre: str
    ref: str = ""
    id: str = ""            # identifiant de la procédure (workflow)
    code: str = ""          # « P07 » : référence courte citée par la rédaction (« P07-12 » = étape 12)
    version: str = ""
    etapes: List[Etape] = field(default_factory=list)
    # tout le déroulé, dans l'ordre : (« tache » ou « decision », étape réalisée dans l'applicatif)
    deroule: List[Tuple[str, bool]] = field(default_factory=list)

    @property
    def libelle(self) -> str:
        return f"{self.titre} ({self.ref})" if self.ref else self.titre


@dataclass
class Faits:
    applicatif: str
    ecrans: List[Ecran] = field(default_factory=list)
    codes: List[Dict[str, str]] = field(default_factory=list)
    regles: List[Dict[str, str]] = field(default_factory=list)
    donnees: List[Dict[str, str]] = field(default_factory=list)
    procedures: List[Procedure] = field(default_factory=list)
    design_css: str = ""
    texte: str = ""         # tout le texte source, pour vérifier qu'un chiffre cité y figure

    def ecran(self, nom: str) -> Optional[Ecran]:
        n = norm(nom)
        return next((e for e in self.ecrans if norm(e.nom) == n), None)

    @property
    def nb_etapes(self) -> int:
        return sum(len(p.etapes) for p in self.procedures)


def _type(raw: Optional[str]) -> str:
    raw = (raw or "").strip().lower()
    return TYPES_CHAMP.get(raw, raw.capitalize())


def faits_applicatif(detail: Dict[str, Any], procedures: List[Dict[str, Any]]) -> Faits:
    """detail : réponse de GET /api/tools/{id} ; procedures : lignes workflows qui utilisent l'applicatif."""
    tool = detail.get("tool") or {}
    name = tool.get("name") or "Applicatif"
    olds = {norm(name)}
    f = Faits(applicatif=name, design_css=tool.get("design_css") or "")
    textes: List[str] = [tool.get("description") or ""]

    # « obligatoire » est une case à cocher : non cochée partout, elle n'a simplement pas été renseignée
    renseigne = any(c.get("required") for s in detail.get("screens") or [] for c in s.get("fields") or [])
    for s in detail.get("screens") or []:
        # case non renseignée : la maquette de l'écran le dit (libellé marqué obligatoire), sinon on ne sait pas
        mq = {norm(lib): req for lib, _, req in champs_maquette(s.get("html") or "")} if not renseigne else {}
        mq = mq if any(mq.values()) else {}
        champs = [Champ(nom=c.get("name") or c.get("field_name") or "", type=_type(c.get("field_type")),
                        obligatoire=bool(c.get("required")) if renseigne else mq.get(norm(c.get("name") or c.get("field_name") or "")),
                        exemple=str(c.get("example_value") or ""))
                  for c in s.get("fields") or []]
        f.ecrans.append(Ecran(id=str(s.get("id")), nom=s.get("name") or "", description=s.get("description") or "",
                              champs=[c for c in champs if c.nom], html=s.get("html") or ""))
        textes += [s.get("name") or "", s.get("description") or ""] + [f"{c.nom} {c.exemple}" for c in champs]
    for key, attr, kind, label in (("codes", "codes", "code_type", "code"), ("business_rules", "regles", "rule_type", "rule"),
                                   ("data_entities", "donnees", "nature", "name")):
        items = [{"nature": it.get(kind) or "", "nom": it.get(label) or "", "description": it.get("description") or ""}
                 for it in detail.get(key) or []]
        setattr(f, attr, items)
        textes += [f"{it['nom']} {it['description']}" for it in items]

    for rang, p in enumerate(procedures, start=1):
        meta = p.get("procedure_metadata_json") or {}
        enr = p.get("enrichments_json") or {}
        proc = Procedure(titre=meta.get("nom") or p.get("title") or "Procédure sans titre", ref=meta.get("ref") or "",
                         version=str(meta.get("version") or p.get("version") or ""), id=str(p.get("id") or ""),
                         code=f"P{rang:02d}")
        textes += [proc.titre, meta.get("objet") or ""]
        rg = meta.get("regles_gestion") or []
        textes += [r if isinstance(r, str) else str(r.get("description", r)) for r in (rg if isinstance(rg, list) else [rg])]
        for s in p.get("workflow_json") or []:
            if not isinstance(s, dict):
                continue
            e = enr.get(str(s.get("id"))) or {}
            textes += [s.get("étape") or "", s.get("condition") or ""] + [str(e.get(k) or "") for k in
                                                                          ("descriptif", "declencheur", "duree_estimee", "frequence", "kpi")]
            type_bpmn = str(s.get("typeBpmn") or "")
            avec_app = mentions(s.get("outil"), olds)
            if not type_bpmn.endswith("Event"):
                proc.deroule.append(("decision" if type_bpmn.endswith("Gateway") else "tache", bool(avec_app)))
            if not avec_app:
                continue
            proc.etapes.append(Etape(id=str(s.get("id")), numero=str(s.get("id")), libelle=s.get("étape") or s.get("etape") or "",
                                     acteur=s.get("acteur") or s.get("département") or "", condition=s.get("condition") or "",
                                     ecrans=[str(i) for i in e.get("ecrans") or []]))
        if proc.etapes:
            f.procedures.append(proc)
    f.texte = "\n".join(t for t in textes if t)
    return f


def charger_faits(tool_id: str) -> Optional[Faits]:
    """Faits d'un applicatif lus en base (fiche et procédures qui l'utilisent) ; None s'il est introuvable."""
    from fastapi import HTTPException
    try:
        from routers.specifications_router import _resolve_tool_scope
        detail, procedures = _resolve_tool_scope(tool_id)
    except HTTPException:
        return None
    return faits_applicatif(detail, procedures)
