/**
 * Classeurs Excel mis en forme, écrits directement en OOXML (jszip est déjà là ; la version libre de SheetJS
 * n'écrit aucun style). Chaque feuille : titre, sous-titre, chiffres clés éventuels, puis un tableau avec en-tête
 * pétrole figé, filtres, lignes alternées, bordures fines, colonnes dimensionnées et texte renvoyé à la ligne.
 */
import JSZip from 'jszip';

export interface XCol { header: string; width: number; num?: boolean; bold?: boolean }
export interface XSheet {
    name: string;
    title?: string;
    subtitle?: string;
    /** chiffres clés : [valeur, libellé] */
    figures?: [string, string][];
    columns: XCol[];
    rows: (string | number | null | undefined)[][];
}

const esc = (s: string) => s
    // caractères interdits en XML
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g, '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const colName = (i: number) => { let s = ''; i++; while (i) { const m = (i - 1) % 26; s = String.fromCharCode(65 + m) + s; i = Math.floor((i - 1) / 26); } return s; };
const sheetName = (n: string) => n.replace(/[\\/?*[\]:]/g, ' ').slice(0, 31) || 'Feuille';

// styles : l'indice dans cellXfs. Même charte que les Word (word_pro.py) : Arial, texte presque noir, gris foncé
// pour le secondaire, filets fins, en-têtes en gras soulignés d'un filet pétrole, pas de lignes alternées ni d'aplats.
const S = { def: 0, title: 1, sub: 2, head: 3, body: 4, bodyZ: 5, num: 6, numZ: 7, figV: 8, figL: 9, bold: 10, boldZ: 11, headNum: 12, figLb: 13 };

const STYLES = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="7">
<font><sz val="10"/><color rgb="FF1A1A1A"/><name val="Arial"/><family val="2"/></font>
<font><b/><sz val="15"/><color rgb="FF1A1A1A"/><name val="Arial"/><family val="2"/></font>
<font><sz val="10"/><color rgb="FF4D4D4D"/><name val="Arial"/><family val="2"/></font>
<font><b/><sz val="10"/><color rgb="FF1A1A1A"/><name val="Arial"/><family val="2"/></font>
<font><b/><sz val="18"/><color rgb="FF1A1A1A"/><name val="Arial"/><family val="2"/></font>
<font><sz val="9"/><color rgb="FF4D4D4D"/><name val="Arial"/><family val="2"/></font>
<font><b/><sz val="10"/><color rgb="FF1A1A1A"/><name val="Arial"/><family val="2"/></font>
</fonts>
<fills count="2">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
</fills>
<borders count="3">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left/><right/><top/><bottom style="thin"><color rgb="FFCFCFCF"/></bottom><diagonal/></border>
<border><left/><right/><top/><bottom style="medium"><color rgb="FF0B6E80"/></bottom><diagonal/></border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="14">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="0" borderId="2" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="bottom" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf>
<xf numFmtId="0" fontId="4" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="left" vertical="bottom"/></xf>
<xf numFmtId="0" fontId="5" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf>
<xf numFmtId="0" fontId="6" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="6" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="0" borderId="2" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="bottom" wrapText="1"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment horizontal="left" vertical="bottom"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>`;

function cell(ref: string, v: string | number | null | undefined, style: number): string {
    if (v === null || v === undefined || v === '') return `<c r="${ref}" s="${style}"/>`;
    if (typeof v === 'number' && Number.isFinite(v)) return `<c r="${ref}" s="${style}"><v>${v}</v></c>`;
    return `<c r="${ref}" s="${style}" t="inlineStr"><is><t xml:space="preserve">${esc(String(v))}</t></is></c>`;
}

/** Hauteur de ligne estimée pour du texte renvoyé à la ligne (Excel ne la recalcule pas à l'ouverture). */
function rowHeight(values: (string | number | null | undefined)[], cols: XCol[]): number {
    let lines = 1;
    values.forEach((v, i) => {
        const text = v == null ? '' : String(v);
        const per = Math.max(4, Math.floor((cols[i]?.width ?? 12) * 1.15));
        const n = text.split('\n').reduce((acc, part) => acc + Math.max(1, Math.ceil(part.length / per)), 0);
        lines = Math.max(lines, n);
    });
    return Math.min(260, 4 + 13.5 * lines);
}

function sheetXml(sh: XSheet): { xml: string; filter: string | null } {
    const rows: string[] = [];
    let r = 0;
    const ncol = sh.columns.length;
    if (sh.title) { r++; rows.push(`<row r="${r}" ht="24" customHeight="1">${cell(`A${r}`, sh.title, S.title)}</row>`); }
    if (sh.subtitle) { r++; rows.push(`<row r="${r}">${cell(`A${r}`, sh.subtitle, S.sub)}</row>`); }
    if (sh.figures?.length && sh.figures.length > ncol) {
        // trop peu de colonnes pour les mettre côte à côte : un chiffre par ligne, son libellé à droite
        r++;
        rows.push(`<row r="${r}" ht="8" customHeight="1"/>`);
        for (const [v, l] of sh.figures) {
            r++;
            rows.push(`<row r="${r}" ht="26" customHeight="1">${cell(`A${r}`, v, S.figV)}${cell(`B${r}`, l, S.figLb)}</row>`);
        }
    } else if (sh.figures?.length) {
        r++;
        rows.push(`<row r="${r}" ht="8" customHeight="1"/>`);
        r++;
        rows.push(`<row r="${r}" ht="30" customHeight="1">${sh.figures.map(([v], i) => cell(`${colName(i)}${r}`, v, S.figV)).join('')}</row>`);
        r++;
        rows.push(`<row r="${r}" ht="18" customHeight="1">${sh.figures.map(([, l], i) => cell(`${colName(i)}${r}`, l, S.figL)).join('')}</row>`);
    }
    if (r) { r++; rows.push(`<row r="${r}" ht="8" customHeight="1"/>`); }
    r++;
    const headRow = r;
    // en-tête plus haut si un intitulé ne tient pas sur une ligne (gras : un peu plus large que le texte courant)
    const headLines = Math.max(1, ...sh.columns.map(c => Math.ceil(c.header.length / Math.max(4, Math.floor(c.width * 0.95)))));
    rows.push(`<row r="${r}" ht="${9 + 13 * headLines}" customHeight="1">${sh.columns.map((c, i) => cell(`${colName(i)}${r}`, c.header, c.num ? S.headNum : S.head)).join('')}</row>`);
    sh.rows.forEach((vals, n) => {
        r++;
        const z = n % 2 === 1;
        const cells = sh.columns.map((c, i) => {
            const v = vals[i];
            const style = c.num && typeof v === 'number' ? (z ? S.numZ : S.num) : c.bold ? (z ? S.boldZ : S.bold) : (z ? S.bodyZ : S.body);
            return cell(`${colName(i)}${r}`, v, style);
        }).join('');
        rows.push(`<row r="${r}" ht="${rowHeight(vals, sh.columns).toFixed(1)}" customHeight="1">${cells}</row>`);
    });
    const last = colName(ncol - 1);
    const filter = sh.rows.length ? `A${headRow}:${last}${r}` : null;
    const cols = `<cols>${sh.columns.map((c, i) => `<col min="${i + 1}" max="${i + 1}" width="${c.width}" customWidth="1"/>`).join('')}</cols>`;
    const pane = `<sheetViews><sheetView workbookViewId="0" showGridLines="0"><pane ySplit="${headRow}" topLeftCell="A${headRow + 1}" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="A${headRow + 1}" sqref="A${headRow + 1}"/></sheetView></sheetViews>`;
    const xml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">${pane}<sheetFormatPr defaultRowHeight="15"/>${cols}<sheetData>${rows.join('')}</sheetData>${filter ? `<autoFilter ref="${filter}"/>` : ''}<pageMargins left="0.5" right="0.5" top="0.6" bottom="0.6" header="0.3" footer="0.3"/><pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>`;
    return { xml, filter };
}

export async function xlsxPro(sheets: XSheet[], meta: { title?: string } = {}): Promise<Blob> {
    const zip = new JSZip();
    const names = sheets.map(s => sheetName(s.name));
    const built = sheets.map(sheetXml);
    zip.file('[Content_Types].xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>${names.map((_, i) => `<Override PartName="/xl/worksheets/sheet${i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`).join('')}<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>`);
    zip.file('_rels/.rels', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>`);
    zip.file('docProps/core.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>${esc(meta.title || '')}</dc:title><dc:creator>ProcessMate</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">${new Date().toISOString().slice(0, 19)}Z</dcterms:created></cp:coreProperties>`);
    const defined = built.map((b, i) => b.filter ? `<definedName name="_xlnm._FilterDatabase" localSheetId="${i}" hidden="1">'${names[i].replace(/'/g, "''")}'!${b.filter.replace(/([A-Z]+)(\d+)/g, '$$$1$$$2')}</definedName>` : '').join('');
    zip.file('xl/workbook.xml', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>${names.map((n, i) => `<sheet name="${esc(n)}" sheetId="${i + 1}" r:id="rId${i + 1}"/>`).join('')}</sheets>${defined ? `<definedNames>${defined}</definedNames>` : ''}</workbook>`);
    zip.file('xl/_rels/workbook.xml.rels', `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">${names.map((_, i) => `<Relationship Id="rId${i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet${i + 1}.xml"/>`).join('')}<Relationship Id="rId${names.length + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>`);
    zip.file('xl/styles.xml', STYLES);
    built.forEach((b, i) => zip.file(`xl/worksheets/sheet${i + 1}.xml`, b.xml));
    return zip.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', compression: 'DEFLATE' });
}

/** Libellés français des types d'étape, pour les colonnes « Type » des exports. */
export const BPMN_TYPE_FR: Record<string, string> = {
    StartEvent: 'Début', EndEvent: 'Fin', Task: 'Tâche',
    ExclusiveGateway: 'Décision', ParallelGateway: 'Parallèle', InclusiveGateway: 'Décision multiple',
};
