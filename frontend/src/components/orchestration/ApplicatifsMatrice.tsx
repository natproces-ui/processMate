'use client';

// Analyse > Applicatifs > Matrice : applicatifs en lignes, procédures en colonnes, nombre d'étapes au croisement.
// Un clic sur une ligne ouvre le bout en bout de l'applicatif.

import { useMemo } from 'react';
import { normToolName, splitToolNames } from '@/lib/toolsApi';
import type { Table1Row } from '@/logic/types';

export interface MatriceSource { procId: string; title: string; ref: string; rows: Table1Row[] }
export interface MatriceTool { key: string; name: string; color: string; steps: number; procs: number }

export default function ApplicatifsMatrice({ tools, sources, selected, onSelect }: {
    tools: MatriceTool[];
    sources: MatriceSource[];
    selected?: string;
    onSelect: (name: string) => void;
}) {
    // nombre d'étapes par applicatif et par procédure
    const counts = useMemo(() => {
        const m = new Map<string, Map<string, number>>();
        for (const s of sources) for (const r of s.rows) for (const n of splitToolNames(r.outil)) {
            const k = normToolName(n);
            const row = m.get(k) ?? new Map<string, number>();
            row.set(s.procId, (row.get(s.procId) ?? 0) + 1);
            m.set(k, row);
        }
        return m;
    }, [sources]);
    // colonnes : les procédures qui citent au moins un des applicatifs affichés, les plus outillées d'abord
    const cols = useMemo(() => {
        const keys = new Set(tools.map(t => t.key));
        const weight = (s: MatriceSource) => s.rows.reduce((n, r) => n + splitToolNames(r.outil).filter(x => keys.has(normToolName(x))).length, 0);
        return sources.map(s => ({ s, w: weight(s) })).filter(c => c.w).sort((a, b) => b.w - a.w).map(c => c.s);
    }, [sources, tools]);

    if (!tools.length) return <p className="p-8 text-center text-sm text-gray-400">Aucun applicatif ne correspond.</p>;

    return (
        <div className="h-full bg-white border border-gray-200 rounded-xl overflow-auto">
            <table className="min-w-full text-xs border-separate border-spacing-0">
                <thead>
                    <tr>
                        <th className="sticky top-0 left-0 z-20 bg-gray-50 border-b border-r border-gray-200 text-left px-4 py-2 font-semibold text-gray-600 min-w-[200px] align-bottom">Applicatif</th>
                        <th className="sticky top-0 z-10 bg-gray-50 border-b border-gray-200 px-3 py-2 font-semibold text-gray-600 align-bottom">Procédures</th>
                        <th className="sticky top-0 z-10 bg-gray-50 border-b border-r border-gray-200 px-3 py-2 font-semibold text-gray-600 align-bottom">Étapes</th>
                        {cols.map(s => (
                            <th key={s.procId} title={`${s.ref ? s.ref + ' ' : ''}${s.title}`}
                                className="sticky top-0 z-10 bg-gray-50 border-b border-gray-200 px-2 py-2 font-medium text-gray-600 text-left align-bottom">
                                <span className="block w-32 leading-snug line-clamp-3">
                                    {s.ref && <span className="block text-gray-400">{s.ref}</span>}{s.title}
                                </span>
                            </th>
                        ))}
                        <th className="sticky top-0 bg-gray-50 border-b border-gray-200 w-full" />
                    </tr>
                </thead>
                <tbody>
                    {tools.map(t => {
                        const row = counts.get(t.key);
                        const on = t.key === selected;
                        const bg = on ? 'bg-[#EEF7F8]' : 'bg-white group-hover:bg-gray-50';
                        return (
                            <tr key={t.key} onClick={() => onSelect(t.name)} className="cursor-pointer group" aria-selected={on}>
                                <td className={`sticky left-0 z-10 ${bg} border-b border-r border-gray-100 px-4 py-2`}>
                                    <span className={`flex items-center gap-2 text-gray-900 ${on ? 'font-semibold' : 'font-medium'}`}>
                                        <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: t.color }} />{t.name}
                                    </span>
                                </td>
                                <td className={`${bg} border-b border-gray-100 px-3 py-2 text-center text-gray-700 tabular-nums`}>{t.procs}</td>
                                <td className={`${bg} border-b border-r border-gray-100 px-3 py-2 text-center text-gray-700 tabular-nums`}>{t.steps}</td>
                                {cols.map(s => {
                                    const n = row?.get(s.procId);
                                    return (
                                        <td key={s.procId} className={`${bg} border-b border-gray-100 px-2 py-2`}>
                                            {n ? <span className="inline-flex min-w-[1.5rem] h-6 px-1.5 rounded-md items-center justify-center text-[11px] font-semibold tabular-nums"
                                                style={{ backgroundColor: `${t.color}1F`, color: t.color }}
                                                title={`${s.title} : ${n} étape${n > 1 ? 's' : ''}`}>{n}</span> : null}
                                        </td>
                                    );
                                })}
                                <td className={`${bg} border-b border-gray-100`} />
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}
