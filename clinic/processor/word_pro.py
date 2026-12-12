"""Mise en forme Word commune aux livrables (dossier applicatif, fiche procédure) : un rendu de cabinet, pas un brouillon.

Page de garde, sommaire mis à jour à l'ouverture, en-tête et pied de page numérotés, titres hiérarchisés,
tableaux à en-tête coloré répété sur chaque page et lignes alternées, chiffres clés, encadrés, figures légendées.
python-docx ne couvre pas tout : les quelques réglages manquants passent par l'OOXML directement.
"""
from __future__ import annotations

import base64
import io
from datetime import date
from typing import Iterable, Optional, Sequence

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Emu

PETROLE = "0B6E80"
ENCRE = "1B2330"
GRIS = "6B7686"
LIGNE = "D5DCE0"
ZEBRE = "F4F8F9"
FOND_DOUX = "EAF4F6"


def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_)


# ─── OOXML ───────────────────────────────────────────────────────────────────

def _shade(cell, hex_: str):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in tcPr.findall(qn("w:shd")):
        tcPr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), hex_)
    tcPr.append(shd)


def _cell_margins(table, top=60, bottom=60, left=90, right=90):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}"); el.set(qn("w:w"), str(v)); el.set(qn("w:type"), "dxa"); mar.append(el)
    tblPr.append(mar)


def _borders(table, color=LIGNE, inside_v=False, outer=True):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        on = (side == "insideH") or (side == "insideV" and inside_v) or (side in ("top", "bottom") and outer)
        el.set(qn("w:val"), "single" if on else "nil")
        if on:
            el.set(qn("w:sz"), "4"); el.set(qn("w:space"), "0"); el.set(qn("w:color"), color)
        b.append(el)
    tblPr.append(b)


def _repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader"); el.set(qn("w:val"), "true"); trPr.append(el)


def _cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:cantSplit"); el.set(qn("w:val"), "true"); trPr.append(el)


def _field(paragraph, instr: str, placeholder: str = ""):
    """Champ Word (PAGE, NUMPAGES, TOC) : calculé par Word."""
    run = paragraph.add_run()
    for kind, text in (("begin", None), ("instr", instr), ("separate", None), ("text", placeholder), ("end", None)):
        if kind == "instr":
            t = OxmlElement("w:instrText"); t.set(qn("xml:space"), "preserve"); t.text = f" {text} "; run._r.append(t)
        elif kind == "text":
            t = OxmlElement("w:t"); t.text = text or ""; run._r.append(t)
        else:
            f = OxmlElement("w:fldChar"); f.set(qn("w:fldCharType"), kind); run._r.append(f)
    return run


def _para_border_bottom(paragraph, color=PETROLE, sz=8):
    pPr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom"); b.set(qn("w:val"), "single"); b.set(qn("w:sz"), str(sz)); b.set(qn("w:space"), "4"); b.set(qn("w:color"), color)
    bdr.append(b); pPr.append(bdr)


def _keep_next(paragraph):
    paragraph.paragraph_format.keep_with_next = True


# ─── Document ────────────────────────────────────────────────────────────────

class ProDoc:
    """Un livrable Word : ProDoc(titre, sous_titre).cover(...) puis sections, tableaux, figures ; .bytes()."""

    def __init__(self, title: str, subtitle: str = "", header_label: str = ""):
        self.title, self.subtitle = title, subtitle
        self.doc = Document()
        self._figures = 0
        self._styles()
        sec = self.doc.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2)
        sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2)
        sec.header_distance = sec.footer_distance = Cm(1)
        sec.different_first_page_header_footer = True
        self._header_footer(sec, header_label or title)
        # le sommaire et les numéros de page se mettent à jour à l'ouverture
        settings = self.doc.settings.element
        upd = OxmlElement("w:updateFields"); upd.set(qn("w:val"), "true"); settings.append(upd)

    # styles
    def _styles(self):
        st = self.doc.styles
        normal = st["Normal"]
        normal.font.name = "Calibri"; normal.font.size = Pt(10); normal.font.color.rgb = rgb(ENCRE)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
        pf = normal.paragraph_format; pf.space_after = Pt(4); pf.line_spacing = 1.15
        for name, size, color, before, after, bold in (("Heading 1", 16, PETROLE, 18, 8, True), ("Heading 2", 12.5, ENCRE, 14, 6, True),
                                                       ("Heading 3", 11, PETROLE, 10, 4, True)):
            s = st[name]
            s.font.name = "Calibri"; s.font.size = Pt(size); s.font.bold = bold; s.font.color.rgb = rgb(color); s.font.italic = False
            rpr = s.element.get_or_add_rPr(); fonts = rpr.find(qn("w:rFonts"))
            if fonts is None:
                fonts = OxmlElement("w:rFonts"); rpr.append(fonts)
            for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                fonts.set(qn(a), "Calibri")
            for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                if fonts.get(qn(a)) is not None:
                    del fonts.attrib[qn(a)]
            s.paragraph_format.space_before = Pt(before); s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
        for name in ("List Bullet",):
            st[name].font.size = Pt(10)

    def _header_footer(self, sec, label: str):
        hp = sec.header.paragraphs[0]
        hp.text = ""
        r = hp.add_run(label); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        _para_border_bottom(hp, LIGNE, 4)
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = fp.add_run(f"Édité le {date.today().strftime('%d/%m/%Y')}    Page "); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        for instr in ("PAGE",):
            run = _field(fp, instr, "1"); run.font.size = Pt(8.5); run.font.color.rgb = rgb(GRIS)
        r = fp.add_run(" sur "); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        run = _field(fp, "NUMPAGES", "1"); run.font.size = Pt(8.5); run.font.color.rgb = rgb(GRIS)

    # page de garde
    def cover(self, kicker: str, facts: Sequence[tuple[str, str]] = (), note: str = ""):
        d = self.doc
        for _ in range(5):
            d.add_paragraph()
        p = d.add_paragraph(); r = p.add_run(kicker.upper()); r.font.size = Pt(10); r.font.bold = True; r.font.color.rgb = rgb(PETROLE)
        r.font._element.get_or_add_rPr()
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(2)
        r = p.add_run(self.title); r.font.size = Pt(30); r.font.bold = True; r.font.color.rgb = rgb(ENCRE)
        if self.subtitle:
            p = d.add_paragraph(); r = p.add_run(self.subtitle); r.font.size = Pt(14); r.font.color.rgb = rgb(GRIS)
        bar = d.add_paragraph(); _para_border_bottom(bar, PETROLE, 18)
        d.add_paragraph()
        if facts:
            t = d.add_table(rows=0, cols=2)
            t.alignment = WD_TABLE_ALIGNMENT.LEFT
            _borders(t, LIGNE, outer=False); _cell_margins(t, 70, 70, 0, 120)
            for k, v in facts:
                c = t.add_row().cells
                c[0].width, c[1].width = Cm(4.5), Cm(11)
                c[0].text = ""; rr = c[0].paragraphs[0].add_run(k); rr.font.size = Pt(9.5); rr.font.color.rgb = rgb(GRIS)
                c[1].text = ""; rr = c[1].paragraphs[0].add_run(v); rr.font.size = Pt(10.5); rr.font.bold = True
        if note:
            d.add_paragraph()
            p = d.add_paragraph(); r = p.add_run(note); r.font.size = Pt(9); r.font.italic = True; r.font.color.rgb = rgb(GRIS)
        self.page_break()

    def toc(self, title: str = "Sommaire"):
        p = self.doc.add_paragraph(); r = p.add_run(title); r.font.size = Pt(16); r.font.bold = True; r.font.color.rgb = rgb(PETROLE)
        _para_border_bottom(p, PETROLE, 8)
        p = self.doc.add_paragraph()
        _field(p, 'TOC \\o "1-2" \\h \\z \\u', "Le sommaire se met à jour à l'ouverture du document (accepter la mise à jour des champs).")
        self.page_break()

    # texte
    def h1(self, text: str):
        p = self.doc.add_paragraph(text, style="Heading 1"); _para_border_bottom(p, PETROLE, 6); return p

    def h2(self, text: str):
        p = self.doc.add_paragraph(text, style="Heading 2"); p.paragraph_format.space_before = Pt(18); return p

    def h3(self, text: str):
        return self.doc.add_paragraph(text, style="Heading 3")

    def para(self, text: str, size: float = 10, color: str = ENCRE, italic=False, bold=False, after: float = 4):
        p = self.doc.add_paragraph(); p.paragraph_format.space_after = Pt(after)
        r = p.add_run(text); r.font.size = Pt(size); r.font.color.rgb = rgb(color); r.font.italic = italic; r.font.bold = bold
        return p

    def muted(self, text: str):
        p = self.para(text, 9, GRIS); p.paragraph_format.keep_with_next = True; return p

    def bullets(self, items: Iterable[str]):
        for it in items:
            p = self.doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after = Pt(2)
            r = p.add_run(it); r.font.size = Pt(10)

    def callout(self, text: str, fill: str = FOND_DOUX, color: str = "0B4F5C"):
        t = self.doc.add_table(rows=1, cols=1); _borders(t, fill, outer=False); _cell_margins(t, 110, 110, 160, 160)
        c = t.rows[0].cells[0]; _shade(c, fill); c.width = Cm(17)
        c.text = ""; r = c.paragraphs[0].add_run(text); r.font.size = Pt(9.5); r.font.color.rgb = rgb(color)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def key_figures(self, figures: Sequence[tuple[str, str]]):
        """Chiffres clés sur une ligne : grand nombre, libellé dessous."""
        t = self.doc.add_table(rows=1, cols=len(figures)); t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _borders(t, "FFFFFF", outer=False); _cell_margins(t, 120, 120, 120, 120)
        for c, (value, label) in zip(t.rows[0].cells, figures):
            _shade(c, ZEBRE); c.width = Cm(17 / len(figures))
            c.text = ""; p = c.paragraphs[0]; p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after = Pt(0)
            r = p.add_run(value); r.font.size = Pt(22); r.font.bold = True; r.font.color.rgb = rgb(PETROLE)
            p2 = c.add_paragraph(); p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p2.add_run(label); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(4)

    def table(self, headers: Sequence[str], rows: Sequence[Sequence], widths_cm: Sequence[float], num_cols: Sequence[int] = (),
              bold_first: bool = False, size: float = 9):
        t = self.doc.add_table(rows=1, cols=len(headers)); t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _borders(t, LIGNE); _cell_margins(t)
        hdr = t.rows[0]; _repeat_header(hdr); _cant_split(hdr)
        for i, h in enumerate(headers):
            c = hdr.cells[i]; _shade(c, PETROLE); c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            c.text = ""; p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(0)
            if i in num_cols:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = p.add_run(str(h)); r.font.size = Pt(size); r.font.bold = True; r.font.color.rgb = rgb("FFFFFF")
        for n, row in enumerate(rows):
            tr = t.add_row(); _cant_split(tr)
            for i, v in enumerate(row):
                c = tr.cells[i]
                if n % 2:
                    _shade(c, ZEBRE)
                c.text = ""
                lines = str(v if v is not None else "").split("\n")
                for li, line in enumerate(lines):
                    p = c.paragraphs[0] if li == 0 else c.add_paragraph()
                    p.paragraph_format.space_after = Pt(0); p.paragraph_format.line_spacing = 1.1
                    if i in num_cols:
                        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                    # « Libellé : valeur » sur les lignes suivantes : libellé en gris
                    if li > 0 and " : " in line and len(line.split(" : ", 1)[0]) < 24:
                        k, val = line.split(" : ", 1)
                        rk = p.add_run(k + " : "); rk.font.size = Pt(size - 0.5); rk.font.color.rgb = rgb(GRIS)
                        rv = p.add_run(val); rv.font.size = Pt(size - 0.5)
                    else:
                        r = p.add_run(line); r.font.size = Pt(size)
                        if (bold_first and i == 0) or (li == 0 and i == 1 and len(lines) > 1):
                            r.font.bold = True
        for row in t.rows:
            for i, w in enumerate(widths_cm):
                row.cells[i].width = Cm(w)
        # L'en-tête ne reste jamais seul en bas de page ; un petit tableau (≤ 12 lignes) reste d'un seul tenant
        held = t.rows[:-1] if len(rows) <= 12 else t.rows[:2]
        for row in held:
            for c in row.cells:
                for p in c.paragraphs:
                    p.paragraph_format.keep_with_next = True
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    def figure(self, image_data_url_or_bytes, caption: str, max_width_cm: float = 17, max_height_cm: float = 21, border: bool = False):
        raw = image_data_url_or_bytes
        if isinstance(raw, str):
            if "," not in raw:
                return False
            raw = base64.b64decode(raw.split(",", 1)[1])
        try:
            from PIL import Image
            w_px, h_px = Image.open(io.BytesIO(raw)).size
        except Exception:
            return False
        width = Cm(max_width_cm)
        if h_px * max_width_cm / max(w_px, 1) > max_height_cm:
            width = Cm(max_height_cm * w_px / max(h_px, 1))
        p = self.doc.add_paragraph(); p.alignment = WD_ALIGN_PARAGRAPH.CENTER; p.paragraph_format.space_after = Pt(2)
        _keep_next(p)
        run = p.add_run()
        try:
            run.add_picture(io.BytesIO(raw), width=width)
        except Exception:
            r = p.add_run("(image illisible)"); r.font.italic = True; r.font.color.rgb = rgb(GRIS)
            return False
        if border:
            pic = run._r.find(".//" + qn("pic:spPr"))
            if pic is not None:
                ln = OxmlElement("a:ln"); ln.set("w", "6350")
                sf = OxmlElement("a:solidFill"); clr = OxmlElement("a:srgbClr"); clr.set("val", LIGNE); sf.append(clr); ln.append(sf); pic.append(ln)
        self._figures += 1
        cp = self.doc.add_paragraph(); cp.alignment = WD_ALIGN_PARAGRAPH.CENTER; cp.paragraph_format.space_after = Pt(10)
        r = cp.add_run(f"Figure {self._figures} : {caption}"); r.font.size = Pt(8.5); r.font.italic = True; r.font.color.rgb = rgb(GRIS)
        return True

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def bytes(self) -> bytes:
        buf = io.BytesIO(); self.doc.save(buf); return buf.getvalue()
