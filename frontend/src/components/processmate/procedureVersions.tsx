'use client';

// AS IS / TO BE, partagé par les deux éditeurs (panneau du chat et éditeur de l'espace de travail) :
// lecture de la paire de versions, sélecteur, et préparation d'une version pour « Comparer ».
import { useCallback, useEffect, useState } from 'react';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { orchestrationApi, type Procedure } from '@/lib/orchestrationApi';
import type { CompareSide } from '@/components/processmate/ProcedureCompare';

export interface ProcedurePair { asis: Procedure; tobe: Procedure | null }
export type VersionSide = 'asis' | 'tobe';

/** Une version du référentiel, prête pour la comparaison (étapes, descriptions, logigramme) */
export function compareSideFromProcedure(p: Procedure): CompareSide {
    const rows = (p.workflow_json || []) as Table1Row[];
    const enrichments = new Map<string, TaskEnrichment>();
    Object.entries(p.enrichments_json || {}).forEach(([k, v]) => { if (k !== '__bpmn_xml__') enrichments.set(k, v as TaskEnrichment); });
    const xml = (p.enrichments_json?.__bpmn_xml__ as string) || (rows.length ? generateBPMNSimple(rows, p.nom) : '');
    return { rows, enrichments, xml };
}

/** Les deux versions du processus d'une procédure du référentiel (null tant qu'elles ne sont pas lues) */
export function useProcedurePair(procedureId?: string | null) {
    const [pair, setPair] = useState<ProcedurePair | null>(null);
    const reload = useCallback(async () => {
        if (!procedureId) { setPair(null); return null; }
        try {
            const r = await orchestrationApi.getTobe(procedureId);
            const next = { asis: r.asis, tobe: r.tobe };
            setPair(next);
            return next;
        } catch { setPair(null); return null; }
    }, [procedureId]);
    useEffect(() => { void reload(); }, [reload]);
    return { pair, setPair, reload };
}

/** Sélecteur AS IS | TO BE (la version affichée est en pétrole) */
export function VersionSwitch({ pair, side, onSelect, describe }: {
    pair: ProcedurePair;
    side: VersionSide;
    onSelect: (side: VersionSide) => void;
    /** infobulle de chaque version (par défaut : son statut) */
    describe?: (side: VersionSide, status: string) => string;
}) {
    return (
        <div role="tablist" aria-label="Version du processus" className="inline-flex shrink-0 rounded-lg border border-neutral-300 p-0.5">
            {([['asis', 'AS IS'], ['tobe', 'TO BE']] as const).map(([id, label]) => {
                const status = id === 'asis' ? pair.asis.status : pair.tobe ? pair.tobe.status : 'identique à l’AS IS';
                return (
                    <button key={id} type="button" role="tab" aria-selected={side === id} onClick={() => onSelect(id)}
                        title={describe ? describe(id, status) : `${label} : ${status}`}
                        className={`rounded-md px-2.5 py-1 text-xs font-semibold ${side === id ? 'bg-petrole text-white' : 'text-neutral-700 hover:bg-neutral-100'}`}>
                        {label}
                    </button>
                );
            })}
        </div>
    );
}
