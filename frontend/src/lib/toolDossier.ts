/**
 * Dossier applicatif : le bout en bout d'un applicatif dans les procédures, à remettre tel quel.
 *  - Excel : la synthèse par procédure, toutes les étapes de l'applicatif avec leur détail, les règles de gestion ;
 *  - Word : la même chose, avec le sous-logigramme de chaque procédure (produit par le serveur, sans IA).
 * Tout vient des procédures elles-mêmes : étapes, descriptions, déclencheurs, écrans choisis, règles de gestion.
 */
import * as XLSX from 'xlsx';
import { API_CONFIG } from '@/lib/api-config';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { diagramPng, fileName, saveBlob } from '@/lib/procedureExport';
import { rulesCiting, toolExchanges, toolSteps, toolSubWorkflow, type Exchange } from '@/logic/toolSubWorkflow';
import { loadToolDetail } from '@/components/orchestration/StepScreensPicker';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';

export interface DossierSource {
    id: string;
    title: string;
    ref: string;
    rows: Table1Row[];
    enrichments: Record<string, TaskEnrichment>;
    metadata?: Record<string, unknown> | null;
}

export interface DossierStep {
    id: string; etape: string; acteur: string; departement: string; applicatifs: string;
    description: string; declencheur: string; ecrans: string[];
}

export interface DossierProcedure { title: string; ref: string; sub: Table1Row[]; steps: DossierStep[]; regles: string[] }
export interface Dossier { tool: string; version: string; procedures: DossierProcedure[]; exchanges: Exchange[] }

/** Noms des écrans choisis sur les étapes (les étapes ne gardent que leur identifiant). */
async function screenNames(sources: DossierSource[], tool: string): Promise<Map<string, string>> {
    const values = new Set<string>();
    sources.forEach(s => toolSteps(s.rows, tool).forEach(r => { if (s.enrichments[r.id]?.ecrans?.length) values.add(r.outil); }));
    const names = new Map<string, string>();
    await Promise.all([...values].map(v => loadToolDetail(v).then(d => d?.screens.forEach(e => names.set(e.id, e.name))).catch(() => undefined)));
    return names;
}

export async function buildDossier(tool: string, version: string, sources: DossierSource[]): Promise<Dossier> {
    const screens = await screenNames(sources, tool);
    return {
        tool, version,
        exchanges: toolExchanges(sources.map(s => ({ procId: s.id, title: s.title, rows: s.rows })), tool),
        procedures: sources.map(s => ({
            title: s.title, ref: s.ref,
            sub: toolSubWorkflow(s.rows, tool),
            regles: rulesCiting((s.metadata || {}).regles_gestion, tool),
            steps: toolSteps(s.rows, tool).map(r => {
                const e = s.enrichments[r.id] || ({} as TaskEnrichment);
                return {
                    id: String(r.id), etape: r.étape || '', acteur: r.acteur || '', departement: r.département || '',
                    applicatifs: r.outil || '', description: e.descriptif || '', declencheur: e.declencheur || '',
                    ecrans: (e.ecrans || []).map(id => screens.get(id)).filter((n): n is string => !!n),
                };
            }),
        })).filter(p => p.steps.length),
    };
}

export function dossierXlsx(d: Dossier): Blob {
    const wb = XLSX.utils.book_new();
    const synth = XLSX.utils.json_to_sheet(d.procedures.map(p => ({
        'Procédure': p.title, 'Réf.': p.ref, [`Étapes avec ${d.tool}`]: p.steps.length,
        'Acteurs': [...new Set(p.steps.map(s => s.acteur).filter(Boolean))].join(', '),
        'Autres applicatifs': [...new Set(p.steps.flatMap(s => s.applicatifs.split(/\s*[,;]\s*/)).filter(n => n && n.toLowerCase() !== d.tool.toLowerCase()))].join(', '),
        'Règles qui le citent': p.regles.length,
    })));
    synth['!cols'] = [50, 12, 14, 40, 40, 14].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, synth, 'Synthèse');
    const steps = XLSX.utils.json_to_sheet(d.procedures.flatMap(p => p.steps.map(s => ({
        'Procédure': p.title, 'Réf.': p.ref, 'N°': s.id, 'Étape': s.etape, 'Acteur': s.acteur, 'Département': s.departement,
        'Applicatifs de l’étape': s.applicatifs, 'Description': s.description, 'Déclencheur': s.declencheur, 'Écrans': s.ecrans.join(', '),
    }))));
    steps['!cols'] = [40, 12, 6, 40, 24, 24, 28, 70, 30, 30].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, steps, 'Étapes');
    const rules = XLSX.utils.json_to_sheet(d.procedures.flatMap(p => p.regles.map(r => ({ 'Procédure': p.title, 'Réf.': p.ref, 'Règle de gestion': r }))));
    rules['!cols'] = [40, 12, 100].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, rules, 'Règles de gestion');
    const ex = XLSX.utils.json_to_sheet(d.exchanges.flatMap(e => [
        ...e.together.map(x => ({ 'Applicatif': e.name, 'Nature': 'Même étape', 'Procédure': x.procTitle, 'Étape': x.from, 'Étape suivante': '' })),
        ...e.outgoing.map(x => ({ 'Applicatif': e.name, 'Nature': `${d.tool} puis ${e.name}`, 'Procédure': x.procTitle, 'Étape': x.from, 'Étape suivante': x.to || '' })),
        ...e.incoming.map(x => ({ 'Applicatif': e.name, 'Nature': `${e.name} puis ${d.tool}`, 'Procédure': x.procTitle, 'Étape': x.from, 'Étape suivante': x.to || '' })),
    ]));
    ex['!cols'] = [24, 24, 40, 40, 40].map(w => ({ wch: w }));
    XLSX.utils.book_append_sheet(wb, ex, 'Échanges');
    const out = XLSX.write(wb, { bookType: 'xlsx', type: 'array' }) as ArrayBuffer;
    return new Blob([out], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' });
}

const blobToDataUrl = (b: Blob) => new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result)); r.onerror = () => reject(r.error); r.readAsDataURL(b);
});

export async function dossierWord(d: Dossier, onProgress?: (done: number, total: number) => void): Promise<Blob> {
    const procedures = [];
    for (const [i, p] of d.procedures.entries()) {
        onProgress?.(i, d.procedures.length);
        const png = p.sub.length
            ? await diagramPng({ title: p.title, workflow: p.sub, enrichments: {}, bpmnXml: generateBPMNSimple(p.sub, p.title) }).catch(() => null)
            : null;
        procedures.push({ title: p.title, ref: p.ref, image: png ? await blobToDataUrl(png) : null, steps: p.steps, regles: p.regles });
    }
    onProgress?.(d.procedures.length, d.procedures.length);
    const res = await fetch(API_CONFIG.getFullUrl('/api/tools/dossier-word'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            tool: d.tool, version: d.version, procedures,
            echanges: d.exchanges.map(e => ({ applicatif: e.name, meme_etape: e.together.length, sortants: e.outgoing.length, entrants: e.incoming.length, procedures: e.procedures })),
        }),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === 'string' ? err.detail : 'Le dossier Word n’a pas pu être produit.');
    }
    return await res.blob();
}

export async function downloadDossier(kind: 'word' | 'xlsx', d: Dossier, onProgress?: (done: number, total: number) => void) {
    const base = `Dossier ${d.tool} ${d.version}`;
    if (kind === 'xlsx') return saveBlob(dossierXlsx(d), fileName(base, 'xlsx'));
    return saveBlob(await dossierWord(d, onProgress), fileName(base, 'docx'));
}
