'use client';

// Analyse > Applicatifs > Matrice : applicatifs en lignes, procédures en colonnes, nombre d'étapes au croisement.
// Un clic sur une ligne ouvre le bout en bout de l'applicatif.

import { useMemo } from 'react';
import { normToolName, splitToolNames } from '@/lib/toolsApi';
import type { Table1Row } from '@/logic/types';

export interface MatriceSource { procId: string; title: string; ref: string; rows: Table1Row[] }
export interface MatriceTool { key: string; name: string; color: string; steps: number; procs: number }

export default function ApplicatifsMatrice({ tools, sources, onSelect }: {
    tools: MatriceTool[];
    sources: MatriceSource[];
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
    const cols = sources.filter(s => s.rows.some(r => splitToolNames(r.outil).length));

    if (!tools.length) return <p className="p-8 text-center text-sm text-gray-400">Aucun applicatif ne correspond.</p>;

    return (
        <div className="bg-white border border-gray-200 rounded-xl overflow-auto max-h-full">
            <table className="text-xs border-separate border-spacing-0">
                <thead>
                    <tr>
                        <th className="sticky top-0 left-0 z-20 bg-gray-50 border-b border-r border-gray-200 text-left px-3 py-2 font-semibold text-gray-600 min-w-[200px]">Applicatif</th>
                        <th className="sticky top-0 z-10 bg-gray-50 border-b border-gray-200 px-2 py-2 font-semibold text-gray-600">Proc.</th>
                        <th className="sticky top-0 z-10 bg-gray-50 border-b border-r border-gray-200 px-2 py-2 font-semibold text-gray-600">Étapes</th>
                        {cols.map(s => (
                            <th key={s.procId} title={`${s.ref ? s.ref + ' ' : ''}${s.title}`}
                                className="sticky top-0 z-10 bg-gray-50 border-b border-gray-200 px-1 py-2 font-medium text-gray-500 align-bottom">
                                <div className="w-7 h-28 mx-auto flex items-end justify-center">
                                    <span className="[writing-mode:vertical-rl] rotate-180 truncate max-h-28">{s.ref || s.title}</span>
                                </div>
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {tools.map(t => {
                        const row = counts.get(t.key);
                        return (
                            <tr key={t.key} onClick={() => onSelect(t.name)} className="cursor-pointer hover:bg-[#0B6E80]/[0.04] group">
                                <td className="sticky left-0 z-10 bg-white group-hover:bg-[#F3F8F9] border-b border-r border-gray-100 px-3 py-1.5">
                                    <span className="flex items-center gap-2 font-medium text-gray-800">
                                        <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: t.color }} />{t.name}
                                    </span>
                                </td>
                                <td className="border-b border-gray-100 px-2 py-1.5 text-center text-gray-700">{t.procs}</td>
                                <td className="border-b border-r border-gray-100 px-2 py-1.5 text-center text-gray-700">{t.steps}</td>
                                {cols.map(s => {
                                    const n = row?.get(s.procId);
                                    return (
                                        <td key={s.procId} className="border-b border-gray-100 px-1 py-1.5 text-center">
                                            {n ? <span className="inline-flex w-5 h-5 rounded-full items-center justify-center text-[10px] font-bold text-white" style={{ backgroundColor: t.color }}
                                                title={`${s.title} : ${n} étape${n > 1 ? 's' : ''}`}>{n}</span> : null}
                                        </td>
                                    );
                                })}
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}
