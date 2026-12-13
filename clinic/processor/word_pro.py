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
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor, Emu

PETROLE = "0B6E80"
ENCRE = "1A1A1A"      # texte : presque noir
GRIS = "4D4D4D"       # secondaire : gris foncé, lisible à l'impression (pas de gris clair pour du texte)
LIGNE = "CFCFCF"      # filets entre lignes
ZEBRE = None          # pas de lignes alternées : des filets suffisent
FOND_DOUX = "EAF4F6"

TITRE = "Arial"       # titres : même police que le texte, comme les procédures du client (format CIH)
CORPS = "Arial"       # texte et tableaux : neutre, présent sur tous les postes


def _font(target, name: str):
    """Police sur un style ou un run, toutes écritures comprises, sans police de thème qui l'écraserait."""
    rpr = target.element.get_or_add_rPr() if hasattr(target, "element") and not hasattr(target, "_r") else target._r.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts"); rpr.insert(0, fonts)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        fonts.set(qn(a), name)
    for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
        if fonts.get(qn(a)) is not None:
            del fonts.attrib[qn(a)]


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


GRILLE, TEINTE = "A9C6CC", "E4F2F4"   # grille des livrables : traits pétrole clair, en-tête pétrole, libellés sur teinte pétrole
# (le gris de fond reste réservé aux fiches procédure au format CIH, qui ont leur propre modèle)


def _grille(table, color=GRILLE):
    tblPr = table._tbl.tblPr
    b = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "4"); el.set(qn("w:space"), "0"); el.set(qn("w:color"), color)
        b.append(el)
    tblPr.append(b)


def _cell_bottom(cell, color: str, sz: int):
    tcPr = cell._tc.get_or_add_tcPr()
    b = OxmlElement("w:tcBorders"); el = OxmlElement("w:bottom")
    el.set(qn("w:val"), "single"); el.set(qn("w:sz"), str(sz)); el.set(qn("w:space"), "0"); el.set(qn("w:color"), color)
    b.append(el); tcPr.append(b)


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


def _para_top_border(paragraph, color=LIGNE, sz=4):
    pPr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:top"); b.set(qn("w:val"), "single"); b.set(qn("w:sz"), str(sz)); b.set(qn("w:space"), "6"); b.set(qn("w:color"), color)
    bdr.append(b); pPr.append(bdr)


def _keep_next(paragraph):
    paragraph.paragraph_format.keep_with_next = True


# ─── Document ────────────────────────────────────────────────────────────────

PAYSAGE_L, PAYSAGE_H = 25.7, 14.5   # surface d'une figure sur une page à l'italienne, légende comprise


class ProDoc:
    """Un livrable Word : ProDoc(titre, sous_titre).cover(...) puis sections, tableaux, figures ; .bytes()."""

    def __init__(self, title: str, subtitle: str = "", header_label: str = "", part_breaks: bool = True, grille: bool = True):
        self.title, self.subtitle = title, subtitle
        self.grille = grille     # tableaux en grille complète, en-tête sur fond gris (spécifications)
        self.doc = Document()
        self._figures = 0
        self._started = False   # la première partie suit le sommaire ; les suivantes commencent une page
        self._part_breaks = part_breaks  # rapports courts : les parties s'enchaînent
        self._styles()
        sec = self.doc.sections[0]
        sec.page_width, sec.page_height = Cm(21), Cm(29.7)
        sec.left_margin = sec.right_margin = Cm(2)
        sec.top_margin, sec.bottom_margin = Cm(2.2), Cm(2)
        sec.header_distance = sec.footer_distance = Cm(1)
        sec.different_first_page_header_footer = True
        self._label = header_label or title
        self._header_footer(sec, self._label)
        # le sommaire et les numéros de page se mettent à jour à l'ouverture
        settings = self.doc.settings.element
        upd = OxmlElement("w:updateFields"); upd.set(qn("w:val"), "true"); settings.append(upd)

    # styles
    def _styles(self):
        st = self.doc.styles
        normal = st["Normal"]
        normal.font.name = CORPS; normal.font.size = Pt(10); normal.font.color.rgb = rgb(ENCRE)
        _font(normal, CORPS)
        pf = normal.paragraph_format; pf.space_after = Pt(5); pf.line_spacing = 1.2
        for name, size, before, after in (("Heading 1", 16, 6, 10), ("Heading 2", 12.5, 16, 6), ("Heading 3", 10.5, 12, 4)):
            s = st[name]
            s.font.name = TITRE if name != "Heading 3" else CORPS
            s.font.size = Pt(size); s.font.bold = True; s.font.italic = False
            s.font.color.rgb = rgb(ENCRE)
            _font(s, TITRE if name != "Heading 3" else CORPS)
            s.paragraph_format.space_before = Pt(before); s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
        st["List Bullet"].font.size = Pt(10)

    def _header_footer(self, sec, label: str, partie: bool = False, largeur: float = 17, pied: Optional[bool] = None):
        hp = sec.header.paragraphs[0]
        hp.text = ""
        r = hp.add_run(label); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        # à droite : la partie en cours (titre de niveau 1 le plus proche), calculée par Word
        htabs = hp.paragraph_format.tab_stops
        htabs.add_tab_stop(Cm(8.25), WD_TAB_ALIGNMENT.CLEAR); htabs.add_tab_stop(Cm(16.51), WD_TAB_ALIGNMENT.CLEAR)
        htabs.add_tab_stop(Cm(largeur), WD_TAB_ALIGNMENT.RIGHT)
        if partie:
            hp.add_run("\t")
            run = _field(hp, "STYLEREF 1", ""); run.font.size = Pt(8.5); run.font.bold = True; run.font.color.rgb = rgb(PETROLE)
        if not (not partie if pied is None else pied):   # section des parties : le pied de la section précédente
            sec.footer.is_linked_to_previous = True
            return
        fp = sec.footer.paragraphs[0]
        _para_top_border(fp, LIGNE, 4)
        tabs = fp.paragraph_format.tab_stops   # le style Pied de page porte des taquets à 8,25 et 16,5 cm : annulés
        tabs.add_tab_stop(Cm(8.25), WD_TAB_ALIGNMENT.CLEAR); tabs.add_tab_stop(Cm(16.51), WD_TAB_ALIGNMENT.CLEAR)
        tabs.add_tab_stop(Cm(largeur), WD_TAB_ALIGNMENT.RIGHT)
        r = fp.add_run(f"Édité le {date.today().strftime('%d/%m/%Y')}\t"); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        run = _field(fp, "PAGE", "1"); run.font.size = Pt(8.5); run.font.color.rgb = rgb(ENCRE)
        r = fp.add_run(" / "); r.font.size = Pt(8.5); r.font.color.rgb = rgb(GRIS)
        run = _field(fp, "NUMPAGES", "1"); run.font.size = Pt(8.5); run.font.color.rgb = rgb(GRIS)

    # page de garde : le genre du document en petit, le titre en grand, les faits dans un tableau sobre
    def cover(self, kicker: str, facts: Sequence[tuple[str, str]] = (), note: str = "", validation: Sequence[tuple[str, str]] = ()):
        """Page de garde : filet pétrole en tête de page, le genre du document, le titre en grand, puis la fiche
        d'identification du document en grille et, en bas, l'avertissement sur les sources."""
        d = self.doc
        top = d.add_paragraph(); top.paragraph_format.space_after = Pt(0); _para_border_bottom(top, PETROLE, 36)
        for _ in range(5):
            d.add_paragraph().paragraph_format.space_after = Pt(6)
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(10)
        r = p.add_run(kicker); r.font.size = Pt(12); r.font.color.rgb = rgb(PETROLE); r.font.bold = True
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(10); p.paragraph_format.line_spacing = 1.0
        r = p.add_run(self.title); r.font.size = Pt(32); r.font.bold = True; r.font.color.rgb = rgb(ENCRE); _font(r, TITRE)
        if self.subtitle:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(0)
            r = p.add_run(self.subtitle); r.font.size = Pt(14); r.font.color.rgb = rgb(GRIS)
        bar = d.add_paragraph(); bar.paragraph_format.space_after = Pt(40); _para_border_bottom(bar, PETROLE, 12)
        facts = [(k, v) for k, v in facts if v]
        if facts:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(6)
            r = p.add_run("Identification du document"); r.font.size = Pt(10.5); r.font.bold = True; r.font.color.rgb = rgb(ENCRE)
            t = d.add_table(rows=0, cols=2); t.alignment = WD_TABLE_ALIGNMENT.LEFT
            _grille(t); _cell_margins(t, 85, 85, 115, 115)
            for k, v in facts:
                row = t.add_row(); _cant_split(row); c = row.cells
                c[0].width, c[1].width = Cm(4.6), Cm(12.4)
                _shade(c[0], TEINTE)
                c[0].text = ""; rr = c[0].paragraphs[0].add_run(k); rr.font.size = Pt(9.5); rr.font.bold = True; rr.font.color.rgb = rgb(ENCRE)
                c[1].text = ""; rr = c[1].paragraphs[0].add_run(v); rr.font.size = Pt(10); rr.font.color.rgb = rgb(ENCRE)
                for cc in c:
                    cc.paragraphs[0].paragraph_format.space_after = Pt(0)
        if validation:
            # circuit de validation : qui rédige, vérifie, approuve ; cases à remplir à la signature
            p = d.add_paragraph(); p.paragraph_format.space_before = Pt(22); p.paragraph_format.space_after = Pt(6)
            r = p.add_run("Circuit de validation"); r.font.size = Pt(10.5); r.font.bold = True; r.font.color.rgb = rgb(ENCRE)
            t = d.add_table(rows=1, cols=5); t.alignment = WD_TABLE_ALIGNMENT.LEFT
            _grille(t); _cell_margins(t, 85, 85, 115, 115)
            larg = (3.2, 4.6, 3.6, 2.6, 3.0)
            for i, h in enumerate(("", "Nom", "Fonction", "Date", "Visa")):
                c = t.rows[0].cells[i]; c.width = Cm(larg[i]); _shade(c, PETROLE); c.text = ""
                rr = c.paragraphs[0].add_run(h); rr.font.size = Pt(9.5); rr.font.bold = True; rr.font.color.rgb = rgb("FFFFFF")
                c.paragraphs[0].paragraph_format.space_after = Pt(0)
            for role, nom in validation:
                row = t.add_row(); _cant_split(row)
                trPr = row._tr.get_or_add_trPr(); h = OxmlElement("w:trHeight"); h.set(qn("w:val"), "560"); h.set(qn("w:hRule"), "atLeast"); trPr.append(h)
                for i, v in enumerate((role, nom, "", "", "")):
                    c = row.cells[i]; c.width = Cm(larg[i]); c.text = ""
                    c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                    if i == 0:
                        _shade(c, TEINTE)
                    rr = c.paragraphs[0].add_run(v); rr.font.size = Pt(9.5); rr.font.bold = i == 0; rr.font.color.rgb = rgb(ENCRE)
                    c.paragraphs[0].paragraph_format.space_after = Pt(0)
        if note:
            d.add_paragraph().paragraph_format.space_after = Pt(18)
            p = d.add_paragraph()
            r = p.add_run(note); r.font.size = Pt(9); r.font.color.rgb = rgb(GRIS)
        self.page_break()

    def masthead(self, kicker: str, facts: Sequence[tuple[str, str]] = ()):
        """En-tête de première page pour un document court (rapport de pilotage) : pas de couverture ni de sommaire,
        le contenu commence tout de suite. Repères (statut, période…) sur une ligne, filet pétrole dessous."""
        d = self.doc
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(2)
        r = p.add_run(kicker); r.font.size = Pt(10); r.font.color.rgb = rgb(PETROLE); r.font.bold = True
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(2); p.paragraph_format.line_spacing = 1.05
        r = p.add_run(self.title); r.font.size = Pt(22); r.font.bold = True; r.font.color.rgb = rgb(ENCRE); _font(r, TITRE)
        if self.subtitle:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(4)
            r = p.add_run(self.subtitle); r.font.size = Pt(11); r.font.color.rgb = rgb(GRIS)
        facts = [(k, v) for k, v in facts if v]
        if facts:
            t = d.add_table(rows=2, cols=len(facts)); t.alignment = WD_TABLE_ALIGNMENT.LEFT
            _borders(t, "FFFFFF", outer=False); _cell_margins(t, 20, 0, 0, 160)
            for i, (k, v) in enumerate(facts):
                for row, text, size, color in ((0, k, 8.5, GRIS), (1, v, 10, ENCRE)):
                    c = t.rows[row].cells[i]; c.width = Cm(17 / len(facts)); c.text = ""
                    q = c.paragraphs[0]; q.paragraph_format.space_after = Pt(0)
                    rr = q.add_run(text); rr.font.size = Pt(size); rr.font.color.rgb = rgb(color); rr.font.bold = row == 1
        bar = d.add_paragraph(); bar.paragraph_format.space_after = Pt(10); _para_border_bottom(bar, PETROLE, 12)
        self._started = False

    def toc(self, title: str = "Sommaire"):
        p = self.doc.add_paragraph(); r = p.add_run(title); r.font.size = Pt(18); r.font.color.rgb = rgb(ENCRE); _font(r, TITRE)
        p.paragraph_format.space_after = Pt(10); _para_border_bottom(p, PETROLE, 8)
        p = self.doc.add_paragraph()
        _field(p, 'TOC \\o "1-2" \\h \\z \\u', "Le sommaire se calcule à l’ouverture du document.")
        # pas de paragraphe de saut : un sommaire qui remplit sa page le repousserait et laisserait une page
        # blanche ; la première partie commence sa propre page
        self._break_next = True

    # pages à l'italienne : une figure trop large pour être lue en portrait passe sur une page paysage
    def _section(self, paysage: bool):
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.orientation = WD_ORIENT.LANDSCAPE if paysage else WD_ORIENT.PORTRAIT
        sec.page_width, sec.page_height = (Cm(29.7), Cm(21)) if paysage else (Cm(21), Cm(29.7))
        sec.different_first_page_header_footer = False
        sec.header.is_linked_to_previous = False
        sec.footer.is_linked_to_previous = False
        for q in list(sec.header.paragraphs) + list(sec.footer.paragraphs):
            q.text = ""
        self._header_footer(sec, self._label, partie=self._started, largeur=25.7 if paysage else 17, pied=True)
        self._paysage = paysage

    def _portrait(self) -> bool:
        """Revient au portrait après une ou plusieurs figures en paysage ; vrai si une page vient d'être ouverte."""
        if getattr(self, "_paysage", False):
            self._section(False)
            return True
        return False

    # texte
    def h1(self, text: str):
        """Titre de partie : commence une page, filet pétrole dessous."""
        if self._portrait():
            p = self.doc.add_paragraph(text, style="Heading 1"); _para_border_bottom(p, PETROLE, 8)
            self._started = True
            return p
        if getattr(self, "_break_next", False):
            # après le sommaire : nouvelle section, dont l'en-tête rappelle la partie en cours
            sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
            sec.different_first_page_header_footer = False
            sec.header.is_linked_to_previous = False
            for q in sec.header.paragraphs:
                q.text = ""
            self._header_footer(sec, self._label, partie=True)
        p = self.doc.add_paragraph(text, style="Heading 1"); _para_border_bottom(p, PETROLE, 8)
        p.paragraph_format.page_break_before = self._started and self._part_breaks and not getattr(self, "_break_next", False)
        self._break_next = False
        if not self._part_breaks and self._started:
            p.paragraph_format.space_before = Pt(22)
        self._started = True
        return p

    def h2(self, text: str):
        self._portrait()
        return self.doc.add_paragraph(text, style="Heading 2")

    def h3(self, text: str):
        self._portrait()
        return self.doc.add_paragraph(text, style="Heading 3")

    def para(self, text: str, size: float = 10, color: str = ENCRE, italic=False, bold=False, after: float = 5, keep: bool = False):
        """keep : le paragraphe introduit le tableau ou la figure qui suit et ne reste pas seul en bas de page."""
        self._portrait()
        p = self.doc.add_paragraph(); p.paragraph_format.space_after = Pt(after); p.paragraph_format.keep_with_next = keep
        r = p.add_run(text); r.font.size = Pt(size); r.font.color.rgb = rgb(color); r.font.italic = italic; r.font.bold = bold
        return p

    def muted(self, text: str):
        p = self.para(text, 9.5, GRIS); p.paragraph_format.keep_with_next = True; return p

    def bullets(self, items: Iterable[str]):
        self._portrait()
        for it in items:
            p = self.doc.add_paragraph(style="List Bullet"); p.paragraph_format.space_after = Pt(2)
            r = p.add_run(it); r.font.size = Pt(10)

    def callout(self, text: str, fill: str = FOND_DOUX, color: str = ENCRE):
        """Chapô : le paragraphe qui ouvre une partie, un peu plus grand que le texte. Ni trait ni aplat."""
        p = self.para(text, 11, color, after=10)
        p.paragraph_format.line_spacing = 1.3
        return p

    def key_figures(self, figures: Sequence[tuple[str, str]]):
        """Chiffres clés sur une ligne : grand nombre, libellé dessous, filets fins, sans aplat."""
        self._portrait()
        t = self.doc.add_table(rows=1, cols=len(figures)); t.alignment = WD_TABLE_ALIGNMENT.LEFT
        _borders(t, LIGNE, inside_v=True, outer=False); _cell_margins(t, 60, 60, 0, 160)
        for i, (c, (value, label)) in enumerate(zip(t.rows[0].cells, figures)):
            c.width = Cm(17 / len(figures))
            c.text = ""; p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(0)
            if i:
                p.paragraph_format.left_indent = Cm(0.3)
            r = p.add_run(value); r.font.size = Pt(24); r.font.color.rgb = rgb(ENCRE); _font(r, TITRE)
            p2 = c.add_paragraph(); p2.paragraph_format.space_after = Pt(0)
            if i:
                p2.paragraph_format.left_indent = Cm(0.3)
            r = p2.add_run(label); r.font.size = Pt(9); r.font.color.rgb = rgb(GRIS)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(6)

    def progress(self, pct: int, label: str = ""):
        """Barre d'avancement : part faite en pétrole, reste en gris clair, valeur à droite."""
        self._portrait()
        pct = max(0, min(100, int(pct or 0)))
        t = self.doc.add_table(rows=1, cols=3); t.alignment = WD_TABLE_ALIGNMENT.LEFT; t.autofit = False
        _borders(t, "FFFFFF", outer=False); _cell_margins(t, 0, 0, 0, 0)
        done, rest = max(pct, 1) * 0.13, max(100 - pct, 1) * 0.13
        for c, w, fill in ((t.rows[0].cells[0], done, PETROLE), (t.rows[0].cells[1], rest, "E3E6E8"), (t.rows[0].cells[2], 3.6, None)):
            c.width = Cm(w)
            if fill:
                _shade(c, fill)
            c.text = ""; c.paragraphs[0].paragraph_format.space_after = Pt(0)
        r = t.rows[0].cells[2].paragraphs[0]; r.paragraph_format.left_indent = Cm(0.3)
        rr = r.add_run(f"{pct} %" + (f"  {label}" if label else "")); rr.font.size = Pt(10); rr.font.bold = True
        trPr = t.rows[0]._tr.get_or_add_trPr(); h = OxmlElement("w:trHeight"); h.set(qn("w:val"), "300"); h.set(qn("w:hRule"), "exact"); trPr.append(h)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(4)

    def fields(self, pairs: Sequence[tuple[str, str]], label_cm: float = 4):
        """Fiche libellé / valeur (une remarque, une opération) : libellés en gris foncé, valeurs en noir, filets fins."""
        self._portrait()
        pairs = [(k, v) for k, v in pairs if v]
        if not pairs:
            return None
        t = self.doc.add_table(rows=0, cols=2); t.alignment = WD_TABLE_ALIGNMENT.LEFT
        if self.grille:
            _grille(t); _cell_margins(t, 85, 85, 115, 115)
        else:
            _borders(t, LIGNE, outer=False); _cell_margins(t, 50, 50, 0, 120)
        for i, (k, v) in enumerate(pairs):
            row = t.add_row(); _cant_split(row); c = row.cells
            c[0].width, c[1].width = Cm(label_cm), Cm(17 - label_cm)
            c[0].text = ""; r = c[0].paragraphs[0].add_run(k)
            if self.grille:
                _shade(c[0], TEINTE); r.font.size = Pt(9.5); r.font.bold = True; r.font.color.rgb = rgb(ENCRE)
            else:
                r.font.size = Pt(9); r.font.color.rgb = rgb(GRIS)
            c[1].text = ""
            for li, line in enumerate(str(v).split("\n")):
                p = c[1].paragraphs[0] if li == 0 else c[1].add_paragraph()
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(line); r.font.size = Pt(10)
            for cc in c:
                cc.paragraphs[0].paragraph_format.space_after = Pt(0)
                if i < len(pairs) - 1:
                    cc.paragraphs[0].paragraph_format.keep_with_next = True
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    def table(self, headers: Sequence[str], rows: Sequence[Sequence], widths_cm: Sequence[float], num_cols: Sequence[int] = (),
              bold_first: bool = False, size: float = 9):
        self._portrait()
        t = self.doc.add_table(rows=1, cols=len(headers)); t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        if self.grille:
            size = max(size, 9.5)
            _grille(t); _cell_margins(t, 85, 85, 115, 115)
        else:
            _borders(t, LIGNE, outer=False); _cell_margins(t)
        hdr = t.rows[0]; _repeat_header(hdr); _cant_split(hdr)
        for i, h in enumerate(headers):
            c = hdr.cells[i]
            if self.grille:
                c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER; _shade(c, PETROLE)
            else:
                c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM; _cell_bottom(c, PETROLE, 12)
            c.text = ""; p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(0)
            if i in num_cols:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = p.add_run(str(h)); r.font.size = Pt(size); r.font.bold = True; r.font.color.rgb = rgb("FFFFFF" if self.grille else ENCRE)
        for n, row in enumerate(rows):
            tr = t.add_row(); _cant_split(tr)
            for i, v in enumerate(row):
                c = tr.cells[i]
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
        # L'en-tête ne reste jamais seul en bas de page ; un petit tableau (≤ 6 lignes) reste d'un seul tenant
        held = t.rows[:-1] if len(rows) <= 6 else t.rows[:2]
        for row in held:
            for c in row.cells:
                for p in c.paragraphs:
                    p.paragraph_format.keep_with_next = True
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)
        return t

    def figure(self, image_data_url_or_bytes, caption: str, max_width_cm: float = 17, max_height_cm: float = 21, border: bool = False,
               paysage=False):
        """paysage : figure dessinée par le moteur (830 px de mise en page = 17 cm) ; si le portrait la réduit au point
        que son texte devient petit, elle passe sur une page à l'italienne, où elle est imprimée plus grande ;
        « toujours » : la figure a été taillée pour l'italienne (suites d'une même figure dans le même sens)."""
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
        ratio = h_px / max(w_px, 1)
        largeur = min(max_width_cm, max_height_cm / ratio)
        if paysage:
            naturelle = w_px / (1.5 if raw[:2] == b"\xff\xd8" else 2) * 17 / 830
            italienne = min(naturelle, PAYSAGE_L, PAYSAGE_H / ratio)
            if paysage == "toujours" or (largeur < 0.85 * naturelle and italienne > 1.12 * largeur):
                if not getattr(self, "_paysage", False):
                    self._section(True)
                largeur = italienne
            else:
                self._portrait()
        else:
            self._portrait()
        width = Cm(largeur)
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
        r = cp.add_run(f"Figure {self._figures}. "); r.font.size = Pt(9); r.font.bold = True; r.font.color.rgb = rgb(ENCRE)
        r = cp.add_run(caption); r.font.size = Pt(9); r.font.color.rgb = rgb(GRIS)
        return True

    def page_break(self):
        self._portrait()
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def bytes(self) -> bytes:
        buf = io.BytesIO(); self.doc.save(buf); return buf.getvalue()
