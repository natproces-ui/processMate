"""
specifications_router.py — Génération de SFD depuis les procédures ProcessMate.

Préfixe : /api/orchestration/specifications
Persistance : table Supabase `specifications`
"""

import asyncio
import io
import json
import re
import uuid
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

import httpx
import openpyxl
from fastapi import APIRouter, HTTPException, Form, File, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from google.genai import types as genai_types
from pydantic import BaseModel

from database.supabase_client import get_supabase
from sfd.generation import generate_sfd, chat_with_sfd
from sfd.data_transformer import build_sfd_context, build_tool_context
from sfd.html_renderer import render_html  # noqa: F401 (ancien rendu à thèmes, plus servi)
from sfd.word_renderer import render_docx  # noqa: F401 (ancien rendu à thèmes)
from sfd.word_pro_renderer import render_docx_pro, render_html_pro
from sfd.controle import controler
from sfd.sources import charger_faits, faits_applicatif
from sfd.redaction import rediger_applicatif
from sfd.prototype_renderer import render_prototype
from sfd.livrables import adequation_xlsx, jira_csv, recette_xlsx
from sfd.suivi import appliquer_rattachements, fraicheur, rattachements
from urllib.parse import quote
from sfd.themes import list_themes
from sfd.schema import SFDDocument

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/orchestration/specifications",
    tags=["Spécifications SFD"],
)


# ─── MODÈLES ──────────────────────────────────────────────────────────────────

class GenerateRequest(BaseModel):
    scope_type: str                         # 'theme' | 'category' | 'subcategory' | 'procedures' | 'applicatif'
    scope_id: Optional[str] = None         # UUID taxonomy (requis sauf pour scope_type='procedures')
    procedure_ids: Optional[List[str]] = None  # requis si scope_type='procedures'
    title: Optional[str] = ""
    style: Optional[str] = "corporate_blue"


class ChatRequest(BaseModel):
    message: str
    chat_history: Optional[List[Dict[str, str]]] = []


class StyleRequest(BaseModel):
    style: str


# ─── HELPERS ──────────────────────────────────────────────────────────────────

def _get_descendant_ids(all_nodes: List[Dict], root_id: str) -> List[str]:
    """Retourne récursivement tous les IDs descendants d'un nœud taxonomique."""
    children = [n["id"] for n in all_nodes if n.get("parent_id") == root_id]
    ids = [root_id]
    for cid in children:
        ids.extend(_get_descendant_ids(all_nodes, cid))
    return ids


def _resolve_procedures(db, scope_type: str, scope_id: Optional[str], procedure_ids: Optional[List[str]]) -> List[Dict]:
    """Résout le scope en liste de rows workflow avec les colonnes nécessaires."""
    select_cols = "id, title, taxonomy_id, workflow_json, enrichments_json, procedure_metadata_json"

    if scope_type == "procedures":
        if not procedure_ids:
            raise HTTPException(400, "procedure_ids requis pour scope_type='procedures'")
        res = db.table("workflows").select(select_cols).in_("id", procedure_ids).execute()
        return res.data or []

    if not scope_id:
        raise HTTPException(400, f"scope_id requis pour scope_type='{scope_type}'")

    # Récupérer tous les nœuds, puis descendre récursivement
    all_nodes = db.table("process_taxonomy").select("id, parent_id, name, level").execute().data or []
    descendant_ids = _get_descendant_ids(all_nodes, scope_id)

    res = db.table("workflows").select(select_cols).in_("taxonomy_id", descendant_ids).execute()
    return res.data or []


def _resolve_tool_scope(tool_id: Optional[str]):
    """Périmètre « applicatif » : sa fiche et les procédures (dernière version) dont des étapes l'utilisent.
    AS IS d'abord ; la version TO BE n'est prise que si l'AS IS ne l'utilise pas."""
    if not tool_id:
        raise HTTPException(400, "scope_id (l'applicatif) requis pour scope_type='applicatif'")
    from routers.tools_router import get_tool
    from routers.orchestration_router import _get_latest_workflows
    from manager.tool_references import steps_using
    detail = get_tool(tool_id)
    name = detail["tool"]["name"]
    procedures = []
    for wf in _get_latest_workflows():
        for w in (wf, wf.get("_tobe")):
            if w and steps_using(w.get("workflow_json"), name):
                procedures.append(w)
                break
    return detail, procedures


def _resolve_scope_name(db, scope_type: str, scope_id: Optional[str]) -> str:
    """Retourne le nom du nœud taxonomique sélectionné."""
    if scope_type == "procedures":
        return "Sélection de procédures"
    if not scope_id:
        return scope_type
    row = db.table("process_taxonomy").select("name").eq("id", scope_id).execute().data
    return row[0]["name"] if row else scope_id


_FAITS_CACHE: Dict[str, tuple] = {}


def _faits(row: Dict):
    """Faits sources d'une spécification d'applicatif (fiche et procédures), gardés une minute : l'aperçu, le Word
    et le prototype ouverts à la suite ne relisent pas toute la base. Autres périmètres : None."""
    if row.get("scope_type") != "applicatif" or not row.get("scope_id"):
        return None
    import time
    key = str(row["scope_id"])
    hit = _FAITS_CACHE.get(key)
    if hit and time.monotonic() - hit[0] < 60:
        return hit[1]
    try:
        faits = charger_faits(key)
    except Exception as exc:   # la fiche reste lisible même si les procédures ne le sont pas
        logger.warning(f"[specs] Faits de l'applicatif {key} illisibles : {exc}")
        faits = None
    _FAITS_CACHE[key] = (time.monotonic(), faits)
    return faits


def _prepare(row: Dict):
    """Spécification rapprochée de ses faits sources, faits et rapport de contrôle."""
    sfd = SFDDocument(**row["sfd_json"])
    if row.get("status"):
        sfd.meta.statut = row["status"]
    faits = _faits(row)
    sfd, rapport = controler(sfd, faits)
    return sfd, faits, rapport


def _scope_label(row: Dict) -> str:
    n = len(row.get("procedure_ids") or [])
    scope = row.get("scope_name") or ""
    if row.get("scope_type") == "applicatif":
        scope = f"Applicatif {scope}"
    return ", ".join(x for x in (scope, f"{n} procédure{'s' if n > 1 else ''}" if n else "") if x)


def _spec_summary(spec: Dict) -> Dict:
    """Version allégée d'un row specification (sans sfd_json complet)."""
    return {k: v for k, v in spec.items() if k != "sfd_json"}


# ─── EXTRACTION DES SOURCES EXTERNES ─────────────────────────────────────────

_BINARY_MIME: Dict[str, str] = {
    ".pdf":  "application/pdf",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".webp": "image/webp",
    ".gif":  "image/gif",
}

_TEXT_STRIP_RE = re.compile(r"<[^>]+>")


def _excel_to_text(content: bytes) -> str:
    """Extrait le texte d'un fichier Excel (toutes les feuilles)."""
    wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    parts: List[str] = []
    for sheet in wb.worksheets:
        parts.append(f"=== Feuille : {sheet.title} ===")
        for row in sheet.iter_rows(values_only=True):
            cells = [str(c) if c is not None else "" for c in row]
            line  = " | ".join(cells).strip(" |")
            if line:
                parts.append(line)
    return "\n".join(parts)


async def _url_to_text(url: str) -> str:
    """Récupère une URL et extrait le texte brut (sans balises HTML)."""
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": "ProcessMate SFD/1.0"})
        resp.raise_for_status()
        raw  = _TEXT_STRIP_RE.sub(" ", resp.text)
        clean = re.sub(r"\s+", " ", raw).strip()
        return clean[:25_000]  # plafonné à 25k chars par URL


async def _process_sources(
    source_files: List[UploadFile],
    source_urls:  List[str],
) -> tuple[str, List[Any]]:
    """
    Retourne (additional_sources_text, image_parts).

    - Excel → texte injecté dans additional_sources
    - PDFs / images → parts Gemini multimodal
    - URLs → texte injecté dans additional_sources
    """
    text_blocks: List[str] = []
    image_parts: List[Any] = []

    for upload in source_files:
        content  = await upload.read()
        filename = upload.filename or ""
        ext      = Path(filename).suffix.lower()
        mime     = _BINARY_MIME.get(ext)

        if mime:
            # PDF ou image → part binaire pour Gemini multimodal
            image_parts.append(genai_types.Part.from_bytes(data=content, mime_type=mime))
            logger.info(f"[sources] Fichier binaire : {filename} ({mime}, {len(content)} bytes)")
        elif ext in (".xlsx", ".xls", ".xlsm"):
            try:
                text = _excel_to_text(content)
                text_blocks.append(f"--- Source Excel : {filename} ---\n{text}")
                logger.info(f"[sources] Excel extrait : {filename}")
            except Exception as exc:
                logger.warning(f"[sources] Impossible de lire Excel {filename} : {exc}")
        else:
            logger.warning(f"[sources] Format non supporté ignoré : {filename}")

    for url in source_urls:
        url = url.strip()
        if not url:
            continue
        try:
            text = await _url_to_text(url)
            text_blocks.append(f"--- Source URL : {url} ---\n{text}")
            logger.info(f"[sources] URL récupérée : {url} ({len(text)} chars)")
        except Exception as exc:
            logger.warning(f"[sources] Impossible de récupérer {url} : {exc}")

    return "\n\n".join(text_blocks), image_parts


# ─── ENDPOINTS ────────────────────────────────────────────────────────────────

@router.get("/themes")
async def get_themes():
    """Retourne les thèmes visuels disponibles."""
    return {"success": True, "themes": list_themes()}


@router.get("")
async def list_specifications(
    status: Optional[str] = None,
    scope_type: Optional[str] = None,
):
    """Liste les spécifications générées, sans le sfd_json complet."""
    db = get_supabase()
    query = db.table("specifications").select(
        "id, scope_type, scope_id, scope_name, title, style, status, version, procedure_ids, generated_by, created_at, updated_at"
    ).order("created_at", desc=True)

    if status:
        query = query.eq("status", status)
    if scope_type:
        query = query.eq("scope_type", scope_type)

    res = query.execute()
    return {"success": True, "specifications": res.data or []}


class _Fichier:
    """Fichier source lu avant la fin de la requête : une génération en arrière-plan le relit après."""

    def __init__(self, filename: str, data: bytes):
        self.filename, self._data = filename, data

    async def read(self) -> bytes:
        return self._data


async def _generer(scope_type: str, scope_id: Optional[str], proc_ids_list: Optional[List[str]], title: str,
                   style: str, user_instructions: str, urls_list: List[str], source_files: List[Any],
                   avancer=lambda _: None) -> Dict:
    """Résout le périmètre, rédige, contrôle et enregistre ; renvoie la ligne enregistrée."""
    db = get_supabase()
    avancer("Lecture de la fiche et des procédures")
    tool_detail = None
    if scope_type == "applicatif":
        tool_detail, procedures = _resolve_tool_scope(scope_id)
        if not procedures:
            raise HTTPException(404, "Aucune procédure n'utilise cet applicatif")
        scope_name = tool_detail["tool"]["name"]
    else:
        procedures = _resolve_procedures(db, scope_type, scope_id, proc_ids_list)
        if not procedures:
            raise HTTPException(404, "Aucune procédure trouvée pour ce scope")
        scope_name = _resolve_scope_name(db, scope_type, scope_id)
    title = title or (f"Spécification fonctionnelle de {scope_name}" if scope_type == "applicatif" else scope_name)
    logger.info(f"[specs/generate] scope={scope_type} name={scope_name} procs={len(procedures)} "
                f"files={len(source_files)} urls={len(urls_list)} instructions={'oui' if user_instructions else 'non'}")

    additional_sources, image_parts = await _process_sources(source_files, urls_list)

    try:
        if tool_detail is not None:
            # applicatif : faits de la base, rédaction en deux passes à schéma imposé, contrôle (sfd/redaction.py)
            faits = faits_applicatif(tool_detail, procedures)
            sfd = await rediger_applicatif(tool_detail, procedures, faits, title, instructions=user_instructions or "",
                                           complement=additional_sources or "", images=image_parts or None, avancer=avancer)
        else:
            avancer("Rédaction de la spécification")
            context = build_sfd_context(procedures=procedures, scope_type=scope_type, scope_name=scope_name,
                                        additional_sources=additional_sources)
            sfd = await generate_sfd(context=context, scope_type=scope_type, scope_name=scope_name,
                                     procedure_count=len(procedures), title=title,
                                     user_instructions=user_instructions or "", image_parts=image_parts or None)
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception(f"[specs/generate] Erreur de rédaction : {exc}")
        raise HTTPException(500, f"Erreur de génération : {exc}")

    avancer("Enregistrement")
    now = datetime.utcnow().isoformat()
    row = {
        "id": str(uuid.uuid4()), "scope_type": scope_type, "scope_id": scope_id, "scope_name": scope_name,
        "procedure_ids": [str(p["id"]) for p in procedures], "title": title, "sfd_json": sfd.model_dump(),
        "style": style or "corporate_blue", "status": "draft", "version": 1, "chat_history": [],
        "created_at": now, "updated_at": now,
    }
    try:
        res = db.table("specifications").insert(row).execute()
    except Exception as exc:
        # base pas encore à jour (contrainte sur scope_type sans « applicatif ») : la spécification est gardée
        # sous le type « procedures », le nom de l'applicatif reste dans scope_name
        if scope_type != "applicatif" or "scope_type" not in str(exc):
            raise
        logger.warning("[specs/generate] scope_type 'applicatif' refusé par la base (clinic/database/specifications_applicatif.sql)")
        row = {**row, "scope_type": "procedures", "scope_id": None, "scope_name": f"Applicatif {scope_name}"}
        res = db.table("specifications").insert(row).execute()
    if not res.data:
        raise HTTPException(500, "Échec de la sauvegarde")
    return {**res.data[0], "_procedure_count": len(procedures)}


@router.post("/generate")
async def generate_specification(
    scope_type:        str           = Form(...),
    scope_id:          Optional[str] = Form(None),
    procedure_ids:     Optional[str] = Form(None),   # JSON list encodé
    title:             Optional[str] = Form(""),
    style:             Optional[str] = Form("corporate_blue"),
    user_instructions: Optional[str] = Form(""),
    source_urls:       Optional[str] = Form(""),     # JSON list encodé
    source_files:      List[UploadFile] = File(default=[]),
):
    """Génère une spécification et répond une fois enregistrée (voir /generate/start pour l'arrière-plan)."""
    row = await _generer(scope_type, scope_id, json.loads(procedure_ids) if procedure_ids else None, title or "",
                         style or "", user_instructions or "", json.loads(source_urls) if source_urls else [], source_files)
    n = row.pop("_procedure_count")
    return {"success": True, "specification": row, "procedure_count": n}


# ─── Génération en arrière-plan ──────────────────────────────────────────────
# Une spécification d'applicatif demande quelques minutes : l'écran lance la génération puis suit son
# avancement ; l'utilisateur peut quitter, la spécification arrive dans la bibliothèque. Les tâches vivent en
# mémoire du serveur (une heure) : un redémarrage les perd, la spécification déjà enregistrée reste.

_JOBS: Dict[str, Dict[str, Any]] = {}


def _job_org() -> Optional[str]:
    from database.org_scope import current_org_id
    return current_org_id()


@router.post("/generate/start")
async def start_generation(
    scope_type:        str           = Form(...),
    scope_id:          Optional[str] = Form(None),
    procedure_ids:     Optional[str] = Form(None),
    title:             Optional[str] = Form(""),
    style:             Optional[str] = Form("corporate_blue"),
    user_instructions: Optional[str] = Form(""),
    source_urls:       Optional[str] = Form(""),
    source_files:      List[UploadFile] = File(default=[]),
):
    import asyncio, time
    fichiers = [_Fichier(f.filename or "", await f.read()) for f in source_files]
    now = time.time()
    for k in [k for k, j in _JOBS.items() if now - j["debut"] > 3600]:
        _JOBS.pop(k, None)
    job_id = str(uuid.uuid4())
    job = {"id": job_id, "org": _job_org(), "etat": "en_cours", "etape": "Démarrage", "debut": now,
           "specification": None, "erreur": None}
    _JOBS[job_id] = job

    def avancer(etape: str):
        job["etape"] = etape

    async def run():
        try:
            row = await _generer(scope_type, scope_id, json.loads(procedure_ids) if procedure_ids else None, title or "",
                                 style or "", user_instructions or "", json.loads(source_urls) if source_urls else [],
                                 fichiers, avancer)
            row.pop("_procedure_count", None)
            job.update(etat="termine", etape="Terminé", specification=_spec_summary(row))
        except HTTPException as exc:
            job.update(etat="echec", erreur=str(exc.detail))
        except Exception as exc:
            logger.exception(f"[specs/generate] Tâche {job_id} : {exc}")
            job.update(etat="echec", erreur=str(exc)[:300])

    job["_task"] = asyncio.create_task(run())   # la tâche hérite du contexte (organisation, utilisateur)
    return {"success": True, "job_id": job_id}


@router.get("/generate/jobs/{job_id}")
async def generation_status(job_id: str):
    import time
    job = _JOBS.get(job_id)
    if not job or job.get("org") != _job_org():
        raise HTTPException(404, "Génération introuvable (terminée depuis plus d'une heure ou serveur redémarré)")
    return {"success": True, "job": {k: v for k, v in job.items() if not k.startswith("_") and k != "org"} |
            {"duree": round(time.time() - job["debut"])}}


@router.get("/{spec_id}")
async def get_specification(spec_id: str):
    """Retourne le détail complet d'une spécification (avec sfd_json)."""
    db = get_supabase()
    res = db.table("specifications").select("*").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    return {"success": True, "specification": res.data[0]}


@router.get("/{spec_id}/preview", response_class=HTMLResponse)
async def preview_specification(spec_id: str):
    """Retourne le rendu HTML de la spécification."""
    db = get_supabase()
    res = db.table("specifications").select("sfd_json, status, scope_type, scope_id, scope_name, procedure_ids").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    row = res.data[0]
    try:
        # même document que le Word (charte commune), pas l'ancien rendu à thèmes
        sfd, faits, rapport = await asyncio.to_thread(_prepare, row)
        # les figures sont dessinées par un navigateur : hors de la boucle, pour ne pas bloquer les autres requêtes
        contenu = await asyncio.to_thread(render_html_pro, sfd, _scope_label(row), faits, rapport)
        return HTMLResponse(content=contenu, status_code=200)
    except Exception as exc:
        logger.exception(f"[specs/preview] Erreur rendu HTML : {exc}")
        raise HTTPException(500, f"Erreur de rendu : {exc}")


@router.post("/{spec_id}/export")
async def export_specification(spec_id: str):
    """Génère et retourne le document Word (.docx) de la spécification."""
    db = get_supabase()
    res = db.table("specifications").select("sfd_json, title, status, scope_type, scope_id, scope_name, procedure_ids").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")

    row   = res.data[0]
    title = row.get("title") or "specification"

    try:
        sfd, faits, rapport = await asyncio.to_thread(_prepare, row)
        docx  = await asyncio.to_thread(render_docx_pro, sfd, _scope_label(row), faits, rapport)
        fname = title.replace("/", "-")[:80]
        ascii_name = fname.encode("ascii", "ignore").decode().strip() or "specification"
        return Response(
            content     = docx,
            media_type  = "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers     = {"Content-Disposition": f"attachment; filename=\"{ascii_name}.docx\"; filename*=UTF-8''{quote(fname)}.docx"},
        )
    except Exception as exc:
        logger.exception(f"[specs/export] Erreur rendu Word : {exc}")
        raise HTTPException(500, f"Erreur d'export : {exc}")


@router.post("/{spec_id}/prototype")
async def prototype_specification(spec_id: str):
    """Prototype d'écrans cliquable (HTML autonome) tiré de la spécification : écrans, contrôles, cas d'utilisation."""
    db = get_supabase()
    res = db.table("specifications").select("sfd_json, title, status, scope_type, scope_id, scope_name, procedure_ids").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    row = res.data[0]
    sfd, faits, _ = _prepare(row)   # écrans et champs de la fiche : vrais types, valeurs des listes, maquettes
    label = _scope_label(row)
    fname = f"Prototype {(row.get('title') or 'specification').replace('/', '-')[:70]}"
    ascii_name = fname.encode("ascii", "ignore").decode().strip() or "prototype"
    return Response(
        content    = render_prototype(sfd, label, faits).encode("utf-8"),
        media_type = "text/html; charset=utf-8",
        headers    = {"Content-Disposition": f"attachment; filename=\"{ascii_name}.html\"; filename*=UTF-8''{quote(fname)}.html"},
    )


_LIVRABLES = {
    "recette":    ("Cahier de recette", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "adequation": ("Matrice d'adéquation", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "jira":       ("Backlog Jira", "csv", "text/csv; charset=utf-8"),
}


@router.get("/{spec_id}/livrables/{kind}")
async def livrable_specification(spec_id: str, kind: str):
    """Livrables tirés de la spécification sans IA : cahier de recette, matrice d'adéquation, backlog Jira (CSV)."""
    if kind not in _LIVRABLES:
        raise HTTPException(404, "Livrable inconnu")
    db = get_supabase()
    res = db.table("specifications").select("sfd_json, title, status, scope_type, scope_id, scope_name, procedure_ids").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    row = res.data[0]
    sfd, faits, _ = _prepare(row)
    label = _scope_label(row)
    nom, ext, mime = _LIVRABLES[kind]
    if kind == "recette":
        content = recette_xlsx(sfd, label)
    elif kind == "adequation":
        content = adequation_xlsx(sfd, label)
    else:
        content = jira_csv(sfd, faits.applicatif if faits else (row.get("scope_name") or ""))
    fname = f"{nom}, {(row.get('title') or 'specification').replace('/', '-')[:70]}"
    ascii_name = fname.encode("ascii", "ignore").decode().strip() or kind
    return Response(content=content, media_type=mime,
                    headers={"Content-Disposition": f"attachment; filename=\"{ascii_name}.{ext}\"; filename*=UTF-8''{quote(fname)}.{ext}"})


def _row(spec_id: str, champs: str = "sfd_json, title, status, scope_type, scope_id, scope_name, procedure_ids, created_at") -> Dict:
    res = get_supabase().table("specifications").select(champs).eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    return res.data[0]


@router.get("/{spec_id}/fraicheur")
async def fraicheur_specification(spec_id: str):
    """Ce qui a changé dans la fiche et les procédures depuis la génération (spécification d'applicatif)."""
    import asyncio
    row = _row(spec_id, "scope_type, scope_id, procedure_ids, created_at")
    if row.get("scope_type") != "applicatif" or not row.get("scope_id"):
        return {"success": True, "fraicheur": None}
    try:
        detail, procedures = await asyncio.to_thread(_resolve_tool_scope, row["scope_id"])
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"success": True, "fraicheur": {"a_jour": False, "changements": ["L'applicatif n'existe plus au référentiel."]}}
        raise
    return {"success": True, "fraicheur": fraicheur(row.get("created_at"), detail, procedures, row.get("procedure_ids") or [])}


@router.get("/{spec_id}/rattachements")
async def rattachements_proposes(spec_id: str):
    """Liens étape ↔ écran de la fiche établis par les cas d'utilisation, absents des procédures."""
    row = _row(spec_id)
    sfd, faits, _ = _prepare(row)
    return {"success": True, "liens": rattachements(sfd, faits) if faits else []}


class _Lien(BaseModel):
    workflow_id: str
    etape_id: str
    ecran_id: str


class _Rattacher(BaseModel):
    liens: List[_Lien]


@router.post("/{spec_id}/rattachements")
async def rattacher_etapes(spec_id: str, body: _Rattacher, request: Request):
    """Enregistre dans les procédures les liens choisis parmi ceux que la spécification propose (jamais d'autres),
    avec le droit d'écriture de chaque procédure et une version « spécification »."""
    from manager import version_store
    from manager.save_targets import enforce_write
    row = _row(spec_id)
    sfd, faits, _ = _prepare(row)
    proposes = {(l["workflow_id"], l["etape_id"], l["ecran_id"]) for l in (rattachements(sfd, faits) if faits else [])}
    choisis = [l.model_dump() for l in body.liens if (l.workflow_id, l.etape_id, l.ecran_id) in proposes]
    if not choisis:
        raise HTTPException(400, "Aucun lien à enregistrer parmi ceux que la spécification propose")
    db = get_supabase()
    faits_ok, refuses = 0, []
    par_wf: Dict[str, List[Dict]] = {}
    for l in choisis:
        par_wf.setdefault(l["workflow_id"], []).append(l)
    from manager import access_control as ac
    user = ac._request_user(request)
    for wf_id, liens in par_wf.items():
        wf = (db.table("workflows").select("id, session_id, title, workflow_json, enrichments_json, procedure_metadata_json")
              .eq("id", wf_id).execute().data or [None])[0]
        if not wf:
            continue
        try:
            enforce_write(request, wf_id)
        except HTTPException:
            refuses.append((wf.get("procedure_metadata_json") or {}).get("nom") or wf.get("title") or wf_id)
            continue
        # liens d'écran : pas une modification du contenu de la procédure (pas de last_modified_at, sinon la
        # spécification se signalerait « à mettre à jour » à cause de ses propres liens) ; la version garde la trace
        update = {"enrichments_json": appliquer_rattachements(wf.get("enrichments_json"), liens)}
        db.table("workflows").update(update).eq("id", wf_id).execute()
        version_store.record_save(wf_id, wf, {**wf, **update}, "spécification", getattr(user, "id", None))
        faits_ok += len(liens)
    _FAITS_CACHE.pop(str(row.get("scope_id")), None)
    return {"success": True, "enregistres": faits_ok, "procedures_refusees": refuses}


@router.get("/{spec_id}/controle")
async def controle_specification(spec_id: str):
    """Rapport de contrôle : couverture des étapes, points à trancher, écarts avec la fiche ou internes au document."""
    db = get_supabase()
    res = db.table("specifications").select("sfd_json, status, scope_type, scope_id, scope_name, procedure_ids").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")
    _, faits, rapport = _prepare(res.data[0])
    return {"success": True, "controle": {**rapport.to_dict(), "sources": bool(faits)}}


@router.post("/{spec_id}/chat")
async def chat_specification(spec_id: str, body: ChatRequest):
    """Raffine la spécification via chat Gemini."""
    db = get_supabase()
    res = db.table("specifications").select("*").eq("id", spec_id).execute()
    if not res.data:
        raise HTTPException(404, "Spécification introuvable")

    spec = res.data[0]

    try:
        current_sfd = SFDDocument(**spec["sfd_json"])
        result = await chat_with_sfd(
            current_sfd  = current_sfd,
            user_message = body.message,
            chat_history = body.chat_history or spec.get("chat_history") or [],
            scope_name   = spec.get("scope_name", ""),
        )
    except Exception as exc:
        logger.exception(f"[specs/chat] Erreur Gemini : {exc}")
        raise HTTPException(500, f"Erreur de chat : {exc}")

    # Mettre à jour l'historique et le sfd_json
    history = (spec.get("chat_history") or []) + [
        {"role": "user",      "content": body.message},
        {"role": "assistant", "content": result["agent_message"]},
    ]

    now = datetime.utcnow().isoformat()
    db.table("specifications").update({
        "sfd_json":     result["sfd"].model_dump(),
        "chat_history": history,
        "updated_at":   now,
    }).eq("id", spec_id).execute()

    return {
        "success":          True,
        "agent_message":    result["agent_message"],
        "sections_modified": result["sections_modified"],
        "sfd_json":         result["sfd"].model_dump(),
    }


@router.patch("/{spec_id}/style")
async def update_style(spec_id: str, body: StyleRequest):
    """Change le thème visuel d'une spécification."""
    db = get_supabase()
    db.table("specifications").update({
        "style":      body.style,
        "updated_at": datetime.utcnow().isoformat(),
    }).eq("id", spec_id).execute()
    return {"success": True, "style": body.style}


@router.patch("/{spec_id}/status")
async def update_status(spec_id: str, status: str):
    """Change le statut (draft → validated → archived)."""
    valid = {"draft", "validated", "archived"}
    if status not in valid:
        raise HTTPException(400, f"Statut invalide. Valeurs : {valid}")
    db = get_supabase()
    db.table("specifications").update({
        "status":     status,
        "updated_at": datetime.utcnow().isoformat(),
    }).eq("id", spec_id).execute()
    return {"success": True, "status": status}


@router.delete("/{spec_id}")
async def delete_specification(spec_id: str):
    """Supprime définitivement une spécification."""
    db = get_supabase()
    db.table("specifications").delete().eq("id", spec_id).execute()
    return {"success": True}
