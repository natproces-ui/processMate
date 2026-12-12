'use client';

import SourceCitation from '@/components/shared/SourceCitation';
import CircuitBar from '@/components/shared/CircuitBar';
import { useState, useRef, useCallback, useEffect, useMemo } from 'react';
import dynamic from 'next/dynamic';
import { generateBPMNSimple } from '@/logic/bpmnGeneratorSimple';
import { parseWorkflowFromModeler, type ParseResult } from '@/logic/bpmnParser';
import type { Table1Row } from '@/logic/types';
import { TaskEnrichment, DEFAULT_PROCESS_METADATA, mergeEnrichments, mergeProcedureMetadata } from '@/logic/bpmnTypes';
import type { BpmnEditorHandle } from '@/components/new-way/BpmnEditor';
import DocumentExportPanel from '@/components/DocumentExportPanel';
import ProcessTable from '@/components/ProcessTable';
import ProcedureItView from '@/components/processmate/ProcedureItView';
import { diagramPng } from '@/lib/procedureExport';
import ProcedureOverview from '@/components/processmate/ProcedureOverview';
import ProcedureAnalysis from '@/components/processmate/ProcedureAnalysis';
import ProcedureCompare, { diffVersions } from '@/components/processmate/ProcedureCompare';
import { VersionSwitch, compareSideFromProcedure, useProcedurePair, type VersionSide } from '@/components/processmate/procedureVersions';
import { useEditorConversation, markChatVersionSaved, contentKey, type ChatVersion, type EditorContent } from '@/components/processmate/useEditorConversation';
import ReferentialPicker from '@/components/processmate/ReferentialPicker';
import { PaneHandle, usePaneWidth } from '@/components/shared/PaneSplit';
import { chatHref, readViewParam, type ViewParam } from '@/lib/procedureViews';
import { useLeaveGuard } from '@/lib/useLeaveGuard';
import { useToolRenamed, renameToolInRows, renameToolInEnrichments, renameToolInXml } from '@/lib/toolRename';
import { useAuth } from '@/context/AuthContext';
import ChatInterface from '@/components/ChatInterface';
import SaveToBiblioModal from '@/components/SaveToBiblioModal';
import { Procedure } from '@/lib/orchestrationApi';
import { orchestrationApi } from '@/lib/orchestrationApi';
import ToolPicker from '@/components/orchestration/ToolPicker';
import ToolDetailPanel from '@/components/orchestration/ToolDetailPanel';
import StepScreensPicker from '@/components/orchestration/StepScreensPicker';
import ProcessLinksEditor from '@/components/orchestration/ProcessLinksEditor';
import ProcessChainView from '@/components/orchestration/ProcessChainView';
import { ScreenHoverCard, ScreenHoverTarget } from '@/components/orchestration/ScreenHover';
import { LINK_LABELS, type ProcedureLinks, type StepLink } from '@/lib/processLinks';
import { VERSIONS_ENABLED, type VersionDetail } from '@/lib/versionsApi';
import { BPMN_PRESERVE_LAYOUT, OPEN_POINTS_UI_ENABLED } from '@/lib/features';
import VersionHistoryModal from '@/components/shared/VersionHistoryModal';
import OpenPointsPanel, { readOpenPoints, type OpenPoint } from '@/components/shared/OpenPointsPanel';
import { applyLabelChanges } from '@/logic/bpmnLabelPatch';
import { diffWorkflows, isEmptyDiff, isLabelOnly } from '@/logic/workflowDiff';
import {
    Download, Save, Maximize2, X, MessageSquare,
    CheckCircle, AlertCircle, Loader2,
    Edit2, Check, Settings2, Play, History, Columns2, Minimize2, Shapes, Undo2, Redo2,
} from 'lucide-react';

const BpmnEditor = dynamic(() => import('@/components/new-way/BpmnEditor'), {
    ssr: false,
    loading: () => (
        <div className="w-full h-full flex items-center justify-center bg-white">
            <div className="flex flex-col items-center gap-2">
                <Loader2 className="w-6 h-6 animate-spin text-blue-400" />
                <p className="text-xs text-slate-400">Chargement de l’éditeur…</p>
            </div>
        </div>
    ),
});

// ─── Types ────────────────────────────────────────────────────

type Section = 'ensemble' | 'tableau' | 'it' | 'fiche' | 'caracteristiques' | 'qualite' | 'diagramme' | 'descriptions' | 'outils' | 'liens' | 'analyse' | 'comparer';

interface ExtendedMeta {
    objet: string;
    definition: string;
    perimeter: string;
    proprietaire: string;
    references: string;
    regles_gestion: string[];
    [key: string]: unknown;
}

function readMeta(raw: Record<string, unknown>): ExtendedMeta {
    return {
        ...raw,
        objet: (raw.objet as string) || '',
        definition: (raw.definition as string) || '',
        perimeter: (raw.perimeter as string) || (raw.perimetre as string) || '',
        proprietaire: (raw.proprietaire as string) || '',
        references: (raw.references as string) || '',
        regles_gestion: Array.isArray(raw.regles_gestion)
            ? (raw.regles_gestion as string[])
            : typeof raw.regles_gestion === 'string' && raw.regles_gestion
                ? raw.regles_gestion.split('\n').map(r => r.trim()).filter(Boolean)
                : [],
    };
}

function emptyEnrichment(id: string): TaskEnrichment {
    return { id_tache: id, descriptif: '', declencheur: '', applicatif: '', duree_estimee: '', frequence: '', kpi: '' };
}

interface Content { data: Table1Row[]; enr: Map<string, TaskEnrichment>; meta: ExtendedMeta }
const same = (a: unknown, b: unknown) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
const contentJson = (c: Content) => JSON.stringify([c.data, Object.fromEntries(c.enr), c.meta]);

// ─── ProcedureEditor ──────────────────────────────────────────

interface Props {
    procedure: Procedure;
    hideHeader?: boolean;
    /** ouvrir une autre procédure (l'autre version du même processus, une procédure du chat) dans l'espace de
     *  travail ; avec la version laissée par le chat quand elle n'est pas encore enregistrée */
    onOpenProcedure?: (procedureId: string, chatVersion?: ChatVersion) => void;
    /** ouvrir cette procédure à côté du chat, dans la même vue (et la même conversation si elle existe) */
    onOpenInChat?: (href: string) => void;
    /** version laissée par le chat, pas encore enregistrée : affichée à la place du référentiel, à relire */
    chatVersion?: ChatVersion;
    /** enregistrée au référentiel : l'espace de travail relit la procédure */
    onSaved?: () => void;
    /** vue ouverte (adresse ?vue=), et changement de vue à refléter dans l'adresse */
    initialView?: string | null;
    onViewChange?: (view: ViewParam) => void;
    /** conversation du chat à rouvrir (adresse ?c=, onglet rouvert) : le chat s'ouvre dessus */
    initialConversationId?: string | null;
    /** conversation ouverte dans le chat (l'adresse la reflète) */
    onConversationChange?: (id: string | null) => void;
    /** des modifications ne sont pas enregistrées (rubrique en édition, chat, logigramme) : l'espace de travail prévient avant de fermer l'onglet */
    onDirtyChange?: (dirty: boolean) => void;
}

/** Vue de l'adresse ↔ rubrique de l'éditeur */
const SECTION_OF: Partial<Record<ViewParam, string>> = { logigramme: 'diagramme', irritants: 'analyse', applicatifs: 'outils' };
/** les vues qui montrent le logigramme : en les ouvrant, il suit le tableau */
const DIAGRAM_VIEWS = new Set<string>(['ensemble', 'diagramme', 'analyse', 'comparer', 'fiche']);
const VIEW_OF: Record<string, ViewParam> = { diagramme: 'logigramme', analyse: 'irritants', outils: 'applicatifs' };

const enrichmentsMap = (raw: Record<string, unknown> | null | undefined) => {
    const map = new Map<string, TaskEnrichment>();
    Object.entries(raw || {}).forEach(([id, enr]) => { if (id !== '__bpmn_xml__') map.set(id, enr as TaskEnrichment); });
    return map;
};

export default function ProcedureEditor({ procedure, hideHeader, onOpenProcedure, onOpenInChat, chatVersion, onSaved, initialView, onViewChange, initialConversationId, onConversationChange, onDirtyChange }: Props) {

    // ─── Données ──────────────────────────────────────────────
    // la version laissée par le chat, s'il y en a une à relire ; sinon le référentiel
    const [data, setData] = useState<Table1Row[]>(() => ((chatVersion?.workflow ?? (procedure as any).workflow_json) || []) as Table1Row[]);
    const [enrichments, setEnrichments] = useState<Map<string, TaskEnrichment>>(() =>
        enrichmentsMap(chatVersion ? chatVersion.enrichments : (procedure as any).enrichments_json));
    const savedBpmnXml = (chatVersion ? chatVersion.bpmnXml : ((procedure as any).enrichments_json?.__bpmn_xml__ as string)) || null;
    const [meta, setMeta] = useState<ExtendedMeta>(() =>
        readMeta(((chatVersion?.procedureMetadata ?? procedure.metadata) || {}) as Record<string, unknown>)
    );
    /** version du chat affichée, pas encore enregistrée au référentiel */
    const [chatPending, setChatPending] = useState(!!chatVersion);
    const [bpmnXml, setBpmnXml] = useState<string | null>(null);
    const [title] = useState(procedure.nom);

    // ─── UI ───────────────────────────────────────────────────
    const [activeSection, setActiveSection] = useState<Section>(() => {
        const v = readViewParam(initialView);
        return (v ? (SECTION_OF[v] ?? v) : 'ensemble') as Section;
    });
    const onViewChangeRef = useRef(onViewChange); onViewChangeRef.current = onViewChange;
    useEffect(() => { onViewChangeRef.current?.(VIEW_OF[activeSection] ?? (activeSection as ViewParam)); }, [activeSection]);
    // section quittée pour « Comparer » : on y revient en fermant la comparaison
    const beforeCompare = useRef<Section>('ensemble');
    const [chatOpen, setChatOpen] = useState(!!initialConversationId);
    const [chatMounted, setChatMounted] = useState(false);
    useEffect(() => { if (chatOpen) setChatMounted(true); }, [chatOpen]);
    const [editorFullscreen, setEditorFullscreen] = useState(false);
    const [saving, setSaving] = useState(false);
    const [saveModalOpen, setSaveModalOpen] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [success, setSuccess] = useState<string | null>(null);
    const [managingTool, setManagingTool] = useState<string | null>(null);
    const [walkthroughOpen, setWalkthroughOpen] = useState(false);
    const [hoveredStep, setHoveredStep] = useState<{ id: string; rect: DOMRect } | null>(null);
    const [versionsOpen, setVersionsOpen] = useState(false);
    const [chatText, setChatText] = useState<{ id: number; text: string }>();

    // ─── Modifier ─────────────────────────────────────────────
    // Les rubriques sont modifiables dès qu'on les ouvre (en lecture seule pour un lecteur) ; on enregistre une fois,
    // depuis la barre de la procédure. Le logigramme s'ouvre en lecture et passe en modification à la demande.
    const { access } = useAuth();
    const editable = !access?.read_only;
    const [diagramEditing, setDiagramEditing] = useState(false);
    const [canvasHistory, setCanvasHistory] = useState({ undo: false, redo: false });
    const [newRegle, setNewRegle] = useState('');

    // ─── Surbrillance des modifications IA récemment appliquées ──────────
    // Tant qu'aucune sauvegarde manuelle n'a eu lieu depuis, on surligne les étapes
    // (diagramme/descriptions/outils) et les champs (caractéristiques/qualité) touchés
    // par la dernière application de modification IA.
    const [aiChangesDismissed, setAiChangesDismissed] = useState(false);
    const recentAiChangeItems = aiChangesDismissed ? [] : (
        ((procedure.metadata as any)?.recent_ai_changes?.items as
            { partie: string; target_step_id: string | null; target_field: string | null }[] | undefined) || []
    );
    const aiChangedStepIds = new Set(
        recentAiChangeItems.filter(i => i.target_step_id).map(i => i.target_step_id as string)
    );
    const aiChangedFields = new Set(
        recentAiChangeItems.filter(i => i.target_field && !i.target_step_id).map(i => i.target_field as string)
    );

    const editorRef = useRef<BpmnEditorHandle>(null);
    const modelerRef = useRef<any>(null);

    const showError = (msg: string) => { setError(msg); setTimeout(() => setError(null), 5000); };
    const showSuccess = (msg: string) => { setSuccess(msg); setTimeout(() => setSuccess(null), 4000); };

    // ── Synchronisation diagramme → tableau (voir synchronise.md) ──
    // Même logique que SttPanel.tsx : le canevas permet d'ajouter des tâches/outils
    // que la section Outils/Descriptions ne voit jamais tant que rien ne relit le
    // diagramme. `runParser` ne touche que `data`/`enrichments` (l'état confirmé), pas
    // les drafts en cours d'édition d'une autre section, pour ne pas écraser une saisie
    // en cours ailleurs dans l'éditeur.
    const runParser = useCallback((): ParseResult | null => {
        const modeler = modelerRef.current;
        if (!modeler) return null;
        return parseWorkflowFromModeler(modeler, data, enrichments);
    }, [data, enrichments]);

    const applySyncResult = useCallback((parsed: ParseResult) => {
        setData(parsed.rows);
        setEnrichments(parsed.enrichments);
        canvasUnreadRef.current = false;
        xmlRowsRef.current = parsed.rows;
    }, []);
    /** les étapes d'après lesquelles le logigramme affiché est dessiné */
    const xmlRowsRef = useRef<Table1Row[]>(data);

    // Charger le BPMN sauvegardé ou régénérer
    useEffect(() => {
        if (savedBpmnXml) setBpmnXml(savedBpmnXml);
        else if (data.length > 0) setBpmnXml(generateBPMNSimple(data, title));
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, []);

    // ─── AS IS / TO BE (mêmes composants que le panneau du chat) ──
    const { pair, reload: reloadPair } = useProcedurePair(procedure.id);
    const side: VersionSide = pair?.tobe && pair.tobe.id === procedure.id ? 'tobe' : 'asis';
    /** onglet TO BE choisi alors qu'aucun TO BE n'existe encore : on le dit, et on propose de le créer */
    const [tobeMissing, setTobeMissing] = useState(false);
    const [creatingTobe, setCreatingTobe] = useState(false);
    const tobeDiff = useMemo(() => {
        if (side !== 'tobe' || !pair?.tobe) return undefined;
        return diffVersions((pair.asis.workflow_json || []) as Table1Row[], data,
            (pair.tobe.metadata?.origines as Record<string, string> | undefined) || {}).tobeDiff;
    }, [side, pair, data]);
    const selectVersion = (target: VersionSide) => {
        if (!pair) return;
        if (target === side) { setTobeMissing(false); return; }
        const id = target === 'asis' ? pair.asis.id : pair.tobe?.id;
        if (id) { setTobeMissing(false); onOpenProcedure?.(id); return; }
        setTobeMissing(true);
    };
    const createTobe = async () => {
        if (!pair) return;
        setCreatingTobe(true);
        try {
            const r = await orchestrationApi.createTobe(pair.asis.id);
            await reloadPair();
            setTobeMissing(false);
            showSuccess('TO BE créé à partir de l’AS IS. L’AS IS reste inchangé.');
            onOpenProcedure?.(r.procedure.id);
        } catch (e) { showError(e instanceof Error ? e.message : 'TO BE impossible à créer'); }
        finally { setCreatingTobe(false); }
    };
    /** Le tableau a changé depuis le dessin du logigramme : il le suit (libellés seuls : mise en page conservée) */
    const diagramFromRows = (): string | null => {
        if (same(xmlRowsRef.current, data)) return bpmnXml;
        const diff = diffWorkflows(xmlRowsRef.current, data);
        let xml: string | null = isEmptyDiff(diff) ? bpmnXml
            : BPMN_PRESERVE_LAYOUT && bpmnXml && isLabelOnly(diff) ? applyLabelChanges(bpmnXml, diff) : null;
        if (!xml && data.length > 0) {
            try { xml = generateBPMNSimple(data, title); }
            catch (err: any) { showError(`Logigramme impossible à dessiner : ${err.message || 'erreur inconnue'}. Vérifiez les sorties des étapes.`); return bpmnXml; }
            if (BPMN_PRESERVE_LAYOUT && bpmnXml) showSuccess('Logigramme redessiné d’après le tableau : sa mise en page manuelle est réinitialisée.');
        }
        xmlRowsRef.current = data;
        setBpmnXml(xml);
        return xml;
    };
    /** Le logigramme modifié à la main : le tableau le relit (la Vue d'ensemble, le Tableau et les rubriques
     *  montrent alors les mêmes étapes que lui) */
    const readCanvas = () => {
        if (!canvasUnreadRef.current) return;
        const parsed = runParser();
        if (parsed && parsed.rows.length > 0) {
            applySyncResult(parsed);
            if (parsed.warnings.length > 0) showError(`Logigramme relu : ${parsed.warnings[0]}${parsed.warnings.length > 1 ? ` (+${parsed.warnings.length - 1} autre(s))` : ''}`);
        }
    };
    const finishDiagramEditing = () => { readCanvas(); setDiagramEditing(false); };
    /** Changer de rubrique : en quittant le logigramme, il est relu et repasse en lecture ; en ouvrant une vue qui le
     *  montre, il suit le tableau */
    const goTo = (next: Section) => {
        if (activeSection === 'diagramme' && next !== 'diagramme') finishDiagramEditing();
        else if (DIAGRAM_VIEWS.has(next)) diagramFromRows();
        setActiveSection(next);
    };
    const toggleCompare = () => {
        if (activeSection === 'comparer') { goTo(beforeCompare.current); return; }
        beforeCompare.current = activeSection;
        goTo('comparer');
    };
    // les irritants sont rattachés à l'AS IS : sur le TO BE, l'onglet n'existe pas
    useEffect(() => {
        if (side === 'tobe' && activeSection === 'analyse') setActiveSection('ensemble');
    }, [side, activeSection]);

    // ─── Le chat de l'éditeur : même modèle que le panneau à côté du chat ──
    const contentOf = (d: Table1Row[], e: Map<string, TaskEnrichment>, m: ExtendedMeta, xml: string | null): EditorContent => ({
        title, workflow: d, enrichments: Object.fromEntries(e),
        procedureMetadata: { ...m, nom: title, regles_gestion: m.regles_gestion.join('\n') } as Record<string, unknown>, bpmnXml: xml,
    });
    /** contenu au référentiel (au chargement, puis à chaque enregistrement) : ce qui distingue l'inenregistré */
    const savedKeyRef = useRef(contentKey({ workflow: (procedure as any).workflow_json || [], enrichments: Object.fromEntries(enrichmentsMap((procedure as any).enrichments_json)) }));
    const conv = useEditorConversation(procedure.id,
        () => contentOf(data, enrichments, meta, bpmnXml),
        () => contentKey(contentOf(data, enrichments, meta, bpmnXml)) !== savedKeyRef.current);
    const activeKeyRef = useRef(conv.activeKey); activeKeyRef.current = conv.activeKey;
    const [pickerOpen, setPickerOpen] = useState(false);
    const [chatW, setChatW] = usePaneWidth('pm-editor-chat', 420, 320, 720);
    // ─── Ce qui est au référentiel, pour dire ce qui ne l'est pas ──
    // (étapes, détails et caractéristiques ; le logigramme compte dès qu'on le modifie à la main)
    const savedContentRef = useRef<Content & { xml: string | null }>({
        data: ((procedure as any).workflow_json || []) as Table1Row[],
        enr: enrichmentsMap((procedure as any).enrichments_json),
        meta: readMeta((procedure.metadata || {}) as Record<string, unknown>),
        xml: ((procedure as any).enrichments_json?.__bpmn_xml__ as string) || null,
    });
    const [canvasChanged, setCanvasChanged] = useState(false);
    /** modifié sur le canevas depuis la dernière relecture : le tableau n'en sait rien encore */
    const canvasUnreadRef = useRef(false);
    const contentDirty = canvasChanged || contentJson({ data, enr: enrichments, meta }) !== contentJson(savedContentRef.current);
    const dirty = contentDirty;
    const onDirtyChangeRef = useRef(onDirtyChange); onDirtyChangeRef.current = onDirtyChange;
    useEffect(() => { onDirtyChangeRef.current?.(dirty); }, [dirty]);
    useEffect(() => () => onDirtyChangeRef.current?.(false), []);
    useLeaveGuard(dirty, `Les modifications de « ${title} » ne sont pas enregistrées. Les abandonner ?`);

    // Applicatif renommé ou fusionné dans le référentiel : le serveur a déjà réécrit la procédure, la copie
    // ouverte et ce qu'on sait du référentiel suivent (sans quoi Enregistrer remettrait l'ancien nom).
    useToolRenamed(r => {
        const apply = (d: Table1Row[], e: Map<string, TaskEnrichment>) => [renameToolInRows(d, r), renameToolInEnrichments(e, r)] as const;
        setData(d => renameToolInRows(d, r));
        setEnrichments(e => renameToolInEnrichments(e, r));
        setBpmnXml(x => renameToolInXml(x, r));
        xmlRowsRef.current = renameToolInRows(xmlRowsRef.current, r);
        const s = savedContentRef.current;
        const [sd, se] = apply(s.data, s.enr);
        const sx = renameToolInXml(s.xml, r);
        savedContentRef.current = { ...s, data: sd, enr: se, xml: sx };
        savedKeyRef.current = contentKey(contentOf(sd, se, s.meta, sx));
    });

    /** après un enregistrement au référentiel : la conversation et l'espace de travail le savent */
    const afterSave =(d: Table1Row[], e: Map<string, TaskEnrichment>, m: ExtendedMeta, xml: string | null) => {
        const saved = contentOf(d, e, m, xml);
        savedKeyRef.current = contentKey(saved);
        savedContentRef.current = { data: d, enr: new Map(e), meta: m, xml };
        setCanvasChanged(false);
        if (chatPending && chatVersion) { void markChatVersionSaved(chatVersion, saved, procedure.id); setChatPending(false); }
        void conv.markSaved();
        onSaved?.();
    };
    // le chat vient de créer le TO BE : le sélecteur AS IS | TO BE le montre
    useEffect(() => { if (conv.worked) void reloadPair(); }, [conv.worked]); // eslint-disable-line react-hooks/exhaustive-deps
    /** ouvrir une procédure du chat (TO BE créé, procédure jointe) dans son onglet, avec la version du chat à relire */
    const openChatProcedure = (key: string) => {
        if (key === conv.activeKey) return;
        const p = conv.chatProcedures.find(x => x.key === key) ?? (conv.worked?.key === key ? conv.worked : null);
        if (!p) return;
        if (p.workflow_db_id) onOpenProcedure?.(p.workflow_db_id, conv.chatVersionOf(p) ?? undefined);
        else if (conv.conversationId) onOpenInChat?.(`/?c=${encodeURIComponent(conv.conversationId)}`);
        if (conv.worked?.key === key) conv.dismissWorked();
    };
    /** revenir à ce qui est au référentiel */
    const backToReferential = () => {
        const { data: d, enr: e, meta: m, xml: saved } = savedContentRef.current;
        const xml = saved || (d.length ? generateBPMNSimple(d, title) : null);
        setData(d); setEnrichments(new Map(e)); setMeta(m); setBpmnXml(xml); xmlRowsRef.current = d;
        if (xml) editorRef.current?.importXml(xml);
        setCanvasChanged(false); canvasUnreadRef.current = false;
        setChatPending(false);
    };

    // ─── Persistance centrale ─────────────────────────────────
    const saveToDb = async (
        d: Table1Row[],
        e: Map<string, TaskEnrichment>,
        m: ExtendedMeta,
        xml?: string | null,
    ) => {
        setSaving(true);
        try {
            const currentXml = xml !== undefined ? xml : (await editorRef.current?.saveXml() ?? bpmnXml ?? null);
            const enrichObj: Record<string, unknown> = {};
            e.forEach((v, k) => { enrichObj[k] = v; });
            await orchestrationApi.saveWorkflowData(
                procedure.id,
                d as unknown[],
                enrichObj,
                { ...m, nom: title, regles_gestion: m.regles_gestion.join('\n'), recent_ai_changes: null },
                currentXml,
            );
            setAiChangesDismissed(true);
            afterSave(d, e, m, currentXml);
        } catch (err: any) {
            showError(`Erreur : ${err.message}`);
            throw err;
        } finally {
            setSaving(false);
        }
    };

    // ─── Enregistrer : une fois, pour toute la procédure ───────
    // Sur le logigramme en cours de modification, le canevas fait foi (le tableau le relit) ; ailleurs, le
    // logigramme suit le tableau. Ce qui est enregistré est donc toujours cohérent.
    const saveAll = async (): Promise<boolean> => {
        let d = data, e = enrichments;
        let xml: string | null;
        if (activeSection === 'diagramme' && editorRef.current) {
            xml = (await editorRef.current.saveXml()) ?? bpmnXml;
            if (canvasUnreadRef.current) {
                const parsed = runParser();
                if (parsed && parsed.rows.length > 0) {
                    d = parsed.rows; e = parsed.enrichments;
                    applySyncResult(parsed);
                    if (parsed.warnings.length > 0) showError(`Logigramme relu : ${parsed.warnings[0]}${parsed.warnings.length > 1 ? ` (+${parsed.warnings.length - 1} autre(s))` : ''}`);
                }
            }
            if (xml) setBpmnXml(xml);
        } else xml = diagramFromRows();
        try {
            await saveToDb(d, e, meta, xml);
            showSuccess('Procédure enregistrée au référentiel');
            if (activeSection === 'liens') loadLinks();
            return true;
        } catch { return false; /* erreur déjà affichée */ }
    };

    // ─── Modifications dans les rubriques ─────────────────────
    // Changer l'outil d'une étape retire ses écrans : ils appartenaient à l'ancien outil
    const changeStepTool = (rowId: string, name: string) => {
        const previous = data.find(r => r.id === rowId)?.outil;
        setData(prev => prev.map(r => r.id === rowId ? { ...r, outil: name } : r));
        if (name === previous) return;
        setEnrichments(prev => {
            const old = prev.get(rowId);
            if (!old?.ecrans?.length) return prev;
            const next = new Map(prev); next.set(rowId, { ...old, ecrans: [] });
            return next;
        });
    };
    const updateEnrichment = (rowId: string, patch: Partial<TaskEnrichment>) => setEnrichments(prev => {
        const next = new Map(prev);
        next.set(rowId, { ...(prev.get(rowId) ?? emptyEnrichment(rowId)), ...patch });
        return next;
    });

    // ── Liens entre procédures : sortants enregistrés ici, entrants recalculés par le backend ──
    const [links, setLinks] = useState<ProcedureLinks | null>(null);
    const [linksError, setLinksError] = useState<string | null>(null);

    const loadLinks = useCallback(async () => {
        try {
            const res = await orchestrationApi.getProcedureLinks(procedure.id);
            setLinks({ sortants: res.sortants, entrants: res.entrants });
            setLinksError(null);
        } catch (err: any) {
            setLinksError(err.message || 'Liens indisponibles');
        }
    }, [procedure.id]);

    useEffect(() => {
        if (activeSection === 'liens') loadLinks();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [activeSection]);

    // ─── BPMN helpers ────────────────────────────────────────
    const handleGenerateBPMN = useCallback(async () => {
        const xml = generateBPMNSimple(data, title);
        setBpmnXml(xml); xmlRowsRef.current = data;
        if (editorRef.current) await editorRef.current.importXml(xml);
        showSuccess('Diagramme BPMN régénéré');
    }, [data, title]);

    const handleDownloadBPMN = useCallback(async () => {
        const xml = await editorRef.current?.saveXml() ?? bpmnXml;
        if (!xml) { showError("Générez d'abord le diagramme"); return; }
        const blob = new Blob([xml], { type: 'application/xml' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = `${title.replace(/\s+/g, '_')}.bpmn`;
        a.click(); URL.revokeObjectURL(url);
    }, [bpmnXml, title]);

    // Pour SaveToBiblioModal
    const handleSave = useCallback(async (nom: string, category: string) => {
        setSaving(true);
        try {
            const enrichObj: Record<string, unknown> = {};
            enrichments.forEach((v, k) => { enrichObj[k] = v; });
            await orchestrationApi.saveWorkflowData(
                procedure.id, data as unknown[], enrichObj,
                { ...meta, nom, category, recent_ai_changes: null },
            );
            setAiChangesDismissed(true);
            afterSave(data, enrichments, meta, bpmnXml);
            showSuccess('Procédure sauvegardée');
        } catch (err: any) {
            showError(`Erreur : ${err.message}`);
            throw err;
        } finally {
            setSaving(false);
        }
    }, [data, enrichments, meta, procedure]);

    const captureBpmnDiagram = useCallback(async (): Promise<string | null> => {
        if (!editorRef.current) {
            try {
                const png = await diagramPng({ title, workflow: data, enrichments, bpmnXml });
                return await new Promise<string | null>(resolve => {
                    const r = new FileReader();
                    r.onload = () => resolve(String(r.result)); r.onerror = () => resolve(null);
                    r.readAsDataURL(png);
                });
            } catch { return null; }
        }
        try {
            const svg = await editorRef.current.saveSvg();
            if (!svg) return null;
            return await new Promise<string | null>((resolve) => {
                const img = new Image();
                const blob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' });
                const url = URL.createObjectURL(blob);
                img.onload = () => {
                    const canvas = document.createElement('canvas');
                    const scale = 2;
                    canvas.width = img.width * scale;
                    canvas.height = img.height * scale;
                    const ctx = canvas.getContext('2d')!;
                    ctx.fillStyle = '#ffffff';
                    ctx.fillRect(0, 0, canvas.width, canvas.height);
                    ctx.scale(scale, scale);
                    ctx.drawImage(img, 0, 0);
                    URL.revokeObjectURL(url);
                    resolve(canvas.toDataURL('image/png', 1.0));
                };
                img.onerror = () => { URL.revokeObjectURL(url); resolve(null); };
                img.src = url;
            });
        } catch { return null; }
    }, [title, data, enrichments, bpmnXml]);

    // Régénère le diagramme BPMN à partir du workflow reçu du chat au lieu de le
    // détruire (bpmnXml: null) — évite d'obliger un clic manuel sur "Générer le diagramme".
    // Régénération complète (pas de patch incrémental) : les positions/ajouts manuels
    // faits directement dans l'éditeur BPMN sont donc réinitialisés à chaque modif chat.
    // Procédure réécrite depuis le chat : les étapes s'affichent pendant l'écriture (aperçu,
    // jamais enregistré : le brouillon n'est mis à jour qu'avec la version finale)
    const handleWorkflowPreview = useCallback((rows: Table1Row[], opts?: { isNew?: boolean; procedureKey?: string }) => {
        if (opts?.isNew || (opts?.procedureKey && opts.procedureKey !== activeKeyRef.current)) return; // une autre procédure
        if (rows.length === 0) return; // abandon : le chat restaure le point de retour
        setData(rows);
        try {
            const xml = generateBPMNSimple(rows, title);
            setBpmnXml(xml); xmlRowsRef.current = rows;
            if (xml) editorRef.current?.importXml(xml);
        } catch { /* aperçu partiel non dessinable : le tableau suffit */ }
    }, [title]);

    const handleWorkflowFromChat = useCallback((
        workflow: Table1Row[],
        _: string,
        newEnrichments: Map<string, TaskEnrichment>,
        procedureMetadata?: any,
        options?: { isNew?: boolean; procedureKey?: string },
    ) => {
        // une nouvelle procédure, ou une autre procédure du chat : jamais écrite dans celle de l'éditeur
        // (elle apparaît dans le chat, et s'ouvre dans son onglet)
        if (options?.isNew || (options?.procedureKey && options.procedureKey !== activeKeyRef.current)) return;
        // Libellés seulement : le diagramme existant est modifié sur place (positions conservées)
        const diff = diffWorkflows(data, workflow);
        let xml: string | null = BPMN_PRESERVE_LAYOUT && bpmnXml && isLabelOnly(diff) ? applyLabelChanges(bpmnXml, diff) : null;
        setData(workflow);
        if (!xml && workflow.length > 0) {
            try { xml = generateBPMNSimple(workflow, title); }
            catch (err: any) { showError(`Diagramme non régénéré : ${err.message || 'erreur inconnue'}`); }
            if (BPMN_PRESERVE_LAYOUT && xml && bpmnXml && !isEmptyDiff(diff)) showSuccess('Diagramme recalculé : sa mise en page manuelle a été réinitialisée.');
        }
        setBpmnXml(xml); xmlRowsRef.current = workflow;
        if (xml) { editorRef.current?.importXml(xml); canvasUnreadRef.current = false; }
        if (newEnrichments?.size > 0) setEnrichments(prev => mergeEnrichments(prev, newEnrichments));
        if (procedureMetadata) setMeta(prev => readMeta(mergeProcedureMetadata(prev, procedureMetadata)));
    }, [title, data, bpmnXml]);

    // ─── Lot 5 : points de restauration du chat, versions, points ouverts ──
    const takeSnapshot = () => ({ data, enrichments: new Map(enrichments), meta, bpmnXml });
    const restoreSnapshot = (raw: unknown) => {
        const snap = raw as ReturnType<typeof takeSnapshot>;
        setData(snap.data); setEnrichments(snap.enrichments); setMeta(snap.meta);
        setBpmnXml(snap.bpmnXml); xmlRowsRef.current = snap.data;
        if (snap.bpmnXml) { editorRef.current?.importXml(snap.bpmnXml); canvasUnreadRef.current = false; }
    };
    const handleVersionRestored = (v: VersionDetail) => {
        const map = new Map<string, TaskEnrichment>(Object.entries(v.enrichments_json || {}) as [string, TaskEnrichment][]);
        const m = readMeta({ ...meta, ...(v.metadata || {}) });
        const rows = v.workflow_json || [];
        const xml = v.bpmn_xml || (rows.length ? generateBPMNSimple(rows, title) : null);
        setData(rows); setEnrichments(map); setMeta(m);
        setBpmnXml(xml); xmlRowsRef.current = rows;
        if (xml) { editorRef.current?.importXml(xml); canvasUnreadRef.current = false; }
        showSuccess(`Version ${v.version} rétablie dans l’éditeur. Enregistrez-la pour la remettre au référentiel.`);
    };
    const openPoints = readOpenPoints(meta);
    const updateOpenPoints = async (points: OpenPoint[]) => {
        const m = { ...meta, open_points: points };
        setMeta(m);
        try { await saveToDb(data, enrichments, m); } catch { /* erreur déjà affichée */ }
    };
    const answerPoint = (point: OpenPoint, answer: string) => {
        const step = data.find(r => r.id === point.step_id);
        setChatOpen(true);
        setChatText({ id: Date.now(), text: `Réponse au point ouvert « ${point.question} »${step ? ` (étape « ${step.étape} »)` : ''} : ${answer}. Mets la procédure à jour en conséquence.` });
    };

    // ─── Config sections ──────────────────────────────────────
    /** les vues de la procédure : mêmes vues, mêmes mots et même ordre que le panneau à côté du chat */
    const VIEWS: { id: Section; label: string; title?: string }[] = [
        { id: 'ensemble', label: 'Vue d’ensemble', title: 'Le logigramme et le détail de chaque étape côte à côte' },
        { id: 'tableau', label: 'Tableau' },
        { id: 'diagramme', label: 'Logigramme' },
        { id: 'it', label: 'Vue IT', title: 'Le logigramme vu par les applicatifs utilisés à chaque étape' },
        { id: 'fiche', label: 'Fiche & export' },
        ...(side === 'asis' ? [{ id: 'analyse' as Section, label: 'Irritants et pistes', title: 'Les défaillances par axe de transformation et les pistes, reliées aux étapes du logigramme' }] : []),
    ];
    /** les rubriques que seul l'éditeur fait compléter */
    const DETAILS: { id: Section; label: string }[] = [
        { id: 'caracteristiques', label: 'Caractéristiques' },
        { id: 'qualite', label: 'Qualité' },
        { id: 'descriptions', label: 'Descriptions' },
        { id: 'outils', label: 'Applicatifs' },
        { id: 'liens', label: 'Liens' },
    ];
    const cmd = 'inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-medium text-neutral-900 hover:bg-neutral-100 disabled:opacity-40 [&_svg]:text-neutral-600';
    const tabClass = (on: boolean) => `border-b-2 px-2.5 font-medium whitespace-nowrap transition-colors ${on
        ? 'border-petrole text-neutral-900' : 'border-transparent text-slate-500 hover:text-slate-700 hover:border-slate-300'}`;

    // ─────────────────────────────────────────────────────────
    return (
        <div className="flex flex-col h-full overflow-hidden bg-slate-50">

            {/* Notifications */}
            {error && (
                <div className="mx-4 mt-3 p-3 bg-red-50 border border-red-200 text-red-700 rounded-lg flex items-center gap-2 text-sm flex-shrink-0">
                    <AlertCircle className="w-4 h-4 flex-shrink-0" /><span>{error}</span>
                </div>
            )}
            {success && (
                <div className="mx-4 mt-3 p-3 bg-green-50 border border-green-200 text-green-700 rounded-lg flex items-center gap-2 text-sm flex-shrink-0">
                    <CheckCircle className="w-4 h-4 flex-shrink-0" /><span>{success}</span>
                </div>
            )}

            {/* Header */}
            {!hideHeader && (
                <div className="flex-shrink-0 bg-white border-b border-slate-200 px-6 py-3 flex items-center justify-between gap-4">
                    <h2 className="text-base font-bold text-slate-800 truncate">{title}</h2>
                    <div className="flex items-center gap-2">
                    {VERSIONS_ENABLED && (
                        <button type="button" onClick={() => setVersionsOpen(true)} title="Historique des versions"
                            className="flex-shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-white border border-slate-200 text-slate-600 hover:border-slate-300">
                            <History className="w-3.5 h-3.5" />Versions
                        </button>
                    )}
                    <button type="button" onClick={() => setChatOpen(o => !o)}
                        className={`flex-shrink-0 flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${chatOpen
                            ? 'bg-blue-100 text-blue-700 hover:bg-blue-200'
                            : 'bg-white border border-slate-200 text-slate-600 hover:border-slate-300'}`}>
                        <MessageSquare className="w-3.5 h-3.5" />
                        {chatOpen ? 'Masquer le chat' : 'Chat IA'}
                    </button>
                    </div>
                </div>
            )}

            {/* Circuit : campagne, RACI, soumettre / relire / valider (partagé avec le Studio) */}
            <CircuitBar procedureId={procedure?.id} onSave={async () => (dirty ? saveAll() : undefined)} />

            {/* Navigation sections */}
            <div className="flex-shrink-0 bg-white border-b border-slate-200 px-6">
                {/* les vues, puis la version et la comparaison ; les onglets passent à la ligne plutôt que de se cacher */}
                <div className="flex min-w-0 flex-wrap items-center gap-x-3">
                    <div role="tablist" aria-label="Vue de la procédure" className="flex min-w-0 w-full flex-wrap items-center md:w-auto md:flex-1">
                        {VIEWS.map(v => (
                            <button key={v.id} type="button" role="tab" aria-selected={activeSection === v.id} title={v.title}
                                onClick={() => goTo(v.id)} className={`py-3 text-sm ${tabClass(activeSection === v.id)}`}>
                                {v.label}
                            </button>
                        ))}
                    </div>
                    <div className="flex shrink-0 items-center gap-2 py-1.5">
                        <button type="button" onClick={() => setChatOpen(o => !o)} aria-pressed={chatOpen}
                            title={chatOpen ? 'Masquer le chat' : 'Travailler cette procédure avec l’assistant, à côté'}
                            className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap ${chatOpen ? 'border-petrole bg-petrole-tint text-petrole' : 'border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
                            <MessageSquare className="w-3.5 h-3.5" />Chat
                        </button>
                        {pair && <VersionSwitch pair={pair} side={tobeMissing ? 'tobe' : side} onSelect={selectVersion} />}
                        {pair?.tobe && !tobeMissing && (
                            <button type="button" onClick={toggleCompare} aria-pressed={activeSection === 'comparer'}
                                title={side === 'tobe' ? 'Afficher l’AS IS à côté du TO BE' : 'Afficher le TO BE à côté de l’AS IS'}
                                className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium whitespace-nowrap ${activeSection === 'comparer' ? 'border-petrole bg-petrole-tint text-petrole' : 'border-slate-200 text-slate-700 hover:bg-slate-50'}`}>
                                <Columns2 className="w-3.5 h-3.5" />{activeSection === 'comparer' ? 'Fermer la comparaison' : 'Comparer'}
                            </button>
                        )}
                    </div>
                </div>
                {/* les rubriques à compléter, et le défilement des écrans */}
                <div className="flex min-w-0 flex-wrap items-center gap-x-3 border-t border-slate-100">
                    <div className="flex min-w-0 flex-1 flex-wrap items-center">
                        <span className="pr-1.5 text-xs text-slate-400">Compléter</span>
                        {DETAILS.map(d => (
                            <button key={d.id} type="button" onClick={() => goTo(d.id)}
                                className={`py-2 text-xs ${tabClass(activeSection === d.id)}`}>
                                {d.label}
                            </button>
                        ))}
                    </div>
                    {editable && (
                        <div className="flex shrink-0 items-center gap-2">
                            {dirty && (
                                <button type="button" onClick={backToReferential} disabled={saving}
                                    title="Abandonner les modifications et revenir à la version du référentiel"
                                    className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 whitespace-nowrap">
                                    Revenir au référentiel
                                </button>
                            )}
                            <button type="button" onClick={() => void saveAll()} disabled={saving || !dirty}
                                title={dirty ? 'Modifications pas encore enregistrées : les enregistrer au référentiel' : 'Rien à enregistrer'}
                                className="flex items-center gap-1.5 rounded-lg bg-petrole px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-40 whitespace-nowrap">
                                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}Enregistrer
                            </button>
                        </div>
                    )}
                    <button type="button" onClick={() => setWalkthroughOpen(true)} disabled={data.length === 0}
                        title="Parcourir les écrans de la procédure, étape par étape"
                        className="my-1 flex shrink-0 items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 text-white text-xs font-semibold hover:bg-slate-800 disabled:opacity-40 whitespace-nowrap">
                        <Play className="w-3.5 h-3.5" fill="currentColor" />Défiler les écrans
                    </button>
                </div>
            </div>

            <div className="flex min-h-0 flex-1">
            {/* Contenu scrollable */}
            <div className="min-w-0 flex-1 overflow-y-auto p-6 space-y-4">

                {/* Version laissée par le chat, pas encore au référentiel */}
                {chatPending && chatVersion && (
                    <div className="rounded-xl border border-petrole/30 bg-petrole-tint px-4 py-3">
                        <p className="text-sm font-semibold text-slate-900">Version modifiée par le chat, pas encore enregistrée au référentiel.</p>
                        <p className="mt-0.5 text-xs leading-relaxed text-slate-700">
                            Relisez-la (Vue d’ensemble, Tableau, Logigramme), retouchez-la si besoin, puis enregistrez-la. Le référentiel reste inchangé d’ici là.
                        </p>
                    </div>
                )}

                {/* Le chat a créé ou modifié une autre procédure (le TO BE) : on le dit, on l'ouvre dans son onglet */}
                {conv.worked && (() => {
                    const w = conv.worked;
                    const tobe = (w.procedureMetadata as Record<string, unknown> | null | undefined)?.asis_id === procedure.id;
                    const name = tobe ? 'le TO BE' : `« ${w.title} »`;
                    const changed = !!conv.chatVersionOf(w) || !w.workflow_db_id;
                    return (
                        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-petrole/30 bg-petrole-tint px-4 py-3">
                            <p className="min-w-0 flex-1 text-sm text-slate-800">
                                {changed
                                    ? <>Le chat a modifié {name}. Ses modifications sont dans la conversation : ouvrez-le pour les relire et les enregistrer.</>
                                    : <>Le chat a ajouté {name} à la conversation{tobe ? ', à partir de cet AS IS' : ''}.</>}
                            </p>
                            <button type="button" onClick={() => openChatProcedure(w.key)}
                                className="rounded-lg bg-petrole px-3 py-1.5 text-xs font-medium text-white hover:opacity-90">
                                {w.workflow_db_id ? `Ouvrir ${tobe ? 'le TO BE' : 'la procédure'}` : 'Ouvrir à côté du chat'}
                            </button>
                            <button type="button" onClick={conv.dismissWorked} aria-label="Fermer" className="rounded p-1 text-slate-500 hover:bg-white/60">
                                <X className="h-3.5 w-3.5" />
                            </button>
                        </div>
                    );
                })()}

                {/* TO BE pas encore créé : on le dit, la version affichée reste l'AS IS */}
                {tobeMissing && pair && (
                    <div className="rounded-xl border border-petrole/30 bg-petrole-tint px-4 py-3">
                        <p className="text-sm font-semibold text-slate-900">Le TO BE est identique à l’AS IS pour l’instant.</p>
                        <p className="mt-0.5 text-xs leading-relaxed text-slate-700">
                            Créez-le pour le modifier : il part d’une copie de l’AS IS, qui reste intact. Pour le mettre à niveau avec
                            l’assistant, ouvrez-le à côté du chat.
                        </p>
                        <div className="mt-2.5 flex flex-wrap gap-2">
                            <button type="button" onClick={() => void createTobe()} disabled={creatingTobe}
                                className="flex items-center gap-1.5 rounded-lg bg-petrole px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50">
                                {creatingTobe && <Loader2 className="h-3.5 w-3.5 animate-spin" />}Créer le TO BE
                            </button>
                            <button type="button" onClick={() => setChatOpen(true)}
                                className="rounded-lg border border-petrole bg-white px-3 py-1.5 text-xs font-medium text-petrole hover:bg-petrole-tint">
                                Le préparer avec le chat
                            </button>
                        </div>
                    </div>
                )}

                {/* VUE D'ENSEMBLE : logigramme et détail des étapes (TO BE : ce qui change est coloré) */}
                {activeSection === 'ensemble' && (
                    bpmnXml && data.length > 0
                        ? <div className="h-[calc(100vh-15rem)] min-h-[480px]"><ProcedureOverview xml={bpmnXml} rows={data} enrichments={enrichments} diff={tobeDiff} /></div>
                        : <p className="text-sm text-slate-500">Aucune étape pour l’instant.</p>
                )}

                {/* IRRITANTS ET PISTES : défaillances de l'AS IS, reliées au logigramme */}
                {activeSection === 'analyse' && side === 'asis' && bpmnXml && (
                    <div className="h-[calc(100vh-15rem)] min-h-[480px]"><ProcedureAnalysis procedureId={procedure.id} xml={bpmnXml} rows={data} /></div>
                )}

                {/* COMPARER : l'autre version à côté, telle qu'au référentiel */}
                {activeSection === 'comparer' && pair?.tobe && bpmnXml && (() => {
                    const current = { rows: data, xml: bpmnXml, enrichments };
                    const other = compareSideFromProcedure(side === 'tobe' ? pair.asis : pair.tobe);
                    return (
                        <div className="h-[calc(100vh-15rem)] min-h-[520px]">
                            <ProcedureCompare asis={side === 'tobe' ? other : current} tobe={side === 'tobe' ? current : other}
                                origines={(pair.tobe.metadata?.origines as Record<string, string> | undefined) || undefined} />
                        </div>
                    );
                })()}

                {/* TABLEAU : les étapes ligne à ligne ; en lecture tant qu'on ne clique pas sur Éditer */}
                {activeSection === 'tableau' && (
                    <div className="space-y-3">
                        <div className="flex items-center justify-between gap-3">
                            <div>
                                <h3 className="text-base font-bold text-slate-800">Tableau des étapes</h3>
                                {editable && <p className="text-xs text-slate-500">Le logigramme suit le tableau.</p>}
                            </div>
                        </div>
                        <ProcessTable
                            data={data}
                            enrichments={enrichments}
                            processTitle={title} hideTitle readOnly={!editable}
                            onDataChange={setData}
                            onEnrichmentsChange={setEnrichments}
                            onShowSuccess={showSuccess}
                            highlightedRowIds={aiChangedStepIds}
                        />
                    </div>
                )}

                {/* VUE IT : le logigramme vu par les applicatifs (lecture) */}
                {activeSection === 'it' && (
                    <div className="h-[calc(100vh-15rem)] min-h-[480px]"><ProcedureItView rows={data} title={title} /></div>
                )}

                {/* ══════════════════════════════════════════════
                    CARACTÉRISTIQUES
                ══════════════════════════════════════════════ */}
                {activeSection === 'caracteristiques' && (
                    <div className="max-w-3xl space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-base font-bold text-slate-800">Caractéristiques</h3>
                        </div>

                        <div className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100">
                            {([
                                { label: 'Objet', key: 'objet', multiline: true, placeholder: "Objet de la procédure…" },
                                { label: 'Définition', key: 'definition', multiline: true, placeholder: "Définition et contexte…" },
                                { label: 'Périmètre', key: 'perimeter', multiline: true, placeholder: "Périmètre d'application…" },
                                { label: 'Propriétaire', key: 'proprietaire', multiline: false, placeholder: "Direction / propriétaire…" },
                                { label: 'Références', key: 'references', multiline: true, placeholder: "Textes réglementaires, circulaires, normes de référence…" },
                            ] as const).map(({ label, key, multiline, placeholder }) => (
                                <div key={key} className={`flex gap-6 px-5 py-4 ${aiChangedFields.has(key) ? 'bg-amber-50 border-l-4 border-l-amber-400' : ''}`}>
                                    <dt className="w-28 shrink-0 text-xs font-semibold text-slate-500 uppercase tracking-wide pt-0.5">
                                        {label}
                                        {aiChangedFields.has(key) && <span className="ml-1 rounded-full bg-amber-400 px-1 text-[9px] font-bold text-white align-top">IA</span>}
                                    </dt>
                                    <dd className="flex-1">
                                        {!editable ? (
                                            <p className="text-sm text-slate-800 whitespace-pre-wrap leading-relaxed">
                                                {(meta as any)[key] || <span className="text-slate-400 italic">Non renseigné</span>}
                                            </p>
                                        ) : multiline ? (
                                            <textarea
                                                value={(meta as any)[key] || ''}
                                                onChange={e => setMeta(d => ({ ...d, [key]: e.target.value }))}
                                                placeholder={placeholder} rows={3}
                                                className="w-full text-sm px-3 py-2 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-petrole/30 focus:border-petrole resize-none leading-relaxed"
                                            />
                                        ) : (
                                            <input type="text"
                                                value={(meta as any)[key] || ''}
                                                onChange={e => setMeta(d => ({ ...d, [key]: e.target.value }))}
                                                placeholder={placeholder}
                                                className="w-full text-sm px-3 py-2 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-petrole/30 focus:border-petrole"
                                            />
                                        )}
                                    </dd>
                                </div>
                            ))}

                            {/* Champs en lecture seule */}
                            {[
                                { label: 'Référence', value: procedure.ref || '—' },
                                { label: 'Domaine', value: procedure.category || '—' },
                                { label: 'Version', value: `v${procedure.version}` },
                                { label: 'Statut', value: procedure.status },
                            ].map(({ label, value }) => (
                                <div key={label} className="flex gap-6 px-5 py-3">
                                    <dt className="w-28 shrink-0 text-xs font-semibold text-slate-500 uppercase tracking-wide pt-0.5">
                                        {label}
                                    </dt>
                                    <dd className="flex-1 text-sm text-slate-600">{value}</dd>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                {/* ══════════════════════════════════════════════
                    QUALITÉ — règles de gestion
                ══════════════════════════════════════════════ */}
                {activeSection === 'qualite' && (
                    <div className="max-w-3xl space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-base font-bold text-slate-800 flex items-center gap-1.5">
                                Règles de gestion
                                {aiChangedFields.has('regles_gestion') && <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[9px] font-bold text-white">IA</span>}
                            </h3>
                        </div>

                        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
                            {meta.regles_gestion.length === 0 && !editable && (
                                <div className="px-5 py-10 text-center text-slate-400 text-sm italic">
                                    Aucune règle de gestion définie.
                                </div>
                            )}

                            <div className="divide-y divide-slate-100">
                                {meta.regles_gestion.map((regle, i) => (
                                    <div key={i} className="flex items-center gap-3 px-5 py-3">
                                        <span className="flex-shrink-0 w-6 h-6 bg-blue-100 text-blue-700 rounded-full flex items-center justify-center text-xs font-bold">
                                            {i + 1}
                                        </span>
                                        {editable ? (
                                            <>
                                                <input type="text" value={regle}
                                                    onChange={e => setMeta(d => ({
                                                        ...d,
                                                        regles_gestion: d.regles_gestion.map((r, j) => j === i ? e.target.value : r),
                                                    }))}
                                                    className="flex-1 text-sm px-3 py-1.5 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-petrole/30 focus:border-petrole"
                                                />
                                                <button type="button"
                                                    onClick={() => setMeta(d => ({
                                                        ...d,
                                                        regles_gestion: d.regles_gestion.filter((_, j) => j !== i),
                                                    }))}
                                                    className="p-1.5 text-slate-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors flex-shrink-0">
                                                    <X className="w-3.5 h-3.5" />
                                                </button>
                                            </>
                                        ) : (
                                            <p className="flex-1 text-sm text-slate-800">{regle}</p>
                                        )}
                                    </div>
                                ))}
                            </div>

                            {editable && (
                                <div className="px-5 py-3 border-t border-dashed border-slate-200 flex gap-2">
                                    <input type="text" value={newRegle}
                                        onChange={e => setNewRegle(e.target.value)}
                                        onKeyDown={e => {
                                            if (e.key === 'Enter' && newRegle.trim()) {
                                                setMeta(d => ({ ...d, regles_gestion: [...d.regles_gestion, newRegle.trim()] }));
                                                setNewRegle('');
                                            }
                                        }}
                                        placeholder="Nouvelle règle… (Entrée pour ajouter)"
                                        className="flex-1 text-sm px-3 py-2 border border-dashed border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-petrole/30 focus:border-petrole"
                                    />
                                    <button type="button" disabled={!newRegle.trim()}
                                        onClick={() => {
                                            if (newRegle.trim()) {
                                                setMeta(d => ({ ...d, regles_gestion: [...d.regles_gestion, newRegle.trim()] }));
                                                setNewRegle('');
                                            }
                                        }}
                                        className="px-3 py-2 bg-blue-50 text-blue-700 text-xs font-medium rounded-lg hover:bg-blue-100 disabled:opacity-40 transition-colors">
                                        + Ajouter
                                    </button>
                                </div>
                            )}
                        </div>
                    </div>
                )}

                {/* ══════════════════════════════════════════════
                    DIAGRAMME
                ══════════════════════════════════════════════ */}
                {OPEN_POINTS_UI_ENABLED && activeSection === 'diagramme' && data.length > 0 && (
                    <OpenPointsPanel title={title} points={openPoints} rows={data}
                        onChange={updateOpenPoints} onAnswer={answerPoint} procedureId={procedure?.id} />
                )}
                {activeSection === 'diagramme' && (
                    <div className="space-y-3">
                        <h3 className="text-base font-bold text-slate-800">Logigramme</h3>

                        {!bpmnXml && data.length > 0 && (
                            <button type="button" onClick={handleGenerateBPMN}
                                className="w-full py-4 bg-white border border-dashed border-slate-300 rounded-xl text-sm font-medium text-slate-500 hover:border-petrole hover:text-petrole transition-colors">
                                Dessiner le logigramme
                            </button>
                        )}

                        {!bpmnXml && data.length === 0 && (
                            <div className="bg-white rounded-xl border border-slate-200 px-5 py-10 text-center text-slate-400 text-sm">
                                Aucune étape pour l’instant. Ajoutez des étapes dans le tableau ou demandez-les au chat.
                            </div>
                        )}

                        {bpmnXml && (
                            <div className={`bg-white border border-slate-200 rounded-xl overflow-hidden ${editorFullscreen ? 'fixed inset-4 z-50 shadow-2xl' : ''}`}>
                                {/* lecture par défaut ; « Modifier le logigramme » donne la palette, annuler et rétablir */}
                                <div role="toolbar" aria-label="Commandes du logigramme" className="flex flex-wrap items-center gap-1 border-b border-slate-100 bg-slate-50 px-3 py-1.5">
                                    <span className="mr-auto text-xs font-medium text-slate-500">
                                        {diagramEditing ? 'Modification du logigramme : ajoutez, déplacez ou supprimez des éléments.' : ''}
                                    </span>
                                    {editable && (diagramEditing ? (
                                        <>
                                            <button type="button" onClick={() => editorRef.current?.undo()} disabled={!canvasHistory.undo}
                                                title="Annuler la dernière modification du logigramme" aria-label="Annuler" className={cmd}><Undo2 className="w-4 h-4" /></button>
                                            <button type="button" onClick={() => editorRef.current?.redo()} disabled={!canvasHistory.redo}
                                                title="Rétablir la modification annulée" aria-label="Rétablir" className={cmd}><Redo2 className="w-4 h-4" /></button>
                                            <button type="button" onClick={finishDiagramEditing}
                                                title="Repasser en lecture ; les modifications restent à enregistrer"
                                                className="ml-1 flex items-center gap-1.5 rounded-lg border border-petrole bg-petrole-tint px-2.5 py-1 text-xs font-medium text-petrole">
                                                <Check className="w-3.5 h-3.5" />Terminer la modification
                                            </button>
                                        </>
                                    ) : (
                                        <button type="button" onClick={() => setDiagramEditing(true)}
                                            className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50">
                                            <Edit2 className="w-3.5 h-3.5" />Modifier le logigramme
                                        </button>
                                    ))}
                                    <span aria-hidden className="mx-1 h-4 w-px bg-slate-200" />
                                    <button type="button" onClick={handleDownloadBPMN} title="Le logigramme au format BPMN" className={cmd}>
                                        <Download className="w-3.5 h-3.5" />Télécharger
                                    </button>
                                    <button type="button" onClick={() => setEditorFullscreen(f => !f)}
                                        title={editorFullscreen ? 'Quitter le plein écran' : 'Plein écran'} aria-label={editorFullscreen ? 'Quitter le plein écran' : 'Plein écran'} className={cmd}>
                                        {editorFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
                                    </button>
                                </div>
                                <div style={{ height: editorFullscreen ? 'calc(100% - 46px)' : '560px' }}>
                                    <BpmnEditor
                                        ref={editorRef}
                                        initialXml={bpmnXml}
                                        paletteOpen={diagramEditing}
                                        readOnly={!diagramEditing}
                                        onChange={xml => { setBpmnXml(xml); setCanvasChanged(true); canvasUnreadRef.current = true; }}
                                        onError={showError}
                                        onReady={() => { }}
                                        onModelerReady={m => {
                                            modelerRef.current = m;
                                            const stack = m.get('commandStack');
                                            const read = () => setCanvasHistory({ undo: stack.canUndo(), redo: stack.canRedo() });
                                            m.get('eventBus').on('commandStack.changed', read);
                                            m.get('eventBus').on('import.done', read);
                                            read();
                                        }}
                                        highlightStepIds={Array.from(aiChangedStepIds)}
                                        onStepHover={(id, rect) => setHoveredStep(id && rect ? { id, rect } : null)}
                                    />
                                </div>
                            </div>
                        )}

                    </div>
                )}

                {/* FICHE & EXPORT : la fiche Word et les téléchargements */}
                {activeSection === 'fiche' && (
                    bpmnXml && data.length > 0 ? (
                        <DocumentExportPanel
                            data={data}
                            enrichments={enrichments}
                            processMetadata={DEFAULT_PROCESS_METADATA}
                            bpmnXml={bpmnXml}
                            diagramCaptureFn={captureBpmnDiagram}
                            initialMeta={procedure.metadata}
                            onSuccess={showSuccess}
                            onError={showError}
                        />
                    ) : <p className="text-sm text-slate-500">La fiche est disponible dès que la procédure a des étapes.</p>
                )}

                {/* ══════════════════════════════════════════════
                    DESCRIPTIONS
                ══════════════════════════════════════════════ */}
                {activeSection === 'descriptions' && (
                    <div className="max-w-3xl space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-base font-bold text-slate-800">Descriptions des étapes</h3>
                        </div>

                        {data.length === 0 ? (
                            <div className="bg-white rounded-xl border border-slate-200 px-5 py-10 text-center text-slate-400 text-sm">
                                Aucune étape disponible. Générez le workflow via le Chat IA.
                            </div>
                        ) : (
                            <div className="space-y-3">
                                {data.map((row, idx) => {
                                    const enr = enrichments.get(row.id);
                                    const isAiChanged = aiChangedStepIds.has(row.id);
                                    return (
                                        <div key={row.id} className={`bg-white rounded-xl border overflow-hidden ${isAiChanged ? 'border-amber-300' : 'border-slate-200'}`}>
                                            <div className={`flex items-center gap-3 px-5 py-3 border-b border-slate-100 ${isAiChanged ? 'bg-amber-50 border-l-4 border-l-amber-400' : 'bg-slate-50'}`}>
                                                <span className="flex-shrink-0 w-6 h-6 bg-slate-200 text-slate-700 rounded-full flex items-center justify-center text-xs font-bold">
                                                    {idx + 1}
                                                </span>
                                                <ScreenHoverTarget toolName={row.outil} screenIds={enrichments.get(row.id)?.ecrans} className="flex-1 text-sm font-semibold text-slate-800">{row.étape}</ScreenHoverTarget>
                                                {isAiChanged && <span className="rounded-full bg-amber-400 px-1.5 py-0.5 text-[9px] font-bold text-white">IA</span>}
                                                {row.département && (
                                                    <span className="text-xs text-slate-400 bg-slate-100 px-2 py-0.5 rounded-full">
                                                        {row.département}
                                                    </span>
                                                )}
                                            </div>
                                            <div className="px-5 py-4">
                                                {!editable ? (
                                                    <>
                                                        <p className="text-sm text-slate-700 whitespace-pre-wrap leading-relaxed">
                                                            {enr?.descriptif || <span className="text-slate-400 italic">Aucune description</span>}
                                                        </p>
                                                        {enr?.source?.fichier && <div className="mt-1.5"><SourceCitation source={enr.source} /></div>}
                                                    </>
                                                ) : (
                                                    <textarea
                                                        value={enrichments.get(row.id)?.descriptif || ''}
                                                        onChange={e => {
                                                            const cur = enrichments.get(row.id) ?? emptyEnrichment(row.id);
                                                            const next = new Map(enrichments);
                                                            next.set(row.id, { ...cur, descriptif: e.target.value });
                                                            setEnrichments(next);
                                                        }}
                                                        placeholder={`Description de l'étape "${row.étape}"…`}
                                                        rows={3}
                                                        className="w-full text-sm px-3 py-2 border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-petrole/30 focus:border-petrole resize-y leading-relaxed"
                                                    />
                                                )}
                                                {editable && enr?.source?.fichier && <div className="mt-1.5"><SourceCitation source={enr.source} /></div>}
                                            </div>
                                        </div>
                                    );
                                })}
                            </div>
                        )}
                    </div>
                )}

                {/* ══════════════════════════════════════════════
                    OUTILS
                ══════════════════════════════════════════════ */}
                {activeSection === 'outils' && (
                    <div className="max-w-4xl space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-base font-bold text-slate-800">Applicatifs par étape</h3>
                        </div>

                        {data.length === 0 ? (
                            <div className="bg-white rounded-xl border border-slate-200 px-5 py-10 text-center text-slate-400 text-sm">
                                Aucune étape disponible.
                            </div>
                        ) : (
                            <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
                                <table className="w-full text-sm">
                                    <thead>
                                        <tr className="bg-slate-50 border-b border-slate-200">
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide w-10">#</th>
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide">Étape</th>
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide w-36">Acteur</th>
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide w-56">Applicatif</th>
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide">Écrans</th>
                                            <th className="text-left px-4 py-3 text-xs font-semibold text-slate-500 uppercase tracking-wide w-10" />
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-slate-100">
                                        {data.map((row, idx) => (
                                            <tr key={row.id} className={aiChangedStepIds.has(row.id) ? 'bg-amber-50 border-l-4 border-l-amber-400' : 'hover:bg-slate-50/50 transition-colors'}>
                                                <td className="px-4 py-3 text-xs text-slate-400 font-mono">
                                                    {idx + 1}
                                                    {aiChangedStepIds.has(row.id) && <span className="ml-1 rounded-full bg-amber-400 px-1 text-[9px] font-bold text-white align-top">IA</span>}
                                                </td>
                                                <td className="px-4 py-3 text-slate-800 font-medium">
                                                    <ScreenHoverTarget toolName={row.outil} screenIds={enrichments.get(row.id)?.ecrans}>{row.étape}</ScreenHoverTarget>
                                                </td>
                                                <td className="px-4 py-3 text-slate-500 text-xs">{row.acteur || '—'}</td>
                                                <td className="px-4 py-3">
                                                    {!editable ? (
                                                        <span className={row.outil
                                                            ? 'text-slate-800 bg-slate-100 px-2 py-0.5 rounded text-xs font-medium'
                                                            : 'text-slate-400 italic text-xs'}>
                                                            {row.outil || 'Non renseigné'}
                                                        </span>
                                                    ) : (
                                                        <ToolPicker
                                                            value={row.outil || ''}
                                                            onChange={name => changeStepTool(row.id, name)}
                                                            placeholder="Ex: SAP, Core Banking…"
                                                        />
                                                    )}
                                                </td>
                                                <td className="px-4 py-3">
                                                    <StepScreensPicker
                                                        toolName={row.outil || ''}
                                                        value={enrichments.get(row.id)?.ecrans ?? []}
                                                        onChange={ids => updateEnrichment(row.id, { ecrans: ids })}
                                                        readOnly={!editable}
                                                    />
                                                </td>
                                                <td className="px-4 py-3">
                                                    {row.outil && (
                                                        <button type="button" onClick={() => setManagingTool(row.outil)}
                                                            title="Gérer les écrans/champs/codes de cet applicatif"
                                                            className="p-1.5 text-slate-400 hover:text-violet-600 hover:bg-violet-50 rounded-lg">
                                                            <Settings2 className="w-3.5 h-3.5" />
                                                        </button>
                                                    )}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        )}
                    </div>
                )}

                {/* ══════════════════════════════════════════════
                    LIENS
                ══════════════════════════════════════════════ */}
                {activeSection === 'liens' && (
                    <div className="max-w-4xl space-y-4">
                        <div className="flex items-center justify-between">
                            <h3 className="text-base font-bold text-slate-800">Liens avec d'autres process</h3>
                        </div>

                        {/* Nécessite — au niveau de la procédure */}
                        <div className="bg-white rounded-xl border border-slate-200 px-5 py-4 space-y-2">
                            <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Prérequis de cette procédure</p>
                            <ProcessLinksEditor
                                types={['necessite']}
                                value={((meta.necessite as string[] | undefined) ?? [])
                                    .map(cible => ({ type: 'necessite' as const, cible }))}
                                onChange={items => setMeta(prev => ({ ...prev, necessite: items.map(i => i.cible) }))}
                                excludeSessionId={procedure.session_id}
                                readOnly={!editable}
                            />
                        </div>

                        {/* Fait appel à / Déclenche — posés sur les étapes */}
                        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
                            <p className="px-5 pt-4 pb-2 text-xs font-semibold text-slate-500 uppercase tracking-wide">Liens posés sur les étapes</p>
                            {(() => {
                                const source = enrichments;
                                const rows = editable ? data : data.filter(r => source.get(r.id)?.liens?.length);
                                if (rows.length === 0) {
                                    return <p className="px-5 pb-4 text-xs text-slate-400 italic">Aucun lien posé sur les étapes.</p>;
                                }
                                return (
                                    <div className="divide-y divide-slate-100">
                                        {rows.map(row => (
                                            <div key={row.id} className="px-5 py-3 flex gap-4">
                                                <div className="w-56 shrink-0 text-sm text-slate-800 font-medium">
                                                    <span className="text-xs text-slate-400 font-mono mr-1.5">{row.id}</span>{row.étape}
                                                </div>
                                                <div className="flex-1 min-w-0">
                                                    <ProcessLinksEditor
                                                        types={['fait_appel_a', 'declenche']}
                                                        value={source.get(row.id)?.liens ?? []}
                                                        onChange={items => updateEnrichment(row.id, { liens: items as StepLink[] })}
                                                        excludeSessionId={procedure.session_id}
                                                        readOnly={!editable}
                                                    />
                                                </div>
                                            </div>
                                        ))}
                                    </div>
                                );
                            })()}
                        </div>

                        {/* Sens inverse — calculé, jamais saisi ici */}
                        <div className="bg-white rounded-xl border border-slate-200 px-5 py-4 space-y-2">
                            <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">Les autres process vers celui-ci</p>
                            {linksError ? (
                                <p className="text-xs text-red-600">{linksError}</p>
                            ) : !links ? (
                                <Loader2 className="w-4 h-4 animate-spin text-slate-400" />
                            ) : links.entrants.length === 0 ? (
                                <p className="text-xs text-slate-400 italic">Aucun process ne pointe vers celui-ci.</p>
                            ) : (
                                <ul className="space-y-1.5">
                                    {links.entrants.map((l, i) => (
                                        <li key={`${l.session_id}-${l.type}-${l.step_id ?? ''}-${i}`} className="flex items-center gap-2 text-sm">
                                            <span className={`text-[11px] font-semibold px-1.5 py-0.5 rounded border shrink-0 ${LINK_LABELS[l.type].color}`}>
                                                {LINK_LABELS[l.type].inverse}
                                            </span>
                                            <span className="text-slate-800">{l.nom}</span>
                                            {l.step_name && <span className="text-xs text-slate-400 truncate">— étape « {l.step_name} »</span>}
                                        </li>
                                    ))}
                                </ul>
                            )}
                        </div>
                    </div>
                )}
            </div>

            {/* Chat à côté : monté dès la première ouverture puis seulement masqué, la conversation survit au masquage */}
            {chatMounted && chatOpen && <PaneHandle width={chatW} setWidth={setChatW} grows={-1} initial={420} label="Largeur du chat" />}
            {chatMounted && (
                <aside hidden={!chatOpen} aria-label="Chat" style={{ width: chatW }} className="flex min-h-0 shrink-0 flex-col border-l border-slate-200 bg-white">
                    <ChatInterface
                        variant="sidebar"
                        onCollapse={() => setChatOpen(false)}
                        onExpand={onOpenInChat ? () => onOpenInChat(chatHref(procedure.id, VIEW_OF[activeSection] ?? (activeSection as ViewParam), conv.conversationId)) : undefined}
                        currentWorkflow={data}
                        currentEnrichments={enrichments}
                        currentProcedureMetadata={meta}
                        onWorkflowGenerated={handleWorkflowFromChat}
                        onWorkflowPreview={handleWorkflowPreview}
                        onError={showError}
                        onSuccess={showSuccess}
                        procedureId={procedure?.id}
                        initialConversationId={initialConversationId}
                        showTitle
                        restoreGenerated={false}
                        insertText={chatText}
                        onCheckpoint={takeSnapshot}
                        onRestore={restoreSnapshot}
                        onAgentOpenPoint={point => updateOpenPoints([...openPoints, point as unknown as OpenPoint])}
                        onAgentAnswerPoint={(id, answer) => updateOpenPoints(openPoints.map(p => p.id === id ? { ...p, statut: 'repondu', reponse: answer } : p))}
                        conversationProcedures={conv.chatProcedures}
                        activeProcedureKey={conv.activeKey}
                        onSelectProcedure={openChatProcedure}
                        onPickProcedure={() => setPickerOpen(true)}
                        {...conv.chatProps}
                        onConversationChange={id => { conv.chatProps.onConversationChange(id); onConversationChange?.(id); }}
                    />
                </aside>
            )}
            <ReferentialPicker open={pickerOpen} onClose={() => setPickerOpen(false)} inChat={conv.inChat}
                onPick={async id => { try { await conv.attach(id); } catch (e) { showError(e instanceof Error ? e.message : 'Procédure non jointe'); } }} />
            </div>

            {/* Modale sauvegarde */}
            {versionsOpen && (
                <VersionHistoryModal procedureId={procedure.id} currentWorkflow={data}
                    onClose={() => setVersionsOpen(false)} onRestored={handleVersionRestored} />
            )}
            <SaveToBiblioModal
                open={saveModalOpen}
                initialNom={title}
                onClose={() => setSaveModalOpen(false)}
                onConfirm={handleSave}
            />

            {managingTool && (
                <ToolDetailPanel toolName={managingTool} onClose={() => setManagingTool(null)} />
            )}

            {hoveredStep && (() => {
                const row = data.find(r => r.id === hoveredStep.id);
                const ids = enrichments.get(hoveredStep.id)?.ecrans;
                return row?.outil && ids?.length ? <ScreenHoverCard toolName={row.outil} screenIds={ids} anchor={hoveredStep.rect} /> : null;
            })()}
            {walkthroughOpen && (
                // Version enregistrée : la procédure mise en avant sur la carte de son thème
                <ProcessChainView initialWorkflowId={procedure.id} onClose={() => setWalkthroughOpen(false)} />
            )}
        </div>
    );
}
