// Vues d'une procédure dans l'adresse (?vue=) : les mêmes noms pour les deux éditeurs, l'éditeur de l'espace de
// travail et le panneau à côté du chat. Passer de l'un à l'autre garde la procédure, sa version (AS IS ou TO BE : chacune
// a son identifiant) et la vue ; une vue que l'autre éditeur n'a pas ouvre sa vue d'ensemble.

/** Vues communes aux deux éditeurs */
export type SharedView = 'ensemble' | 'tableau' | 'logigramme' | 'it' | 'fiche' | 'irritants';
/** Rubriques propres à l'éditeur de l'espace de travail */
export type EditorOnlyView = 'caracteristiques' | 'qualite' | 'descriptions' | 'applicatifs' | 'liens' | 'comparer';
export type ViewParam = SharedView | EditorOnlyView;

const SHARED: SharedView[] = ['ensemble', 'tableau', 'logigramme', 'it', 'fiche', 'irritants'];
const ALL: ViewParam[] = [...SHARED, 'caracteristiques', 'qualite', 'descriptions', 'applicatifs', 'liens', 'comparer'];

export const readViewParam = (v: string | null | undefined): ViewParam | undefined =>
    ALL.includes(v as ViewParam) ? (v as ViewParam) : undefined;

/** La vue à ouvrir dans le panneau à côté du chat (ses vues à lui) */
export const sharedView = (v: ViewParam | undefined): SharedView => (v && SHARED.includes(v as SharedView) ? (v as SharedView) : 'ensemble');

/** Adresse de la procédure dans l'éditeur de l'espace de travail (avec la conversation de son chat, s'il y en a une) */
export const editorHref = (procedureId: string, view?: ViewParam, conversationId?: string | null) =>
    `/orchestration?tab=workspace&procedure=${encodeURIComponent(procedureId)}${view && view !== 'ensemble' ? `&vue=${view}` : ''}${conversationId ? `&c=${encodeURIComponent(conversationId)}` : ''}`;

/** Adresse de la procédure à côté du chat */
export const chatHref = (procedureId: string, view?: ViewParam, conversationId?: string | null) => {
    const v = sharedView(view);
    return `/?procedure=${encodeURIComponent(procedureId)}${v !== 'ensemble' ? `&vue=${v}` : ''}${conversationId ? `&c=${encodeURIComponent(conversationId)}` : ''}`;
};

/** Vues du panneau à côté du chat, par leur nom interne */
export type PanelView = 'ensemble' | 'analyse' | 'table' | 'bpmn' | 'it' | 'fiche';
const PANEL_OF: Record<SharedView, PanelView> = { ensemble: 'ensemble', tableau: 'table', logigramme: 'bpmn', it: 'it', fiche: 'fiche', irritants: 'analyse' };
export const panelView = (v: ViewParam | undefined): PanelView => PANEL_OF[sharedView(v)];
export const viewOfPanel = (v: PanelView, comparing = false): ViewParam =>
    comparing ? 'comparer' : (Object.keys(PANEL_OF) as SharedView[]).find(k => PANEL_OF[k] === v) ?? 'ensemble';
