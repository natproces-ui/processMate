"""
Corrections & Révisions — ProcessMate
Upload d'un PDF annoté → Gemini détecte les remarques → affichage 3 colonnes
"""
from __future__ import annotations
import io
import logging
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from processor.corrections_processor import analyze_pdf_corrections

# python-docx pour l'export
from docx import Document
from docx.shared import Inches, Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/corrections", tags=["Corrections"])

# ─── Session store en mémoire ─────────────────────────────────
# (mêmes pattern que process_discovery)
_sessions: dict[str, dict] = {}

MAX_FILE_SIZE = 30 * 1024 * 1024  # 30 Mo


# ─── Modèles ──────────────────────────────────────────────────

class RemarkStatusUpdate(BaseModel):
    status: str   # "pending" | "treated" | "ignored"


# ─── Endpoints ────────────────────────────────────────────────

@router.post("/analyze")
async def analyze_document(file: UploadFile = File(...)):
    """Upload un PDF et retourne les remarques détectées par Gemini."""
    if not file.content_type or "pdf" not in file.content_type.lower():
        raise HTTPException(400, "Seuls les fichiers PDF sont acceptés")

    pdf_bytes = await file.read()
    if len(pdf_bytes) > MAX_FILE_SIZE:
        raise HTTPException(413, f"Fichier trop volumineux (max {MAX_FILE_SIZE // (1024*1024)} Mo)")
    if len(pdf_bytes) == 0:
        raise HTTPException(400, "Le fichier est vide")

    try:
        result = await analyze_pdf_corrections(pdf_bytes, file.filename or "document.pdf")
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        logger.error("Erreur analyse corrections: %s", e, exc_info=True)
        raise HTTPException(500, f"Erreur lors de l'analyse IA : {e}")

    _sessions[result["session_id"]] = result
    return {"success": True, **result}


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """Récupère une session d'analyse (remarques + synthèse)."""
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session introuvable ou expirée")
    return {"success": True, **session}


@router.patch("/sessions/{session_id}/remarks/{remark_id}")
async def update_remark_status(session_id: str, remark_id: str, body: RemarkStatusUpdate):
    """Met à jour le statut d'une remarque (pending / treated / ignored)."""
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session introuvable")
    if body.status not in ("pending", "treated", "ignored"):
        raise HTTPException(400, "Statut invalide")

    for remark in session.get("remarks", []):
        if remark["id"] == remark_id:
            remark["status"] = body.status
            return {"success": True}

    raise HTTPException(404, "Remarque introuvable")


@router.get("/sessions/{session_id}/report")
async def download_corrections_report(session_id: str):
    """Génère et retourne le rapport Word des corrections."""
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, "Session introuvable")

    try:
        docx_bytes = _build_corrections_docx(session)
    except Exception as e:
        logger.error("Erreur génération rapport corrections: %s", e)
        raise HTTPException(500, "Erreur lors de la génération du rapport")

    title_slug = session.get("document_title", "rapport").replace(" ", "_")[:40]
    filename = f"corrections_{title_slug}.docx"

    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─── Génération rapport Word ───────────────────────────────────

CRIT_LABELS = {"haute": "Haute", "moyenne": "Moyenne", "faible": "Faible"}
STATUS_LABELS = {"pending": "À traiter", "treated": "Traitée", "ignored": "Écartée"}
TYPE_LABELS = {
    "surlignement": "Surlignement",
    "manuscrit":    "Note manuscrite",
    "rature":       "Rature",
    "soulignement": "Soulignement",
    "encadrement":  "Encadrement",
    "diagramme":    "Annotation du logigramme",
    "commentaire":  "Commentaire",
}


def _build_corrections_docx(session: dict) -> bytes:
    """Rapport de révision, pour le rédacteur qui corrige : les remarques page par page, chacune lisible d'un coup
    d'œil (texte concerné, ce qui est demandé, correction proposée), puis un récapitulatif."""
    from processor.word_pro import ProDoc

    remarks = sorted(session.get("remarks", []), key=lambda x: (x.get("page") or 1, x.get("id") or ""))
    title = session.get("document_title") or "Document"
    total = len(remarks)
    treated = sum(1 for r in remarks if r.get("status") == "treated")
    pending = sum(1 for r in remarks if r.get("status", "pending") == "pending")
    high = sum(1 for r in remarks if r.get("criticite") == "haute")
    pages = sorted({r.get("page") or 1 for r in remarks})

    d = ProDoc(title, "Remarques de révision et corrections proposées", header_label=f"Révision, {title}", part_breaks=False)
    facts = [("Remarques", str(total)), ("À traiter", str(pending)), ("Traitées", str(treated)),
             ("Pages annotées", ", ".join(str(p) for p in pages) if pages else "Aucune"),
             ("Édité le", datetime.utcnow().strftime("%d/%m/%Y"))]
    if session.get("total_pages_analyzed"):
        facts.insert(3, ("Pages analysées", str(session["total_pages_analyzed"])))
    d.cover("Rapport de révision", facts)
    d.toc()

    d.h1("1. Synthèse")
    d.key_figures([(str(total), "remarques"), (str(high), "de criticité haute"), (str(pending), "à traiter"), (str(treated), "traitées")])
    if session.get("synthese"):
        d.para(session["synthese"])

    d.h1("2. Remarques page par page")
    if not remarks:
        d.para("Aucune remarque relevée dans ce document.")
    n = 0
    for page in pages:
        d.h2(f"Page {page}")
        for r in (x for x in remarks if (x.get("page") or 1) == page):
            n += 1
            kind = TYPE_LABELS.get(r.get("type", ""), r.get("type", "") or "Remarque")
            d.h3(f"{n}. {kind}" + (f", {r['zone']}" if r.get("zone") else ""))
            d.fields([
                ("Texte concerné", r.get("texte_concerne") or ""),
                ("Ce qui est demandé", r.get("interpretation") or ""),
                ("Correction proposée", r.get("suggestion") or ""),
                ("Criticité", CRIT_LABELS.get(r.get("criticite", ""), r.get("criticite", ""))),
                ("Statut", STATUS_LABELS.get(r.get("status", "pending"), r.get("status", ""))),
            ], label_cm=3.8)

    if remarks:
        d.h1("3. Récapitulatif")
        order = {"haute": 0, "moyenne": 1, "faible": 2}
        d.table(["N°", "Page", "Remarque", "Criticité", "Statut"],
                [[i, r.get("page") or 1,
                  TYPE_LABELS.get(r.get("type", ""), r.get("type", "")) + (f"\n{r['zone']}" if r.get("zone") else ""),
                  CRIT_LABELS.get(r.get("criticite", ""), r.get("criticite", "")),
                  STATUS_LABELS.get(r.get("status", "pending"), r.get("status", ""))]
                 for i, r in sorted(enumerate(remarks, 1), key=lambda ir: (order.get(ir[1].get("criticite"), 1), ir[0]))],
                [1.2, 1.4, 9, 2.4, 3], num_cols=(0, 1), size=9)
    return d.bytes()
