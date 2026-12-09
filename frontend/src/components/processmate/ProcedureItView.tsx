'use client';

// Vue IT en lecture : le logigramme de la procédure vu par les applicatifs. Mêmes couloirs, mêmes positions et
// mêmes flux que le logigramme métier ; chaque étape porte son applicatif en titre, « (Manuel) » s'il n'y en a pas.
// Le dessin vient du même générateur que la Vue IT du panneau du chat (bpmnGeneratorOutillage) : il est recalculé
// depuis les étapes, jamais enregistré. Un clic sur un applicatif ouvre sa carte, puis sa fiche complète.
import { useMemo, useRef, useState } from 'react';
import { Maximize2, ZoomIn, ZoomOut } from 'lucide-react';
import type { Table1Row } from '@/logic/types';
import { generateBPMNOutillage } from '@/logic/bpmnGeneratorOutillage';
import StepLinkedDiagram, { type StepLinkedDiagramHandle } from '@/components/shared/StepLinkedDiagram';
import ToolQuickCard from '@/components/orchestration/ToolQuickCard';
import ToolDetailPanel from '@/components/orchestration/ToolDetailPanel';

export default function ProcedureItView({ rows, title }: { rows: Table1Row[]; title: string }) {
    const diagram = useRef<StepLinkedDiagramHandle>(null);
    const [tool, setTool] = useState<{ name: string; x: number; y: number } | null>(null);
    const [managed, setManaged] = useState<string | null>(null);
    const xml = useMemo(() => {
        try { return rows.length ? generateBPMNOutillage(rows, title) : ''; } catch { return ''; }
    }, [rows, title]);
    const manual = rows.filter(r => r.typeBpmn === 'Task' && !r.outil?.trim()).length;

    if (!xml) return <p className="text-sm text-slate-500">Aucune étape pour l’instant.</p>;
    return (
        <div className="flex h-full flex-col overflow-hidden rounded-xl border border-slate-200 bg-white">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-2">
                <p className="text-xs text-slate-600">
                    Chaque étape porte l’applicatif utilisé{manual > 0 ? `, ou « (Manuel) » s’il n’y en a pas (${manual} étape${manual > 1 ? 's' : ''})` : ''}.
                    Cliquez un applicatif pour voir ses écrans.
                </p>
                <div className="flex items-center gap-0.5">
                    <button type="button" title="Zoom arrière" onClick={() => diagram.current?.zoomOut()} className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><ZoomOut className="h-3.5 w-3.5" /></button>
                    <button type="button" title="Zoom avant" onClick={() => diagram.current?.zoomIn()} className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><ZoomIn className="h-3.5 w-3.5" /></button>
                    <button type="button" title="Ajuster à la largeur" onClick={() => diagram.current?.fit()} className="rounded p-1.5 text-slate-500 hover:bg-slate-100"><Maximize2 className="h-3.5 w-3.5" /></button>
                </div>
            </div>
            <div className="min-h-0 flex-1">
                <StepLinkedDiagram ref={diagram} xml={xml} onToolClick={(name, x, y) => setTool({ name, x, y })} />
            </div>
            {tool && (
                <ToolQuickCard toolName={tool.name} anchor={{ x: tool.x, y: tool.y }}
                    onClose={() => setTool(null)} onManage={() => { setManaged(tool.name); setTool(null); }} />
            )}
            {managed && <ToolDetailPanel toolName={managed} onClose={() => setManaged(null)} />}
        </div>
    );
}
