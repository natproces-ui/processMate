"""
Router Référentiel d'outils ProcessMate — voir referentiel-outils.md.

Référentiel global à toute la plateforme (tools/tool_screens/tool_screen_fields/
tool_codes, schéma : clinic/database/tools_registry_schema.sql). `Table1Row.outil`
(dans workflows.workflow_json) reste la seule source de "quel outil pour cette étape" —
ce routeur gère le catalogue (écrans/champs/codes). Le choix des écrans par étape vit
dans enrichments_json[step_id].ecrans ; seule la vue inverse (screen-usages) le lit.
"""

import asyncio
import json
import logging
import os
import uuid
from typing import Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from google.genai import types as genai_types
from pydantic import BaseModel

from database.supabase_client import get_supabase, upload_file_to_storage, download_file_from_storage
from prompts.tool_screen_extraction_prompt import get_tool_screen_extraction_prompt
from manager.model_manager import GeminiModelManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/tools", tags=["Référentiel outils"])

# case = case à cocher, fichier = dépôt de pièce, affichage = valeur affichée (non saisie)
FIELD_TYPES = {"texte", "nombre", "date", "liste", "case", "fichier", "affichage"}
CODE_TYPES = {"transaction", "produit", "erreur", "informatique"}
RULE_TYPES = {"validation", "calcul", "controle", "autre"}
DATA_NATURES = {"entree", "sortie", "reference"}


# ─── Modèles ──────────────────────────────────────────────────

class ToolCreate(BaseModel):
    name: str
    color: Optional[str] = None


class ToolUpdate(BaseModel):
    # Renommer : le nouveau nom est réécrit dans toutes les procédures (manager/tool_references.py)
    name: Optional[str] = None
    color: Optional[str] = None
    # Charte graphique de l'applicatif (CSS), appliquée à la page HTML de chacun de ses écrans
    design_css: Optional[str] = None
    # Fiche d'identité (database/tools_identite.sql) ; une chaîne vide efface la valeur
    description: Optional[str] = None
    vendor: Optional[str] = None
    business_owner: Optional[str] = None
    it_owner: Optional[str] = None
    lifecycle: Optional[str] = None
    criticality: Optional[str] = None


_IDENTITE = ("description", "vendor", "business_owner", "it_owner", "lifecycle", "criticality")
LIFECYCLE_FR = {"en_projet": "En projet", "en_service": "En service", "en_remplacement": "En remplacement", "retire": "Retiré"}
CRITICALITY_FR = {"haute": "Haute", "moyenne": "Moyenne", "faible": "Faible"}


class ToolScreenUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    # Page de l'écran (HTML sans script), affichée dans un iframe isolé avec design_css
    html: Optional[str] = None


class ToolScreenCreate(BaseModel):
    name: str
    description: Optional[str] = None


class ToolScreenFieldCreate(BaseModel):
    name: str
    field_type: str = "texte"
    required: bool = False
    example_value: Optional[str] = None


class ToolScreenFieldUpdate(BaseModel):
    name: Optional[str] = None
    field_type: Optional[str] = None
    required: Optional[bool] = None
    example_value: Optional[str] = None


class ToolCodeCreate(BaseModel):
    code_type: str
    code: str
    language: Optional[str] = None  # pertinent seulement pour code_type == "informatique"
    description: Optional[str] = None


class ToolBusinessRuleCreate(BaseModel):
    rule: str
    rule_type: str = "autre"
    description: Optional[str] = None


class ToolDataEntityCreate(BaseModel):
    name: str
    nature: str = "reference"
    description: Optional[str] = None


# ─── Outils : recherche / création (picker chercher-ou-créer) ─

@router.get("")
def search_tools(q: str = "", limit: int = 20):
    """Recherche pour le picker chercher-ou-créer (RACIMatrix.tsx en est l'inspiration)."""
    db = get_supabase()
    query = db.table("tools").select("id, name, color").order("name").limit(limit)
    if q.strip():
        query = query.ilike("name", f"%{q.strip()}%")
    result = query.execute()
    return {"success": True, "tools": result.data, "total": len(result.data)}


@router.post("")
def create_tool(body: ToolCreate):
    name = " ".join(body.name.split())
    if not name:
        raise HTTPException(400, "Le nom de l'outil est requis")
    db = get_supabase()

    # Chercher-ou-créer : un nom déjà présent (aux majuscules et espaces près) renvoie
    # l'outil existant — « sharepoint  » ne crée pas un doublon de « SharePoint ».
    existing = _same_name_tool(db, name, except_id="")
    if existing:
        return {"success": True, "tool": _tool_or_404(db, existing["id"]), "created": False}

    result = db.table("tools").insert({"name": name, "color": body.color}).execute()
    return {"success": True, "tool": result.data[0], "created": True}


# ─── Gestion des applicatifs (Référentiel > Applicatifs) ──────

@router.get("/inventory")
def tools_inventory():
    """Les applicatifs du référentiel avec leur usage, les noms cités par des étapes sans être au référentiel,
    et les écritures d'un même nom à unifier (proposées, jamais appliquées d'office)."""
    import collections
    from manager.tool_references import names_in, norm, spelling_key
    from routers.orchestration_router import _get_latest_workflows
    db = get_supabase()
    tools = db.table("tools").select("id, name, color").order("name").execute().data or []
    screens = collections.Counter(s["tool_id"] for s in db.table("tool_screens").select("tool_id").execute().data or [])
    refs = {norm(t["name"]) for t in tools}
    steps: Dict[str, int] = collections.Counter()
    procs: Dict[str, set] = collections.defaultdict(set)
    spelling: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for wf in _get_latest_workflows():
        for w in (wf, wf.get("_tobe")):
            if not w:
                continue
            for row in w.get("workflow_json") or []:
                if not isinstance(row, dict):
                    continue
                for n in names_in(row.get("outil"), refs):
                    steps[norm(n)] += 1
                    procs[norm(n)].add(wf["id"])
                    spelling[norm(n)][n] += 1
    out_tools = [{**t, "screens": screens.get(t["id"], 0), "etapes": steps.get(norm(t["name"]), 0),
                  "procedures": len(procs.get(norm(t["name"]), ()))} for t in tools]
    unreferenced = sorted(({"name": spelling[k].most_common(1)[0][0], "etapes": steps[k], "procedures": len(procs[k])}
                           for k in steps if k not in refs), key=lambda u: (-u["etapes"], u["name"].casefold()))
    groups: Dict[str, list] = collections.defaultdict(list)
    for t in out_tools:
        groups[spelling_key(t["name"])].append({"name": t["name"], "tool_id": t["id"], "etapes": t["etapes"]})
    for u in unreferenced:
        groups[spelling_key(u["name"])].append({"name": u["name"], "tool_id": None, "etapes": u["etapes"]})
    variants = [sorted(g, key=lambda x: (x["tool_id"] is None, -x["etapes"])) for g in groups.values() if len(g) > 1]
    return {"success": True, "tools": out_tools, "unreferenced": unreferenced, "variants": variants}


class ToolAttach(BaseModel):
    names: List[str]


@router.post("/{tool_id}/attach")
def attach_names(tool_id: str, body: ToolAttach, request: Request):
    """Rattacher à un applicatif du référentiel des noms cités par des étapes (autre écriture, ancien nom) :
    ces noms sont remplacés par le sien dans toutes les procédures."""
    access = _require_steward(request)
    names = [n for n in (" ".join(x.split()) for x in body.names) if n]
    if not names:
        raise HTTPException(400, "Aucun nom à rattacher")
    db = get_supabase()
    tool = _tool_or_404(db, tool_id)
    from manager.tool_references import rename_everywhere
    renamed = rename_everywhere(db, names, tool["name"])
    from manager.access_control import audit, current_org
    audit("applicatif.rattache", access.user, current_org(request), "tool", tool_id,
          {"noms": names, "applicatif": tool["name"], "procedures": renamed})
    return {"success": True, "tool": tool, "procedures_updated": renamed}


# ─── Dossier applicatif (Word) : le bout en bout d'un applicatif dans les procédures ──

class DossierStep(BaseModel):
    id: str
    etape: str = ""
    acteur: str = ""
    departement: str = ""
    applicatifs: str = ""
    description: str = ""
    declencheur: str = ""
    ecrans: List[str] = []


class DossierProcedure(BaseModel):
    title: str
    ref: str = ""
    objet: str = ""  # objet de la procédure, tel que rédigé dans sa fiche
    image: Optional[str] = None  # PNG en data URL : le sous-logigramme
    steps: List[DossierStep] = []
    regles: List[str] = []


class DossierEchangeDetail(BaseModel):
    nature: str
    procedure: str
    etape: str
    suivante: str = ""


class DossierEchange(BaseModel):
    applicatif: str
    meme_etape: int = 0
    sortants: int = 0
    entrants: int = 0
    procedures: int = 0
    details: List[DossierEchangeDetail] = []


class DossierChamp(BaseModel):
    name: str
    field_type: str = "texte"
    required: bool = False
    example_value: Optional[str] = None


class DossierEcran(BaseModel):
    name: str
    description: Optional[str] = None
    image: Optional[str] = None  # PNG en data URL : la page dessinée de l'écran
    fields: List[DossierChamp] = []


class DossierLigne(BaseModel):
    type: str = ""
    name: str
    description: Optional[str] = None


class DossierFiche(BaseModel):
    # identité (libellés déjà en français : « En service », « Haute »)
    description: str = ""
    editeur: str = ""
    responsable_metier: str = ""
    responsable_it: str = ""
    cycle_de_vie: str = ""
    criticite: str = ""
    ecrans: List[DossierEcran] = []
    codes: List[DossierLigne] = []
    regles: List[DossierLigne] = []
    donnees: List[DossierLigne] = []


class DossierBody(BaseModel):
    tool: str
    version: str = "AS IS"
    procedures: List[DossierProcedure]
    echanges: List[DossierEchange] = []
    fiche: Optional[DossierFiche] = None
    organisation: str = ""


_TYPES_CHAMP = {"texte": "Texte", "nombre": "Nombre", "date": "Date", "liste": "Liste", "case": "Case à cocher",
                "fichier": "Pièce jointe", "affichage": "Affiché"}
_TYPES_CODE = {"transaction": "Transaction", "produit": "Produit", "erreur": "Erreur", "informatique": "Informatique"}
_TYPES_REGLE = {"validation": "Validation", "calcul": "Calcul", "controle": "Contrôle", "autre": "Autre"}
_NATURES = {"entree": "Entrée", "sortie": "Sortie", "reference": "Référence"}


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' if n > 1 else ''}"


def _usage(pairs) -> str:
    """« 3 étapes, 2 procédures » : où un élément sert, en chiffres."""
    if not pairs:
        return ""
    procs = {p.title for p, _ in pairs}
    return f"{_plural(len(pairs), 'étape')}, {_plural(len(procs), 'procédure')}"


def _inventaire_reprise(body, usages: dict, ops: dict) -> list:
    """Ce qu'un système cible devra reprendre de l'applicatif, par nature, avec une référence par élément.
    Tout vient du dossier (fiche et procédures) ; la couverture cible reste vide : elle se décide en atelier."""
    fiche = body.fiche or DossierFiche()
    groupes = []

    def groupe(title: str, prefix: str, rows: list):
        groupes.append((title, [[f"{prefix}{i:02d}", *r, ""] for i, r in enumerate(rows, 1)]))

    ecrans = []
    for e in fiche.ecrans:
        req = sum(1 for f in e.fields if f.required)
        detail = _plural(len(e.fields), "champ") + (f", dont {req} obligatoire{'s' if req > 1 else ''}" if req else "")
        if e.fields:
            detail += "\n" + ", ".join(f.name for f in e.fields)
        ecrans.append([e.name, detail, _usage(usages.get(e.name, []))])
    groupe("Écrans et champs", "E", ecrans)
    groupe("Opérations sans écran décrit", "O",
           [[label, "Dans : " + ", ".join(sorted(ps)), _plural(len(ps), "procédure")]
            for label, ps in sorted(ops.items(), key=lambda kv: (-len(kv[1]), kv[0]))])
    groupe("Codes", "C", [[f"{c.name}", " : ".join(x for x in (_TYPES_CODE.get(c.type, c.type), c.description or "") if x), ""]
                          for c in fiche.codes])
    groupe("Règles propres à l'applicatif", "R",
           [[x.name, " : ".join(v for v in (_TYPES_REGLE.get(x.type, x.type), x.description or "") if v), ""] for x in fiche.regles])
    groupe("Règles de gestion des procédures", "G",
           [[p.title, r, ""] for p in body.procedures for r in p.regles])
    groupe("Données", "D", [[x.name, " : ".join(v for v in (_NATURES.get(x.type, x.type), x.description or "") if v), ""] for x in fiche.donnees])
    groupe("Interfaces", "I", [[e.applicatif, ", ".join(v for v in (
        f"{_plural(e.meme_etape, 'étape')} en commun" if e.meme_etape else "",
        f"{e.sortants} passage{'s' if e.sortants > 1 else ''} vers {e.applicatif}" if e.sortants else "",
        f"{e.entrants} passage{'s' if e.entrants > 1 else ''} depuis {e.applicatif}" if e.entrants else "") if v),
        _plural(e.procedures, "procédure")] for e in body.echanges])
    return [(t, rows) for t, rows in groupes if rows]


@router.post("/dossier-word")
def dossier_word(body: DossierBody):
    """Dossier Word d'un applicatif, prêt à remettre. Il répond, dans l'ordre, aux questions qu'on se pose sur un
    applicatif : à quoi il sert (où il intervient, ce qu'il permet de faire, avec qui il échange), avec quels écrans,
    sur quel référentiel, par quelles interfaces, et dans quels parcours (sous-logigramme et déroulé par procédure).
    Tout vient des procédures et de la fiche de l'applicatif : aucun texte inventé, aucune intelligence artificielle."""
    from collections import defaultdict
    from datetime import date
    from fastapi.responses import Response
    from processor.word_pro import ProDoc

    tool, procs = body.tool, body.procedures
    fiche = body.fiche or DossierFiche()
    steps = [(p, s) for p in procs for s in p.steps]
    n_steps = len(steps)

    # étapes qui citent chaque écran (dans les procédures de ce dossier)
    usages: dict = defaultdict(list)
    for p, s in steps:
        for name in s.ecrans:
            usages[name].append((p, s))

    d = ProDoc(tool, f"Fonctions, écrans et parcours dans les procédures {body.version}",
               header_label=f"Dossier applicatif {tool}, {body.version}")
    facts = [("Applicatif", tool), ("Processus", body.version), ("Procédures", str(len(procs))),
             ("Étapes réalisées avec l'applicatif", str(n_steps))]
    identite = [("Éditeur", fiche.editeur), ("Responsable métier", fiche.responsable_metier),
                ("Responsable informatique", fiche.responsable_it), ("Cycle de vie", fiche.cycle_de_vie),
                ("Criticité", fiche.criticite)]
    facts[1:1] = [(k, v) for k, v in identite if v]
    if fiche.ecrans:
        facts.append(("Écrans décrits", str(len(fiche.ecrans))))
    if body.echanges:
        facts.append(("Applicatifs en relation", str(len(body.echanges))))
    if body.organisation:
        facts.insert(0, ("Organisation", body.organisation))
    facts.append(("Édité le", date.today().strftime("%d/%m/%Y")))
    d.cover("Dossier applicatif", facts)
    d.toc()

    part = 0

    def partie(title: str) -> int:
        nonlocal part
        part += 1
        d.h1(f"{part}. {title}")
        return part

    # ── 1. Rôle de l'applicatif ────────────────────────────────────────────────
    n = partie("Rôle de l'applicatif")
    # identité d'abord : ce que l'applicatif fait, qui en répond, où il en est
    if fiche.description:
        d.callout(fiche.description)
    d.fields(identite, label_cm=4.4)
    figures = [(str(len(procs)), _plural(len(procs), "procédure").split(" ", 1)[1]),
               (str(n_steps), _plural(n_steps, "étape").split(" ", 1)[1])]
    if fiche.ecrans:
        figures.append((str(len(fiche.ecrans)), _plural(len(fiche.ecrans), "écran").split(" ", 1)[1]))
    if body.echanges:
        figures.append((str(len(body.echanges)), "applicatifs en relation" if len(body.echanges) > 1 else "applicatif en relation"))
    d.key_figures(figures)

    # 1.1 où il intervient : par service, avec ses acteurs
    services: dict = defaultdict(lambda: {"acteurs": set(), "etapes": 0, "procs": set()})
    for p, s in steps:
        k = s.departement or s.acteur or "Non précisé"
        services[k]["etapes"] += 1
        services[k]["procs"].add(p.title)
        if s.acteur and s.acteur != k:
            services[k]["acteurs"].add(s.acteur)
    d.h2(f"{n}.1 Où il intervient")
    d.para(f"{tool} est utilisé dans {_plural(len(procs), 'procédure')} {body.version}, sur {_plural(n_steps, 'étape')}, "
           f"par {_plural(len(services), 'service')}.")
    d.table(["Service", "Acteurs", "Étapes", "Procédures"],
            [[k, ", ".join(sorted(v["acteurs"])), v["etapes"], len(v["procs"])]
             for k, v in sorted(services.items(), key=lambda kv: -kv[1]["etapes"])],
            [5.2, 7.2, 2.2, 2.4], num_cols=(2, 3), bold_first=True)

    # 1.2 ce qu'il permet de faire : ses fonctions (écrans), puis les opérations sans écran rattaché
    d.h2(f"{n}.2 Ce qu'il permet de faire")
    if fiche.ecrans:
        d.table(["Fonction (écran)", "Ce qu'elle couvre", "Étapes"],
                [[e.name, e.description or "", len(usages.get(e.name, [])) or ""] for e in fiche.ecrans],
                [4.6, 10.4, 2], num_cols=(2,), bold_first=True)
    ops: dict = defaultdict(set)
    for p, s in steps:
        if not s.ecrans:
            ops[s.etape].add(p.title)
    if ops:
        if fiche.ecrans:
            d.h3("Opérations sans écran rattaché")
        d.table(["Opération réalisée avec l'applicatif", "Procédures"],
                [[label, "\n".join(sorted(ps))] for label, ps in sorted(ops.items(), key=lambda kv: (-len(kv[1]), kv[0]))],
                [8, 9], bold_first=True, size=9)

    # 1.3 avec qui il échange
    if body.echanges:
        d.h2(f"{n}.3 Avec quels applicatifs")
        top = sorted(body.echanges, key=lambda e: -(e.meme_etape + e.sortants + e.entrants))
        d.para(f"{tool} partage des étapes ou s'enchaîne avec {_plural(len(top), 'applicatif')} : "
               + ", ".join(e.applicatif for e in top) + ". La partie Interfaces en donne le détail.")

    # ── 2. Fonctions et écrans ─────────────────────────────────────────────────
    if fiche.ecrans:
        n = partie("Fonctions et écrans")
        for i, e in enumerate(fiche.ecrans, 1):
            h = d.h2(f"{n}.{i} {e.name}")
            h.paragraph_format.page_break_before = i > 1
            if e.description:
                d.para(e.description).paragraph_format.keep_with_next = True
            if e.image:
                d.figure(e.image, f"écran « {e.name} »", max_width_cm=17, max_height_cm=13, border=True)
            u = usages.get(e.name, [])
            if u:
                d.h3("Étapes qui l'utilisent")
                d.table(["Procédure", "Étape", "Acteur"], [[p.title, s.etape, s.acteur] for p, s in u], [6.5, 6.5, 4], size=9)
            if e.fields:
                d.h3("Champs")
                d.table(["Champ", "Type", "Obligatoire", "Exemple"],
                        [[f.name, _TYPES_CHAMP.get(f.field_type, f.field_type), "Oui" if f.required else "", f.example_value or ""] for f in e.fields],
                        [5.6, 2.8, 2.4, 6.2], bold_first=True, size=9)

    # ── 3. Référentiel ─────────────────────────────────────────────────────────
    if fiche.codes or fiche.regles or fiche.donnees:
        n = partie("Référentiel de l'applicatif")
        k = 0
        if fiche.codes:
            k += 1; d.h2(f"{n}.{k} Codes")
            d.table(["Type", "Code", "Description"],
                    [[_TYPES_CODE.get(c.type, c.type), c.name, c.description or ""] for c in fiche.codes], [2.8, 4.2, 10], size=9)
        if fiche.regles:
            k += 1; d.h2(f"{n}.{k} Règles propres à l'applicatif")
            d.table(["Type", "Règle", "Description"],
                    [[_TYPES_REGLE.get(r_.type, r_.type), r_.name, r_.description or ""] for r_ in fiche.regles], [2.6, 4.6, 9.8], size=9)
        if fiche.donnees:
            k += 1; d.h2(f"{n}.{k} Données")
            d.table(["Nature", "Donnée", "Description"],
                    [[_NATURES.get(x.type, x.type), x.name, x.description or ""] for x in fiche.donnees], [2.6, 4.6, 9.8], size=9)

    # ── 4. Interfaces ──────────────────────────────────────────────────────────
    if body.echanges:
        n = partie("Interfaces avec les autres applicatifs")
        d.para("Relevées dans l'enchaînement des étapes : deux applicatifs sur une même étape, ou une étape de l'un "
               "suivie d'une étape de l'autre.")
        d.table(["Applicatif", "Même étape", f"{tool} puis lui", f"Lui puis {tool}", "Procédures"],
                [[e.applicatif, e.meme_etape, e.sortants, e.entrants, e.procedures] for e in body.echanges],
                [5.6, 2.6, 3, 3, 2.8], num_cols=(1, 2, 3, 4), bold_first=True)
        k = 0
        for e in body.echanges:
            if not e.details:
                continue
            k += 1
            d.h2(f"{n}.{k} {e.applicatif}")
            d.table(["Nature", "Procédure", "Étape", "Étape suivante"],
                    [[x.nature, x.procedure, x.etape, x.suivante] for x in e.details], [3.4, 5, 4.3, 4.3], size=9)

    # ── 5. Parcours dans les procédures ────────────────────────────────────────
    n = partie("Parcours dans les procédures")
    for i, p in enumerate(procs, 1):
        h = d.h2(f"{n}.{i} {p.title}")
        h.paragraph_format.page_break_before = i > 1
        p_actors = sorted({s.acteur for s in p.steps if s.acteur})
        d.muted(", ".join(x for x in (f"Réf. {p.ref}" if p.ref else "", _plural(len(p.steps), "étape") + f" avec {tool}",
                                       ("acteurs : " + ", ".join(p_actors)) if p_actors else "") if x))
        if p.objet:
            d.callout(p.objet)
        if p.image:
            d.figure(p.image, f"étapes de « {p.title} » réalisées avec {tool}", max_height_cm=12)
        d.h3("Déroulé")
        d.table(["N°", "Étape", "Acteur", "Description"],
                [[s.id,
                  s.etape
                  + (f"\nApplicatifs : {s.applicatifs}" if s.applicatifs and s.applicatifs.strip().lower() != tool.lower() else "")
                  + (f"\nDéclencheur : {s.declencheur}" if s.declencheur else "")
                  + (f"\nÉcrans : {', '.join(s.ecrans)}" if s.ecrans else ""),
                  s.acteur + (f"\n{s.departement}" if s.departement and s.departement != s.acteur else ""),
                  s.description] for s in p.steps],
                [1, 5, 3.4, 7.6], num_cols=(0,))
        if p.regles:
            d.h3(f"Règles de gestion qui citent {tool}")
            d.bullets(p.regles)

    # ── Annexe : inventaire de reprise ─────────────────────────────────────────
    groupes = _inventaire_reprise(body, usages, ops)
    if groupes:
        d.h1("Annexe. Inventaire de reprise")
        total = sum(len(rows) for _, rows in groupes)
        d.para(f"Ce qu'un système cible devra reprendre de {tool} : {_plural(total, 'élément')}, relevés dans la fiche "
               "de l'applicatif et dans les procédures. La colonne « Couverture cible » se remplit en atelier : "
               "Standard, Paramétrage, Développement, Changement de procédure ou Abandon.")
        for t, rows in groupes:
            d.h2(t)
            d.table(["Réf.", "Élément", "À reprendre", "Utilisé dans", "Couverture cible"], rows,
                    [1.3, 4, 6.4, 3, 2.3], size=9)

    name = "".join(c if (c.isascii() and c.isalnum()) or c in " -_+" else " " for c in tool).strip() or "applicatif"
    return Response(d.bytes(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="Dossier {name}.docx"'})


@router.get("/{tool_id}")
def get_tool(tool_id: str):
    db = get_supabase()
    tool = db.table("tools").select("*").eq("id", tool_id).execute()
    if not tool.data:
        raise HTTPException(404, "Outil introuvable")

    screens = db.table("tool_screens").select("*").eq("tool_id", tool_id).order("created_at").execute()
    codes = db.table("tool_codes").select("*").eq("tool_id", tool_id).order("code_type").execute()
    business_rules = db.table("tool_business_rules").select("*").eq("tool_id", tool_id).order("created_at").execute()
    data_entities = db.table("tool_data_entities").select("*").eq("tool_id", tool_id).order("name").execute()

    screens_with_fields = []
    for screen in screens.data:
        fields = (
            db.table("tool_screen_fields")
            .select("*")
            .eq("screen_id", screen["id"])
            .order("sort_order")
            .order("created_at")  # ordre de saisie à sort_order égal (champs ajoutés avant que sort_order soit renseigné)
            .execute()
        )
        screens_with_fields.append({**screen, "fields": fields.data})

    return {
        "success": True, "tool": tool.data[0], "screens": screens_with_fields, "codes": codes.data,
        "business_rules": business_rules.data, "data_entities": data_entities.data,
    }


def _require_steward(request: Request):
    """Renommer, fusionner ou supprimer un applicatif touche toutes les procédures : pilotage seulement."""
    from manager.access_control import require_role
    return require_role("admin", "pilote")(request)


def _tool_or_404(db, tool_id: str) -> dict:
    res = db.table("tools").select("id, name, color").eq("id", tool_id).execute()
    if not res.data:
        raise HTTPException(404, "Applicatif introuvable")
    return res.data[0]


def _same_name_tool(db, name: str, except_id: str) -> Optional[dict]:
    from manager.tool_references import norm
    for t in db.table("tools").select("id, name").execute().data or []:
        if t["id"] != except_id and norm(t["name"]) == norm(name):
            return t
    return None


@router.put("/{tool_id}")
def update_tool(tool_id: str, body: ToolUpdate, request: Request):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"success": True}
    db = get_supabase()
    renamed = 0
    if "name" in updates:
        from manager.tool_references import rename_everywhere
        new = " ".join(updates["name"].split())
        if not new:
            raise HTTPException(400, "Le nom de l'applicatif est requis")
        current = _tool_or_404(db, tool_id)
        if new == current["name"]:
            updates.pop("name")
        else:
            access = _require_steward(request)
            other = _same_name_tool(db, new, tool_id)
            if other:
                raise HTTPException(409, f"Un applicatif « {other['name']} » existe déjà : fusionnez les deux plutôt que de renommer.")
            updates["name"] = new
            renamed = rename_everywhere(db, [current["name"]], new)
            from manager.access_control import audit, current_org
            audit("applicatif.renomme", access.user, current_org(request), "tool", tool_id,
                  {"avant": current["name"], "apres": new, "procedures": renamed})
        if not updates:
            return {"success": True, "tool": current, "procedures_updated": 0}
    for k in _IDENTITE:
        if k in updates:
            updates[k] = " ".join(updates[k].split()) if k != "description" else updates[k].strip()
            updates[k] = updates[k] or None
    if updates.get("lifecycle") and updates["lifecycle"] not in LIFECYCLE_FR:
        raise HTTPException(400, "Cycle de vie inconnu")
    if updates.get("criticality") and updates["criticality"] not in CRITICALITY_FR:
        raise HTTPException(400, "Criticité inconnue")
    try:
        result = db.table("tools").update(updates).eq("id", tool_id).execute()
    except Exception as e:
        if any(k in updates for k in _IDENTITE) and ("column" in str(e).lower() or "PGRST204" in str(e)):
            raise HTTPException(409, "La fiche d'identité n'est pas encore installée en base : "
                                     "appliquer le script clinic/database/tools_identite.sql.")
        raise
    if not result.data:
        raise HTTPException(404, "Outil introuvable")
    return {"success": True, "tool": result.data[0], "procedures_updated": renamed}


def _tool_usages(name: str) -> List[dict]:
    """Procédures (AS IS et TO BE, dernière version) dont des étapes utilisent l'applicatif."""
    from routers.orchestration_router import _get_latest_workflows
    from manager.tool_references import steps_using
    out = []
    for wf in _get_latest_workflows():
        for w in (wf, wf.get("_tobe")):
            if not w:
                continue
            steps = steps_using(w.get("workflow_json"), name)
            if steps:
                out.append({"workflow_id": w["id"], "procedure_title": w.get("title") or "",
                            "tobe": w is not wf, "steps": steps})
    return out


@router.get("/{tool_id}/usages")
def get_tool_usages(tool_id: str):
    """Les procédures et les étapes qui utilisent l'applicatif (avant de le supprimer ou de le fusionner)."""
    db = get_supabase()
    tool = _tool_or_404(db, tool_id)
    return {"success": True, "usages": _tool_usages(tool["name"])}


class ToolMerge(BaseModel):
    into_id: str


_TOOL_CHILDREN = ("tool_screens", "tool_codes", "tool_business_rules", "tool_data_entities")


@router.post("/{tool_id}/merge")
def merge_tool(tool_id: str, body: ToolMerge, request: Request):
    """Fusionner un doublon dans un autre applicatif : ses écrans, codes, règles et données passent à
    l'applicatif gardé (les écrans choisis sur les étapes restent valables), son nom est remplacé dans
    toutes les procédures, puis il est supprimé du référentiel."""
    access = _require_steward(request)
    if body.into_id == tool_id:
        raise HTTPException(400, "Choisissez un autre applicatif que lui-même")
    db = get_supabase()
    source, target = _tool_or_404(db, tool_id), _tool_or_404(db, body.into_id)
    from manager.tool_references import rename_everywhere
    moved = {}
    for table in _TOOL_CHILDREN:
        res = db.table(table).update({"tool_id": target["id"]}).eq("tool_id", source["id"]).execute()
        moved[table] = len(res.data or [])
    renamed = rename_everywhere(db, [source["name"]], target["name"])
    db.table("tools").delete().eq("id", source["id"]).execute()
    from manager.access_control import audit, current_org
    audit("applicatif.fusionne", access.user, current_org(request), "tool", target["id"],
          {"supprime": source["name"], "garde": target["name"], "procedures": renamed, **moved})
    return {"success": True, "tool": target, "procedures_updated": renamed, "moved": moved}


@router.delete("/{tool_id}")
def delete_tool(tool_id: str, request: Request):
    """Supprimer un applicatif qui n'est plus utilisé par aucune procédure (sinon : le fusionner)."""
    access = _require_steward(request)
    db = get_supabase()
    tool = _tool_or_404(db, tool_id)
    usages = _tool_usages(tool["name"])
    if usages:
        names = ", ".join(f"« {u['procedure_title']} »" for u in usages[:3]) + (" …" if len(usages) > 3 else "")
        raise HTTPException(409, f"« {tool['name']} » est utilisé par {len(usages)} procédure(s) ({names}). "
                                 f"Changez l'applicatif de ces étapes, ou fusionnez-le avec un autre.")
    screen_ids = [r["id"] for r in db.table("tool_screens").select("id").eq("tool_id", tool_id).execute().data or []]
    if screen_ids:
        db.table("tool_screen_fields").delete().in_("screen_id", screen_ids).execute()
    for table in _TOOL_CHILDREN:
        db.table(table).delete().eq("tool_id", tool_id).execute()
    db.table("tools").delete().eq("id", tool_id).execute()
    from manager.access_control import audit, current_org
    audit("applicatif.supprime", access.user, current_org(request), "tool", tool_id, {"nom": tool["name"]})
    return {"success": True}


@router.get("/{tool_id}/screen-usages")
def get_screen_usages(tool_id: str):
    """Vue inverse écran → étapes : quelles étapes de quelles procédures ont sélectionné
    chaque écran de l'outil (enrichments_json[step_id].ecrans). Dernière version de
    chaque procédure seulement, comme le reste de l'orchestration."""
    from routers.orchestration_router import _get_latest_workflows

    db = get_supabase()
    screens = db.table("tool_screens").select("id").eq("tool_id", tool_id).execute()
    usages = {s["id"]: [] for s in screens.data}
    if not usages:
        return {"success": True, "usages": usages}

    # Calcul côté base si database/procedure_links_functions.sql est appliqué
    try:
        rows = db.rpc("screen_step_usages", {"p_screen_ids": list(usages)}).execute().data or []
        for r in rows:
            usages[r["screen_id"]].append({k: r[k] for k in ("workflow_id", "procedure_title", "step_id", "step_name")})
        return {"success": True, "usages": usages}
    except Exception as e:
        logger.warning(f"screen_step_usages indisponible, calcul Python ({e})")

    for wf in _get_latest_workflows():
        enrichments = wf.get("enrichments_json") or {}
        step_names = {
            str(row.get("id")): row.get("étape") or ""
            for row in (wf.get("workflow_json") or []) if isinstance(row, dict)
        }
        for step_id, enr in enrichments.items():
            if step_id.startswith("__") or not isinstance(enr, dict):
                continue
            for screen_id in enr.get("ecrans") or []:
                if screen_id in usages:
                    usages[screen_id].append({
                        "workflow_id": wf["id"],
                        "procedure_title": wf.get("title") or "",
                        "step_id": step_id,
                        "step_name": step_names.get(step_id, ""),
                    })

    return {"success": True, "usages": usages}


# ─── Écrans ───────────────────────────────────────────────────

@router.post("/{tool_id}/screens")
async def add_screen(
    tool_id: str,
    name: str = Form(...),
    description: str = Form(""),
    screenshot: Optional[UploadFile] = File(default=None),
):
    db = get_supabase()
    if not db.table("tools").select("id").eq("id", tool_id).execute().data:
        raise HTTPException(404, "Outil introuvable")

    screenshot_path = None
    if screenshot and screenshot.filename:
        raw = await screenshot.read()
        if raw:
            safe_name = f"{uuid.uuid4().hex}_{screenshot.filename}"
            # Même bucket que le reste de l'app (upload_file_to_storage), préfixé par
            # tool_id au lieu de session_id — voir supabase_client.py.
            screenshot_path = upload_file_to_storage(
                session_id=f"tools/{tool_id}", filename=safe_name, file_data=raw, file_type="image",
            )

    result = db.table("tool_screens").insert({
        "tool_id": tool_id, "name": name, "description": description,
        "screenshot_path": screenshot_path,
    }).execute()
    return {"success": True, "screen": result.data[0]}


@router.get("/screens/{screen_id}/screenshot")
def get_screen_screenshot(screen_id: str):
    """Reproxy la capture depuis le bucket privé — le bucket n'est pas public
    (voir regulatory_impact_processor.py pour le même pattern download+reproxy)."""
    from fastapi.responses import Response

    db = get_supabase()
    screen = db.table("tool_screens").select("screenshot_path").eq("id", screen_id).execute()
    if not screen.data or not screen.data[0].get("screenshot_path"):
        raise HTTPException(404, "Aucune capture pour cet écran")
    data = download_file_from_storage(screen.data[0]["screenshot_path"])
    return Response(content=data, media_type="image/png")


@router.put("/screens/{screen_id}")
def update_screen(screen_id: str, body: ToolScreenUpdate):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"success": True}
    db = get_supabase()
    result = db.table("tool_screens").update(updates).eq("id", screen_id).execute()
    if not result.data:
        raise HTTPException(404, "Écran introuvable")
    return {"success": True, "screen": result.data[0]}


@router.delete("/screens/{screen_id}")
def delete_screen(screen_id: str):
    db = get_supabase()
    db.table("tool_screens").delete().eq("id", screen_id).execute()
    return {"success": True}


# ─── Champs d'un écran ────────────────────────────────────────

@router.post("/screens/{screen_id}/fields")
def add_field(screen_id: str, body: ToolScreenFieldCreate):
    if body.field_type not in FIELD_TYPES:
        raise HTTPException(400, f"field_type doit être parmi {sorted(FIELD_TYPES)}")
    db = get_supabase()
    # Le nouveau champ se place après les autres : c'est l'ordre affiché sur la maquette
    last = (db.table("tool_screen_fields").select("sort_order").eq("screen_id", screen_id)
            .order("sort_order", desc=True).limit(1).execute())
    result = db.table("tool_screen_fields").insert({
        "screen_id": screen_id, "name": body.name, "field_type": body.field_type,
        "required": body.required, "example_value": body.example_value,
        "sort_order": (last.data[0]["sort_order"] + 1) if last.data else 0,
    }).execute()
    return {"success": True, "field": result.data[0]}


@router.put("/fields/{field_id}")
def update_field(field_id: str, body: ToolScreenFieldUpdate):
    if body.field_type and body.field_type not in FIELD_TYPES:
        raise HTTPException(400, f"field_type doit être parmi {sorted(FIELD_TYPES)}")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        return {"success": True}
    db = get_supabase()
    result = db.table("tool_screen_fields").update(updates).eq("id", field_id).execute()
    return {"success": True, "field": result.data[0] if result.data else None}


@router.delete("/fields/{field_id}")
def delete_field(field_id: str):
    db = get_supabase()
    db.table("tool_screen_fields").delete().eq("id", field_id).execute()
    return {"success": True}


# ─── Extraction des champs assistée par IA ─────────────────────

@router.post("/screens/{screen_id}/extract-fields")
async def extract_fields(screen_id: str):
    """
    Propose une liste de champs à partir de la capture déjà associée à l'écran, via
    Gemini vision (même technique que img_processor.py — prompt + image). Ne sauvegarde
    rien automatiquement : retourne une proposition, à confirmer/corriger côté frontend
    avant tout appel à add_field — voir la consigne "ne rien décider silencieusement"
    dans referentiel-outils.md.
    """
    db = get_supabase()
    screen = db.table("tool_screens").select("screenshot_path").eq("id", screen_id).execute()
    if not screen.data or not screen.data[0].get("screenshot_path"):
        raise HTTPException(400, "Cet écran n'a pas de capture — ajoutez-en une d'abord")

    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(500, "GOOGLE_API_KEY non configurée")

    image_bytes = download_file_from_storage(screen.data[0]["screenshot_path"])
    prompt = get_tool_screen_extraction_prompt()
    image_part = genai_types.Part.from_bytes(data=image_bytes, mime_type="image/png")

    # Passe par GeminiModelManager plutôt qu'un genai.Client() nu — même pattern que
    # img_processor.py : retry + fallback Flash → Flash Lite sur 429/503/timeout, avec
    # des messages d'erreur déjà rédigés pour l'utilisateur plutôt qu'une trace brute.
    model_manager = GeminiModelManager(api_key)

    async def _extract_task(model_name: str):
        return await asyncio.wait_for(
            asyncio.to_thread(
                model_manager.get_model(model_name).generate_content,
                model=model_name,
                contents=[prompt, image_part],
                config=genai_types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                ),
            ),
            timeout=45,
        )

    result = await model_manager.execute_with_fallback(_extract_task, task_name="Extraction champs écran outil")
    if not result["success"]:
        raise HTTPException(502, result["message"])

    response = result["result"]
    try:
        parsed = json.loads(response.text)
    except (ValueError, AttributeError) as e:
        logger.error(f"Extraction champs — réponse IA non parseable : {e}")
        raise HTTPException(502, "L'IA n'a pas renvoyé un JSON exploitable, réessayez")

    fields = parsed.get("fields", [])
    for f in fields:
        if f.get("field_type") not in FIELD_TYPES:
            f["field_type"] = "texte"

    return {"success": True, "fields": fields}


# ─── Codes (catalogue par outil) ────────────────────────────────

@router.post("/{tool_id}/codes")
def add_code(tool_id: str, body: ToolCodeCreate):
    if body.code_type not in CODE_TYPES:
        raise HTTPException(400, f"code_type doit être parmi {sorted(CODE_TYPES)}")
    db = get_supabase()
    result = db.table("tool_codes").insert({
        "tool_id": tool_id, "code_type": body.code_type,
        "code": body.code, "language": body.language, "description": body.description,
    }).execute()
    return {"success": True, "code": result.data[0]}


@router.delete("/codes/{code_id}")
def delete_code(code_id: str):
    db = get_supabase()
    db.table("tool_codes").delete().eq("id", code_id).execute()
    return {"success": True}


# ─── Règles de gestion (ce que l'outil impose/vérifie, pas le processus) ────

@router.post("/{tool_id}/rules")
def add_rule(tool_id: str, body: ToolBusinessRuleCreate):
    if body.rule_type not in RULE_TYPES:
        raise HTTPException(400, f"rule_type doit être parmi {sorted(RULE_TYPES)}")
    db = get_supabase()
    result = db.table("tool_business_rules").insert({
        "tool_id": tool_id, "rule": body.rule,
        "rule_type": body.rule_type, "description": body.description,
    }).execute()
    return {"success": True, "rule": result.data[0]}


@router.delete("/rules/{rule_id}")
def delete_rule(rule_id: str):
    db = get_supabase()
    db.table("tool_business_rules").delete().eq("id", rule_id).execute()
    return {"success": True}


# ─── Données (entités/objets métier manipulés par l'outil, pas les champs UI) ─

@router.post("/{tool_id}/data-entities")
def add_data_entity(tool_id: str, body: ToolDataEntityCreate):
    if body.nature not in DATA_NATURES:
        raise HTTPException(400, f"nature doit être parmi {sorted(DATA_NATURES)}")
    db = get_supabase()
    result = db.table("tool_data_entities").insert({
        "tool_id": tool_id, "name": body.name,
        "nature": body.nature, "description": body.description,
    }).execute()
    return {"success": True, "data_entity": result.data[0]}


@router.delete("/data-entities/{entity_id}")
def delete_data_entity(entity_id: str):
    db = get_supabase()
    db.table("tool_data_entities").delete().eq("id", entity_id).execute()
    return {"success": True}
