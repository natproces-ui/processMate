"""
Document Builder - Construction de rapports Word au format CIH Bank
Style procédure bancaire : header table, Généralités, Logigramme, Description des opérations
Couleurs exactes extraites du document de référence CIH Bank.
"""

from docx import Document
from docx.shared import Inches, Pt, RGBColor, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import base64
import io
import tempfile
import logging
from typing import Dict, List, Any, Optional

from processor.word_pro import _field, _para_border_bottom, _cant_split

logger = logging.getLogger(__name__)

# ── Palette CIH Bank (extraite du document de référence) ─────────────────────
BLUE_H1       = RGBColor(0, 153, 204)    # #0099CC — fond H1 (Généralités, 1. Description)
GREY_H2       = RGBColor(191, 191, 191)  # #BFBFBF — fond H2 (Objet, Périmètre, 1.1, 1.3...)
GREY_CELL     = RGBColor(242, 242, 242)  # #F2F2F2 — fond cellule label gauche tableau opération
WHITE         = RGBColor(255, 255, 255)
BLACK         = RGBColor(0x1A, 0x1A, 0x1A)   # texte presque noir
GREY_TEXT     = RGBColor(0x4D, 0x4D, 0x4D)   # secondaire : gris foncé lisible
BORDER_LIGHT  = 'E7E6E6'                 # bordures tableau header
BORDER_TABLE  = '404040'                 # bordures tableaux opérations


def _set_cell_bg(cell, hex_color: str):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    # Supprimer ancien shd si présent
    for old in tcPr.findall(qn('w:shd')):
        tcPr.remove(old)
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_color)
    tcPr.append(shd)


def _set_para_bg(p, hex_color: str):
    """Fond coloré sur un paragraphe (pour H1/H2)."""
    pPr = p._p.get_or_add_pPr()
    for old in pPr.findall(qn('w:shd')):
        pPr.remove(old)
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), hex_color)
    pPr.append(shd)


def _set_table_borders(table, color=BORDER_TABLE, sz=4):
    tbl = table._tbl
    tblPr = tbl.find(qn('w:tblPr'))
    if tblPr is None:
        tblPr = OxmlElement('w:tblPr')
        tbl.insert(0, tblPr)
    existing = tblPr.find(qn('w:tblBorders'))
    if existing is not None:
        tblPr.remove(existing)
    tblBorders = OxmlElement('w:tblBorders')
    for side in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        el = OxmlElement(f'w:{side}')
        el.set(qn('w:val'), 'single')
        el.set(qn('w:sz'), str(sz))
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), color)
        tblBorders.append(el)
    tblPr.append(tblBorders)


def _set_col_width(table, col_idx: int, width_cm: float):
    for row in table.rows:
        cell = row.cells[col_idx]
        tc = cell._tc
        tcPr = tc.get_or_add_tcPr()
        tcW = tcPr.find(qn('w:tcW'))
        if tcW is None:
            tcW = OxmlElement('w:tcW')
            tcPr.append(tcW)
        tcW.set(qn('w:w'), str(int(width_cm * 567)))
        tcW.set(qn('w:type'), 'dxa')


def _run(paragraph, text, bold=False, size=11, color=None, italic=False, name='Arial'):
    r = paragraph.add_run(text)
    r.font.name = name
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    if color:
        r.font.color.rgb = color
    return r


class DocumentBuilder:
    """
    Génère des documents Word au format procédure CIH Bank.
    Structure : Header table → Généralités → Sommaire → 1. Description procédure
    """

    def __init__(self):
        self.doc = Document()
        self.step_id_to_name: Dict[str, str] = {}
        self._set_margins()
        self._apply_cih_styles()

    def _set_margins(self):
        for section in self.doc.sections:
            section.top_margin    = Cm(2.0)
            section.bottom_margin = Cm(2.0)
            section.left_margin   = Cm(2.5)
            section.right_margin  = Cm(2.5)

    def _apply_cih_styles(self):
        styles = self.doc.styles

        normal = styles['Normal']
        normal.font.name = 'Arial'
        normal.font.size = Pt(11)
        normal.font.color.rgb = BLACK
        normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        normal.paragraph_format.line_spacing = 1.15
        normal.paragraph_format.space_after = Pt(4)

        # H1 — fond #0099CC, texte blanc (style TOC)
        h1 = styles['Heading 1']
        h1.font.name = 'Arial'
        h1.font.size = Pt(12)
        h1.font.bold = True
        h1.font.color.rgb = WHITE
        h1.paragraph_format.space_before = Pt(10)
        h1.paragraph_format.space_after = Pt(4)
        h1.paragraph_format.keep_with_next = True

        # H2 — fond #BFBFBF, texte noir
        h2 = styles['Heading 2']
        h2.font.name = 'Arial'
        h2.font.size = Pt(11)
        h2.font.bold = True
        h2.font.color.rgb = BLACK
        h2.paragraph_format.space_before = Pt(8)
        h2.paragraph_format.space_after = Pt(4)
        h2.paragraph_format.keep_with_next = True

        try:
            h3 = styles['Heading 3']
        except KeyError:
            h3 = styles.add_style('Heading 3', WD_STYLE_TYPE.PARAGRAPH)
        h3.font.name = 'Arial'
        h3.font.size = Pt(11)
        h3.font.bold = True
        h3.font.color.rgb = BLACK
        h3.paragraph_format.space_before = Pt(8)
        h3.paragraph_format.space_after = Pt(4)

        logger.info("✅ Styles CIH Bank appliqués")

    # ── Point d'entrée ────────────────────────────────────────────────────────

    def generate_process_report(
        self,
        metadata: Dict[str, Any],
        workflow: List[Dict[str, str]],
        enrichments: Dict[str, Dict[str, str]],
        diagram_image: Optional[str] = None,
        options: Dict[str, Any] = None
    ) -> str:
        if options is None:
            options = {'include_diagram': True, 'include_enrichments': True, 'include_annexes': True, 'detail_level': 'standard'}

        logger.info(f"🔨 Génération procédure '{metadata.get('nom', 'Procédure')}'")

        self.doc.core_properties.title = metadata.get('nom') or 'Procédure'
        self.step_id_to_name = {s['id']: s['étape'] for s in workflow}
        self._add_header_footer(metadata)

        self._add_procedure_header(metadata)
        self._add_generalites(metadata)
        self._add_table_of_contents()
        self._add_h1("1. Description de la procédure")
        self._add_regles_gestion(metadata)

        if options.get('include_diagram') and diagram_image:
            self._add_logigramme(diagram_image)
        else:
            self._add_logigramme_placeholder()

        self._add_description_operations(workflow, enrichments, options)

        if options.get('include_annexes') and metadata.get('annexe'):
            self._add_annexes(metadata['annexe'])

        # fin de document : un seul paragraphe vide, minuscule (sur une page pleine, l'espacement en ouvrait une blanche ;
        # Word en exige un après un tableau final)
        body = self.doc.element.body
        trailing = []
        for para in reversed(list(self.doc.paragraphs)):
            if para.text.strip() or para._p.xpath('.//w:drawing|.//w:br') or para._p.getparent() is not body:
                break
            trailing.append(para)
        for para in trailing[1:]:
            body.remove(para._p)
        if trailing:
            pf = trailing[0].paragraph_format
            pf.space_before = pf.space_after = Pt(0); pf.line_spacing = Pt(1)
            for r in trailing[0].runs:
                r.font.size = Pt(1)
            # marque de paragraphe masquée : Word ne lui réserve plus de ligne (sinon, page pleine = page blanche)
            rpr = OxmlElement('w:rPr')
            for tag, val in (('w:vanish', None), ('w:sz', '2')):
                e = OxmlElement(tag)
                if val:
                    e.set(qn('w:val'), val)
                rpr.append(e)
            trailing[0]._p.get_or_add_pPr().append(rpr)

        tmp = tempfile.NamedTemporaryFile(delete=False, suffix='.docx', prefix='processmate_')
        self.doc.save(tmp.name)
        logger.info(f"💾 Document sauvegardé : {tmp.name}")
        return tmp.name

    # ── En-tête et pied de page (pages suivantes), champs mis à jour à l'ouverture ──

    def _add_header_footer(self, metadata: Dict[str, Any]):
        grey = GREY_TEXT
        sec = self.doc.sections[0]
        sec.header_distance = sec.footer_distance = Cm(1)
        sec.different_first_page_header_footer = True
        hp = sec.header.paragraphs[0]
        ref = ', '.join(v for v in (f"Réf. {metadata.get('ref')}" if metadata.get('ref') else '',
                                    f"version {metadata.get('version')}" if metadata.get('version') else '') if v)
        # le style En-tête porte des taquets (centre 8,25 cm, droite 16,5 cm) : on les annule, droite à 16 cm
        tabs = hp.paragraph_format.tab_stops
        tabs.add_tab_stop(Inches(3.25), WD_TAB_ALIGNMENT.CLEAR)
        tabs.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.CLEAR)
        tabs.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
        if ref:
            _run(hp, f"\t{ref}", size=9.5, color=grey)
        _para_border_bottom(hp, BORDER_LIGHT, 4)
        # pied de page comme le modèle CIH : nom de la procédure à gauche, numéro de page à droite
        for sp in (sec.footer, sec.first_page_footer):
            fp = sp.paragraphs[0]
            ftabs = fp.paragraph_format.tab_stops
            ftabs.add_tab_stop(Inches(3.25), WD_TAB_ALIGNMENT.CLEAR)
            ftabs.add_tab_stop(Inches(6.5), WD_TAB_ALIGNMENT.CLEAR)
            ftabs.add_tab_stop(Cm(16), WD_TAB_ALIGNMENT.RIGHT)
            _run(fp, metadata.get('nom') or 'Procédure', size=9.5, color=grey)
            _run(fp, "\tPage ", size=9.5, color=grey)
            r = _field(fp, "PAGE", "1"); r.font.size = Pt(8.5); r.font.color.rgb = grey
            _run(fp, " sur ", size=9.5, color=grey)
            r = _field(fp, "NUMPAGES", "1"); r.font.size = Pt(8.5); r.font.color.rgb = grey
        settings = self.doc.settings.element
        upd = OxmlElement('w:updateFields'); upd.set(qn('w:val'), 'true'); settings.append(upd)

    def _empty(self, text: str = "Sans objet."):
        p = self.doc.add_paragraph()
        _run(p, text, size=10, color=GREY_TEXT)

    # ── 1. Header ────────────────────────────────────────────────────────────

    def _add_procedure_header(self, metadata: Dict[str, Any]):
        """
        Pôle/Direction centré au-dessus, puis tableau 2 colonnes :
        gauche = Procédure (gris) + titre (noir gras) | droite = Réf/Version/Dates
        Bordures légères #E7E6E6.
        """
        # Pôle / Direction au-dessus (centré, petite police)
        p_pole = self.doc.add_paragraph()
        p_pole.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _run(p_pole, metadata.get('pole', "Pôle Systèmes d'information"), size=10, color=BLACK)

        p_dir = self.doc.add_paragraph()
        p_dir.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _run(p_dir, metadata.get('direction', 'Direction Organisation et Reengineering de Processus'), size=10, color=BLACK)

        self.doc.add_paragraph()  # espace

        # Tableau header
        table = self.doc.add_table(rows=1, cols=2)
        table.style = 'Table Grid'
        _set_table_borders(table, color=BORDER_LIGHT, sz=4)

        cell_left  = table.cell(0, 0)
        cell_right = table.cell(0, 1)

        # Colonne gauche : "Procédure" en gris/cyan + titre en gras noir
        p_proc = cell_left.paragraphs[0]
        p_proc.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _run(p_proc, "Procédure", bold=True, size=11, color=BLUE_H1)

        p_nom = cell_left.add_paragraph()
        p_nom.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _run(p_nom, metadata.get('nom', 'Procédure'), size=18, color=BLACK, name='Arial')

        # Colonne droite : Réf / Version / Dates
        cell_left.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        cell_right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        for i, (label, key) in enumerate([
            ("Réf. : ", 'ref'),
            ("Version : ", 'version'),
            ("Date de prise d'effet : ", 'dateEffet'),
            ("Date de diffusion : ", 'dateDiffusion'),
        ]):
            p = cell_right.paragraphs[0] if i == 0 else cell_right.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            _run(p, label, size=10.5, color=GREY_TEXT)
            _run(p, str(metadata.get(key) or ''), size=10.5, bold=True)

        # Largeurs : 60% / 40%
        total_cm = 16.0
        _set_col_width(table, 0, total_cm * 0.60)
        _set_col_width(table, 1, total_cm * 0.40)

        self.doc.add_paragraph()

    # ── 2. Généralités ───────────────────────────────────────────────────────

    def _add_generalites(self, metadata: Dict[str, Any]):
        self._add_h1("Généralités")

        self._add_h2("Objet")
        objet = metadata.get('objet', '')
        self.doc.add_paragraph(objet) if objet else self._empty("À compléter.")

        self._add_h2("Périmètre d'application")
        perimeter = metadata.get('perimeter', '')
        self.doc.add_paragraph(perimeter) if perimeter else self._empty("À compléter.")

        self._add_h2("Responsabilités")
        internes = metadata.get('responsabilites_internes', [])
        externes = metadata.get('responsabilites_externes', [])
        if internes:
            bp = self.doc.add_paragraph(style='List Bullet')
            _run(bp, "Acteurs internes :", bold=True)
            for actor in internes:
                sp = self.doc.add_paragraph(style='List Bullet 2')
                _run(sp, actor)
        if externes:
            bp = self.doc.add_paragraph(style='List Bullet')
            _run(bp, "Acteurs externes :", bold=True)
            for actor in externes:
                sp = self.doc.add_paragraph(style='List Bullet 2')
                _run(sp, actor)
        if not internes and not externes:
            self._empty()

        self._add_h2("Références")
        references = metadata.get('references', '')
        if references:
            if isinstance(references, list):
                for ref in references:
                    bp = self.doc.add_paragraph(style='List Bullet')
                    _run(bp, ref)
            else:
                self.doc.add_paragraph(references)
        else:
            self._empty()

        self._add_h2("Définitions")
        definitions = metadata.get('definitions', [])
        if definitions:
            for item in definitions:
                if isinstance(item, dict):
                    p = self.doc.add_paragraph()
                    _run(p, f"{item.get('terme', '')} : ", bold=True)
                    _run(p, item.get('definition', ''))
        else:
            self._empty()

        self._add_h2("Abréviations")
        abbreviations = metadata.get('abbreviations', [])
        if abbreviations:
            for item in abbreviations:
                if isinstance(item, dict):
                    p = self.doc.add_paragraph()
                    _run(p, f"{item.get('abrv', '')} : ", bold=True)
                    _run(p, item.get('signification', ''))
        else:
            self._empty()

        self.doc.add_page_break()

    # ── 3. Sommaire ──────────────────────────────────────────────────────────

    def _add_table_of_contents(self):
        p_title = self.doc.add_paragraph()
        _run(p_title, "Sommaire :", bold=True, size=11, color=BLACK)

        paragraph = self.doc.add_paragraph()
        run = paragraph.add_run()
        fldChar = OxmlElement('w:fldChar')
        fldChar.set(qn('w:fldCharType'), 'begin')
        run._r.append(fldChar)
        instrText = OxmlElement('w:instrText')
        instrText.set(qn('xml:space'), 'preserve')
        instrText.text = 'TOC \\o "1-3" \\h \\z \\u'
        run._r.append(instrText)
        sep = OxmlElement('w:fldChar'); sep.set(qn('w:fldCharType'), 'separate'); run._r.append(sep)
        t = OxmlElement('w:t'); t.text = "Le sommaire se calcule à l’ouverture du document."; run._r.append(t)
        fldChar2 = OxmlElement('w:fldChar')
        fldChar2.set(qn('w:fldCharType'), 'end')
        run._r.append(fldChar2)

        self.doc.add_page_break()

    # ── 4. Règles de gestion ─────────────────────────────────────────────────

    def _add_regles_gestion(self, metadata: Dict[str, Any]):
        self._add_h2("1.1 Règles de gestion")
        regles = metadata.get('regles_gestion', '')
        if regles:
            if isinstance(regles, list):
                for regle in regles:
                    bp = self.doc.add_paragraph(style='List Bullet')
                    _run(bp, regle)
            else:
                for line in regles.split('\n'):
                    line = line.strip()
                    if line:
                        bp = self.doc.add_paragraph(style='List Bullet')
                        _run(bp, line)
        else:
            self._empty()

    # ── 5. Logigramme ────────────────────────────────────────────────────────

    def _add_logigramme(self, diagram_base64: str):
        h2 = self._add_h2("1.2 Logigramme")
        try:
            b64 = diagram_base64.split(',')[1] if diagram_base64.startswith('data:image') else diagram_base64
            image_data = base64.b64decode(b64)
            # 16 cm de large au plus. Un logigramme haut (plus de 12 cm à pleine largeur) a sa page à lui et peut y
            # prendre 22 cm de haut : réduit pour tenir sous le titre, il devenait illisible.
            width, height, own_page = Cm(16), None, False
            try:
                from PIL import Image
                w_px, h_px = Image.open(io.BytesIO(image_data)).size
                full_h = h_px * 16 / w_px
                own_page = full_h > 12
                if full_h > 22:
                    width, height = None, Cm(22)
            except Exception:
                pass
            if own_page:
                h2.paragraph_format.page_break_before = True
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(io.BytesIO(image_data), width=width, height=height)
            cap = self.doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _run(cap, "Logigramme de la procédure", size=10, color=GREY_TEXT)
            # la suite commence une page (pas de saut de page après la légende : la page est pleine, il en créerait une vide)
            self._next_on_new_page = own_page
            logger.info(f"✅ Logigramme inséré ({len(image_data)} bytes)")
        except Exception as e:
            logger.error(f"❌ Erreur logigramme : {e}")
            self._empty("Logigramme non disponible.")

    def _add_logigramme_placeholder(self):
        self._add_h2("1.2 Logigramme")
        self._empty("Logigramme non inclus.")

    # ── 6. Description des opérations ────────────────────────────────────────

    def _add_description_operations(self, workflow, enrichments, options):
        h = self._add_h2("1.3 Description des opérations")
        if getattr(self, "_next_on_new_page", False):
            h.paragraph_format.page_break_before = True

        op_number = 0
        for step in workflow:
            op_number += 1
            enrichment = enrichments.get(step['id']) if options.get('include_enrichments') else None
            self._add_operation_block(step, enrichment, op_number)

        logger.info(f"✅ {op_number} opérations documentées")

    def _add_operation_block(self, step, enrichment, number):
        """
        Format CIH Bank :
        Numéro. Titre (gras)
        Elément déclencheur : ... (italique, si présent)
        Tableau 2 colonnes : Acteur | valeur / Description | valeur
        Applicatif : xxx (si présent)
        """
        # Titre : numéro en bleu CIH, intitulé en gras ; gardé avec son tableau
        p_title = self.doc.add_paragraph()
        p_title.paragraph_format.space_before = Pt(10)
        p_title.paragraph_format.keep_with_next = True
        _run(p_title, f"{number}.  ", bold=True)
        _run(p_title, step['étape'], bold=True)

        # Élément déclencheur
        declencheur = ''
        if step['typeBpmn'] == 'StartEvent':
            declencheur = (enrichment.get('declencheur', '') if enrichment else '') or step.get('condition', '')
        elif enrichment:
            declencheur = enrichment.get('declencheur', '')
        if declencheur:
            p_dec = self.doc.add_paragraph()
            p_dec.paragraph_format.keep_with_next = True
            _run(p_dec, "Élément déclencheur", bold=True)
            _run(p_dec, f" : {declencheur}")

        acteur = step.get('acteur', '')
        dept = step.get('département', '')
        label_desc = "Commentaire" if step['typeBpmn'] in ['ExclusiveGateway', 'StartEvent', 'EndEvent'] else "Description"
        outil = step.get('outil', '').strip() or (enrichment.get('applicatif', '').strip() if enrichment else '')
        indicateurs = []
        if enrichment:
            for label, key in [("Durée estimée", 'duree_estimee'), ("Fréquence", 'frequence'), ("KPI", 'kpi')]:
                if enrichment.get(key):
                    indicateurs.append(f"{label} : {enrichment[key]}")
        # format CIH : tableau Acteur / Description, applicatif et indicateurs sous le tableau
        # le service n'est ajouté que s'il n'est pas déjà dans le nom de l'acteur (« Chargé d'affaires - Agence »)
        rows = [("Acteur :", [f"{acteur} - {dept}" if dept and dept.lower() not in acteur.lower() else acteur]),
                (f"{label_desc} :", self._build_description(step, enrichment))]

        table = self.doc.add_table(rows=len(rows), cols=2)
        table.style = 'Table Grid'
        _set_table_borders(table, color=BORDER_TABLE, sz=4)
        for i, (label, lines) in enumerate(rows):
            c_lbl, c_val = table.cell(i, 0), table.cell(i, 1)
            _set_cell_bg(c_lbl, 'D9D9D9')  # gris Word « plus sombre 15 % » : le E7E6E6 du modèle est trop pâle
            c_lbl.vertical_alignment = WD_ALIGN_VERTICAL.CENTER if i else WD_ALIGN_VERTICAL.TOP
            c_val.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            _run(c_lbl.paragraphs[0], label, size=11)
            for j, line in enumerate(lines):
                pv = c_val.paragraphs[0] if j == 0 else c_val.add_paragraph()
                if line.startswith('• '):
                    try:
                        pv.style = self.doc.styles['List Bullet']
                    except Exception:
                        pass
                    line = line[2:]
                _run(pv, line, size=11)
            _cant_split(table.rows[i])
            if i < len(rows) - 1:
                for c in (c_lbl, c_val):
                    for pp in c.paragraphs:
                        pp.paragraph_format.keep_with_next = True
            for c in (c_lbl, c_val):
                for pp in c.paragraphs:
                    pp.paragraph_format.space_after = Pt(2)

        total_cm = 16.0
        _set_col_width(table, 0, total_cm * 0.20)
        _set_col_width(table, 1, total_cm * 0.80)

        last = table.rows[-1].cells[1].paragraphs[-1]
        for line in ([f"Applicatif : {outil}"] if outil else []) + indicateurs:
            last.paragraph_format.keep_with_next = True
            p = self.doc.add_paragraph(); p.paragraph_format.space_after = Pt(0)
            k, v = line.split(" : ", 1)
            _run(p, f"{k} : ", size=11); _run(p, v, size=11)
            last = p
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def _build_description(self, step, enrichment):
        lines = []
        type_bpmn = step['typeBpmn']

        if enrichment and enrichment.get('descriptif'):
            for line in enrichment['descriptif'].split('\n'):
                line = line.strip()
                if line:
                    lines.append(line)

        if type_bpmn == 'ExclusiveGateway':
            condition = step.get('condition', '')
            if condition and not lines:
                lines.append(f"Point de décision : {condition}")
            for out in step.get('outputs', []):
                label     = out.get('label', '')     if isinstance(out, dict) else out.label
                target_id = out.get('targetId', '')  if isinstance(out, dict) else out.targetId
                target_name = self.step_id_to_name.get(target_id, target_id)
                if label and target_name:
                    lines.append(f"• Si {label} : {target_name}")
        elif type_bpmn == 'EndEvent' and not lines:
            lines.append("Fin du processus.")
        elif type_bpmn == 'StartEvent' and not lines:
            lines.append("Début du processus.")

        return lines if lines else ['Sans commentaire.']

    # ── 7. Annexes ───────────────────────────────────────────────────────────

    def _add_annexes(self, annexe_items: List[Dict[str, str]]):
        self._add_h1("Annexes").paragraph_format.page_break_before = True
        for item in annexe_items:
            titre = item.get('titre', '').strip()
            contenu = item.get('contenu', '').strip()
            image = item.get('image', '')
            if not titre and not contenu and not image:
                continue
            if titre:
                self._add_h2(titre)
            for line in contenu.split('\n'):
                line = line.strip()
                if line:
                    self.doc.add_paragraph(line)
            if image:
                self._add_annexe_image(image)

    def _add_annexe_image(self, image_base64: str):
        try:
            b64 = image_base64.split(',')[1] if image_base64.startswith('data:image') else image_base64
            image_data = base64.b64decode(b64)
            p = self.doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.add_run().add_picture(io.BytesIO(image_data), width=Inches(6.3))
            logger.info(f"✅ Image d'annexe insérée ({len(image_data)} bytes)")
        except Exception as e:
            logger.error(f"❌ Erreur image d'annexe : {e}")
            p = self.doc.add_paragraph()
            _run(p, f"[Image d'annexe non disponible : {e}]", color=RGBColor(200, 0, 0))

    # ── Helpers titres ────────────────────────────────────────────────────────

    def _add_h1(self, text: str):
        """H1 avec fond #0099CC et texte blanc."""
        p = self.doc.add_paragraph(style='Heading 1')
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _set_para_bg(p, '0099CC')
        _run(p, text, bold=True, size=12, color=WHITE)
        return p

    def _add_h2(self, text: str):
        """H2 avec fond #BFBFBF et texte noir."""
        p = self.doc.add_paragraph(style='Heading 2')
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _set_para_bg(p, 'BFBFBF')
        _para_border_bottom(p, '0099CC', 6)   # filet bleu sous le bandeau gris, comme le modèle CIH
        _run(p, text, bold=True, size=11, color=BLACK)
        return p