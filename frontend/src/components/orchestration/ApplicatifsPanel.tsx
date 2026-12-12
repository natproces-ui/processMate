'use client';

// Analyse > Applicatifs : le bout en bout d'un applicatif. À gauche les applicatifs ; à droite, pour celui choisi,
// chaque procédure qui l'utilise avec son sous-logigramme (seulement ses étapes à lui, dans leur ordre) ou la
// procédure complète avec ses étapes en évidence. Un clic sur une étape montre son détail (description,
// déclencheur, écrans) ; les règles de gestion qui citent l'applicatif sont sous chaque procédure.
// Le dossier de l'applicatif se télécharge en Word (avec les sous-logigrammes) ou en Excel.

import { Fragment, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertCircle, ChevronDown, ChevronsDownUp, ChevronsUpDown, Download, ExternalLink, Loader2, Maximize2, PanelLeftClose, PanelLeftOpen, RefreshCw, RotateCcw, Search, Server, Settings2, X, ZoomIn, ZoomOut } from 'lucide-react';
import { useProceduresStore } from '@/store/proceduresStore';
import { orchestrationApi, type Procedure } from '@/lib/orchestrationApi';
import { toolsApi, normToolName, splitToolNames, type Tool } from '@/lib/toolsApi';
import { useToolRenamed } from '@/lib/toolRename';
import { editorHref } from '@/lib/procedureViews';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { rulesCiting, toolExchanges, toolSteps, toolSubWorkflow, SUB_START, SUB_END, type ExchangeStep } from '@/logic/toolSubWorkflow';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';
import StepLinkedDiagram, { type StepLinkedDiagramHandle } from '@/components/shared/StepLinkedDiagram';
import ToolChips from '@/components/orchestration/ToolChips';
import StepScreensPicker from '@/components/orchestration/StepScreensPicker';
import ToolDetailPanel from '@/components/orchestration/ToolDetailPanel';
import ApplicatifsMatrice from '@/components/orchestration/ApplicatifsMatrice';
import { buildDossier, downloadDossier, type DossierSource } from '@/lib/toolDossier';

type Version = 'asis' | 'tobe';
type Mode = 'sous' | 'complet';

interface Source extends DossierSource { procId: string }
interface Usage { name: string; key: string; color: string | null; steps: number; procs: number }

const PALETTE = ['#0B6E80', '#2C7BE5', '#8E44AD', '#475569', '#4F46E5', '#BE185D', '#1E3A8A', '#0E7490'];
const colorOf = (u: { name: string; color: string | null }) => {
    if (u.color && /^#[0-9a-f]{6}$/i.test(u.color)) return u.color;
    let h = 0; for (const c of u.name) h = (h * 31 + c.charCodeAt(0)) >>> 0;
    return PALETTE[h % PALETTE.length];
};
const plural = (n: number, w: string) => `${n} ${w}${n > 1 ? 's' : ''}`;
const enrOf = (p: Procedure): Record<string, TaskEnrichment> => (p.enrichments_json || {}) as Record<string, TaskEnrichment>;

function sourceOf(p: Procedure, procId: string): Source {
    return {
        id: p.id, procId, title: p.nom, ref: p.ref || '', rows: (p.workflow_json || []) as Table1Row[],
        enrichments: enrOf(p), metadata: p.metadata,
    };
}

export default function ApplicatifsPanel() {
    const { procedures, loading, error, fetchProcedures } = useProceduresStore();
    const [referential, setReferential] = useState<Tool[]>([]);
    const [version, setVersion] = useState<Version>('asis');
    const [tobes, setTobes] = useState<Map<string, Procedure | null> | null>(null);
    const [tobeLoading, setTobeLoading] = useState(false);
    const [search, setSearch] = useState('');
    const [view, setView] = useState<'bout' | 'matrice'>('bout');
    const [listOpen, setListOpen] = useState(true);
    const [selected, setSelected] = useState<string | null>(() =>
        typeof window !== 'undefined' ? new URLSearchParams(window.location.search).get('applicatif') : null);

    const loadReferential = () => toolsApi.search('', 500).then(r => setReferential(r.tools)).catch(() => {});
    useEffect(() => { void fetchProcedures(); void loadReferential(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
    useToolRenamed(r => {
        void fetchProcedures(true); void loadReferential(); setTobes(null);
        setSelected(s => (s && r.olds.some(o => normToolName(o) === normToolName(s)) ? r.name : s));
    });

    const asis = useMemo(() => procedures.filter(p => !p.asis_id), [procedures]);

    // TO BE : chargés à la demande (une requête par procédure qui en a un)
    useEffect(() => {
        if (version !== 'tobe' || tobes) return;
        let cancelled = false;
        setTobeLoading(true);
        (async () => {
            const withTobe = asis.filter(p => p.tobe_id);
            const map = new Map<string, Procedure | null>();
            for (let i = 0; i < withTobe.length; i += 6) {
                const chunk = withTobe.slice(i, i + 6);
                const res = await Promise.all(chunk.map(p => orchestrationApi.getTobe(p.id).then(r => r.tobe).catch(() => null)));
                chunk.forEach((p, j) => map.set(p.id, res[j]));
            }
            if (!cancelled) { setTobes(map); setTobeLoading(false); }
        })();
        return () => { cancelled = true; };
    }, [version, tobes, asis]);

    const sources: Source[] = useMemo(() => {
        if (version === 'asis') return asis.map(p => sourceOf(p, p.id));
        return asis.flatMap(p => { const t = tobes?.get(p.id); return t ? [sourceOf({ ...t, nom: t.nom || p.nom, ref: t.ref || p.ref }, p.id)] : []; });
    }, [version, asis, tobes]);

    // applicatifs cités par les étapes, sous le nom du référentiel quand il le connaît
    const usages: Usage[] = useMemo(() => {
        const ref = new Map(referential.map(t => [normToolName(t.name), t]));
        const map = new Map<string, Usage & { procSet: Set<string> }>();
        for (const s of sources) for (const r of s.rows) {
            if (r.typeBpmn === 'StartEvent' || r.typeBpmn === 'EndEvent') continue;
            for (const n of splitToolNames(r.outil)) {
                const key = normToolName(n);
                const u = map.get(key) ?? { name: ref.get(key)?.name ?? n, key, color: ref.get(key)?.color ?? null, steps: 0, procs: 0, procSet: new Set<string>() };
                u.steps++; u.procSet.add(s.procId); u.procs = u.procSet.size;
                map.set(key, u);
            }
        }
        return [...map.values()].sort((a, b) => b.steps - a.steps || a.name.localeCompare(b.name, 'fr'));
    }, [sources, referential]);

    const current = usages.find(u => u.key === normToolName(selected || '')) ?? usages[0] ?? null;
    useEffect(() => {
        if (!current || typeof window === 'undefined') return;
        const url = new URL(window.location.href);
        if (url.searchParams.get('applicatif') !== current.name) { url.searchParams.set('applicatif', current.name); window.history.replaceState(null, '', url.toString()); }
    }, [current?.name]); // eslint-disable-line react-hooks/exhaustive-deps

    const colorFor = (name: string) => { const u = usages.find(x => x.key === normToolName(name)); return colorOf(u ?? { name, color: null }); };
    const q = search.trim().toLocaleLowerCase('fr');
    const shown = usages.filter(u => !q || u.name.toLocaleLowerCase('fr').includes(q));

    if (loading && procedures.length === 0) return (
        <div className="flex items-center justify-center h-64 text-gray-400 text-sm"><RefreshCw className="w-5 h-5 animate-spin mr-2" />Chargement des procédures…</div>
    );
    if (error) return (
        <div className="m-6 bg-red-50 border border-red-200 rounded-xl p-4 flex items-center gap-2 text-sm text-red-700"><AlertCircle className="w-4 h-4" />{error}</div>
    );

    return (
        <div className="h-full flex flex-col min-h-0 bg-gray-50">
            {/* Barre commune : vue, version, recherche */}
            <div className="shrink-0 px-4 py-2 border-b border-gray-200 bg-white flex items-center gap-3">
                {view === 'bout' && (
                    <button type="button" onClick={() => setListOpen(o => !o)} title={listOpen ? 'Masquer la liste des applicatifs' : 'Afficher la liste des applicatifs'}
                        className="p-1.5 rounded-md text-gray-500 hover:text-gray-900 hover:bg-gray-100">
                        {listOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeftOpen className="w-4 h-4" />}
                    </button>
                )}
                <div className="inline-flex rounded-lg border border-gray-200 p-0.5 text-xs font-medium" role="tablist" aria-label="Vue">
                    {([['bout', 'Par applicatif'], ['matrice', 'Matrice']] as const).map(([v, l]) => (
                        <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                            className={`px-3 py-1 rounded-md ${view === v ? 'bg-[#0B6E80] text-white' : 'text-gray-600 hover:text-gray-900'}`}>{l}</button>
                    ))}
                </div>
                <VersionSwitch value={version} onChange={setVersion} />
                {tobeLoading && <span className="text-xs text-gray-400 flex items-center gap-1.5"><Loader2 className="w-3.5 h-3.5 animate-spin" />Chargement des TO BE…</span>}
                <div className="relative ml-auto w-64">
                    <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input value={search} onChange={e => setSearch(e.target.value)} placeholder={`Rechercher parmi ${plural(usages.length, 'applicatif')}`}
                        className="w-full pl-8 pr-2 py-1.5 text-sm border border-gray-200 rounded-lg" />
                </div>
            </div>

            {view === 'matrice' ? (
                <div className="flex-1 min-h-0 p-4">
                    <ApplicatifsMatrice sources={sources} tools={shown.map(u => ({ ...u, color: colorOf(u) }))} selected={current?.key}
                        onSelect={n => { setSelected(n); setView('bout'); }} />
                </div>
            ) : (
                <div className="flex-1 flex min-h-0">
                    {listOpen && (
                        <ul className="w-64 shrink-0 border-r border-gray-200 bg-white overflow-y-auto" aria-label="Applicatifs">
                            {shown.map(u => {
                                const on = current?.key === u.key;
                                return (
                                    <li key={u.key}>
                                        <button type="button" onClick={() => setSelected(u.name)} aria-current={on || undefined}
                                            className={`w-full text-left px-4 py-2 border-l-[3px] flex items-center gap-2.5 ${on ? 'border-[#0B6E80] bg-[#0B6E80]/[0.06]' : 'border-transparent hover:bg-gray-50'}`}>
                                            <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: colorOf(u) }} />
                                            <span className="flex-1 min-w-0">
                                                <span className={`block text-sm truncate ${on ? 'font-semibold text-gray-900' : 'text-gray-800'}`}>{u.name}</span>
                                                <span className="block text-[11px] text-gray-400">{plural(u.procs, 'procédure')}, {plural(u.steps, 'étape')}</span>
                                            </span>
                                        </button>
                                    </li>
                                );
                            })}
                            {!shown.length && !tobeLoading && <li className="px-4 py-8 text-center text-xs text-gray-400">{q ? 'Aucun applicatif ne correspond.' : 'Aucune étape n’a d’applicatif.'}</li>}
                        </ul>
                    )}
                    <main className="flex-1 min-w-0 overflow-y-auto">
                        {current
                            ? <ToolEndToEnd key={current.key + version} usage={current} version={version} sources={sources} colorFor={colorFor} />
                            : <div className="h-64 flex flex-col items-center justify-center text-gray-400 text-sm"><Server className="w-8 h-8 mb-2 opacity-30" />Choisissez un applicatif.</div>}
                    </main>
                </div>
            )}
        </div>
    );
}

function VersionSwitch({ value, onChange }: { value: Version; onChange: (v: Version) => void }) {
    return (
        <div className="inline-flex rounded-lg border border-gray-200 p-0.5 text-xs font-semibold" role="group" aria-label="Version">
            {(['asis', 'tobe'] as const).map(v => (
                <button key={v} type="button" onClick={() => onChange(v)} aria-pressed={value === v}
                    className={`px-2.5 py-1 rounded-md ${value === v ? 'bg-gray-900 text-white' : 'text-gray-500 hover:text-gray-800'}`}>
                    {v === 'asis' ? 'AS IS' : 'TO BE'}
                </button>
            ))}
        </div>
    );
}

const iconBtn = 'p-1.5 rounded-md text-gray-500 hover:text-gray-900 hover:bg-gray-100 disabled:opacity-40';

function ToolEndToEnd({ usage, version, sources, colorFor }: { usage: Usage; version: Version; sources: Source[]; colorFor: (name: string) => string }) {
    const [mode, setMode] = useState<Mode>('sous');
    const [filter, setFilter] = useState('');
    const [fiche, setFiche] = useState(false);
    const [menu, setMenu] = useState(false);
    const [exporting, setExporting] = useState<string | null>(null);
    const [exportError, setExportError] = useState<string | null>(null);
    // tout replier / tout déplier : un signal que chaque carte suit, puis chacune reste libre
    const [fold, setFold] = useState({ open: true, n: 0 });

    const concerned = useMemo(() => sources.filter(s => toolSteps(s.rows, usage.name).length), [sources, usage.name]);
    const fq = filter.trim().toLocaleLowerCase('fr');
    const listed = concerned.filter(s => !fq || `${s.ref} ${s.title}`.toLocaleLowerCase('fr').includes(fq));
    const label = version === 'asis' ? 'AS IS' : 'TO BE';

    const exportAs = async (kind: 'word' | 'xlsx') => {
        setMenu(false); setExportError(null); setExporting('Préparation…');
        try {
            const d = await buildDossier(usage.name, label, concerned);
            await downloadDossier(kind, d, (done, total) => setExporting(done < total ? `Logigrammes ${done + 1}/${total}…` : 'Mise en page…'));
        } catch (e: any) {
            setExportError(e.message || 'Le dossier n’a pas pu être produit.');
        } finally {
            setExporting(null);
        }
    };

    return (
        <div>
            <header className="sticky top-0 z-10 bg-gray-50/95 backdrop-blur border-b border-gray-200 px-5 py-2.5 flex items-center gap-x-3 gap-y-2 flex-wrap">
                <div className="flex items-baseline gap-2.5 min-w-0 mr-auto">
                    <span className="w-3 h-3 rounded-full shrink-0 self-center" style={{ backgroundColor: colorOf(usage) }} />
                    <h2 className="text-lg font-bold text-gray-900 whitespace-nowrap">{usage.name}</h2>
                    <span className="text-xs text-gray-500 whitespace-nowrap">{plural(concerned.length, 'procédure')}, {plural(usage.steps, 'étape')}</span>
                </div>
                <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5 text-xs font-medium" role="group" aria-label="Affichage">
                    {([['sous', 'Ses étapes'], ['complet', 'Procédures complètes']] as const).map(([m, l]) => (
                        <button key={m} type="button" onClick={() => setMode(m)} aria-pressed={mode === m}
                            className={`px-2.5 py-1 rounded-md whitespace-nowrap ${mode === m ? 'bg-gray-900 text-white' : 'text-gray-600 hover:text-gray-900'}`}>{l}</button>
                    ))}
                </div>
                {concerned.length > 3 && (
                    <div className="relative w-48">
                        <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                        <input value={filter} onChange={e => setFilter(e.target.value)} placeholder="Filtrer les procédures"
                            className="w-full pl-8 pr-2 py-1.5 text-xs border border-gray-200 rounded-lg bg-white" />
                    </div>
                )}
                <button type="button" className={iconBtn} onClick={() => setFold(f => ({ open: !f.open, n: f.n + 1 }))}
                    title={fold.open ? 'Tout replier' : 'Tout déplier'} aria-label={fold.open ? 'Tout replier' : 'Tout déplier'}>
                    {fold.open ? <ChevronsDownUp className="w-4 h-4" /> : <ChevronsUpDown className="w-4 h-4" />}
                </button>
                <button type="button" onClick={() => setFiche(true)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-700 bg-white border border-gray-200 rounded-lg hover:bg-gray-50 whitespace-nowrap">
                    <Settings2 className="w-3.5 h-3.5" />Fiche applicatif
                </button>
                <div className="relative">
                    <button type="button" onClick={() => setMenu(m => !m)} disabled={!!exporting || !concerned.length}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-60 whitespace-nowrap">
                        {exporting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                        {exporting ?? 'Télécharger le dossier'}<ChevronDown className="w-3 h-3" />
                    </button>
                    {menu && (
                        <div className="absolute right-0 mt-1 w-72 bg-white border border-gray-200 rounded-lg shadow-lg z-20 py-1">
                            <button type="button" onClick={() => exportAs('word')} className="w-full text-left px-3 py-2 hover:bg-gray-50">
                                <span className="block text-sm text-gray-800">Dossier Word {label}</span>
                                <span className="block text-[11px] text-gray-500">Sous-logigrammes, étapes détaillées, règles de gestion</span>
                            </button>
                            <button type="button" onClick={() => exportAs('xlsx')} className="w-full text-left px-3 py-2 hover:bg-gray-50">
                                <span className="block text-sm text-gray-800">Dossier Excel {label}</span>
                                <span className="block text-[11px] text-gray-500">Synthèse, étapes, règles de gestion, une feuille chacune</span>
                            </button>
                        </div>
                    )}
                </div>
            </header>

            <div className="p-5 space-y-4">
                {exportError && <p className="text-sm text-red-700 flex items-center gap-1.5"><AlertCircle className="w-4 h-4" />{exportError}</p>}
                <ExchangesPanel tool={usage.name} sources={concerned} colorOf={colorFor} />
                {listed.map(s => <ProcedureCard key={s.id} source={s} tool={usage.name} mode={mode} fold={fold} />)}
                {!listed.length && <p className="text-sm text-gray-400 py-8 text-center">{fq ? 'Aucune procédure ne correspond.' : `Aucune procédure ${label} n’utilise cet applicatif.`}</p>}
            </div>

            {fiche && <ToolDetailPanel toolName={usage.name} onClose={() => setFiche(false)} />}
        </div>
    );
}

/** Hauteur du cadre d'après les bornes du dessin (le logigramme est cadré à la largeur, zoom 1 au plus) :
 *  un sous-logigramme court ne laisse pas de vide, un long défile dans son cadre au-delà de `max`. */
function diagramHeight(xml: string, max: number): number {
    let top = Infinity, bottom = -Infinity;
    for (const m of xml.matchAll(/<dc:Bounds[^>]*\by="(-?[\d.]+)"[^>]*\bheight="([\d.]+)"/g)) {
        const y = Number(m[1]), h = Number(m[2]);
        top = Math.min(top, y); bottom = Math.max(bottom, y + h);
    }
    return Number.isFinite(top) ? Math.max(240, Math.min(max, Math.round(bottom - top + 48))) : 400;
}

/** Monte son contenu quand il approche de l'écran : des dizaines de logigrammes ne se dessinent pas d'un coup. */
function WhenVisible({ className, style, children }: { className?: string; style?: React.CSSProperties; children: React.ReactNode }) {
    const ref = useRef<HTMLDivElement>(null);
    const [seen, setSeen] = useState(false);
    useEffect(() => {
        const el = ref.current;
        if (!el || seen) return;
        const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { rootMargin: '400px' });
        io.observe(el);
        return () => io.disconnect();
    }, [seen]);
    return <div ref={ref} className={className} style={style}>{seen ? children : null}</div>;
}

function ZoomButtons({ diagram }: { diagram: React.RefObject<StepLinkedDiagramHandle | null> }) {
    return (
        <>
            <button type="button" className={iconBtn} onClick={() => diagram.current?.zoomOut()} title="Réduire" aria-label="Réduire"><ZoomOut className="w-4 h-4" /></button>
            <button type="button" className={iconBtn} onClick={() => diagram.current?.zoomIn()} title="Agrandir le dessin" aria-label="Agrandir le dessin"><ZoomIn className="w-4 h-4" /></button>
            <button type="button" className={iconBtn} onClick={() => diagram.current?.fit()} title="Ajuster à la largeur" aria-label="Ajuster à la largeur"><RotateCcw className="w-4 h-4" /></button>
        </>
    );
}

function ProcedureCard({ source, tool, mode, fold }: { source: Source; tool: string; mode: Mode; fold: { open: boolean; n: number } }) {
    const router = useRouter();
    const [open, setOpen] = useState(true);
    const [step, setStep] = useState<string | null>(null);
    const [rulesOpen, setRulesOpen] = useState(false);
    const [full, setFull] = useState(false);
    const diagram = useRef<StepLinkedDiagramHandle>(null);
    const fullDiagram = useRef<StepLinkedDiagramHandle>(null);
    useEffect(() => { if (fold.n) setOpen(fold.open); }, [fold]);

    const steps = useMemo(() => toolSteps(source.rows, tool), [source.rows, tool]);
    const sub = useMemo(() => toolSubWorkflow(source.rows, tool), [source.rows, tool]);
    const xml = useMemo(() => {
        try { return mode === 'sous' ? generateBPMNSimple(sub, source.title) : (String(source.enrichments.__bpmn_xml__ || '') || generateBPMNSimple(source.rows, source.title)); }
        catch { return ''; }
    }, [mode, sub, source]);
    const rules = useMemo(() => rulesCiting((source.metadata || {}).regles_gestion, tool), [source.metadata, tool]);
    const actors = [...new Set(steps.map(r => r.acteur).filter(Boolean))];
    const row = step ? source.rows.find(r => String(r.id) === step) : null;

    // hauteur du cadre : d'après le dessin, puis à la main (poignée du bas ; double-clic pour revenir)
    const natural = diagramHeight(xml, mode === 'sous' ? 720 : 560);
    const [height, setHeight] = useState<number | null>(null);
    useEffect(() => setHeight(null), [mode]);
    const h = height ?? natural;
    const drag = (e: React.PointerEvent) => {
        e.preventDefault();
        const y0 = e.clientY, h0 = h;
        const move = (ev: PointerEvent) => setHeight(Math.max(200, Math.min(1600, h0 + ev.clientY - y0)));
        const up = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
        window.addEventListener('pointermove', move); window.addEventListener('pointerup', up);
    };

    const select = (id: string | null) => setStep(id && id !== SUB_START && id !== SUB_END && source.rows.some(r => String(r.id) === id) ? id : null);
    const diagramProps = { xml, selectedIds: step ? [step] : [], emphasisIds: mode === 'complet' ? steps.map(r => String(r.id)) : [], onSelect: select };
    const detail = row && (
        <aside className="w-80 shrink-0 border-l border-gray-100 bg-white flex flex-col min-h-0" aria-label="Détail de l'étape">
            <div className="flex items-center justify-between px-4 pt-3">
                <p className="text-[11px] text-gray-400">Étape {row.id}</p>
                <button type="button" className={iconBtn} onClick={() => setStep(null)} title="Fermer le détail" aria-label="Fermer le détail"><X className="w-3.5 h-3.5" /></button>
            </div>
            <div className="px-4 pb-4 overflow-y-auto"><StepDetail row={row} enrichment={source.enrichments[String(row.id)]} /></div>
        </aside>
    );

    return (
        <section className="bg-white border border-gray-200 rounded-xl overflow-hidden" aria-label={source.title}>
            <header className={`pl-2 pr-3 py-2 flex items-center gap-2 ${open ? 'border-b border-gray-100' : ''}`}>
                <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open} title={open ? 'Replier' : 'Déplier'}
                    className="flex-1 min-w-0 flex items-center gap-2 text-left rounded-md px-1.5 py-0.5 hover:bg-gray-50">
                    <ChevronDown className={`w-4 h-4 text-gray-400 shrink-0 transition-transform ${open ? '' : '-rotate-90'}`} />
                    <span className="min-w-0">
                        <span className="block text-sm font-semibold text-gray-900 truncate">{source.ref && <span className="text-gray-400 font-medium mr-1.5">{source.ref}</span>}{source.title}</span>
                        <span className="block text-[11px] text-gray-500 truncate">{plural(steps.length, 'étape')}{actors.length ? `, ${actors.join(', ')}` : ''}</span>
                    </span>
                </button>
                {open && <ZoomButtons diagram={diagram} />}
                <button type="button" className={iconBtn} onClick={() => setFull(true)} title="Plein écran" aria-label="Plein écran"><Maximize2 className="w-4 h-4" /></button>
                <button type="button" onClick={() => router.push(editorHref(source.procId))}
                    className="ml-1 inline-flex items-center gap-1 text-xs text-gray-500 hover:text-[#0B6E80]" title="Ouvrir la procédure dans l’éditeur">
                    <ExternalLink className="w-3.5 h-3.5" />Ouvrir
                </button>
            </header>
            {open && (
                <>
                    <div className="flex min-h-0" style={{ height: h }}>
                        <WhenVisible className="flex-1 min-w-0 bg-gray-50/40">
                            {xml ? <StepLinkedDiagram ref={diagram} {...diagramProps} /> : <p className="p-6 text-sm text-gray-400">Logigramme indisponible.</p>}
                        </WhenVisible>
                        {!full && detail}
                    </div>
                    <div onPointerDown={drag} onDoubleClick={() => setHeight(null)} role="separator" aria-orientation="horizontal"
                        title="Glisser pour agrandir ou réduire, double-clic pour revenir"
                        className="h-2.5 cursor-row-resize border-t border-gray-100 bg-gray-50 hover:bg-[#0B6E80]/10 flex items-center justify-center">
                        <span className="w-10 h-0.5 rounded bg-gray-300" />
                    </div>
                    {rules.length > 0 && (
                        <div className="border-t border-gray-100">
                            <button type="button" onClick={() => setRulesOpen(o => !o)} aria-expanded={rulesOpen}
                                className="w-full px-4 py-2 text-left text-xs font-semibold text-gray-600 hover:bg-gray-50 flex items-center gap-1.5">
                                <ChevronDown className={`w-3.5 h-3.5 transition-transform ${rulesOpen ? '' : '-rotate-90'}`} />
                                {plural(rules.length, 'règle')} de gestion cite{rules.length > 1 ? 'nt' : ''} {tool}
                            </button>
                            {rulesOpen && (
                                <ul className="px-9 pb-3 space-y-1 list-disc text-xs text-gray-700">
                                    {rules.map((r, i) => <li key={i}>{r}</li>)}
                                </ul>
                            )}
                        </div>
                    )}
                </>
            )}
            {full && (
                <FullScreen title={`${source.ref ? source.ref + ' ' : ''}${source.title}`} subtitle={`${tool}, ${plural(steps.length, 'étape')}`}
                    tools={<ZoomButtons diagram={fullDiagram} />} onClose={() => setFull(false)}>
                    <div className="flex-1 min-w-0 bg-gray-50/40">{xml && <StepLinkedDiagram ref={fullDiagram} {...diagramProps} />}</div>
                    {detail}
                </FullScreen>
            )}
        </section>
    );
}

function FullScreen({ title, subtitle, tools, onClose, children }: { title: string; subtitle: string; tools: React.ReactNode; onClose: () => void; children: React.ReactNode }) {
    useEffect(() => {
        const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [onClose]);
    return (
        <div className="fixed inset-0 z-50 bg-white flex flex-col" role="dialog" aria-modal="true" aria-label={title}>
            <header className="shrink-0 px-4 py-2.5 border-b border-gray-200 flex items-center gap-2">
                <div className="flex-1 min-w-0">
                    <p className="text-sm font-semibold text-gray-900 truncate">{title}</p>
                    <p className="text-[11px] text-gray-500">{subtitle}</p>
                </div>
                {tools}
                <button type="button" className={iconBtn} onClick={onClose} title="Fermer (Échap)" aria-label="Fermer le plein écran"><X className="w-4 h-4" /></button>
            </header>
            <div className="flex-1 flex min-h-0">{children}</div>
        </div>
    );
}

function StepDetail({ row, enrichment }: { row: Table1Row; enrichment?: TaskEnrichment }) {
    const e = enrichment || ({} as TaskEnrichment);
    return (
        <div className="space-y-3 text-sm">
            <div>
                <p className="font-semibold text-gray-900">{row.étape}</p>
                <p className="text-xs text-gray-500">{row.acteur}{row.département && row.département !== row.acteur ? ` (${row.département})` : ''}</p>
            </div>
            <ToolChips names={splitToolNames(row.outil)} max={4} />
            <Fold label="Description" text={e.descriptif} open />
            <Fold label="Déclencheur" text={e.declencheur} />
            {row.condition && <Fold label="Condition" text={row.condition} />}
            <Fold label="Écrans" count={e.ecrans?.length}>
                {e.ecrans?.length ? <StepScreensPicker toolName={row.outil} value={e.ecrans} readOnly /> : null}
            </Fold>
        </div>
    );
}

/** Rubrique du détail, pliable ; vide = « Non renseigné », sans pli. */
function Fold({ label, text, count, open: initial = false, children }: { label: string; text?: string; count?: number; open?: boolean; children?: React.ReactNode }) {
    const [open, setOpen] = useState(initial);
    const body = children ?? (text ? <p className="whitespace-pre-line text-gray-700 text-xs leading-relaxed">{text}</p> : null);
    if (!body) return (
        <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">{label}</p>
            <p className="text-xs text-gray-400 italic">Non renseigné</p>
        </div>
    );
    return (
        <div>
            <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
                className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-gray-500 hover:text-gray-900">
                <ChevronDown className={`w-3 h-3 transition-transform ${open ? '' : '-rotate-90'}`} />{label}{count ? ` (${count})` : ''}
            </button>
            {open ? <div className="mt-1">{body}</div> : text ? <p className="mt-0.5 text-xs text-gray-500 truncate">{text}</p> : null}
        </div>
    );
}

/** Échanges de l'applicatif avec les autres, déduits des procédures : même étape, passage de l'un à l'autre. */
function ExchangesPanel({ tool, sources, colorOf: dot }: { tool: string; sources: Source[]; colorOf: (name: string) => string }) {
    const exchanges = useMemo(() => toolExchanges(sources, tool), [sources, tool]);
    const [open, setOpen] = useState(true);
    const [detail, setDetail] = useState<string | null>(null);
    const [all, setAll] = useState(false);
    if (!exchanges.length) return null;
    const shown = all ? exchanges : exchanges.slice(0, 6);
    return (
        <section className="bg-white border border-gray-200 rounded-xl overflow-hidden" aria-label="Échanges avec les autres applicatifs">
            <button type="button" onClick={() => setOpen(o => !o)} aria-expanded={open}
                className={`w-full px-4 py-2.5 flex items-center gap-2 text-left hover:bg-gray-50 ${open ? 'border-b border-gray-100' : ''}`}>
                <ChevronDown className={`w-4 h-4 text-gray-400 transition-transform ${open ? '' : '-rotate-90'}`} />
                <span className="text-sm font-semibold text-gray-900">Échanges avec les autres applicatifs</span>
                <span className="text-xs text-gray-500">{plural(exchanges.length, 'applicatif')}, déduits de l&apos;enchaînement des étapes</span>
            </button>
            {open && (
                <table className="w-full text-xs">
                    <thead>
                        <tr className="text-gray-500 text-left">
                            <th className="px-4 py-2 font-medium">Applicatif</th>
                            <th className="px-3 py-2 font-medium text-center" title="Étapes qui portent les deux applicatifs">Même étape</th>
                            <th className="px-3 py-2 font-medium text-center" title={`Une étape ${tool}, puis une étape de l'autre applicatif`}>{tool} puis lui</th>
                            <th className="px-3 py-2 font-medium text-center" title={`Une étape de l'autre applicatif, puis une étape ${tool}`}>Lui puis {tool}</th>
                            <th className="px-3 py-2 font-medium text-center">Procédures</th>
                        </tr>
                    </thead>
                    <tbody>
                        {shown.map(e => {
                            const on = detail === e.name;
                            return (
                                <Fragment key={e.name}>
                                    <tr onClick={() => setDetail(on ? null : e.name)} aria-expanded={on}
                                        className={`cursor-pointer border-t border-gray-100 ${on ? 'bg-[#EEF7F8]' : 'hover:bg-gray-50'}`}>
                                        <td className="px-4 py-2">
                                            <span className="flex items-center gap-2 font-medium text-gray-900">
                                                <ChevronDown className={`w-3.5 h-3.5 text-gray-400 transition-transform ${on ? '' : '-rotate-90'}`} />
                                                <span className="w-2 h-2 rounded-full" style={{ backgroundColor: dot(e.name) }} />{e.name}
                                            </span>
                                        </td>
                                        <Num n={e.together.length} /><Num n={e.outgoing.length} /><Num n={e.incoming.length} /><Num n={e.procedures} />
                                    </tr>
                                    {on && (
                                        <tr className="bg-[#F7FBFC]">
                                            <td colSpan={5} className="px-10 py-3 space-y-3">
                                                <ExchangeList title="Sur la même étape" steps={e.together} />
                                                <ExchangeList title={`${tool} puis ${e.name}`} steps={e.outgoing} />
                                                <ExchangeList title={`${e.name} puis ${tool}`} steps={e.incoming} />
                                            </td>
                                        </tr>
                                    )}
                                </Fragment>
                            );
                        })}
                    </tbody>
                </table>
            )}
            {open && exchanges.length > 6 && (
                <button type="button" onClick={() => setAll(a => !a)} className="w-full py-2 text-xs text-[#0B6E80] hover:bg-gray-50 border-t border-gray-100">
                    {all ? 'Afficher moins' : `Afficher les ${exchanges.length} applicatifs`}
                </button>
            )}
        </section>
    );
}

const Num = ({ n }: { n: number }) => <td className={`px-3 py-2 text-center tabular-nums ${n ? 'text-gray-800' : 'text-gray-300'}`}>{n}</td>;

function ExchangeList({ title, steps }: { title: string; steps: ExchangeStep[] }) {
    if (!steps.length) return null;
    const byProc = new Map<string, ExchangeStep[]>();
    for (const s of steps) byProc.set(s.procTitle, [...(byProc.get(s.procTitle) ?? []), s]);
    return (
        <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-gray-500 mb-1">{title} ({steps.length})</p>
            <ul className="space-y-1">
                {[...byProc].map(([proc, list]) => (
                    <li key={proc} className="text-gray-700">
                        <span className="font-medium text-gray-900">{proc}</span>
                        <span className="text-gray-500"> : </span>
                        {list.map((s, i) => <span key={i}>{i ? ' ; ' : ''}{s.to ? <>« {s.from} », puis « {s.to} »</> : <>« {s.from} »</>}</span>)}
                    </li>
                ))}
            </ul>
        </div>
    );
}
