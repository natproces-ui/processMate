'use client';

// Le chat de l'éditeur de l'espace de travail, sur le même modèle que le panneau à côté du chat
// (docs/conversation-serveur.md) : la conversation garde sa copie de chaque procédure, le serveur fait foi.
// - avant chaque message, l'éditeur envoie à la conversation ce qu'il affiche (corrections à la main comprises) ;
// - après chaque enregistrement au référentiel, il le déclare enregistré : le chat ne demande pas à tort si le
//   référentiel a changé ;
// - ce que le chat fait à une autre procédure de la conversation (TO BE qu'il vient de créer, procédure jointe) n'est
//   jamais appliqué à celle de l'éditeur : il est signalé, et s'ouvre dans son propre onglet.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { conversationsApi, ProcedureConflict, type StoredProcedure } from '@/lib/conversationsApi';
import { orchestrationApi } from '@/lib/orchestrationApi';

/** Contenu de l'éditeur, sous la forme du référentiel */
export interface EditorContent {
    title: string;
    workflow: unknown[];
    enrichments: Record<string, unknown>;
    procedureMetadata: Record<string, unknown> | null;
    bpmnXml: string | null;
}

/** La version d'une procédure telle que le chat l'a laissée, à relire puis enregistrer dans son éditeur */
export interface ChatVersion {
    conversationId: string;
    key: string;
    version: number;
    title: string;
    workflow: unknown[];
    enrichments: Record<string, unknown>;
    procedureMetadata: Record<string, unknown> | null;
    bpmnXml: string | null;
}

export const contentKey = (c: { workflow?: unknown[]; enrichments?: Record<string, unknown> | null; procedureMetadata?: Record<string, unknown> | null }) =>
    JSON.stringify([c.workflow || [], c.enrichments || {}]);

/** La version du chat vient d'être enregistrée au référentiel (telle quelle ou retouchée dans l'éditeur) : la
 *  conversation le sait, et ne demandera pas si le référentiel a changé */
export async function markChatVersionSaved(cv: ChatVersion, saved: EditorContent, procedureId: string): Promise<void> {
    let version = cv.version;
    if (contentKey(saved) !== contentKey(cv)) {
        try {
            const p = await conversationsApi.editProcedure(cv.conversationId, cv.key, {
                base_version: cv.version, title: saved.title, workflow: saved.workflow, enrichments: saved.enrichments,
                procedureMetadata: saved.procedureMetadata, bpmnXml: saved.bpmnXml,
            });
            version = p.version ?? version + 1;
        } catch { return; }  // la conversation a bougé entre-temps : elle le dira au prochain message
    }
    await conversationsApi.procedureSaved(cv.conversationId, cv.key, procedureId, version).catch(() => null);
}

/** Clé d'une version du référentiel jointe au chat (la même que celle du serveur) */
const refKey = (workflowDbId: string) => `ref:${workflowDbId}`;

export function useEditorConversation(procedureId: string, current: () => EditorContent, isDirty: () => boolean) {
    const conv = useRef<string | null>(null);
    /** la procédure de l'éditeur dans la conversation : sa clé, sa version, ce qui en a été envoyé */
    const mine = useRef<{ key: string; version: number; saved: number | null; sent: string } | null>(null);
    const otherRef = useRef<string | null>(null);
    const [procs, setProcs] = useState<StoredProcedure[]>([]);
    /** versions jointes avant que la conversation existe : le serveur les reprend au premier message */
    const [pending, setPending] = useState<{ id: string; title: string }[]>([]);
    /** autre procédure que le chat vient de créer ou de modifier */
    const [worked, setWorked] = useState<StoredProcedure | null>(null);
    const [conversationId, setConversationId] = useState<string | null>(null);
    const currentRef = useRef(current); currentRef.current = current;
    const dirtyRef = useRef(isDirty); dirtyRef.current = isDirty;

    const learn = useCallback((list: StoredProcedure[]) => {
        const live = list.filter(p => !p.archived);
        setProcs(live);
        setPending(prev => prev.filter(x => !live.some(p => p.workflow_db_id === x.id)));
        const p = live.find(x => x.workflow_db_id === procedureId);
        if (p) mine.current = { key: p.key, version: p.version ?? 1, saved: p.saved_version ?? null, sent: contentKey(p) };
    }, [procedureId]);

    const onConversationChange = useCallback((id: string | null) => {
        conv.current = id;
        setConversationId(id);
        if (!id) { mine.current = null; setProcs([]); setPending([]); setWorked(null); return; }
        conversationsApi.get(id).then(r => { if (conv.current === id && r.procedures) learn(r.procedures); }).catch(() => { /* reprise au prochain tour */ });
    }, [learn]);

    /** Envoie à la conversation ce que l'éditeur affiche ; s'il n'a rien d'inenregistré, le déclare enregistré */
    const flush = useCallback(async () => {
        const id = conv.current;
        if (!id) return;
        let m = mine.current;
        if (!m) {  // conversation plus ancienne, sans cette procédure : elle y entre comme par « Ajouter au chat »
            try { learn((await conversationsApi.attachProcedure(id, procedureId)).procedures); } catch { return; }
            m = mine.current;
            if (!m) return;
        }
        const c = currentRef.current();
        const sent = contentKey(c);
        if (m.sent !== sent) {
            const send = (base: number) => conversationsApi.editProcedure(id, m!.key, {
                base_version: base, title: c.title, workflow: c.workflow, enrichments: c.enrichments,
                procedureMetadata: c.procedureMetadata, bpmnXml: c.bpmnXml,
            });
            let saved: StoredProcedure;
            try { saved = await send(m.version); }
            catch (err) {
                // la copie a changé ailleurs : ce que l'éditeur affiche fait foi, à partir de la version à jour
                if (!(err instanceof ProcedureConflict)) return;
                try { saved = await send(err.procedure.version ?? m.version); } catch { return; }
            }
            m.version = saved.version ?? m.version + 1;
            m.sent = sent;
        }
        if (!dirtyRef.current() && m.saved !== m.version) {
            await conversationsApi.procedureSaved(id, m.key, procedureId, m.version).catch(() => null);
            m.saved = m.version;
        }
    }, [procedureId, learn]);

    const onServerProcedures = useCallback((list: StoredProcedure[], activate?: string) => {
        learn(list);
        const k = otherRef.current ?? activate ?? null;
        otherRef.current = null;
        const p = k ? list.find(x => x.key === k) : null;
        if (p && p.workflow_db_id !== procedureId) setWorked(p);
    }, [learn, procedureId]);

    /** Joindre une version du référentiel au chat, comme on joint un fichier */
    const attach = useCallback(async (workflowDbId: string) => {
        if (workflowDbId === procedureId) return;
        const id = conv.current;
        if (id) {
            await flush();
            learn((await conversationsApi.attachProcedure(id, workflowDbId)).procedures);
            return;
        }
        const r = await orchestrationApi.getProcedure(workflowDbId);
        const title = r.procedure.nom || 'Procédure';
        setPending(prev => prev.some(x => x.id === workflowDbId) ? prev : [...prev, { id: workflowDbId, title }]);
    }, [procedureId, flush, learn]);

    const activeKey = mine.current?.key ?? refKey(procedureId);
    /** Les procédures du chat, celle de l'éditeur en premier, avec ce qu'il affiche */
    const chatProcedures = useMemo((): StoredProcedure[] => {
        const c = current();
        return [
            { key: activeKey, title: c.title, workflow: c.workflow, enrichments: c.enrichments, procedureMetadata: c.procedureMetadata, workflow_db_id: procedureId },
            ...procs.filter(p => p.key !== activeKey && p.workflow_db_id !== procedureId),
            ...pending.map(x => ({ key: refKey(x.id), title: x.title, workflow: [], workflow_db_id: x.id })),
        ];
    }, [procs, pending, activeKey, procedureId, current]);

    /** La version du chat d'une autre procédure, à ouvrir dans son éditeur (null : identique au référentiel) */
    const chatVersionOf = useCallback((p: StoredProcedure): ChatVersion | null => {
        const id = conv.current;
        if (!id || p.saved_version == null || p.version === p.saved_version) return null;
        return {
            conversationId: id, key: p.key, version: p.version ?? 1, title: p.title, workflow: p.workflow || [],
            enrichments: (p.enrichments || {}) as Record<string, unknown>, procedureMetadata: p.procedureMetadata ?? null, bpmnXml: p.bpmnXml ?? null,
        };
    }, []);

    useEffect(() => () => { conv.current = null; }, []);

    return {
        conversationId, activeKey, chatProcedures, worked, dismissWorked: () => setWorked(null), chatVersionOf,
        inChat: new Set(chatProcedures.map(p => p.workflow_db_id).filter(Boolean) as string[]),
        attach, markSaved: flush,
        chatProps: {
            onConversationChange, onServerProcedures, onBeforeSend: flush,
            onOtherProcedureWorked: (k: string) => { otherRef.current = k; },
        },
    };
}
