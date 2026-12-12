"""
Génération de rapports Word pour les campagnes de formalisation.
GET /api/campaigns/{id}/report → téléchargement .docx
"""
from __future__ import annotations
import io
import logging
from datetime import datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from database.supabase_client import get_supabase
from processor.campaign_report_processor import generate_campaign_narrative

# python-docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/campaigns", tags=["Rapports"])

# ─── Palette couleurs ──────────────────────────────────────────

BLUE_PRIMARY  = RGBColor(0x00, 0x27, 0x6D)   # #00276D bleu foncé
BLUE_LIGHT    = RGBColor(0x1A, 0x6B, 0xC4)   # #1A6BC4 bleu moyen
BLUE_PALE     = RGBColor(0xD9, 0xE8, 0xF7)   # #D9E8F7 bleu très clair
GREY_LIGHT    = RGBColor(0xF5, 0xF5, 0xF5)   # #F5F5F5
GREY_TEXT     = RGBColor(0x40, 0x40, 0x40)   # #404040
GREEN         = RGBColor(0x1B, 0x87, 0x3A)   # #1B873A
ORANGE        = RGBColor(0xE0, 0x7B, 0x00)   # #E07B00
RED           = RGBColor(0xC0, 0x2B, 0x2B)   # #C02B2B
WHITE         = RGBColor(0xFF, 0xFF, 0xFF)

DIAGNOSTIC_COLOR = {"positif": GREEN, "attention": ORANGE, "critique": RED}
DIAGNOSTIC_LABEL = {"positif": "POSITIF", "attention": "ATTENTION REQUISE", "critique": "CRITIQUE"}

PROC_STATUS_FR = {
    "pending":    "En attente",
    "in_progress":"En cours",
    "formalized": "Formalisée",
    "validated":  "Validée",
    "skipped":    "Ignorée",
}
PROJECT_STATUS_FR = {
    "draft":     "Brouillon",
    "active":    "En cours",
    "completed": "Terminé",
    "archived":  "Archivé",
    "blocked":   "Bloqué",
    "on_hold":   "En pause",
}
CAMPAIGN_STATUS_FR = PROJECT_STATUS_FR  # alias rétrocompat


# ─── Helpers Word ──────────────────────────────────────────────

def _hex(color: RGBColor) -> str:
    return f"{color[0]:02X}{color[1]:02X}{color[2]:02X}"

def _set_cell_bg(cell, color: RGBColor):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), _hex(color))
    tcPr.append(shd)

def _set_cell_border(cell, sides=("top", "bottom", "left", "right"), color="D0D0D0", sz="4"):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    borders = OxmlElement("w:tcBorders")
    for side in sides:
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), sz)
        el.set(qn("w:color"), color)
        borders.append(el)
    tcPr.append(borders)

def _para_spacing(para, before=0, after=0, line=None):
    pf = para.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line:
        pf.line_spacing = Pt(line)
        pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY

def _heading(doc: Document, text: str, level: int = 1):
    """Titre de section numéroté avec fond bleu (level=1) ou ligne bleue (level=2)."""
    if level == 1:
        para = doc.add_paragraph()
        _para_spacing(para, before=14, after=6)
        pPr = para._p.get_or_add_pPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), _hex(BLUE_PRIMARY))
        pPr.append(shd)
        run = para.add_run(f"  {text}")
        run.font.bold = True
        run.font.size = Pt(12)
        run.font.color.rgb = WHITE
        run.font.name = "Calibri"
        # Applique le style Heading 1 pour le sommaire
        para.style = doc.styles["Heading 1"]
        # Réapplique la mise en forme (le style peut écraser)
        run.font.bold = True; run.font.size = Pt(12)
        run.font.color.rgb = WHITE; run.font.name = "Calibri"
    else:
        para = doc.add_paragraph()
        _para_spacing(para, before=8, after=4)
        run = para.add_run(text)
        run.font.bold = True; run.font.size = Pt(11)
        run.font.color.rgb = BLUE_LIGHT; run.font.name = "Calibri"
        para.style = doc.styles["Heading 2"]
        run.font.bold = True; run.font.size = Pt(11)
        run.font.color.rgb = BLUE_LIGHT; run.font.name = "Calibri"

def _body(doc: Document, text: str):
    para = doc.add_paragraph(text)
    _para_spacing(para, before=2, after=4, line=14)
    para.runs[0].font.size = Pt(10)
    para.runs[0].font.color.rgb = GREY_TEXT
    para.runs[0].font.name = "Calibri"
    return para

def _add_toc(doc: Document):
    """Insère un champ TOC Word natif qui se génère automatiquement à l'ouverture."""
    para = doc.add_paragraph()
    _para_spacing(para, before=0, after=12)
    run = para.add_run()
    r = run._r

    begin = OxmlElement("w:fldChar"); begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText"); instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-2" \\h \\z \\u '
    sep = OxmlElement("w:fldChar"); sep.set(qn("w:fldCharType"), "separate")
    placeholder = OxmlElement("w:t")
    placeholder.text = "Sommaire"
    end = OxmlElement("w:fldChar"); end.set(qn("w:fldCharType"), "end")

    r.append(begin); r.append(instr); r.append(sep)
    r2 = OxmlElement("w:r"); r2.append(placeholder); para._p.append(r2)
    r.append(end)


def _enable_auto_update_fields(doc: Document):
    """Force Word/LibreOffice à mettre à jour le TOC et tous les champs à l'ouverture."""
    settings = doc.settings.element
    # Évite les doublons
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    existing = settings.find(f"{{{ns}}}updateFields")
    if existing is None:
        update_fields = OxmlElement("w:updateFields")
        update_fields.set(qn("w:val"), "true")
        settings.append(update_fields)


# ─── Helpers campagne ──────────────────────────────────────────

import uuid as _uuid_mod

def _is_uuid(val: str) -> bool:
    try:
        _uuid_mod.UUID(str(val))
        return True
    except Exception:
        return False


def _get_campaign_full(campaign_id: str) -> dict:
    db = get_supabase()
    res = db.table("formalization_campaigns").select("*").eq("id", campaign_id).execute()
    if not res.data:
        raise HTTPException(404, "Campagne introuvable")
    campaign = res.data[0]

    cp_res = db.table("campaign_procedures").select("*").eq("campaign_id", campaign_id).execute()
    procs = cp_res.data or []

    if procs:
        pids = [p["procedure_id"] for p in procs]

        # ── Lifecycle depuis workflows ──────────────────────────
        wf_res = db.table("workflows").select("id, procedure_metadata_json").in_("id", pids).execute()
        wf_map = {r["id"]: r for r in (wf_res.data or [])}

        # ── Responsables depuis procedure_assignments (RACI) ────
        # Priorité : raci_role=R > assignment_type=owner > autres
        asgn_res = db.table("procedure_assignments").select(
            "procedure_id, raci_role, assignment_type, "
            "user_profiles!procedure_assignments_user_id_fkey(id, full_name, display_name)"
        ).in_("procedure_id", pids).execute()

        responsible_map: dict[str, str] = {}
        for row in (asgn_res.data or []):
            pid = row.get("procedure_id", "")
            profile = row.get("user_profiles") or {}
            name = (profile.get("full_name") or profile.get("display_name") or "").strip()
            if not name:
                continue
            raci  = row.get("raci_role", "") or ""
            atype = row.get("assignment_type", "") or ""
            current = responsible_map.get(pid)
            if current is None:
                responsible_map[pid] = name
            elif raci == "R":
                responsible_map[pid] = name          # R écrase tout
            elif atype == "owner" and current and raci not in ("R",):
                responsible_map[pid] = name           # owner écrase les autres rôles

        # ── Résolution des assigned_to UUID (campaign_procedures) ─
        at_uuids = [p["assigned_to"] for p in procs if p.get("assigned_to") and _is_uuid(str(p["assigned_to"]))]
        user_name_map: dict[str, str] = {}
        if at_uuids:
            up_res = db.table("user_profiles").select("id, full_name, display_name").in_("id", at_uuids).execute()
            for u in (up_res.data or []):
                user_name_map[u["id"]] = (u.get("full_name") or u.get("display_name") or "").strip()

        # ── Enrichissement de chaque procédure ──────────────────
        for p in procs:
            pid = p["procedure_id"]
            wf = wf_map.get(pid)
            if wf:
                meta = wf.get("procedure_metadata_json") or {}
                stages = meta.get("lifecycle_stages") or []
                n_done = sum(1 for s in stages if s.get("status") == "completed")
                p["lifecycle"] = {"stages_done": n_done, "stages_total": len(stages) or 6}
                if not p.get("procedure_nom"):
                    p["procedure_nom"] = meta.get("nom", "")
                if not p.get("procedure_ref"):
                    p["procedure_ref"] = meta.get("ref", "")

            # Résolution responsable : RACI → assigned_to résolu → valeur brute → —
            if pid in responsible_map:
                p["responsible_name"] = responsible_map[pid]
            elif p.get("assigned_to"):
                at = str(p["assigned_to"])
                p["responsible_name"] = user_name_map.get(at) or (at if not _is_uuid(at) else "—")
            else:
                p["responsible_name"] = "—"

    total = len(procs)
    done = sum(1 for p in procs if p.get("status") in ("formalized", "validated"))
    in_progress = sum(1 for p in procs if p.get("status") == "in_progress")
    pending = total - done - in_progress

    campaign["procedures"] = procs
    campaign["stats"] = {
        "total": total, "done": done,
        "in_progress": in_progress, "pending": pending,
        "progress_pct": round((done / total * 100) if total else 0),
    }
    return campaign


# ─── Assemblage Word ───────────────────────────────────────────

_PRIO_FR = {"haute": "Haute", "moyenne": "Moyenne", "faible": "Faible"}
_DIAG_FR = {"positif": "Positif", "acceptable": "Acceptable", "attention": "Attention requise", "critique": "Critique"}
_PROC_ORDER = {"blocked": 0, "in_progress": 1, "pending": 2, "formalized": 3, "validated": 4}


def _date_fr(v) -> str:
    """2026-09-01 (ou horodatage) : 01/09/2026."""
    s = str(v or "")[:10]
    return f"{s[8:10]}/{s[5:7]}/{s[:4]}" if len(s) == 10 and s[4] == "-" and s[7] == "-" else s


def _period(start, end) -> str:
    fmt = _date_fr
    s, e = fmt(start), fmt(end)
    if s and e:
        return f"du {s} au {e}"
    return f"à partir du {s}" if s else (f"jusqu'au {e}" if e else "Non précisée")


def _diagnostic(d, value: str, label: str = "État du projet"):
    """État en une ligne : libellé gris foncé, verdict en gras (ambre seulement si attention ou critique)."""
    from processor.word_pro import rgb, GRIS
    p = d.doc.add_paragraph(); p.paragraph_format.space_after = Pt(6)
    r = p.add_run(f"{label} : "); r.font.size = Pt(11); r.font.color.rgb = rgb(GRIS)
    r = p.add_run(_DIAG_FR.get(value, value or "Non établi")); r.font.size = Pt(11); r.font.bold = True
    if value in ("attention", "critique"):
        r.font.color.rgb = rgb("B45309")


def _recommandations(d, recs: list, with_owner: bool):
    order = {"haute": 0, "moyenne": 1, "faible": 2}
    recs = sorted(recs, key=lambda x: order.get(x.get("priorite", "moyenne"), 1))
    headers = ["Priorité", "Action", "Description"] + (["Responsable"] if with_owner else [])
    widths = [2.2, 4.6, 7.2, 3] if with_owner else [2.2, 5, 9.8]
    d.table(headers, [[_PRIO_FR.get(x.get("priorite", ""), x.get("priorite", "")), x.get("action", ""), x.get("description", "")]
                      + ([x.get("responsable", "")] if with_owner else []) for x in recs], widths, bold_first=True)


def _decisions(d, decisions: list):
    """Ce que le sponsor doit trancher : la raison d'être d'un rapport de pilotage, en première page."""
    d.h2("Décisions attendues")
    decisions = [x for x in decisions or [] if (x.get("decision") or "").strip()]
    if not decisions:
        d.para("Aucune décision attendue à ce stade.")
        return
    d.table(["N°", "Décision", "Pourquoi", "Échéance"],
            [[i, x.get("decision", ""), x.get("pourquoi", ""), x.get("echeance", "")] for i, x in enumerate(decisions, 1)],
            [1, 6.4, 7, 2.6], num_cols=(0,), bold_first=False)


def _risques(d, risques: list):
    """Trois risques au plus : ce qui menace l'échéance, avec sa parade et qui la porte."""
    d.h2("Principaux risques")
    risques = [x for x in risques or [] if (x.get("risque") or "").strip()][:3]
    if not risques:
        d.para("Aucun risque majeur identifié.")
        return
    d.table(["Risque", "Conséquence", "Parade", "Porté par"],
            [[x.get("risque", ""), x.get("impact", ""), x.get("parade", ""), x.get("responsable", "")] for x in risques],
            [4.4, 4.4, 5.4, 2.8], bold_first=True)


def _build_docx(campaign: dict, narrative: dict) -> bytes:
    """Rapport d'un projet de formalisation, pour son sponsor. Page 1 : l'état, ce qu'il faut décider et les risques,
    lisible seule. Ensuite le détail : avancement, procédures, blocages, recommandations, conclusion."""
    from processor.word_pro import ProDoc

    stats = campaign.get("stats", {})
    procs = campaign.get("procedures", [])
    title = campaign.get("title") or "Projet"
    d = ProDoc(title, campaign.get("description") or "", header_label=f"Rapport de projet, {title}", part_breaks=False)
    d.masthead("Rapport de projet", [
        ("Statut", CAMPAIGN_STATUS_FR.get(campaign.get("status", ""), campaign.get("status", "") or "Non précisé")),
        ("Période", _period(campaign.get("start_date"), campaign.get("end_date"))),
        ("Avancement", f'{stats.get("done", 0)} sur {stats.get("total", 0)} procédures'),
        ("Édité le", datetime.utcnow().strftime("%d/%m/%Y")),
    ])

    # ── Page 1 : synthèse ──
    _diagnostic(d, narrative.get("diagnostic", ""))
    d.progress(stats.get("progress_pct", 0), "formalisé")
    d.para(narrative.get("resume_executif", ""))
    _decisions(d, narrative.get("decisions_attendues"))
    _risques(d, narrative.get("risques"))
    d.page_break()

    # ── Détail ──
    d.h1("1. Avancement")
    d.key_figures([(str(stats.get("total", 0)), "procédures"), (str(stats.get("done", 0)), "formalisées"),
                   (str(stats.get("in_progress", 0)), "en cours"), (str(stats.get("pending", 0)), "à démarrer")])
    if narrative.get("analyse_avancement"):
        d.para(narrative["analyse_avancement"])

    d.h1("2. Procédures du projet")
    if procs:
        ordered = sorted(procs, key=lambda p: (_PROC_ORDER.get(p.get("status", "pending"), 9), p.get("procedure_ref") or ""))
        d.table(["Réf.", "Procédure", "Statut", "Responsable", "Cycle"],
                [[p.get("procedure_ref") or "", p.get("procedure_nom") or "",
                  PROC_STATUS_FR.get(p.get("status", "pending"), p.get("status", "")),
                  "" if p.get("responsible_name") in (None, "—") else p.get("responsible_name"),
                  f'{(p.get("lifecycle") or {}).get("stages_done", 0)} / {(p.get("lifecycle") or {}).get("stages_total", 6)}']
                 for p in ordered], [2.6, 7, 2.6, 3.2, 1.6], num_cols=(4,), size=9)
    else:
        d.para("Aucune procédure dans ce projet.")

    d.h1("3. Points de blocage")
    blocages = narrative.get("points_blocage") or []
    if blocages:
        for i, b in enumerate(blocages, 1):
            d.h3(f"{i}. {b.get('titre', '')}")
            d.para(b.get("description", ""))
            if b.get("procedures_impactees"):
                d.muted("Procédures concernées : " + ", ".join(b["procedures_impactees"]))
    else:
        d.para("Aucun point de blocage majeur relevé.")

    d.h1("4. Recommandations")
    if narrative.get("recommandations"):
        _recommandations(d, narrative["recommandations"], with_owner=True)
    else:
        d.para("Aucune recommandation particulière.")

    if narrative.get("conclusion"):
        d.h1("5. Conclusion")
        d.para(narrative["conclusion"])
    return d.bytes()


def _build_portfolio_docx(projects: list, narrative: dict) -> bytes:
    """Rapport de portefeuille, pour la direction. Page 1 : l'état d'ensemble, les décisions à prendre et les points
    critiques. Ensuite le tableau des projets, l'analyse, les recommandations et la conclusion."""
    from processor.word_pro import ProDoc

    total_projs = len(projects)
    total_procs = sum(p["stats"]["total"] for p in projects)
    done_procs = sum(p["stats"]["done"] for p in projects)
    avg_pct = round(sum(p["stats"]["progress_pct"] for p in projects) / total_projs) if total_projs else 0
    d = ProDoc("Portefeuille des projets", "Projets de formalisation des procédures",
               header_label="Rapport de portefeuille, projets de formalisation", part_breaks=False)
    d.masthead("Rapport de portefeuille", [
        ("Projets", str(total_projs)), ("Procédures", f"{done_procs} formalisées sur {total_procs}"),
        ("Avancement moyen", f"{avg_pct} %"), ("Édité le", datetime.utcnow().strftime("%d/%m/%Y")),
    ])

    # ── Page 1 : synthèse ──
    _diagnostic(d, narrative.get("diagnostic_global", ""), "État du portefeuille")
    d.para(narrative.get("synthese", ""))
    _decisions(d, narrative.get("decisions_attendues"))
    d.h2("Points critiques")
    if narrative.get("points_critiques"):
        d.bullets(narrative["points_critiques"][:5])
    else:
        d.para("Aucun point critique relevé.")
    d.page_break()

    # ── Détail ──
    d.h1("1. Projets")
    status_order = {"blocked": 0, "on_hold": 1, "active": 2, "draft": 3, "completed": 4, "archived": 5}
    rows = []
    for p in sorted(projects, key=lambda p: (status_order.get(p.get("status", ""), 9), -p["stats"]["progress_pct"])):
        s = p["stats"]
        rows.append([p.get("title", ""), PROJECT_STATUS_FR.get(p.get("status", ""), p.get("status", "")),
                     f'{s["done"]} / {s["total"]}', f'{s["progress_pct"]} %', _date_fr(p.get("end_date"))])
    d.table(["Projet", "Statut", "Formalisées", "Avancement", "Échéance"], rows, [6.6, 2.8, 2.6, 2.4, 2.6], num_cols=(2, 3), bold_first=True, size=9)

    n = 1
    if narrative.get("analyse"):
        n += 1; d.h1(f"{n}. Analyse de l'avancement")
        d.para(narrative["analyse"])

    n += 1; d.h1(f"{n}. Recommandations")
    if narrative.get("recommandations"):
        _recommandations(d, narrative["recommandations"], with_owner=False)
    else:
        d.para("Aucune recommandation particulière.")

    if narrative.get("conclusion"):
        n += 1; d.h1(f"{n}. Conclusion")
        d.para(narrative["conclusion"])
    return d.bytes()


# ─── Endpoint ─────────────────────────────────────────────────

@router.get("/{campaign_id}/report")
async def download_campaign_report(campaign_id: str):
    """Génère et retourne le rapport Word (.docx) de la campagne."""
    try:
        campaign = _get_campaign_full(campaign_id)
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Erreur récupération campagne %s: %s", campaign_id, e)
        raise HTTPException(500, "Erreur lors de la récupération de la campagne")

    try:
        narrative = await generate_campaign_narrative(campaign)
    except Exception as e:
        logger.error("Erreur Gemini rapport %s: %s", campaign_id, e)
        raise HTTPException(500, f"Erreur lors de la génération IA : {e}")

    try:
        docx_bytes = _build_docx(campaign, narrative)
    except Exception as e:
        logger.error("Erreur génération Word %s: %s", campaign_id, e)
        raise HTTPException(500, "Erreur lors de la construction du document Word")

    title_slug = (campaign.get("title") or "rapport").replace(" ", "_")[:40]
    filename = f"rapport_projet_{title_slug}.docx"

    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ─── Rapport Portfolio (tous les projets) ─────────────────────

@router.get("/portfolio/report")
async def download_portfolio_report():
    """Génère un rapport Word consolidé de TOUS les projets de formalisation."""
    db = get_supabase()

    # Récupère tous les projets avec leurs stats
    res = db.table("formalization_campaigns").select("*").order("created_at", desc=True).execute()
    projects = res.data or []
    if not projects:
        raise HTTPException(404, "Aucun projet trouvé")

    # Enrichit chaque projet avec ses stats
    for p in projects:
        cp = db.table("campaign_procedures").select("status, procedure_id").eq("campaign_id", p["id"]).execute()
        procs = cp.data or []
        total = len(procs)
        done = sum(1 for x in procs if x.get("status") in ("formalized", "validated"))
        in_progress = sum(1 for x in procs if x.get("status") == "in_progress")
        p["stats"] = {
            "total": total, "done": done,
            "in_progress": in_progress,
            "pending": total - done - in_progress,
            "progress_pct": round((done / total * 100) if total else 0),
        }
        p["procedures"] = procs

    try:
        narrative = await _generate_portfolio_narrative(projects)
    except Exception as e:
        logger.error("Erreur Gemini portfolio: %s", e)
        raise HTTPException(500, f"Erreur IA : {e}")

    try:
        docx_bytes = _build_portfolio_docx(projects, narrative)
    except Exception as e:
        logger.error("Erreur Word portfolio: %s", e)
        raise HTTPException(500, "Erreur lors de la construction du rapport")

    now = datetime.utcnow().strftime("%Y%m%d_%H%M")
    return StreamingResponse(
        io.BytesIO(docx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="portfolio_projets_{now}.docx"'},
    )


# ─── Narrative portfolio (Gemini) ─────────────────────────────

async def _generate_portfolio_narrative(projects: list) -> dict:
    import asyncio, json, re, os
    from manager.model_manager import GeminiModelManager

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY non configurée")

    total_projs   = len(projects)
    active        = [p for p in projects if p.get("status") == "active"]
    blocked       = [p for p in projects if p.get("status") == "blocked"]
    on_hold       = [p for p in projects if p.get("status") == "on_hold"]
    completed     = [p for p in projects if p.get("status") == "completed"]
    total_procs   = sum(p["stats"]["total"] for p in projects)
    done_procs    = sum(p["stats"]["done"]  for p in projects)
    avg_pct       = round(sum(p["stats"]["progress_pct"] for p in projects) / total_projs) if total_projs else 0

    proj_lines = "\n".join(
        f"  - {p.get('title','?')} | statut: {p.get('status','?')} | "
        f"{p['stats']['total']} proc. | {p['stats']['progress_pct']}% avancement"
        for p in projects
    )

    prompt = f"""Tu es un expert en pilotage de projets de formalisation de procédures bancaires.
Tu rédiges un rapport de synthèse du portfolio de projets de formalisation.

DONNÉES DU PORTFOLIO :
- Total projets : {total_projs}
- Actifs : {len(active)} | Bloqués : {len(blocked)} | En pause : {len(on_hold)} | Terminés : {len(completed)}
- Total procédures : {total_procs} | Formalisées : {done_procs} | Avancement moyen : {avg_pct}%

DÉTAIL DES PROJETS :
{proj_lines}

Retourne uniquement du JSON valide (sans markdown) :
{{
  "diagnostic_global": "positif" | "acceptable" | "attention" | "critique",
  "synthese": "Paragraphe de synthèse du portfolio (3-5 phrases).",
  "analyse": "Analyse de l'avancement global, tendances, points forts et retards (3-4 phrases).",
  "points_critiques": ["Point critique 1", "Point critique 2"],
  "recommandations": [
    {{"priorite": "haute"|"moyenne"|"faible", "action": "Action courte", "description": "Détail actionnable"}}
  ],
  "decisions_attendues": [
    {{"decision": "Arbitrage que la direction doit rendre", "pourquoi": "Ce qui reste bloqué sans cette décision", "echeance": "JJ/MM/AAAA si elle découle des échéances des projets, sinon chaîne vide"}}
  ],
  "conclusion": "Conclusion et prochaines étapes (2-3 phrases)."
}}

Règles : « decisions_attendues » ne contient que ce que la direction doit trancher, déduit des données (projet bloqué
ou en pause, retard sur l'échéance), trois au plus, liste vide sinon. « points_critiques » : trois au plus.
N'invente ni nom de personne, ni date, ni fait absent des données."""

    manager = GeminiModelManager(api_key)

    async def _task(model_name: str):
        model = manager.get_model(model_name)
        return await asyncio.wait_for(
            asyncio.to_thread(model.generate_content, model=model_name, contents=[prompt]),
            timeout=120,
        )

    result = await manager.execute_with_fallback(_task, "Rapport portfolio")
    if not result.get("success"):
        raise ValueError(result.get("message") or "Erreur Gemini")

    raw = getattr(result["result"], "text", "") or ""
    raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
    raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        return {"diagnostic_global": "attention", "synthese": raw[:500], "analyse": "",
                "points_critiques": [], "recommandations": [], "decisions_attendues": [], "conclusion": ""}
