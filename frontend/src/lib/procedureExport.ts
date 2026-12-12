/**
 * Téléchargements d'une procédure, pensés pour l'usage et non pour la technique :
 *  - Fiche procédure (Word, format de la fiche CIH) : le livrable ;
 *  - Logigramme (image PNG) : à coller dans un document ou une présentation ;
 *  - Tableau détaillé (Excel .xlsx) : étapes, descriptifs et sources ;
 *  - Fichier BPMN : pour un outil de modélisation.
 * Tout se fait à partir de la procédure elle-même (pas de l'onglet affiché) : marche depuis n'importe quel onglet,
 * toujours sur le logigramme métier (jamais la Vue IT), et pour plusieurs procédures à la fois (« Tout télécharger »).
 */
import { BPMN_TYPE_FR, xlsxPro } from '@/lib/xlsxPro';
import { API_CONFIG } from '@/lib/api-config';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';
import { DEFAULT_CIH_METADATA } from '@/components/DocumentExportPanel';
import { loadPmRenderModules, PM_DIAGRAM_CSS } from '@/components/shared/bpmnLook';

export interface ExportableProcedure {
    title: string;
    workflow: Table1Row[];
    enrichments: Map<string, TaskEnrichment> | Record<string, TaskEnrichment>;
    /** métadonnées rédigées (objet, périmètre, acteurs…), celles de la fiche */
    metadata?: Record<string, unknown> | null;
    /** logigramme métier (avec la mise en page manuelle s'il y en a une) */
    bpmnXml?: string | null;
}

export type ExportKind = 'word' | 'png' | 'xlsx' | 'bpmn';

export const EXPORT_LABELS: Record<ExportKind, string> = {
    word: 'Fiche procédure (Word)',
    png: 'Logigramme (image)',
    xlsx: 'Tableau détaillé (Excel)',
    bpmn: 'Fichier BPMN (outil de modélisation)',
};

const enrichmentsOf = (p: ExportableProcedure): Record<string, TaskEnrichment> =>
    p.enrichments instanceof Map ? Object.fromEntries(p.enrichments) : (p.enrichments || {});

export function fileName(title: string, ext: string): string {
    const base = (title || 'procedure').replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 90) || 'procedure';
    return `${base}.${ext}`;
}

export function saveBlob(blob: Blob, name: string): void {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Logigramme métier de la procédure (celui affiché, sinon recalculé depuis le tableau) */
export function businessXml(p: ExportableProcedure): string {
    return p.bpmnXml || generateBPMNSimple(p.workflow, p.title) || '';
}

interface RegEl { type: string; x: number; y: number; width: number; height: number; id: string; labelTarget?: RegEl; parent?: RegEl }
interface Registry { getAll(): RegEl[]; getGraphics(e: RegEl): SVGGElement | null }

const INK = '#1B2330';
const LINE = '#3A4450';
const FRAME = '#A8B3BB';

/** Flèches des liens : les marqueurs vivent dans <defs>, hors des formes */
const DOC_DIAGRAM_CSS = `marker path{fill:${LINE}!important;stroke:${LINE}!important}`;

const restyle = (el: Element | null | undefined, style: string) => { if (el) el.setAttribute('style', style); };
/** Textes : on complète leur style sans l'écraser, pour garder la police du logigramme de l'application */
const retext = (el: Element, style: string) => el.setAttribute('style', `${el.getAttribute('style') || ''};${style}`);

/** Habillage pour les documents : traits sombres et fins, tâches sans icône, début et fin distincts, en-têtes de
 *  couloirs pétrole, libellés d'événement sous leur cercle. Le contenu (étapes, liens, libellés) ne change pas. */
function polishForDocument(registry: Registry): void {
    const all = registry.getAll();
    for (const el of all) {
        const g = registry.getGraphics(el);
        const v = g?.querySelector(':scope > .djs-visual');
        if (!g || !v) continue;
        const t = el.type;
        if (t === 'bpmn:Participant') {
            v.querySelectorAll(':scope > text').forEach(n => n.remove()); // nom de procédure : déjà le titre du document
            v.querySelectorAll(':scope > rect').forEach((r, i) => { if (i > 0 || r.getAttribute('height') !== '28') restyle(r, `fill:none;stroke:${FRAME};stroke-width:1px`); else r.remove(); });
        } else if (t === 'bpmn:Lane') {
            const external = el.id.startsWith('Lane_ext_');
            const rects = v.querySelectorAll(':scope > rect');
            rects.forEach((r, i) => restyle(r, i === 0 ? `fill:${external ? '#64748B' : '#0B6E80'};fill-opacity:1;stroke:none` : `fill:none;stroke:${FRAME};stroke-width:1px`));
            v.querySelectorAll('text, tspan').forEach(n => retext(n, 'fill:#ffffff;font-weight:600;font-size:12px'));
        } else if (t === 'bpmn:UserTask' || t === 'bpmn:Task' || t === 'bpmn:ManualTask' || t === 'bpmn:SendTask' || t === 'bpmn:ReceiveTask') {
            const external = el.parent?.id?.startsWith('Lane_ext_');
            restyle(v.querySelector(':scope > rect'), `fill:${external ? '#F3F5F7' : '#ffffff'};stroke:${INK};stroke-width:1.3px`);
            v.querySelectorAll(':scope > path').forEach(n => n.remove()); // icône de type de tâche
            v.querySelectorAll('text').forEach(n => retext(n, `fill:${INK};font-size:12px`));
        } else if (t === 'bpmn:StartEvent') {
            restyle(v.querySelector('circle'), `fill:#ffffff;stroke:#0B6E80;stroke-width:2.5px`);
        } else if (t === 'bpmn:EndEvent') {
            restyle(v.querySelector('circle'), `fill:#ffffff;stroke:${INK};stroke-width:4px`);
        } else if (t.endsWith('Gateway')) {
            restyle(v.querySelector('polygon'), `fill:#ffffff;stroke:${INK};stroke-width:1.3px`);
            v.querySelectorAll(':scope > path').forEach(n => restyle(n, `fill:${INK};stroke:${INK};stroke-width:1px`));
        } else if (t === 'bpmn:SequenceFlow') {
            v.querySelectorAll('path').forEach(n => { const s = n.getAttribute('style') || ''; restyle(n, s.replace(/stroke:[^;]+/, `stroke:${LINE}`).replace(/stroke-width:[^;]+/, 'stroke-width:1.3px')); });
        } else if (t === 'label') {
            v.querySelectorAll('text').forEach(n => retext(n, `fill:${INK};font-size:11px`));
            const target = el.labelTarget;
            // libellé d'événement (Début, Fin) : à droite du cercle, hors du trait vertical qui le traverse
            if (target && target.type.endsWith('Event')) {
                v.querySelectorAll('text').forEach(n => n.setAttribute('text-anchor', 'start'));
                v.querySelectorAll('tspan').forEach(n => n.setAttribute('x', '0'));
                const x = target.x + target.width + 8;
                const y = target.y + target.height / 2 - el.height / 2;
                g.setAttribute('transform', `matrix(1 0 0 1 ${x} ${y})`);
            }
        }
    }
}

/** Dessine le logigramme hors écran (aucun onglet à ouvrir) et renvoie son SVG, avec le rendu de l'application :
 *  en-têtes de couloirs en couleur, applicatifs reliés aux étapes (comme à l'écran, pas le dessin brut de bpmn-js). */
export async function diagramSvg(p: ExportableProcedure): Promise<string> {
    const xml = businessXml(p);
    if (!xml) throw new Error('Aucune étape : pas de logigramme à dessiner.');
    const host = document.createElement('div');
    host.style.cssText = 'position:fixed;left:-20000px;top:0;width:1600px;height:1000px;';
    document.body.appendChild(host);
    const [{ default: Viewer }, { laneHeaderModule, linkRendererModule }] = await Promise.all([
        import('bpmn-js/lib/Viewer'), loadPmRenderModules(),
    ]);
    const viewer = new Viewer({ container: host, additionalModules: [laneHeaderModule, linkRendererModule] });
    try {
        await viewer.importXML(xml);
        // le rendu des couloirs finit ses couleurs juste après l'import
        await new Promise(r => setTimeout(r, 80));
        polishForDocument(viewer.get('elementRegistry') as Registry);
        const { svg } = await viewer.saveSVG();
        // les styles du rendu vivent dans la page : on les embarque dans l'image
        return svg.replace(/<svg([^>]*)>/, `<svg$1><style>${PM_DIAGRAM_CSS}${DOC_DIAGRAM_CSS}</style>`);
    } finally {
        viewer.destroy();
        host.remove();
    }
}

/** Image PNG (fond blanc, deux fois la résolution d'écran : nette une fois collée dans Word) */
export async function diagramPng(p: ExportableProcedure): Promise<Blob> {
    const svg = await diagramSvg(p);
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }));
    try {
        const img = await new Promise<HTMLImageElement>((resolve, reject) => {
            const i = new Image();
            i.onload = () => resolve(i);
            i.onerror = () => reject(new Error('Logigramme illisible'));
            i.src = url;
        });
        const scale = 2;
        const canvas = document.createElement('canvas');
        canvas.width = Math.ceil(img.width * scale); canvas.height = Math.ceil(img.height * scale);
        const ctx = canvas.getContext('2d')!;
        ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.scale(scale, scale); ctx.drawImage(img, 0, 0);
        return await new Promise<Blob>((resolve, reject) => canvas.toBlob(b => (b ? resolve(b) : reject(new Error('Image impossible'))), 'image/png'));
    } finally {
        URL.revokeObjectURL(url);
    }
}

const blobToDataUrl = (b: Blob) => new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result)); r.onerror = () => reject(r.error); r.readAsDataURL(b);
});

/** Tableau détaillé : classeur Excel mis en forme (fiche, puis étapes avec descriptifs et sources) */
export async function tableXlsx(p: ExportableProcedure): Promise<Blob> {
    const enr = enrichmentsOf(p);
    const m = (p.metadata || {}) as Record<string, unknown>;
    const text = (v: unknown) => (Array.isArray(v) ? v.filter(Boolean).join('\n') : v ? String(v) : '');
    const ref = text(m.ref || m.reference);
    const today = new Date().toLocaleDateString('fr-FR');
    const tasks = p.workflow.filter(r => r.typeBpmn === 'Task');
    const actors = new Set(p.workflow.map(r => r.acteur).filter(Boolean));
    const tools = new Set(p.workflow.flatMap(r => (r.outil || '').split(',').map(t => t.trim())).filter(Boolean));
    const fiche = [
        ['Procédure', p.title], ['Référence', ref], ['Objet', text(m.objet)], ['Périmètre', text(m.perimeter || m.perimetre)],
        ['Acteurs internes', text(m.responsabilites_internes)], ['Acteurs externes', text(m.responsabilites_externes)],
        ['Références', text(m.references)], ['Règles de gestion', text(m.regles_gestion)],
    ].filter(([, v]) => v);
    const steps = p.workflow.map(r => {
        const e = enr[r.id] || ({} as TaskEnrichment);
        return [/^\d+$/.test(r.id) ? Number(r.id) : r.id, r.étape, BPMN_TYPE_FR[r.typeBpmn] || r.typeBpmn, r.département || '', r.acteur || '', r.typeActeur || '', r.outil || '', r.condition || '',
            (r.outputs || []).map(o => (o.label ? `${o.targetId} (${o.label})` : o.targetId)).join(', '),
            e.descriptif || '', e.source?.fichier ? [e.source.fichier, e.source.endroit].filter(Boolean).join(', ') : '', e.source?.extrait || ''];
    });
    return xlsxPro([
        { name: 'Fiche', title: p.title, subtitle: [ref, `édité le ${today}`].filter(Boolean).join(', '),
          figures: [[String(tasks.length), 'tâches'], [String(actors.size), 'acteurs'], [String(tools.size), 'applicatifs']],
          columns: [{ header: 'Rubrique', width: 24, bold: true }, { header: 'Contenu', width: 110 }], rows: fiche },
        { name: 'Étapes', title: `Étapes de la procédure`, subtitle: p.title,
          columns: [{ header: 'N°', width: 6, num: true }, { header: 'Étape', width: 40, bold: true }, { header: 'Type', width: 13 },
              { header: 'Département', width: 20 }, { header: 'Acteur', width: 22 }, { header: 'Interne / externe', width: 12 },
              { header: 'Applicatifs', width: 18 }, { header: 'Condition', width: 22 }, { header: 'Suite', width: 14 },
              { header: 'Descriptif', width: 60 }, { header: 'Source', width: 28 }, { header: 'Extrait de la source', width: 50 }],
          rows: steps },
    ], { title: p.title });
}

/** Fiche procédure Word (format CIH), produite par le serveur — sans intelligence artificielle */
export async function ficheWord(p: ExportableProcedure, png?: Blob | null): Promise<Blob> {
    const raw = (p.metadata || {}) as Record<string, unknown>;
    const list = (v: unknown) => (Array.isArray(v) ? v.filter(Boolean).map(String) : []);
    const metadata = {
        ...DEFAULT_CIH_METADATA,
        ...Object.fromEntries(Object.entries(raw).filter(([k, v]) => k in DEFAULT_CIH_METADATA && v !== null && v !== undefined && v !== '')),
        nom: String(raw.nom || p.title || 'Procédure'),
        perimeter: String(raw.perimeter || raw.perimetre || ''),
        regles_gestion: Array.isArray(raw.regles_gestion) ? raw.regles_gestion.join('\n') : String(raw.regles_gestion || ''),
        responsabilites_internes: list(raw.responsabilites_internes),
        responsabilites_externes: list(raw.responsabilites_externes),
        definitions: Array.isArray(raw.definitions) ? raw.definitions : [],
        abbreviations: Array.isArray(raw.abbreviations) ? raw.abbreviations : [],
        annexe: Array.isArray(raw.annexe) ? raw.annexe : [],
    };
    const image = png ?? await diagramPng(p).catch(() => null);
    const res = await fetch(API_CONFIG.getFullUrl(API_CONFIG.endpoints.docGenerate), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            metadata, workflow: p.workflow, enrichments: enrichmentsOf(p),
            diagram_image: image ? await blobToDataUrl(image) : null,
            options: { include_diagram: !!image, include_enrichments: true, include_annexes: true, detail_level: 'standard' },
        }),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === 'string' ? err.detail : 'La fiche Word n’a pas pu être produite.');
    }
    const doc = await res.json();
    const file = await fetch(API_CONFIG.getFullUrl(doc.download_url));
    if (!file.ok) throw new Error('La fiche Word n’a pas pu être téléchargée.');
    return await file.blob();
}

/** Un téléchargement d'une procédure */
export async function exportOne(p: ExportableProcedure, kind: ExportKind): Promise<void> {
    if (p.workflow.length === 0) throw new Error('La procédure n’a pas encore d’étapes.');
    if (kind === 'png') return saveBlob(await diagramPng(p), fileName(p.title, 'png'));
    if (kind === 'xlsx') return saveBlob(await tableXlsx(p), fileName(p.title, 'xlsx'));
    if (kind === 'bpmn') return saveBlob(new Blob([businessXml(p)], { type: 'application/xml' }), fileName(p.title, 'bpmn'));
    return saveBlob(await ficheWord(p), fileName(p.title, 'docx'));
}

/** « Tout télécharger » : une archive avec, pour chaque procédure, sa fiche Word, son logigramme et son tableau */
export async function exportAll(procs: ExportableProcedure[], archiveTitle: string,
    onProgress?: (done: number, total: number, title: string) => void): Promise<{ ok: number; failed: string[] }> {
    const JSZip = (await import('jszip')).default;
    const zip = new JSZip();
    const failed: string[] = [];
    const used = new Set<string>();
    let ok = 0;
    for (const [i, p] of procs.entries()) {
        onProgress?.(i, procs.length, p.title);
        let folder = fileName(p.title, '').replace(/\.$/, '');
        while (used.has(folder)) folder += ' (2)';
        used.add(folder);
        try {
            const png = await diagramPng(p);
            zip.file(`${folder}/${fileName(p.title, 'png')}`, png);
            zip.file(`${folder}/${fileName(p.title, 'xlsx')}`, await tableXlsx(p));
            zip.file(`${folder}/${fileName(p.title, 'docx')}`, await ficheWord(p, png));
            ok++;
        } catch {
            failed.push(p.title);
        }
    }
    onProgress?.(procs.length, procs.length, '');
    if (ok > 0) saveBlob(await zip.generateAsync({ type: 'blob' }), fileName(archiveTitle || 'Procédures', 'zip'));
    return { ok, failed };
}
