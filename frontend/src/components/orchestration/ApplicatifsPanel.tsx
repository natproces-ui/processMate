'use client';

// Analyse > Applicatifs : le bout en bout d'un applicatif. À gauche les applicatifs ; à droite, pour celui choisi,
// chaque procédure qui l'utilise avec son sous-logigramme (seulement ses étapes à lui, dans leur ordre) ou la
// procédure complète avec ses étapes en évidence. Un clic sur une étape montre son détail (description,
// déclencheur, écrans) ; les règles de gestion qui citent l'applicatif sont sous chaque procédure.
// Le dossier de l'applicatif se télécharge en Word (avec les sous-logigrammes) ou en Excel.

import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertCircle, ChevronDown, Download, ExternalLink, Loader2, RefreshCw, Search, Server, Settings2 } from 'lucide-react';
import { useProceduresStore } from '@/store/proceduresStore';
import { orchestrationApi, type Procedure } from '@/lib/orchestrationApi';
import { toolsApi, normToolName, splitToolNames, type Tool } from '@/lib/toolsApi';
import { useToolRenamed } from '@/lib/toolRename';
import { editorHref } from '@/lib/procedureViews';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { rulesCiting, toolSteps, toolSubWorkflow, SUB_START, SUB_END } from '@/logic/toolSubWorkflow';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';
import StepLinkedDiagram from '@/components/shared/StepLinkedDiagram';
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

    const q = search.trim().toLocaleLowerCase('fr');
    const shown = usages.filter(u => !q || u.name.toLocaleLowerCase('fr').includes(q));

    if (loading && procedures.length === 0) return (
        <div className="flex items-center justify-center h-64 text-gray-400 text-sm"><RefreshCw className="w-5 h-5 animate-spin mr-2" />Chargement des procédures…</div>
    );
    if (error) return (
        <div className="m-6 bg-red-50 border border-red-200 rounded-xl p-4 flex items-center gap-2 text-sm text-red-700"><AlertCircle className="w-4 h-4" />{error}</div>
    );

    return (
        <div className="h-full flex min-h-0 bg-gray-50">
            {/* Applicatifs */}
            <aside className="w-72 shrink-0 border-r border-gray-200 bg-white flex flex-col min-h-0">
                <div className="p-3 border-b border-gray-100 space-y-2">
                    <div className="flex items-center justify-between">
                        <h2 className="text-sm font-bold text-gray-900">Applicatifs <span className="text-gray-400 font-normal">({usages.length})</span></h2>
                        <VersionSwitch value={version} onChange={setVersion} />
                    </div>
                    <div className="relative">
                        <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                        <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Rechercher un applicatif"
                            className="w-full pl-8 pr-2 py-1.5 text-sm border border-gray-200 rounded-lg" />
                    </div>
                </div>
                <ul className="flex-1 overflow-y-auto" aria-label="Applicatifs">
                    {tobeLoading && <li className="px-4 py-3 text-xs text-gray-400 flex items-center gap-2"><Loader2 className="w-3.5 h-3.5 animate-spin" />Chargement des TO BE…</li>}
                    {shown.map(u => {
                        const on = current?.key === u.key;
                        return (
                            <li key={u.key}>
                                <button type="button" onClick={() => { setSelected(u.name); setView('bout'); }} aria-current={on || undefined}
                                    className={`w-full text-left px-4 py-2.5 border-l-[3px] flex items-center gap-2.5 ${on ? 'border-[#0B6E80] bg-[#0B6E80]/[0.06]' : 'border-transparent hover:bg-gray-50'}`}>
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
            </aside>

            {/* Bout en bout de l'applicatif choisi */}
            <main className="flex-1 min-w-0 overflow-y-auto">
                <div className="px-6 pt-4 flex">
                    <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5 text-xs font-medium" role="tablist" aria-label="Vue">
                        {([['bout', 'Par applicatif'], ['matrice', 'Matrice']] as const).map(([v, l]) => (
                            <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                                className={`px-3 py-1 rounded-md ${view === v ? 'bg-[#0B6E80] text-white' : 'text-gray-600 hover:text-gray-900'}`}>{l}</button>
                        ))}
                    </div>
                </div>
                {view === 'matrice'
                    ? <div className="px-6 pb-6 pt-4"><ApplicatifsMatrice sources={sources} tools={shown.map(u => ({ ...u, color: colorOf(u) }))}
                        onSelect={n => { setSelected(n); setView('bout'); }} /></div>
                    : current
                    ? <ToolEndToEnd key={current.key + version} usage={current} version={version} sources={sources} />
                    : <div className="h-64 flex flex-col items-center justify-center text-gray-400 text-sm"><Server className="w-8 h-8 mb-2 opacity-30" />Choisissez un applicatif.</div>}
            </main>
        </div>
    );
}

function VersionSwitch({ value, onChange }: { value: Version; onChange: (v: Version) => void }) {
    return (
        <div className="inline-flex rounded-lg border border-gray-200 p-0.5 text-[11px] font-semibold" role="group" aria-label="Version">
            {(['asis', 'tobe'] as const).map(v => (
                <button key={v} type="button" onClick={() => onChange(v)} aria-pressed={value === v}
                    className={`px-2 py-0.5 rounded-md ${value === v ? 'bg-[#0B6E80] text-white' : 'text-gray-500 hover:text-gray-800'}`}>
                    {v === 'asis' ? 'AS IS' : 'TO BE'}
                </button>
            ))}
        </div>
    );
}

function ToolEndToEnd({ usage, version, sources }: { usage: Usage; version: Version; sources: Source[] }) {
    const [mode, setMode] = useState<Mode>('sous');
    const [filter, setFilter] = useState('');
    const [fiche, setFiche] = useState(false);
    const [menu, setMenu] = useState(false);
    const [exporting, setExporting] = useState<string | null>(null);
    const [exportError, setExportError] = useState<string | null>(null);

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
        <div className="px-6 pb-6 pt-4 space-y-4">
            <header className="flex items-start gap-4 flex-wrap">
                <div className="flex-1 min-w-0">
                    <h2 className="text-lg font-bold text-gray-900 flex items-center gap-2">
                        <span className="w-3 h-3 rounded-full" style={{ backgroundColor: colorOf(usage) }} />{usage.name}
                    </h2>
                    <p className="text-xs text-gray-500">{label}, {plural(concerned.length, 'procédure')}, {plural(usage.steps, 'étape')}. Les autres applicatifs d&apos;une étape sont indiqués sous elle.</p>
                </div>
                <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5 text-xs font-medium" role="group" aria-label="Affichage">
                    {([['sous', 'Ses étapes'], ['complet', 'Procédures complètes']] as const).map(([m, l]) => (
                        <button key={m} type="button" onClick={() => setMode(m)} aria-pressed={mode === m}
                            className={`px-2.5 py-1 rounded-md ${mode === m ? 'bg-gray-900 text-white' : 'text-gray-600 hover:text-gray-900'}`}>{l}</button>
                    ))}
                </div>
                <button type="button" onClick={() => setFiche(true)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-700 bg-white border border-gray-200 rounded-lg hover:bg-gray-50">
                    <Settings2 className="w-3.5 h-3.5" />Fiche applicatif
                </button>
                <div className="relative">
                    <button type="button" onClick={() => setMenu(m => !m)} disabled={!!exporting || !concerned.length}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-60">
                        {exporting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
                        {exporting ?? 'Télécharger le dossier'}<ChevronDown className="w-3 h-3" />
                    </button>
                    {menu && (
                        <div className="absolute right-0 mt-1 w-72 bg-white border border-gray-200 rounded-lg shadow-lg z-20 py-1">
                            <button type="button" onClick={() => exportAs('word')} className="w-full text-left px-3 py-2 hover:bg-gray-50">
                                <span className="block text-sm text-gray-800">Dossier Word</span>
                                <span className="block text-[11px] text-gray-500">Sous-logigrammes, étapes détaillées, règles de gestion</span>
                            </button>
                            <button type="button" onClick={() => exportAs('xlsx')} className="w-full text-left px-3 py-2 hover:bg-gray-50">
                                <span className="block text-sm text-gray-800">Dossier Excel</span>
                                <span className="block text-[11px] text-gray-500">Synthèse, étapes, règles de gestion, une feuille chacune</span>
                            </button>
                        </div>
                    )}
                </div>
            </header>
            {exportError && <p className="text-sm text-red-700 flex items-center gap-1.5"><AlertCircle className="w-4 h-4" />{exportError}</p>}

            {concerned.length > 4 && (
                <div className="relative max-w-sm">
                    <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input value={filter} onChange={e => setFilter(e.target.value)} placeholder="Filtrer les procédures"
                        className="w-full pl-8 pr-2 py-1.5 text-sm border border-gray-200 rounded-lg bg-white" />
                </div>
            )}

            <div className="space-y-4">
                {listed.map(s => <ProcedureCard key={s.id} source={s} tool={usage.name} mode={mode} />)}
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
function WhenVisible({ height, children }: { height: number; children: React.ReactNode }) {
    const ref = useRef<HTMLDivElement>(null);
    const [seen, setSeen] = useState(false);
    useEffect(() => {
        const el = ref.current;
        if (!el || seen) return;
        const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setSeen(true); io.disconnect(); } }, { rootMargin: '400px' });
        io.observe(el);
        return () => io.disconnect();
    }, [seen]);
    return <div ref={ref} style={{ height }}>{seen ? children : null}</div>;
}

function ProcedureCard({ source, tool, mode }: { source: Source; tool: string; mode: Mode }) {
    const router = useRouter();
    const [step, setStep] = useState<string | null>(null);
    const [rulesOpen, setRulesOpen] = useState(false);
    const steps = useMemo(() => toolSteps(source.rows, tool), [source.rows, tool]);
    const sub = useMemo(() => toolSubWorkflow(source.rows, tool), [source.rows, tool]);
    const xml = useMemo(() => {
        try { return mode === 'sous' ? generateBPMNSimple(sub, source.title) : (String(source.enrichments.__bpmn_xml__ || '') || generateBPMNSimple(source.rows, source.title)); }
        catch { return ''; }
    }, [mode, sub, source]);
    const rules = useMemo(() => rulesCiting((source.metadata || {}).regles_gestion, tool), [source.metadata, tool]);
    const actors = [...new Set(steps.map(r => r.acteur).filter(Boolean))];
    const row = step ? source.rows.find(r => String(r.id) === step) : null;
    const height = diagramHeight(xml, mode === 'sous' ? 720 : 560);

    return (
        <section className="bg-white border border-gray-200 rounded-xl overflow-hidden" aria-label={source.title}>
            <header className="px-4 py-2.5 border-b border-gray-100 flex items-center gap-3">
                <div className="flex-1 min-w-0">
                    <h3 className="text-sm font-semibold text-gray-900 truncate">{source.ref && <span className="text-gray-400 font-medium mr-1.5">{source.ref}</span>}{source.title}</h3>
                    <p className="text-[11px] text-gray-500 truncate">{plural(steps.length, 'étape')}{actors.length ? `, ${actors.join(', ')}` : ''}</p>
                </div>
                <button type="button" onClick={() => router.push(editorHref(source.procId))}
                    className="inline-flex items-center gap-1 text-xs text-gray-500 hover:text-[#0B6E80]" title="Ouvrir la procédure dans l’éditeur">
                    <ExternalLink className="w-3.5 h-3.5" />Ouvrir
                </button>
            </header>
            <div className="flex min-h-0">
                <div className="flex-1 min-w-0 bg-gray-50/40">
                    <WhenVisible height={height}>
                        {xml ? <StepLinkedDiagram xml={xml} selectedIds={step ? [step] : []} emphasisIds={mode === 'complet' ? steps.map(r => String(r.id)) : []}
                            onSelect={id => setStep(id && id !== SUB_START && id !== SUB_END && source.rows.some(r => String(r.id) === id) ? id : null)} />
                            : <p className="p-6 text-sm text-gray-400">Logigramme indisponible.</p>}
                    </WhenVisible>
                </div>
                <aside className="w-80 shrink-0 border-l border-gray-100 p-4 overflow-y-auto" style={{ maxHeight: height }}>
                    {row ? <StepDetail row={row} enrichment={source.enrichments[String(row.id)]} tool={tool} />
                        : <p className="text-xs text-gray-400">Cliquez une étape du logigramme pour voir sa description, son déclencheur et ses écrans.</p>}
                </aside>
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
        </section>
    );
}

function StepDetail({ row, enrichment, tool }: { row: Table1Row; enrichment?: TaskEnrichment; tool: string }) {
    const e = enrichment || ({} as TaskEnrichment);
    return (
        <div className="space-y-3 text-sm">
            <div>
                <p className="text-[11px] text-gray-400">Étape {row.id}</p>
                <p className="font-semibold text-gray-900">{row.étape}</p>
                <p className="text-xs text-gray-500">{row.acteur}{row.département && row.département !== row.acteur ? ` (${row.département})` : ''}</p>
            </div>
            <ToolChips names={splitToolNames(row.outil)} max={4} />
            <Field label="Description">{e.descriptif ? <p className="whitespace-pre-line text-gray-700 text-xs leading-relaxed">{e.descriptif}</p> : null}</Field>
            <Field label="Déclencheur">{e.declencheur ? <p className="text-xs text-gray-700">{e.declencheur}</p> : null}</Field>
            {row.condition && <Field label="Condition"><p className="text-xs text-gray-700">{row.condition}</p></Field>}
            <Field label="Écrans">{e.ecrans?.length ? <StepScreensPicker toolName={row.outil} value={e.ecrans} readOnly /> : null}</Field>
            <p className="text-[11px] text-gray-400">Les autres étapes de {tool} sont dans le même logigramme.</p>
        </div>
    );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
    return (
        <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-gray-400 mb-0.5">{label}</p>
            {children ?? <p className="text-xs text-gray-400 italic">Non renseigné</p>}
        </div>
    );
}
