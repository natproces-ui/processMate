'use client';

// components/orchestration/ToolDetailPanel.tsx
//
// "Fiche outil" — gère écrans, champs (avec extraction IA) et codes d'un outil du
// référentiel. Voir referentiel-outils.md, Prompt 5 : c'était la pièce manquante
// (les endpoints existaient déjà côté toolsApi.ts, mais aucun écran pour les utiliser).
// Ouverte comme modale depuis trois endroits : ApplicatifsPanel (niveau outil),
// ProcessTable (niveau tableau), ProcedureEditor > Outils (niveau procédure).

import { useEffect, useState } from 'react';
import {
    X, Plus, Trash2, Sparkles, Loader2, Upload, Monitor,
    AlertCircle, Check, Hash, ClipboardList, Database, Pencil, GitMerge, Info, BookOpen,
} from 'lucide-react';
import {
    toolsApi, type ToolDetail, type ToolScreen, type ToolCode,
    type ToolFieldType, type ToolCodeType, type ExtractedField,
    type ToolRuleType, type ToolDataNature,
    type ToolBusinessRule, type ToolDataEntity, type ScreenUsage, type Tool, type ToolUsage, splitToolNames,
    type ToolIdentity, LIFECYCLE_LABELS, CRITICALITY_LABELS,
} from '@/lib/toolsApi';
import NextLink from 'next/link';
import ReportToolIssueButton from '@/components/shared/ReportToolIssueButton';
import { useAuth } from '@/context/AuthContext';
import { announceToolRenamed } from '@/lib/toolRename';

interface ToolDetailPanelProps {
    toolName: string;
    onClose: () => void;
}

const FIELD_TYPES: ToolFieldType[] = ['texte', 'nombre', 'date', 'liste', 'case', 'fichier', 'affichage'];
const CODE_TYPES: { value: ToolCodeType; label: string }[] = [
    { value: 'transaction', label: 'Transaction' },
    { value: 'produit', label: 'Produit / référence' },
    { value: 'erreur', label: 'Erreur / retour' },
    { value: 'informatique', label: 'Code informatique' },
];
const RULE_TYPES: { value: ToolRuleType; label: string }[] = [
    { value: 'validation', label: 'Validation' },
    { value: 'calcul', label: 'Calcul' },
    { value: 'controle', label: 'Contrôle' },
    { value: 'autre', label: 'Autre' },
];
const DATA_NATURES: { value: ToolDataNature; label: string }[] = [
    { value: 'entree', label: 'Entrée' },
    { value: 'sortie', label: 'Sortie' },
    { value: 'reference', label: 'Référence' },
];

/** Une étape peut citer plusieurs applicatifs (« DOCKFLOW, E-trade ») : un onglet par applicatif. */
export default function ToolDetailPanel({ toolName, onClose }: ToolDetailPanelProps) {
    const names = splitToolNames(toolName);
    const [current, setCurrent] = useState(names[0] ?? toolName);
    useEffect(() => { setCurrent(splitToolNames(toolName)[0] ?? toolName); }, [toolName]);
    const switcher = names.length > 1 ? (
        <div className="flex flex-wrap gap-1 mt-2" role="tablist" aria-label="Applicatifs de l'étape">
            {names.map(n => (
                <button key={n} type="button" role="tab" aria-selected={n === current} onClick={() => setCurrent(n)}
                    className={`px-2 py-0.5 rounded-md text-xs font-medium ${n === current ? 'bg-[#0B6E80] text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>
                    {n}
                </button>
            ))}
        </div>
    ) : null;
    return <OneToolPanel key={current} toolName={current} onClose={onClose} switcher={switcher} />;
}

function OneToolPanel({ toolName, onClose, switcher }: ToolDetailPanelProps & { switcher: React.ReactNode }) {
    const { access } = useAuth();
    const editable = !access?.read_only;
    /** renommer, fusionner, supprimer : touche toutes les procédures, réservé au pilotage (admin, pilote) */
    const steward = !!access?.can_manage_campaigns;
    const [toolId, setToolId] = useState<string | null>(null);
    const [detail, setDetail] = useState<ToolDetail | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    /** le nom n'est pas au référentiel : on le dit, sans le créer en ouvrant la fiche */
    const [missing, setMissing] = useState(false);
    const [adding, setAdding] = useState(false);
    const name = detail?.tool.name ?? toolName;

    const load = async (id: string) => {
        setLoading(true);
        try {
            const res = await toolsApi.getDetail(id);
            setDetail(res);
            setError(null);
        } catch (e: any) {
            setError(e.message || 'Erreur de chargement');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        let cancelled = false;
        (async () => {
            try {
                // Consulter ne crée rien : un nom absent du référentiel (saisi avant lui, ou variante) est signalé
                const tool = await toolsApi.findByName(toolName);
                if (cancelled) return;
                if (!tool) { setMissing(true); setLoading(false); return; }
                setToolId(tool.id);
                await load(tool.id);
            } catch (e: any) {
                if (!cancelled) { setError(e.message || 'Référentiel indisponible'); setLoading(false); }
            }
        })();
        return () => { cancelled = true; };
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [toolName]);

    const addToReferential = async () => {
        setAdding(true);
        try {
            const res = await toolsApi.createOrGet(toolName);
            setMissing(false); setToolId(res.tool.id);
            await load(res.tool.id);
        } catch (e: any) {
            setError(e.message || 'Ajout impossible');
        } finally {
            setAdding(false);
        }
    };

    return (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
            <div className="bg-white w-full max-w-3xl max-h-[90vh] rounded-xl shadow-xl overflow-hidden flex flex-col">
                <div className="px-5 py-4 border-b border-gray-200 flex items-center justify-between shrink-0">
                    <div className="min-w-0">
                        <p className="text-[11px] font-bold uppercase tracking-wider text-gray-400">Fiche applicatif</p>
                        <h3 className="font-bold text-gray-900 text-lg truncate">{name}</h3>
                        {switcher}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                        {editable && toolId && (
                            <NextLink href={`/orchestration?tab=specifications&applicatif=${encodeURIComponent(toolId)}`} onClick={onClose}
                                title="Spécification fonctionnelle de l'applicatif, tirée de cette fiche et des procédures qui l'utilisent"
                                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium border border-[#0B6E80] text-[#0B6E80] rounded-lg hover:bg-[#0B6E80]/5">
                                <BookOpen className="w-3.5 h-3.5" />Spécifier
                            </NextLink>
                        )}
                        <ReportToolIssueButton toolName={name} />
                        <button type="button" onClick={onClose} className="p-1.5 hover:bg-gray-100 rounded-lg" title="Fermer">
                            <X className="w-4 h-4 text-gray-500" />
                        </button>
                    </div>
                </div>

                {steward && detail && toolId && (
                    <ToolStewardBar tool={detail.tool}
                        onRenamed={async tool => { await load(tool.id); }}
                        onGone={onClose} />
                )}

                <div className="flex-1 overflow-y-auto p-5 space-y-6">
                    {loading && (
                        <div className="flex items-center justify-center py-12 text-gray-400">
                            <Loader2 className="w-5 h-5 animate-spin mr-2" />Chargement…
                        </div>
                    )}
                    {error && (
                        <div className="bg-red-50 border border-red-200 rounded-lg p-3 flex items-center gap-2 text-sm text-red-700">
                            <AlertCircle className="w-4 h-4 shrink-0" />{error}
                        </div>
                    )}
                    {missing && (
                        <div className="border border-gray-200 rounded-lg p-4 text-sm text-gray-600 space-y-3">
                            <p>« {toolName} » n&apos;est pas au référentiel d&apos;applicatifs. Une étape le cite, mais il n&apos;a ni écrans, ni codes, ni règles.</p>
                            <p className="text-xs text-gray-500">Si c&apos;est une autre écriture d&apos;un applicatif déjà connu, choisissez plutôt celui-ci sur l&apos;étape.</p>
                            {editable && (
                                <button type="button" onClick={addToReferential} disabled={adding}
                                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                                    {adding ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Plus className="w-3.5 h-3.5" />}
                                    L&apos;ajouter au référentiel
                                </button>
                            )}
                        </div>
                    )}

                    {detail && toolId && (
                        <>
                            <IdentitySection tool={detail.tool} editable={editable} onSaved={tool => setDetail({ ...detail, tool: { ...detail.tool, ...tool } })} />
                            <ScreensSection toolId={toolId} screens={detail.screens} onReload={() => load(toolId)} />
                            <CodesSection toolId={toolId} codes={detail.codes} onReload={() => load(toolId)} />
                            <RulesSection toolId={toolId} rules={detail.business_rules} onReload={() => load(toolId)} />
                            <DataEntitiesSection toolId={toolId} entities={detail.data_entities} onReload={() => load(toolId)} />
                        </>
                    )}
                </div>
            </div>
        </div>
    );
}

// ─── Gérer le référentiel : renommer, fusionner, supprimer ──────
// Le nom est réécrit dans toutes les procédures côté serveur ; les éditeurs ouverts sont prévenus.

type StewardMode = null | 'rename' | 'merge' | 'delete';

function ToolStewardBar({ tool, onRenamed, onGone }: {
    tool: Tool; onRenamed: (tool: Tool) => void | Promise<void>; onGone: () => void;
}) {
    const [mode, setMode] = useState<StewardMode>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [newName, setNewName] = useState(tool.name);
    const [others, setOthers] = useState<Tool[] | null>(null);
    const [intoId, setIntoId] = useState('');
    const [usages, setUsages] = useState<ToolUsage[] | null>(null);

    const open = (m: StewardMode) => {
        setMode(m); setError(null); setNotice(null);
        if (m === 'rename') setNewName(tool.name);
        if (m === 'merge' && !others) {
            toolsApi.search('', 500)
                .then(r => setOthers(r.tools.filter(t => t.id !== tool.id)))
                .catch(e => setError(e.message || 'Référentiel indisponible'));
        }
        if (m === 'delete') {
            setUsages(null);
            toolsApi.usages(tool.id).then(r => setUsages(r.usages)).catch(e => setError(e.message || 'Usages indisponibles'));
        }
    };
    const procs = (n: number) => `${n} procédure${n > 1 ? 's' : ''}`;

    const run = async (fn: () => Promise<void>) => {
        setBusy(true); setError(null);
        try { await fn(); } catch (e: any) { setError(e.message || 'Opération impossible'); } finally { setBusy(false); }
    };
    const rename = () => run(async () => {
        const res = await toolsApi.rename(tool.id, newName);
        announceToolRenamed({ olds: [tool.name], name: res.tool.name });
        setMode(null);
        setNotice(res.procedures_updated ? `Renommé, et mis à jour dans ${procs(res.procedures_updated)}.` : 'Renommé.');
        await onRenamed(res.tool);
    });
    const merge = () => run(async () => {
        const res = await toolsApi.merge(tool.id, intoId);
        announceToolRenamed({ olds: [tool.name], name: res.tool.name });
        onGone();
    });
    const remove = () => run(async () => {
        await toolsApi.remove(tool.id);
        onGone();
    });

    const tab = (m: Exclude<StewardMode, null>, label: string, Icon: typeof Pencil) => (
        <button type="button" onClick={() => open(mode === m ? null : m)}
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium ${mode === m ? 'bg-[#0B6E80]/10 text-[#0B6E80]' : 'text-gray-500 hover:text-gray-800 hover:bg-gray-100'}`}>
            <Icon className="w-3.5 h-3.5" />{label}
        </button>
    );
    const into = others?.find(t => t.id === intoId);

    return (
        <div className="px-5 py-2 border-b border-gray-100 bg-gray-50/60 shrink-0 space-y-2">
            <div className="flex items-center gap-1">
                <span className="text-[11px] text-gray-400 mr-1">Référentiel</span>
                {tab('rename', 'Renommer', Pencil)}
                {tab('merge', 'Fusionner avec…', GitMerge)}
                {tab('delete', 'Supprimer', Trash2)}
                {notice && <span className="ml-auto text-xs text-[#0B6E80] flex items-center gap-1"><Check className="w-3.5 h-3.5" />{notice}</span>}
            </div>

            {mode === 'rename' && (
                <div className="space-y-2 pb-1">
                    <div className="flex items-center gap-2">
                        <input value={newName} onChange={e => setNewName(e.target.value)} autoFocus aria-label="Nouveau nom"
                            onKeyDown={e => { if (e.key === 'Enter' && newName.trim() && newName.trim() !== tool.name) void rename(); }}
                            className="flex-1 px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                        <button type="button" onClick={rename} disabled={busy || !newName.trim() || newName.trim() === tool.name}
                            className="px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                            {busy ? 'Renommage…' : 'Renommer'}
                        </button>
                    </div>
                    <p className="text-xs text-gray-500">Le nouveau nom remplace l&apos;ancien dans toutes les étapes et tous les logigrammes qui l&apos;utilisent.</p>
                </div>
            )}

            {mode === 'merge' && (
                <div className="space-y-2 pb-1">
                    <div className="flex items-center gap-2">
                        <select value={intoId} onChange={e => setIntoId(e.target.value)} aria-label="Applicatif à garder"
                            className="flex-1 px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg bg-white">
                            <option value="">{others ? 'Choisir l’applicatif à garder' : 'Chargement…'}</option>
                            {others?.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
                        </select>
                        <button type="button" onClick={merge} disabled={busy || !intoId}
                            className="px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                            {busy ? 'Fusion…' : 'Fusionner'}
                        </button>
                    </div>
                    <p className="text-xs text-gray-500">
                        {into
                            ? <>Les écrans, codes, règles et données de « {tool.name} » passent à « {into.name} ». Les étapes qui utilisent « {tool.name} » prennent le nom « {into.name} », puis « {tool.name} » quitte le référentiel.</>
                            : <>Pour un doublon : tout ce que porte « {tool.name} » passe à l&apos;applicatif gardé, et les étapes suivent.</>}
                    </p>
                </div>
            )}

            {mode === 'delete' && (
                <div className="space-y-2 pb-1 text-xs">
                    {!usages && !error && <p className="text-gray-400 flex items-center gap-1.5"><Loader2 className="w-3.5 h-3.5 animate-spin" />Recherche des étapes qui l&apos;utilisent…</p>}
                    {usages && usages.length > 0 && (
                        <>
                            <p className="text-gray-700">« {tool.name} » est utilisé par {procs(usages.length)}. Changez l&apos;applicatif de ces étapes, ou fusionnez-le avec un autre.</p>
                            <ul className="space-y-0.5 text-gray-500 max-h-32 overflow-y-auto">
                                {usages.map(u => (
                                    <li key={u.workflow_id} className="truncate">
                                        {u.procedure_title || 'Procédure sans titre'}{u.tobe ? ' (TO BE)' : ''} : {u.steps.map(s => `${s.id}. ${s.name || 'Étape sans nom'}`).join(', ')}
                                    </li>
                                ))}
                            </ul>
                        </>
                    )}
                    {usages && usages.length === 0 && (
                        <div className="flex items-center gap-2">
                            <p className="flex-1 text-gray-700">Aucune procédure ne l&apos;utilise. Ses écrans, codes, règles et données seront supprimés avec lui.</p>
                            <button type="button" onClick={remove} disabled={busy}
                                className="px-3 py-1.5 font-semibold text-white bg-red-600 hover:bg-red-700 rounded-lg disabled:opacity-50">
                                {busy ? 'Suppression…' : `Supprimer « ${tool.name} »`}
                            </button>
                        </div>
                    )}
                </div>
            )}

            {error && (
                <p className="text-xs text-red-700 flex items-center gap-1.5 pb-1"><AlertCircle className="w-3.5 h-3.5 shrink-0" />{error}</p>
            )}
        </div>
    );
}

// ─── Identité ───────────────────────────────────────────────────
// Ce qu'on demande d'abord à un référentiel applicatif : à quoi il sert, qui en répond, où il en est, ce qu'il pèse.
// Champs modifiables directement, un seul Enregistrer quand quelque chose a changé.

type IdentityKey = keyof ToolIdentity;
const IDENTITY_KEYS: IdentityKey[] = ['description', 'vendor', 'business_owner', 'it_owner', 'lifecycle', 'criticality'];

function IdentitySection({ tool, editable, onSaved }: { tool: Tool; editable: boolean; onSaved: (tool: Tool) => void }) {
    const initial = () => Object.fromEntries(IDENTITY_KEYS.map(k => [k, tool[k] ?? ''])) as Record<IdentityKey, string>;
    const [form, setForm] = useState(initial);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [saved, setSaved] = useState(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
    useEffect(() => { setForm(initial()); setError(null); }, [tool.id]);
    // les colonnes n'existent qu'une fois le script SQL appliqué
    const installed = 'criticality' in tool;
    const changed = IDENTITY_KEYS.filter(k => form[k] !== (tool[k] ?? ''));
    const set = (k: IdentityKey, v: string) => { setForm(f => ({ ...f, [k]: v })); setSaved(false); };

    const save = async () => {
        setBusy(true); setError(null);
        try {
            const res = await toolsApi.updateIdentity(tool.id, Object.fromEntries(changed.map(k => [k, form[k]])));
            onSaved(res.tool); setForm(Object.fromEntries(IDENTITY_KEYS.map(k => [k, res.tool[k] ?? ''])) as Record<IdentityKey, string>);
            setSaved(true);
        } catch (e: any) {
            setError(e.message || 'Enregistrement impossible');
        } finally {
            setBusy(false);
        }
    };

    const input = 'w-full px-2.5 py-1.5 text-sm text-gray-900 border border-gray-200 rounded-lg bg-white focus:outline-none focus:border-[#0B6E80]';
    const label = 'block text-xs font-medium text-gray-600 mb-1';
    const text = (k: IdentityKey, title: string, placeholder: string) => (
        <label className="block">
            <span className={label}>{title}</span>
            {editable
                ? <input value={form[k]} onChange={e => set(k, e.target.value)} placeholder={placeholder} className={input} />
                : <span className="block text-sm text-gray-900 min-h-[1.5rem]">{form[k] || 'Non renseigné'}</span>}
        </label>
    );
    const choice = (k: IdentityKey, title: string, options: Record<string, string>) => (
        <label className="block">
            <span className={label}>{title}</span>
            {editable
                ? <select value={form[k]} onChange={e => set(k, e.target.value)} className={input}>
                    <option value="">Non renseigné</option>
                    {Object.entries(options).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                : <span className="block text-sm text-gray-900 min-h-[1.5rem]">{options[form[k]] || 'Non renseigné'}</span>}
        </label>
    );

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                    <Info className="w-4 h-4 text-gray-700" />Identité
                </h4>
                {saved && !changed.length && <span className="text-xs text-[#0B6E80] flex items-center gap-1"><Check className="w-3.5 h-3.5" />Enregistré</span>}
            </div>
            {!installed ? (
                <p className="text-xs text-gray-600 px-1">
                    Rôle, éditeur, responsables, cycle de vie et criticité seront disponibles une fois la base mise à jour
                    (script clinic/database/tools_identite.sql).
                </p>
            ) : (
                <>
                    <label className="block">
                        <span className={label}>Rôle de l&apos;applicatif</span>
                        {editable
                            ? <textarea value={form.description} onChange={e => set('description', e.target.value)} rows={2}
                                placeholder="Ce qu'il permet de faire, en une ou deux phrases"
                                className={`${input} resize-y`} />
                            : <span className="block text-sm text-gray-900">{form.description || 'Non renseigné'}</span>}
                    </label>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        {text('vendor', 'Éditeur', 'Éditeur ou fournisseur')}
                        {text('business_owner', 'Responsable métier', 'Direction ou personne')}
                        {text('it_owner', 'Responsable informatique', 'Équipe ou personne')}
                        {choice('lifecycle', 'Cycle de vie', LIFECYCLE_LABELS)}
                        {choice('criticality', 'Criticité', CRITICALITY_LABELS)}
                    </div>
                    {editable && changed.length > 0 && (
                        <div className="flex items-center justify-end gap-2">
                            <button type="button" onClick={() => { setForm(initial()); setError(null); }}
                                className="px-2.5 py-1.5 text-xs text-gray-600 hover:bg-gray-100 rounded-lg">Annuler</button>
                            <button type="button" onClick={save} disabled={busy}
                                className="px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                                {busy ? 'Enregistrement…' : 'Enregistrer'}
                            </button>
                        </div>
                    )}
                </>
            )}
            {error && <p className="text-xs text-red-700 flex items-center gap-1.5"><AlertCircle className="w-3.5 h-3.5 shrink-0" />{error}</p>}
        </div>
    );
}

// ─── Écrans ─────────────────────────────────────────────────────

function ScreensSection({ toolId, screens, onReload }: {
    toolId: string; screens: ToolScreen[]; onReload: () => void;
}) {
    const [adding, setAdding] = useState(false);
    const [name, setName] = useState('');
    const [description, setDescription] = useState('');
    const [file, setFile] = useState<File | null>(null);
    const [saving, setSaving] = useState(false);
    // Vue inverse écran → étapes (TaskEnrichment.ecrans). null = indisponible, on n'affiche rien.
    const [usages, setUsages] = useState<Record<string, ScreenUsage[]> | null>(null);

    useEffect(() => {
        let cancelled = false;
        toolsApi.getScreenUsages(toolId)
            .then(res => { if (!cancelled) setUsages(res.usages); })
            .catch(() => { if (!cancelled) setUsages(null); });
        return () => { cancelled = true; };
    }, [toolId, screens]);

    const submit = async () => {
        if (!name.trim()) return;
        setSaving(true);
        try {
            await toolsApi.addScreen(toolId, name.trim(), description.trim(), file ?? undefined);
            setName(''); setDescription(''); setFile(null); setAdding(false);
            onReload();
        } catch { /* laissé visible via l'absence de nouvel écran — pas de blocage silencieux */ }
        finally { setSaving(false); }
    };

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                    <Monitor className="w-4 h-4 text-gray-700" />Écrans ({screens.length})
                </h4>
                {!adding && (
                    <button type="button" onClick={() => setAdding(true)}
                        className="flex items-center gap-1 text-xs text-petrole hover:text-petrole/80 font-medium">
                        <Plus className="w-3.5 h-3.5" />Ajouter un écran
                    </button>
                )}
            </div>

            {adding && (
                <div className="bg-blue-50/50 border border-blue-200 rounded-lg p-3 space-y-2">
                    <input type="text" value={name} onChange={e => setName(e.target.value)}
                        placeholder="Nom de l'écran (ex : Saisie virement)"
                        className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" autoFocus />
                    <input type="text" value={description} onChange={e => setDescription(e.target.value)}
                        placeholder="Description (optionnel)"
                        className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                    <label className="flex items-center gap-2 text-xs text-gray-500 cursor-pointer">
                        <Upload className="w-3.5 h-3.5" />
                        {file ? file.name : 'Joindre une capture d\'écran (optionnel)'}
                        <input type="file" accept="image/*" className="hidden"
                            onChange={e => setFile(e.target.files?.[0] ?? null)} />
                    </label>
                    <div className="flex justify-end gap-2 pt-1">
                        <button type="button" onClick={() => { setAdding(false); setName(''); setDescription(''); setFile(null); }}
                            className="px-2.5 py-1 text-xs text-gray-500 hover:bg-gray-100 rounded-lg">Annuler</button>
                        <button type="button" onClick={submit} disabled={!name.trim() || saving}
                            className="px-2.5 py-1 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50">
                            {saving ? 'Ajout…' : 'Ajouter'}
                        </button>
                    </div>
                </div>
            )}

            {screens.length === 0 && !adding && (
                <p className="text-xs text-gray-400 italic px-1">Aucun écran renseigné pour cet applicatif.</p>
            )}

            <div className="space-y-3">
                {screens.map(screen => (
                    <ScreenCard key={screen.id} screen={screen} usages={usages?.[screen.id] ?? null} onReload={onReload} />
                ))}
            </div>
        </div>
    );
}

function ScreenCard({ screen, usages, onReload }: {
    screen: ToolScreen; usages: ScreenUsage[] | null; onReload: () => void;
}) {
    const [extracting, setExtracting] = useState(false);
    const [proposed, setProposed] = useState<ExtractedField[] | null>(null);
    const [extractError, setExtractError] = useState<string | null>(null);
    const [addingField, setAddingField] = useState(false);
    const [fieldName, setFieldName] = useState('');
    const [fieldType, setFieldType] = useState<ToolFieldType>('texte');
    const [fieldRequired, setFieldRequired] = useState(false);

    const [selectedProposed, setSelectedProposed] = useState<Set<number>>(new Set());
    const [addingSelection, setAddingSelection] = useState(false);

    const extract = async () => {
        setExtracting(true); setExtractError(null);
        try {
            const res = await toolsApi.extractFields(screen.id);
            setProposed(res.fields);
            setSelectedProposed(new Set(res.fields.map((_, i) => i))); // tout coché par défaut, à décocher au besoin
        } catch (e: any) {
            setExtractError(e.message || 'Extraction impossible');
        } finally {
            setExtracting(false);
        }
    };

    const toggleProposed = (i: number) => {
        setSelectedProposed(prev => {
            const next = new Set(prev);
            if (next.has(i)) next.delete(i); else next.add(i);
            return next;
        });
    };

    const addSelectedProposed = async () => {
        if (!proposed || selectedProposed.size === 0) return;
        setAddingSelection(true);
        try {
            const toAdd = proposed.filter((_, i) => selectedProposed.has(i));
            for (const f of toAdd) {
                await toolsApi.addField(screen.id, {
                    name: f.name, field_type: f.field_type, required: f.required, example_value: f.example_value,
                });
            }
            setProposed(prev => prev ? prev.filter((_, i) => !selectedProposed.has(i)) : prev);
            setSelectedProposed(new Set());
            onReload();
        } finally {
            setAddingSelection(false);
        }
    };

    const addManualField = async () => {
        if (!fieldName.trim()) return;
        await toolsApi.addField(screen.id, {
            name: fieldName.trim(), field_type: fieldType, required: fieldRequired, example_value: '',
        });
        setFieldName(''); setFieldType('texte'); setFieldRequired(false); setAddingField(false);
        onReload();
    };

    /** un écran choisi sur des étapes : on dit lesquelles avant de le supprimer (elles le perdraient) */
    const deleteScreen = () => {
        if (usages && usages.length > 0) {
            const list = usages.slice(0, 8).map(u => `${u.procedure_title || 'Procédure sans titre'}, étape ${u.step_id}. ${u.step_name || 'sans nom'}`).join('\n');
            const more = usages.length > 8 ? `\n(et ${usages.length - 8} autres)` : '';
            if (!window.confirm(`« ${screen.name} » est choisi sur ${usages.length} étape${usages.length > 1 ? 's' : ''} :\n${list}${more}\n\nCes étapes le perdront. Supprimer l'écran ?`)) return;
        }
        void toolsApi.deleteScreen(screen.id).then(onReload);
    };

    return (
        <div className="border border-gray-200 rounded-xl overflow-hidden">
            <div className="px-4 py-2.5 bg-gray-50 border-b border-gray-100 flex items-center justify-between gap-3">
                <div className="min-w-0">
                    <p className="text-sm font-semibold text-gray-800 truncate">{screen.name}</p>
                    {screen.description && <p className="text-xs text-gray-400 truncate">{screen.description}</p>}
                </div>
                <button type="button" onClick={deleteScreen}
                    className="p-1 text-gray-300 hover:text-red-500 shrink-0" title="Supprimer l'écran">
                    <Trash2 className="w-3.5 h-3.5" />
                </button>
            </div>

            <div className="p-4 space-y-3">
                {usages && (
                    usages.length === 0 ? (
                        <p className="text-xs text-gray-400 italic">Utilisé par aucune étape pour l'instant.</p>
                    ) : (
                        <div className="text-xs">
                            <p className="font-semibold text-gray-600 mb-1">
                                Utilisé par {usages.length} étape{usages.length > 1 ? 's' : ''}
                            </p>
                            <ul className="space-y-0.5 text-gray-500">
                                {usages.map(u => (
                                    <li key={`${u.workflow_id}-${u.step_id}`} className="truncate">
                                        {u.procedure_title || 'Procédure sans titre'}, étape {u.step_id}. {u.step_name || 'sans nom'}
                                    </li>
                                ))}
                            </ul>
                        </div>
                    )
                )}

                {screen.screenshot_path && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={toolsApi.screenshotUrl(screen.id)} alt={screen.name}
                        className="max-h-48 rounded-lg border border-gray-200" />
                )}

                {/* Champs déjà enregistrés */}
                {screen.fields.length > 0 && (
                    <table className="w-full text-xs">
                        <thead>
                            <tr className="text-left text-gray-400 uppercase tracking-wide">
                                <th className="pb-1 font-semibold">Champ</th>
                                <th className="pb-1 pr-4 font-semibold w-24">Type</th>
                                <th className="pb-1 pr-4 font-semibold w-28">Obligatoire</th>
                                <th className="pb-1 font-semibold">Exemple</th>
                                <th className="pb-1 w-6" />
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-50">
                            {screen.fields.map(f => (
                                <tr key={f.id}>
                                    <td className="py-1.5 font-medium text-gray-700">{f.name}</td>
                                    <td className="py-1.5 text-gray-500">{f.field_type}</td>
                                    <td className="py-1.5 text-gray-500">{f.required ? 'Oui' : 'Non'}</td>
                                    <td className="py-1.5 text-gray-400">{f.example_value || '—'}</td>
                                    <td className="py-1.5">
                                        <button type="button" onClick={() => toolsApi.deleteField(f.id).then(onReload)}
                                            className="text-gray-300 hover:text-red-500">
                                            <Trash2 className="w-3 h-3" />
                                        </button>
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )}

                {/* Champs proposés par l'IA — cochés par défaut, jamais sauvegardés
                    automatiquement : décochez ce qui ne convient pas puis ajoutez la
                    sélection en un seul geste. */}
                {proposed && proposed.length > 0 && (
                    <div className="bg-petrole-tint border border-petrole/30 rounded-lg p-2.5 space-y-1.5">
                        <div className="flex items-center justify-between">
                            <p className="text-[11px] font-semibold text-petrole uppercase tracking-wide">
                                Proposés par l&apos;IA — décochez ce qui ne convient pas
                            </p>
                            <div className="flex items-center gap-2 text-[11px]">
                                <button type="button" onClick={() => setSelectedProposed(new Set(proposed.map((_, i) => i)))}
                                    className="text-petrole hover:text-petrole/80 font-medium">Tout cocher</button>
                                <button type="button" onClick={() => setSelectedProposed(new Set())}
                                    className="text-gray-500 hover:text-gray-700 font-medium">Tout décocher</button>
                            </div>
                        </div>
                        {proposed.map((f, i) => (
                            <label key={i} className="flex items-center gap-2 bg-white rounded-lg px-2 py-1.5 text-xs cursor-pointer">
                                <input type="checkbox" checked={selectedProposed.has(i)} onChange={() => toggleProposed(i)}
                                    className="shrink-0" />
                                <span className="text-gray-700 truncate flex-1">
                                    <strong>{f.name}</strong> — {f.field_type}{f.required ? ' · obligatoire' : ''}
                                    {f.example_value && <span className="text-gray-400"> · ex: {f.example_value}</span>}
                                </span>
                            </label>
                        ))}
                        <div className="flex justify-end pt-1">
                            <button type="button" onClick={addSelectedProposed} disabled={selectedProposed.size === 0 || addingSelection}
                                className="flex items-center gap-1.5 px-3 py-1.5 bg-petrole text-white rounded-lg text-xs font-medium hover:bg-petrole/90 disabled:opacity-40">
                                {addingSelection ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Check className="w-3.5 h-3.5" />}
                                Ajouter la sélection ({selectedProposed.size})
                            </button>
                        </div>
                    </div>
                )}
                {proposed && proposed.length === 0 && (
                    <p className="text-xs text-gray-400 italic">Tous les champs proposés ont été traités.</p>
                )}
                {extractError && (
                    <p className="text-xs text-red-600 flex items-center gap-1"><AlertCircle className="w-3.5 h-3.5" />{extractError}</p>
                )}

                {/* Actions */}
                <div className="flex items-center gap-2 pt-1">
                    <button type="button" onClick={extract} disabled={extracting || !screen.screenshot_path}
                        title={!screen.screenshot_path ? 'Ajoutez une capture pour pouvoir extraire les champs' : undefined}
                        className="flex items-center gap-1.5 px-2.5 py-1.5 bg-petrole-tint text-petrole border border-petrole/30 rounded-lg text-xs font-medium hover:bg-petrole-tint/70 disabled:opacity-40">
                        {extracting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                        Extraire les champs avec l&apos;IA
                    </button>
                    <button type="button" onClick={() => setAddingField(a => !a)}
                        className="flex items-center gap-1.5 px-2.5 py-1.5 border border-gray-200 rounded-lg text-xs font-medium text-gray-600 hover:bg-gray-50">
                        <Plus className="w-3.5 h-3.5" />Champ manuel
                    </button>
                </div>

                {addingField && (
                    <div className="flex items-center gap-2 flex-wrap bg-gray-50 rounded-lg p-2">
                        <input type="text" value={fieldName} onChange={e => setFieldName(e.target.value)}
                            placeholder="Nom du champ" className="flex-1 min-w-[120px] px-2 py-1 text-xs border border-gray-200 rounded" autoFocus />
                        <select value={fieldType} onChange={e => setFieldType(e.target.value as ToolFieldType)}
                            className="px-2 py-1 text-xs border border-gray-200 rounded">
                            {FIELD_TYPES.map(t => <option key={t} value={t}>{t}</option>)}
                        </select>
                        <label className="flex items-center gap-1 text-xs text-gray-500">
                            <input type="checkbox" checked={fieldRequired} onChange={e => setFieldRequired(e.target.checked)} />
                            Obligatoire
                        </label>
                        <button type="button" onClick={addManualField} disabled={!fieldName.trim()}
                            className="px-2 py-1 text-xs bg-blue-600 text-white rounded disabled:opacity-50">Ajouter</button>
                    </div>
                )}
            </div>
        </div>
    );
}

// ─── Codes ──────────────────────────────────────────────────────

function CodesSection({ toolId, codes, onReload }: {
    toolId: string; codes: ToolCode[]; onReload: () => void;
}) {
    const [adding, setAdding] = useState(false);
    const [codeType, setCodeType] = useState<ToolCodeType>('transaction');
    const [code, setCode] = useState('');
    const [language, setLanguage] = useState('');
    const [description, setDescription] = useState('');
    const isSnippet = codeType === 'informatique';

    const submit = async () => {
        if (!code.trim()) return;
        await toolsApi.addCode(toolId, {
            code_type: codeType, code: code.trim(),
            language: isSnippet ? (language.trim() || null) : null,
            description: description.trim() || null,
        });
        setCode(''); setLanguage(''); setDescription(''); setAdding(false);
        onReload();
    };

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                    <Hash className="w-4 h-4 text-gray-700" />Codes ({codes.length})
                </h4>
                {!adding && (
                    <button type="button" onClick={() => setAdding(true)}
                        className="flex items-center gap-1 text-xs text-petrole hover:text-petrole/80 font-medium">
                        <Plus className="w-3.5 h-3.5" />Ajouter un code
                    </button>
                )}
            </div>

            {adding && (
                <div className="bg-white border border-gray-200 rounded-lg p-3 space-y-2">
                    <div className="flex items-center gap-2 flex-wrap">
                        <select value={codeType} onChange={e => setCodeType(e.target.value as ToolCodeType)}
                            className="px-2 py-1.5 text-sm border border-gray-200 rounded-lg">
                            {CODE_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                        </select>
                        {isSnippet && (
                            <input type="text" value={language} onChange={e => setLanguage(e.target.value)}
                                placeholder="Langage (SQL, COBOL, API REST…)"
                                className="flex-1 min-w-[140px] px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                        )}
                        {!isSnippet && (
                            <input type="text" value={description} onChange={e => setDescription(e.target.value)}
                                placeholder="Description (optionnel)"
                                className="flex-1 min-w-[140px] px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                        )}
                    </div>

                    {isSnippet ? (
                        <textarea value={code} onChange={e => setCode(e.target.value)}
                            placeholder="Collez le code ici…" rows={6}
                            className="w-full px-2.5 py-1.5 text-xs font-mono border border-gray-200 rounded-lg resize-y" autoFocus />
                    ) : (
                        <input type="text" value={code} onChange={e => setCode(e.target.value)}
                            placeholder="Code" className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" autoFocus />
                    )}
                    {isSnippet && (
                        <input type="text" value={description} onChange={e => setDescription(e.target.value)}
                            placeholder="Description (optionnel) — à quoi sert ce code, où il est utilisé…"
                            className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                    )}

                    <div className="flex justify-end gap-2">
                        <button type="button" onClick={() => setAdding(false)} className="px-2.5 py-1.5 text-xs text-gray-500 hover:bg-gray-100 rounded-lg">Annuler</button>
                        <button type="button" onClick={submit} disabled={!code.trim()}
                            className="px-2.5 py-1.5 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50">Ajouter</button>
                    </div>
                </div>
            )}

            {codes.length === 0 && !adding && (
                <p className="text-xs text-gray-400 italic px-1">Aucun code renseigné pour cet applicatif.</p>
            )}

            {CODE_TYPES.map(({ value, label }) => {
                const group = codes.filter(c => c.code_type === value);
                if (group.length === 0) return null;
                return (
                    <div key={value} className="space-y-1">
                        <p className="text-[11px] font-semibold text-gray-400 uppercase tracking-wide">{label}</p>
                        {value === 'informatique' ? (
                            <div className="space-y-2">
                                {group.map(c => (
                                    <div key={c.id} className="bg-gray-900 rounded-lg p-3 relative group">
                                        <button type="button" onClick={() => toolsApi.deleteCode(c.id).then(onReload)}
                                            className="absolute top-2 right-2 text-gray-500 hover:text-red-400">
                                            <X className="w-3.5 h-3.5" />
                                        </button>
                                        <div className="flex items-center gap-2 mb-1.5">
                                            {c.language && (
                                                <span className="text-[10px] font-semibold uppercase tracking-wide text-emerald-400 bg-emerald-950/50 px-1.5 py-0.5 rounded">
                                                    {c.language}
                                                </span>
                                            )}
                                            {c.description && <span className="text-[11px] text-gray-400">{c.description}</span>}
                                        </div>
                                        <pre className="text-xs font-mono text-gray-100 whitespace-pre-wrap overflow-x-auto">{c.code}</pre>
                                    </div>
                                ))}
                            </div>
                        ) : (
                            <div className="flex flex-wrap gap-1.5">
                                {group.map(c => (
                                    <span key={c.id} title={c.description || undefined}
                                        className="inline-flex items-center gap-1.5 bg-gray-100 border border-gray-200 rounded-full px-2.5 py-1 text-xs text-gray-700">
                                        {c.code}
                                        <button type="button" onClick={() => toolsApi.deleteCode(c.id).then(onReload)}
                                            className="text-gray-300 hover:text-red-500">
                                            <X className="w-3 h-3" />
                                        </button>
                                    </span>
                                ))}
                            </div>
                        )}
                    </div>
                );
            })}
        </div>
    );
}

// ─── Règles de gestion (ce que l'outil impose/vérifie) ─────────

function RulesSection({ toolId, rules, onReload }: {
    toolId: string; rules: ToolBusinessRule[]; onReload: () => void;
}) {
    const [adding, setAdding] = useState(false);
    const [ruleType, setRuleType] = useState<ToolRuleType>('validation');
    const [rule, setRule] = useState('');
    const [description, setDescription] = useState('');

    const submit = async () => {
        if (!rule.trim()) return;
        await toolsApi.addRule(toolId, {
            rule: rule.trim(), rule_type: ruleType, description: description.trim() || null,
        });
        setRule(''); setDescription(''); setAdding(false);
        onReload();
    };

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                    <ClipboardList className="w-4 h-4 text-gray-700" />Règles de gestion ({rules.length})
                </h4>
                {!adding && (
                    <button type="button" onClick={() => setAdding(true)}
                        className="flex items-center gap-1 text-xs text-petrole hover:text-petrole/80 font-medium">
                        <Plus className="w-3.5 h-3.5" />Ajouter une règle
                    </button>
                )}
            </div>

            {adding && (
                <div className="bg-white border border-gray-200 rounded-lg p-3 space-y-2">
                    <select value={ruleType} onChange={e => setRuleType(e.target.value as ToolRuleType)}
                        className="px-2 py-1.5 text-sm border border-gray-200 rounded-lg">
                        {RULE_TYPES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                    </select>
                    <textarea value={rule} onChange={e => setRule(e.target.value)}
                        placeholder="Ce que l'applicatif impose ou vérifie (ex : le montant ne peut pas dépasser le plafond journalier)"
                        rows={2} className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg resize-y" autoFocus />
                    <input type="text" value={description} onChange={e => setDescription(e.target.value)}
                        placeholder="Contexte (optionnel)"
                        className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                    <div className="flex justify-end gap-2">
                        <button type="button" onClick={() => setAdding(false)} className="px-2.5 py-1.5 text-xs text-gray-500 hover:bg-gray-100 rounded-lg">Annuler</button>
                        <button type="button" onClick={submit} disabled={!rule.trim()}
                            className="px-2.5 py-1.5 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50">Ajouter</button>
                    </div>
                </div>
            )}

            {rules.length === 0 && !adding && (
                <p className="text-xs text-gray-400 italic px-1">Aucune règle de gestion renseignée pour cet applicatif.</p>
            )}

            <div className="space-y-2">
                {rules.map(r => (
                    <div key={r.id} className="bg-white border border-gray-200 rounded-lg p-3 relative group">
                        <button type="button" onClick={() => toolsApi.deleteRule(r.id).then(onReload)}
                            className="absolute top-2 right-2 text-gray-300 hover:text-red-500 opacity-0 group-hover:opacity-100 transition-opacity">
                            <X className="w-3.5 h-3.5" />
                        </button>
                        <span className="text-[10px] font-semibold uppercase tracking-wide text-gray-700 bg-gray-100 px-1.5 py-0.5 rounded">
                            {RULE_TYPES.find(t => t.value === r.rule_type)?.label ?? r.rule_type}
                        </span>
                        <p className="text-sm text-gray-800 mt-1.5">{r.rule}</p>
                        {r.description && <p className="text-xs text-gray-500 mt-0.5">{r.description}</p>}
                    </div>
                ))}
            </div>
        </div>
    );
}

// ─── Données (entités/objets métier manipulés par l'outil) ─────

function DataEntitiesSection({ toolId, entities, onReload }: {
    toolId: string; entities: ToolDataEntity[]; onReload: () => void;
}) {
    const [adding, setAdding] = useState(false);
    const [nature, setNature] = useState<ToolDataNature>('reference');
    const [name, setName] = useState('');
    const [description, setDescription] = useState('');

    const submit = async () => {
        if (!name.trim()) return;
        await toolsApi.addDataEntity(toolId, {
            name: name.trim(), nature, description: description.trim() || null,
        });
        setName(''); setDescription(''); setAdding(false);
        onReload();
    };

    return (
        <div className="space-y-3">
            <div className="flex items-center justify-between">
                <h4 className="text-sm font-bold text-gray-800 flex items-center gap-1.5">
                    <Database className="w-4 h-4 text-gray-700" />Données ({entities.length})
                </h4>
                {!adding && (
                    <button type="button" onClick={() => setAdding(true)}
                        className="flex items-center gap-1 text-xs text-petrole hover:text-petrole/80 font-medium">
                        <Plus className="w-3.5 h-3.5" />Ajouter une donnée
                    </button>
                )}
            </div>

            {adding && (
                <div className="bg-teal-50/50 border border-teal-200 rounded-lg p-3 space-y-2">
                    <div className="flex items-center gap-2 flex-wrap">
                        <select value={nature} onChange={e => setNature(e.target.value as ToolDataNature)}
                            className="px-2 py-1.5 text-sm border border-gray-200 rounded-lg">
                            {DATA_NATURES.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
                        </select>
                        <input type="text" value={name} onChange={e => setName(e.target.value)}
                            placeholder="Nom de la donnée (ex : Compte client, Dossier de crédit)"
                            className="flex-1 min-w-[160px] px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" autoFocus />
                    </div>
                    <input type="text" value={description} onChange={e => setDescription(e.target.value)}
                        placeholder="Description (optionnel)"
                        className="w-full px-2.5 py-1.5 text-sm border border-gray-200 rounded-lg" />
                    <div className="flex justify-end gap-2">
                        <button type="button" onClick={() => setAdding(false)} className="px-2.5 py-1.5 text-xs text-gray-500 hover:bg-gray-100 rounded-lg">Annuler</button>
                        <button type="button" onClick={submit} disabled={!name.trim()}
                            className="px-2.5 py-1.5 text-xs bg-blue-600 text-white rounded-lg hover:bg-blue-700 disabled:opacity-50">Ajouter</button>
                    </div>
                </div>
            )}

            {entities.length === 0 && !adding && (
                <p className="text-xs text-gray-400 italic px-1">Aucune donnée renseignée pour cet applicatif.</p>
            )}

            <div className="flex flex-wrap gap-1.5">
                {entities.map(d => (
                    <span key={d.id} title={d.description || undefined}
                        className="inline-flex items-center gap-1.5 bg-white border border-gray-300 rounded-full px-2.5 py-1 text-xs text-gray-900">
                        <span className="text-[10px] font-semibold text-gray-600">{DATA_NATURES.find(t => t.value === d.nature)?.label ?? d.nature}</span>
                        {d.name}
                        <button type="button" onClick={() => toolsApi.deleteDataEntity(d.id).then(onReload)}
                            className="text-gray-400 hover:text-red-500">
                            <X className="w-3 h-3" />
                        </button>
                    </span>
                ))}
            </div>
        </div>
    );
}
