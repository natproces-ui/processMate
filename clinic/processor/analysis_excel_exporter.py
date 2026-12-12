"""
Générateur Excel universel pour le module d'analyse ProcessMate.
Deux templates : impact (réglementaire/général) et checklist (conformité/couverture).
"""
from __future__ import annotations
import io
from typing import Any, Dict, List, Optional
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

# ─── Charte (même que les Word et les autres Excel) ──────────
# Arial, texte presque noir, gris foncé pour le secondaire, filets fins, en-têtes soulignés d'un filet pétrole.
# Pas d'aplats ni de lignes alternées ; l'ambre est réservé aux défaillances (manquant, bloquant, critique).
INK    = "FF1A1A1A"
MUTED  = "FF4D4D4D"
PETROL = "FF0B6E80"
AMBER  = "FFB45309"
RULE   = "FFCFCFCF"
NONE   = None

COVERAGE_COLORS = {
    "couvert":        (NONE, PETROL),
    "partiel":        (NONE, AMBER),
    "manquant":       (NONE, AMBER),
    "non_applicable": (NONE, MUTED),
}
COVERAGE_LABELS = {
    "couvert": "Couvert", "partiel": "Partiel",
    "manquant": "Manquant", "non_applicable": "Sans objet",
}
CRIT_COLORS = {
    "critical": (NONE, AMBER), "high": (NONE, AMBER),
    "medium":   (NONE, INK),   "low":  (NONE, MUTED),
}
PRIORITY_FR = {"critical": "critique", "high": "haute", "medium": "moyenne", "low": "basse"}
CRIT_LABELS = {"critical": "Critique", "high": "Élevé", "medium": "Moyen", "low": "Faible"}

def _font(bold=False, size=10, color=INK, italic=False):
    return Font(name="Arial", bold=bold, size=size, color=color, italic=italic)

def _fill(hex8):
    return PatternFill(fill_type=None) if not hex8 else PatternFill(fill_type="solid", fgColor=hex8)

def _border(style="thin", color=RULE):
    return Border(bottom=Side(style=style, color=color))

def _align(wrap=True, h="left", v="top"):
    return Alignment(wrap_text=wrap, horizontal=h, vertical=v)

def _row_height(texts, col_widths):
    mx = 1
    for text, w in zip(texts, col_widths):
        t = str(text or "")
        lines = t.count("\n") + 1
        wrap_est = max(1, len(t) // max(w, 10))
        mx = max(mx, lines, wrap_est)
    return min(max(mx * 14, 18), 220)

def _write_title(ws, title, ncols):
    c = ws["A1"]
    c.value = title; c.font = _font(bold=True, size=15)
    c.alignment = _align(wrap=False, h="left", v="center")
    ws.row_dimensions[1].height = 30

def _write_headers(ws, col_defs, row=2):
    ws.row_dimensions[row].height = 24
    for ci, (label, width) in enumerate(col_defs, 1):
        c = ws.cell(row=row, column=ci, value=label)
        c.font = _font(bold=True, size=10)
        c.alignment = _align(wrap=True, h="left", v="bottom")
        c.border = _border("medium", PETROL)
        ws.column_dimensions[get_column_letter(ci)].width = width

# ─── Template Impact ──────────────────────────────────────────

IMPACT_COLS = [
    ("Activité / Procédure", 28), ("Élément source", 34), ("Réf. source", 18),
    ("Impact métier", 52), ("Impact SI", 52), ("Couverture", 14),
    ("Écart identifié", 48), ("Actions recommandées", 60), ("Systèmes", 22),
    ("Section procédure", 30), ("Criticité", 12), ("Dép. externe", 14), ("Confiance", 10),
]

def _write_impact_sheet(ws, analysis, title_prefix):
    ws.title = "Analyse"
    ws.sheet_view.showGridLines = False
    _write_title(ws, title_prefix, len(IMPACT_COLS))
    _write_headers(ws, IMPACT_COLS)

    for ri, item in enumerate(analysis, start=3):
        crit = item.get("criticality", "medium")
        cov  = item.get("coverage_status", "manquant")
        crit_bg, crit_fg = CRIT_COLORS.get(crit, CRIT_COLORS["medium"])
        cov_bg, cov_fg   = COVERAGE_COLORS.get(cov, COVERAGE_COLORS["manquant"])
        row_bg = NONE

        actions_text = "\n".join(
            f"{a.get('title','')} (priorité {PRIORITY_FR.get((a.get('priority') or '').lower(), a.get('priority'))}) : {a.get('description','')}" if a.get('priority') else f"{a.get('title','')} : {a.get('description','')}"
            for a in (item.get("recommended_actions") or [])
        )
        proc_label = f"{item.get('procedure_ref','') or ''} {item.get('procedure_nom','') or ''}".strip()
        row_data = [
            proc_label,
            item.get("source_element", ""),
            item.get("source_ref", ""),
            item.get("business_impact", ""),
            item.get("si_impact", ""),
            COVERAGE_LABELS.get(cov, cov),
            item.get("gap") or "",
            actions_text,
            "\n".join(item.get("impacted_systems") or []),
            item.get("procedure_section", ""),
            CRIT_LABELS.get(crit, crit),
            item.get("external_dependency") or "",
            f"{round((item.get('confidence') or 0) * 100)}%",
        ]
        ws.row_dimensions[ri].height = _row_height(row_data, [c[1] for c in IMPACT_COLS])

        for ci, value in enumerate(row_data, 1):
            c = ws.cell(row=ri, column=ci, value=value)
            c.border = _border()
            if ci == 6:  # Couverture
                c.font = _font(bold=True, size=10, color=cov_fg)
                c.fill = _fill(cov_bg); c.alignment = _align(wrap=False, h="left", v="top")
            elif ci == 11:  # Criticité
                c.font = _font(bold=crit in ("critical", "high"), size=10, color=crit_fg)
                c.fill = _fill(crit_bg); c.alignment = _align(wrap=False, h="left", v="top")
            else:
                c.font = _font(size=10); c.fill = _fill(row_bg); c.alignment = _align()

    ws.freeze_panes = "A3"
    if analysis:
        ws.auto_filter.ref = f"A2:{get_column_letter(len(IMPACT_COLS))}{len(analysis)+2}"

# ─── Template Checklist ───────────────────────────────────────

CHECKLIST_COLS = [
    ("Point de conformité", 40), ("Réf. source", 18), ("Statut", 14),
    ("Procédure", 28), ("Section couverte", 32), ("Écart / Remarque", 50),
    ("Action requise", 44), ("Criticité", 12), ("Confiance", 10),
]

def _write_checklist_sheet(ws, analysis, title_prefix):
    ws.title = "Checklist"
    ws.sheet_view.showGridLines = False
    _write_title(ws, title_prefix, len(CHECKLIST_COLS))
    _write_headers(ws, CHECKLIST_COLS)

    for ri, item in enumerate(analysis, start=3):
        crit = item.get("criticality", "medium")
        cov  = item.get("coverage_status", "manquant")
        crit_bg, crit_fg = CRIT_COLORS.get(crit, CRIT_COLORS["medium"])
        cov_bg, cov_fg   = COVERAGE_COLORS.get(cov, COVERAGE_COLORS["manquant"])
        row_bg = NONE

        first_action = (item.get("recommended_actions") or [{}])[0]
        proc_label = f"{item.get('procedure_ref','') or ''} {item.get('procedure_nom','') or ''}".strip()
        row_data = [
            item.get("source_element", ""),
            item.get("source_ref", ""),
            COVERAGE_LABELS.get(cov, cov),
            proc_label,
            item.get("procedure_section", ""),
            item.get("gap") or item.get("rationale", ""),
            first_action.get("description", "") if first_action else "",
            CRIT_LABELS.get(crit, crit),
            f"{round((item.get('confidence') or 0) * 100)}%",
        ]
        ws.row_dimensions[ri].height = _row_height(row_data, [c[1] for c in CHECKLIST_COLS])

        for ci, value in enumerate(row_data, 1):
            c = ws.cell(row=ri, column=ci, value=value)
            c.border = _border()
            if ci == 3:  # Statut
                c.font = _font(bold=True, size=10, color=cov_fg)
                c.fill = _fill(cov_bg); c.alignment = _align(wrap=False, h="left", v="top")
            elif ci == 8:  # Criticité
                c.font = _font(bold=crit in ("critical", "high"), size=10, color=crit_fg)
                c.fill = _fill(crit_bg); c.alignment = _align(wrap=False, h="left", v="top")
            else:
                c.font = _font(size=10); c.fill = _fill(row_bg); c.alignment = _align()

    ws.freeze_panes = "A3"
    if analysis:
        ws.auto_filter.ref = f"A2:{get_column_letter(len(CHECKLIST_COLS))}{len(analysis)+2}"

# ─── Feuille Synthèse ─────────────────────────────────────────

def _write_summary_sheet(ws, artifact, summary, open_questions, analysis):
    ws.title = "Synthèse"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 100

    _write_title(ws, "Synthèse de l'analyse", 2)

    covered  = sum(1 for a in analysis if a.get("coverage_status") == "couvert")
    partial  = sum(1 for a in analysis if a.get("coverage_status") == "partiel")
    missing  = sum(1 for a in analysis if a.get("coverage_status") == "manquant")
    critical = sum(1 for a in analysis if a.get("criticality") in ("critical", "high"))

    rows = [
        ("Type d'analyse",      artifact.get("intent_label", "")),
        ("Instruction",         artifact.get("instruction_summary", "")),
        ("Synthèse globale",    summary.get("global_assessment", "")),
        ("Sources identifiées", ", ".join(summary.get("sources_identified") or [])),
        ("Non impactées",       ", ".join(summary.get("procedures_not_impacted") or [])),
        ("Points analysés",     str(len(analysis))),
        ("Couverts",          str(covered)),
        ("Partiels",          str(partial)),
        ("Manquants",         str(missing)),
        ("Prioritaires",        str(critical)),
    ]
    for i, (label, value) in enumerate(rows, 2):
        ws.row_dimensions[i].height = max(18, min(14 * max(1, len(str(value)) // 90), 100))
        lc = ws.cell(row=i, column=1, value=label)
        lc.font = _font(bold=True, size=10)
        lc.alignment = _align(wrap=False, h="left", v="top"); lc.border = _border()
        vc = ws.cell(row=i, column=2, value=value)
        vc.font = _font(size=10)
        vc.alignment = _align(wrap=True, h="left", v="top"); vc.border = _border()

    if open_questions:
        row_q = len(rows) + 3
        hc = ws[f"A{row_q}"]
        hc.value = "Questions ouvertes"
        hc.font = _font(bold=True, size=12)
        hc.alignment = _align(wrap=False, h="left", v="bottom")
        ws.row_dimensions[row_q].height = 24
        _write_headers(ws, [("Objet", 28), ("Question", 100)], row=row_q + 1)
        row_q += 1

        for qi, q in enumerate(open_questions, row_q + 1):
            blocking = q.get("blocking", False)
            ws.row_dimensions[qi].height = max(18, min(14 * max(1, len(q.get("question","")) // 90), 100))
            lc = ws.cell(row=qi, column=1, value=f"{'Bloquant' if blocking else 'À clarifier'} : {q.get('target','')}")
            lc.font = _font(bold=True, size=10, color=AMBER if blocking else INK)
            lc.alignment = _align(wrap=True); lc.border = _border()
            vc = ws.cell(row=qi, column=2, value=q.get("question", ""))
            vc.font = _font(size=10)
            vc.alignment = _align(wrap=True); vc.border = _border()

    ws.freeze_panes = "A2"

# ─── Feuille Journal ──────────────────────────────────────────

def _write_log_sheet(ws, analysis_log):
    ws.title = "Journal d'analyse"
    ws.sheet_view.showGridLines = False
    col_defs = [
        ("Procédure", 30), ("Sections examinées", 36),
        ("Résultats", 68), ("Points", 10), ("Justification", 54),
    ]
    _write_title(ws, "Journal d'analyse", len(col_defs))
    _write_headers(ws, col_defs)

    for ri, entry in enumerate(analysis_log, 3):
        n = entry.get("points_analyzed") or 0
        row_bg = NONE
        row_data = [
            entry.get("procedure_nom", ""),
            ", ".join(entry.get("examined_sections") or []),
            entry.get("findings", ""),
            n,
            entry.get("rationale", ""),
        ]
        ws.row_dimensions[ri].height = _row_height(row_data, [c[1] for c in col_defs])
        for ci, value in enumerate(row_data, 1):
            c = ws.cell(row=ri, column=ci, value=value)
            c.border = _border(); c.fill = _fill(row_bg)
            if ci == 4:
                c.font = _font(bold=n > 0, size=10, color=PETROL if n > 0 else MUTED)
                c.alignment = _align(wrap=False, h="right", v="top")
            else:
                c.font = _font(size=10); c.alignment = _align()

    ws.freeze_panes = "A3"

# ─── Fonction principale ──────────────────────────────────────

def generate_analysis_excel(
    artifact: Dict[str, Any],
    analysis: List[Dict[str, Any]],
    summary: Dict[str, Any],
    analysis_log: List[Dict[str, Any]],
    open_questions: List[Dict[str, Any]],
    excel_template: str = "impact",
) -> bytes:
    wb = Workbook()
    ws_main = wb.active
    intent_label = artifact.get("intent_label") or "Analyse"

    if excel_template in ("checklist", "coverage_check"):
        _write_checklist_sheet(ws_main, analysis, intent_label)
    else:
        _write_impact_sheet(ws_main, analysis, intent_label)

    ws_summary = wb.create_sheet()
    _write_summary_sheet(ws_summary, artifact, summary, open_questions, analysis)

    wb.move_sheet(ws_summary, offset=-1)
    wb.active = 0

    if analysis_log:
        ws_log = wb.create_sheet()
        _write_log_sheet(ws_log, analysis_log)

    wb.properties.title = intent_label
    wb.properties.creator = "ProcessMate"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()