/**
 * Dossier applicatif : le bout en bout d'un applicatif dans les procédures, à remettre tel quel.
 *  - Word (produit par le serveur) : page de garde, sommaire, synthèse, fiche de l'applicatif avec ses écrans
 *    dessinés, échanges avec les autres applicatifs, puis chaque procédure avec son sous-logigramme et ses étapes ;
 *  - Excel (produit dans le navigateur) : les mêmes contenus, une feuille par thème, mis en forme.
 * Tout vient des procédures et de la fiche de l'applicatif : aucune intelligence artificielle.
 */
import { API_CONFIG } from '@/lib/api-config';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { diagramPng, fileName, saveBlob } from '@/lib/procedureExport';
import { rulesCiting, toolExchanges, toolSteps, toolSubWorkflow, type Exchange } from '@/logic/toolSubWorkflow';
import { loadToolDetail } from '@/components/orchestration/StepScreensPicker';
import { xlsxPro, type XSheet } from '@/lib/xlsxPro';
import { screenPng } from '@/lib/screenImage';
import { LIFECYCLE_LABELS, CRITICALITY_LABELS, type ToolDetail } from '@/lib/toolsApi';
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

export interface DossierProcedure { title: string; ref: string; objet: string; sub: Table1Row[]; steps: DossierStep[]; regles: string[] }
export interface Dossier { tool: string; version: string; procedures: DossierProcedure[]; exchanges: Exchange[]; fiche: ToolDetail | null }

const FIELD_TYPES: Record<string, string> = { texte: 'Texte', nombre: 'Nombre', date: 'Date', liste: 'Liste', case: 'Case à cocher', fichier: 'Pièce jointe', affichage: 'Affiché' };
const CODE_TYPES: Record<string, string> = { transaction: 'Transaction', produit: 'Produit', erreur: 'Erreur', informatique: 'Informatique' };
const RULE_TYPES: Record<string, string> = { validation: 'Validation', calcul: 'Calcul', controle: 'Contrôle', autre: 'Autre' };
const NATURES: Record<string, string> = { entree: 'Entrée', sortie: 'Sortie', reference: 'Référence' };

/** Noms des écrans choisis sur les étapes (les étapes ne gardent que leur identifiant). */
async function screenNames(sources: DossierSource[], tool: string): Promise<Map<string, string>> {
    const values = new Set<string>();
    sources.forEach(s => toolSteps(s.rows, tool).forEach(r => { if (s.enrichments[r.id]?.ecrans?.length) values.add(r.outil); }));
    const names = new Map<string, string>();
    await Promise.all([...values].map(v => loadToolDetail(v).then(d => d?.screens.forEach(e => names.set(e.id, e.name))).catch(() => undefined)));
    return names;
}

export async function buildDossier(tool: string, version: string, sources: DossierSource[]): Promise<Dossier> {
    const [screens, fiche] = await Promise.all([screenNames(sources, tool), loadToolDetail(tool).catch(() => null)]);
    return {
        tool, version, fiche,
        exchanges: toolExchanges(sources.map(s => ({ procId: s.id, title: s.title, rows: s.rows })), tool),
        procedures: sources.map(s => ({
            title: s.title, ref: s.ref,
            objet: typeof (s.metadata || {}).objet === 'string' ? String((s.metadata || {}).objet) : '',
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

const actorOf = (s: DossierStep) => s.acteur + (s.departement && s.departement !== s.acteur ? ` (${s.departement})` : '');

export function dossierXlsx(d: Dossier): Promise<Blob> {
    const nSteps = d.procedures.reduce((n, p) => n + p.steps.length, 0);
    const actors = new Set(d.procedures.flatMap(p => p.steps.map(s => s.acteur).filter(Boolean)));
    const sub = `${d.version}, édité le ${new Date().toLocaleDateString('fr-FR')}`;
    const sheets: XSheet[] = [{
        name: 'Synthèse', title: `Dossier applicatif ${d.tool}`, subtitle: sub,
        figures: [[String(d.procedures.length), 'procédures'], [String(nSteps), 'étapes'], [String(actors.size), 'acteurs'], [String(d.exchanges.length), 'applicatifs en échange']],
        columns: [{ header: 'Procédure', width: 46, bold: true }, { header: 'Réf.', width: 16 }, { header: 'Étapes', width: 10, num: true },
            { header: 'Acteurs', width: 40 }, { header: 'Autres applicatifs', width: 34 }, { header: 'Règles', width: 10, num: true }],
        rows: d.procedures.map(p => [p.title, p.ref, p.steps.length,
            [...new Set(p.steps.map(s => s.acteur).filter(Boolean))].join(', '),
            [...new Set(p.steps.flatMap(s => s.applicatifs.split(/\s*[,;]\s*/)).filter(n => n && n.toLowerCase() !== d.tool.toLowerCase()))].join(', '),
            p.regles.length]),
    }, {
        name: 'Étapes', title: `Étapes réalisées avec ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Procédure', width: 36, bold: true }, { header: 'Réf.', width: 14 }, { header: 'N°', width: 6, num: true }, { header: 'Étape', width: 34 },
            { header: 'Acteur', width: 26 }, { header: 'Applicatifs de l’étape', width: 22 }, { header: 'Description', width: 70 }, { header: 'Déclencheur', width: 28 }, { header: 'Écrans', width: 24 }],
        rows: d.procedures.flatMap(p => p.steps.map(s => [p.title, p.ref, Number(s.id) || s.id, s.etape, actorOf(s), s.applicatifs, s.description, s.declencheur, s.ecrans.join(', ')])),
    }];
    const f = d.fiche;
    const identite: [string, string][] = f ? ([
        ['Rôle', f.tool.description || ''], ['Éditeur', f.tool.vendor || ''],
        ['Responsable métier', f.tool.business_owner || ''], ['Responsable IT', f.tool.it_owner || ''],
        ['Cycle de vie', f.tool.lifecycle ? LIFECYCLE_LABELS[f.tool.lifecycle] : ''],
        ['Criticité', f.tool.criticality ? CRITICALITY_LABELS[f.tool.criticality] : ''],
    ] as [string, string][]).filter(([, v]) => v.trim()) : [];
    if (identite.length) sheets.splice(1, 0, {
        name: 'Identité', title: `Fiche d’identité de ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Rubrique', width: 24, bold: true }, { header: 'Valeur', width: 90 }],
        rows: identite,
    });
    if (f?.screens.length) sheets.push({
        name: 'Écrans', title: `Écrans de ${d.tool}`, subtitle: 'Un écran par bloc de lignes, avec ses champs',
        columns: [{ header: 'Écran', width: 30, bold: true }, { header: 'Description', width: 60 }, { header: 'Champ', width: 30 }, { header: 'Type', width: 14 }, { header: 'Obligatoire', width: 12 }, { header: 'Exemple', width: 22 }],
        rows: f.screens.flatMap(s => (s.fields.length ? s.fields : [null]).map((fd, i) => [
            i ? '' : s.name, i ? '' : (s.description || ''), fd?.name || '', fd ? (FIELD_TYPES[fd.field_type] || fd.field_type) : '', fd?.required ? 'Oui' : '', fd?.example_value || ''])),
    });
    if (f?.codes.length) sheets.push({
        name: 'Codes', title: `Codes de ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Type', width: 14 }, { header: 'Code', width: 30, bold: true }, { header: 'Description', width: 80 }],
        rows: f.codes.map(c => [CODE_TYPES[c.code_type] || c.code_type, c.code, c.description || '']),
    });
    if (f?.business_rules.length) sheets.push({
        name: 'Règles applicatif', title: `Règles de ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Type', width: 14 }, { header: 'Règle', width: 36, bold: true }, { header: 'Description', width: 84 }],
        rows: f.business_rules.map(r => [RULE_TYPES[r.rule_type] || r.rule_type, r.rule, r.description || '']),
    });
    if (f?.data_entities.length) sheets.push({
        name: 'Données', title: `Données de ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Nature', width: 14 }, { header: 'Donnée', width: 36, bold: true }, { header: 'Description', width: 84 }],
        rows: f.data_entities.map(x => [NATURES[x.nature] || x.nature, x.name, x.description || '']),
    });
    sheets.push({
        name: 'Règles de gestion', title: `Règles de gestion des procédures qui citent ${d.tool}`, subtitle: sub,
        columns: [{ header: 'Procédure', width: 40, bold: true }, { header: 'Réf.', width: 14 }, { header: 'Règle de gestion', width: 100 }],
        rows: d.procedures.flatMap(p => p.regles.map(r => [p.title, p.ref, r])),
    }, {
        name: 'Échanges', title: `Échanges de ${d.tool} avec les autres applicatifs`, subtitle: 'Déduits de l’enchaînement des étapes',
        columns: [{ header: 'Applicatif', width: 24, bold: true }, { header: 'Nature', width: 26 }, { header: 'Procédure', width: 40 }, { header: 'Étape', width: 36 }, { header: 'Étape suivante', width: 36 }],
        rows: d.exchanges.flatMap(e => [
            ...e.together.map(x => [e.name, 'Même étape', x.procTitle, x.from, '']),
            ...e.outgoing.map(x => [e.name, `${d.tool} puis ${e.name}`, x.procTitle, x.from, x.to || '']),
            ...e.incoming.map(x => [e.name, `${e.name} puis ${d.tool}`, x.procTitle, x.from, x.to || '']),
        ]),
    });
    const reprise = repriseRows(d);
    if (reprise.length) sheets.push({
        name: 'Reprise', title: `Inventaire de reprise de ${d.tool}`,
        subtitle: 'Couverture cible à remplir en atelier : Standard, Paramétrage, Développement, Changement de procédure ou Abandon',
        columns: [{ header: 'Réf.', width: 7 }, { header: 'Nature', width: 22 }, { header: 'Élément', width: 32, bold: true },
            { header: 'À reprendre', width: 70 }, { header: 'Utilisé dans', width: 26 }, { header: 'Couverture cible', width: 22 }, { header: 'Commentaire', width: 40 }],
        rows: reprise,
    });
    return xlsxPro(sheets, { title: `Dossier applicatif ${d.tool}` });
}

const plural = (n: number, w: string) => `${n} ${w}${n > 1 ? 's' : ''}`;

/** Inventaire de reprise : ce qu'un système cible devra reprendre, une référence par élément (même contenu que
 *  l'annexe du dossier Word). La couverture cible reste vide : elle se décide en atelier. */
function repriseRows(d: Dossier): string[][] {
    const out: string[][] = [];
    const add = (prefix: string, nature: string, rows: [string, string, string][]) =>
        rows.forEach((r, i) => out.push([`${prefix}${String(i + 1).padStart(2, '0')}`, nature, ...r, '', '']));
    const f = d.fiche;
    const steps = d.procedures.flatMap(p => p.steps.map(s => ({ p, s })));
    const usage = (pairs: { p: DossierProcedure }[]) => pairs.length
        ? `${plural(pairs.length, 'étape')}, ${plural(new Set(pairs.map(x => x.p.title)).size, 'procédure')}` : '';
    add('E', 'Écran', (f?.screens || []).map(e => {
        const req = e.fields.filter(x => x.required).length;
        const detail = plural(e.fields.length, 'champ') + (req ? `, dont ${req} obligatoire${req > 1 ? 's' : ''}` : '')
            + (e.fields.length ? ` : ${e.fields.map(x => x.name).join(', ')}` : '');
        return [e.name, detail, usage(steps.filter(x => x.s.ecrans.includes(e.name)))];
    }));
    const ops = new Map<string, Set<string>>();
    steps.filter(x => !x.s.ecrans.length).forEach(x => ops.set(x.s.etape, (ops.get(x.s.etape) || new Set()).add(x.p.title)));
    add('O', 'Opération sans écran', [...ops].sort((a, b) => b[1].size - a[1].size || a[0].localeCompare(b[0]))
        .map(([label, ps]) => [label, `Dans : ${[...ps].sort().join(', ')}`, plural(ps.size, 'procédure')]));
    add('C', 'Code', (f?.codes || []).map(c => [c.code, [CODE_TYPES[c.code_type] || c.code_type, c.description].filter(Boolean).join(' : '), '']));
    add('R', 'Règle de l’applicatif', (f?.business_rules || []).map(r => [r.rule, [RULE_TYPES[r.rule_type] || r.rule_type, r.description].filter(Boolean).join(' : '), '']));
    add('G', 'Règle de gestion', d.procedures.flatMap(p => p.regles.map(r => [p.title, r, ''] as [string, string, string])));
    add('D', 'Donnée', (f?.data_entities || []).map(x => [x.name, [NATURES[x.nature] || x.nature, x.description].filter(Boolean).join(' : '), '']));
    add('I', 'Interface', d.exchanges.map(e => [e.name, [
        e.together.length ? `${plural(e.together.length, 'étape')} en commun` : '',
        e.outgoing.length ? `${plural(e.outgoing.length, 'passage')} vers ${e.name}` : '',
        e.incoming.length ? `${plural(e.incoming.length, 'passage')} depuis ${e.name}` : '',
    ].filter(Boolean).join(', '), plural(e.procedures, 'procédure')]));
    return out;
}

const blobToDataUrl = (b: Blob) => new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result)); r.onerror = () => reject(r.error); r.readAsDataURL(b);
});

export async function dossierWord(d: Dossier, onProgress?: (label: string) => void): Promise<Blob> {
    const f = d.fiche;
    const ecrans = [];
    for (const [i, s] of (f?.screens || []).entries()) {
        onProgress?.(`Écrans ${i + 1}/${f!.screens.length}…`);
        const image = s.html ? await screenPng(s.html, f!.tool.design_css).catch(() => null) : null;
        ecrans.push({ name: s.name, description: s.description, image,
            fields: s.fields.map(x => ({ name: x.name, field_type: x.field_type, required: x.required, example_value: x.example_value })) });
    }
    const procedures = [];
    for (const [i, p] of d.procedures.entries()) {
        onProgress?.(`Logigrammes ${i + 1}/${d.procedures.length}…`);
        const png = p.sub.length
            ? await diagramPng({ title: p.title, workflow: p.sub, enrichments: {}, bpmnXml: generateBPMNSimple(p.sub, p.title) }).catch(() => null)
            : null;
        procedures.push({ title: p.title, ref: p.ref, objet: p.objet, image: png ? await blobToDataUrl(png) : null, steps: p.steps, regles: p.regles });
    }
    onProgress?.('Mise en page…');
    const res = await fetch(API_CONFIG.getFullUrl('/api/tools/dossier-word'), {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            tool: d.tool, version: d.version, procedures,
            fiche: f ? {
                description: f.tool.description || '', editeur: f.tool.vendor || '',
                responsable_metier: f.tool.business_owner || '', responsable_it: f.tool.it_owner || '',
                cycle_de_vie: f.tool.lifecycle ? LIFECYCLE_LABELS[f.tool.lifecycle] : '',
                criticite: f.tool.criticality ? CRITICALITY_LABELS[f.tool.criticality] : '',
                ecrans,
                codes: f.codes.map(c => ({ type: c.code_type, name: c.code, description: c.description })),
                regles: f.business_rules.map(r => ({ type: r.rule_type, name: r.rule, description: r.description })),
                donnees: f.data_entities.map(x => ({ type: x.nature, name: x.name, description: x.description })),
            } : null,
            echanges: d.exchanges.map(e => ({
                applicatif: e.name, meme_etape: e.together.length, sortants: e.outgoing.length, entrants: e.incoming.length, procedures: e.procedures,
                details: [
                    ...e.together.map(x => ({ nature: 'Même étape', procedure: x.procTitle, etape: x.from, suivante: '' })),
                    ...e.outgoing.map(x => ({ nature: `${d.tool} puis ${e.name}`, procedure: x.procTitle, etape: x.from, suivante: x.to || '' })),
                    ...e.incoming.map(x => ({ nature: `${e.name} puis ${d.tool}`, procedure: x.procTitle, etape: x.from, suivante: x.to || '' })),
                ],
            })),
        }),
    });
    if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(typeof err.detail === 'string' ? err.detail : 'Le dossier Word n’a pas pu être produit.');
    }
    return await res.blob();
}

export async function downloadDossier(kind: 'word' | 'xlsx', d: Dossier, onProgress?: (label: string) => void) {
    const base = `Dossier ${d.tool} ${d.version}`;
    if (kind === 'xlsx') return saveBlob(await dossierXlsx(d), fileName(base, 'xlsx'));
    return saveBlob(await dossierWord(d, onProgress), fileName(base, 'docx'));
}
