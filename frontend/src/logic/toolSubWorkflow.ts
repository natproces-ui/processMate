// Détourage d'une procédure par applicatif : ne garder que les étapes qui utilisent l'applicatif, dans leur ordre.
// Quand des étapes sont sautées entre deux étapes gardées, le lien est recousu (libellé « … » : il se passe autre
// chose entre les deux). Un début et une fin encadrent le sous-logigramme. Les couloirs (acteurs) restent ceux de
// la procédure. Sur chaque étape, on ne montre que les AUTRES applicatifs (celui détouré serait répété partout).

import type { Table1Row } from './types';
import { normToolName, splitToolNames } from '@/lib/toolsApi';

const isEvent = (r: Table1Row) => r.typeBpmn === 'StartEvent' || r.typeBpmn === 'EndEvent';

export function usesTool(row: Table1Row, toolName: string): boolean {
    const key = normToolName(toolName);
    return !isEvent(row) && splitToolNames(row.outil).some(n => normToolName(n) === key);
}

/** Les étapes de la procédure qui utilisent l'applicatif, dans l'ordre du tableau. */
export function toolSteps(rows: Table1Row[], toolName: string): Table1Row[] {
    return (rows || []).filter(r => usesTool(r, toolName));
}

export const SUB_START = 'debut';
export const SUB_END = 'fin';

export function toolSubWorkflow(rows: Table1Row[], toolName: string): Table1Row[] {
    const key = normToolName(toolName);
    const kept = toolSteps(rows, toolName);
    if (!kept.length) return [];
    const byId = new Map((rows || []).map(r => [String(r.id), r]));
    const keptIds = new Set(kept.map(r => String(r.id)));

    // étapes gardées suivantes : directement, ou en traversant les étapes sautées
    const nextKept = (r: Table1Row) => {
        const out = new Map<string, string>();
        for (const o of r.outputs || []) {
            if (!o.targetId) continue;
            if (keptIds.has(o.targetId)) { if (!out.has(o.targetId)) out.set(o.targetId, o.label || ''); continue; }
            const seen = new Set<string>([String(r.id)]);
            const queue = [o.targetId];
            while (queue.length) {
                const id = queue.shift()!;
                if (seen.has(id)) continue;
                seen.add(id);
                if (keptIds.has(id)) { if (!out.has(id)) out.set(id, '…'); continue; }
                for (const o2 of byId.get(id)?.outputs || []) if (o2.targetId) queue.push(o2.targetId);
            }
        }
        out.delete(String(r.id));
        return [...out].map(([targetId, label]) => ({ targetId, label }));
    };

    const edges = new Map(kept.map(r => [String(r.id), nextKept(r)]));
    const reached = new Set([...edges.values()].flat().map(e => e.targetId));
    const firsts = kept.filter(r => !reached.has(String(r.id)));
    const others = (r: Table1Row) => splitToolNames(r.outil).filter(n => normToolName(n) !== key).join(', ');

    const body: Table1Row[] = kept.map(r => {
        const outs = edges.get(String(r.id))!;
        return { ...r, typeBpmn: r.typeBpmn, outil: others(r), outputs: outs.length ? outs : [{ targetId: SUB_END, label: '' }] };
    });
    const first = kept[0], last = kept[kept.length - 1];
    const start: Table1Row = {
        ...first, id: SUB_START, étape: 'Début', typeBpmn: 'StartEvent', condition: '', outil: '',
        outputs: (firsts.length ? firsts : [first]).map(r => ({ targetId: String(r.id), label: '' })),
    };
    const end: Table1Row = { ...last, id: SUB_END, étape: 'Fin', typeBpmn: 'EndEvent', condition: '', outil: '', outputs: [] };
    return [start, ...body, end];
}

/** Règles de gestion de la procédure qui citent l'applicatif (nom entier, sans tenir compte de la casse). */
export function rulesCiting(rules: unknown, toolName: string): string[] {
    const list = Array.isArray(rules) ? rules.map(String) : typeof rules === 'string' ? rules.split('\n') : [];
    // mot entier : « SAA » ne doit pas trouver « versaant »
    const needle = normToolName(toolName).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const re = new RegExp(`(^|[^\\p{L}\\p{N}@+])${needle}(?![\\p{L}\\p{N}@+])`, 'u');
    return list.map(r => r.trim()).filter(r => r && re.test(r.toLocaleLowerCase('fr').replace(/\s+/g, ' ')));
}
