'use client';

import { API_CONFIG } from './api-config';

const BASE = API_CONFIG.baseUrl;

async function fetchJSON<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const tid = setTimeout(() => controller.abort(), 120_000); // 2min pour la génération Gemini
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...init,
      signal: init?.signal ?? controller.signal,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail ?? `Erreur ${res.status}`);
    }
    return res.json();
  } finally {
    clearTimeout(tid);
  }
}

// ─── Types ────────────────────────────────────────────────────────────────────

export type ScopeType = 'theme' | 'category' | 'subcategory' | 'procedures' | 'applicatif';
export type SpecStatus = 'draft' | 'validated' | 'archived';

export interface SpecificationSummary {
  id: string;
  scope_type: ScopeType;
  scope_id: string | null;
  scope_name: string;
  title: string;
  style: string;
  status: SpecStatus;
  version: number;
  procedure_ids: string[];
  generated_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface Specification extends SpecificationSummary {
  sfd_json: Record<string, unknown>;
  chat_history: ChatMessage[];
}

export interface ChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface SFDTheme {
  name: string;
  label: string;
}

export interface GenerateRequest {
  scope_type: ScopeType;
  scope_id?: string;
  procedure_ids?: string[];
  title?: string;
  style?: string;
  user_instructions?: string;
  source_files?: File[];
  source_urls?: string[];
}

export interface GenerateResponse {
  success: boolean;
  specification: Specification;
  procedure_count: number;
}

export interface ControlePoint {
  nature: 'Écart' | 'À trancher' | 'Information';
  partie: string;
  texte: string;
  source: string;
}

export interface Controle {
  points: ControlePoint[];
  etapes_total: number;
  etapes_couvertes: number;
  couverture: number | null;
  champs_fiche: number;
  champs_proposes: number;
  sources: boolean;
}

export interface ChatRequest {
  message: string;
  chat_history?: ChatMessage[];
}

export interface ChatResponse {
  success: boolean;
  agent_message: string;
  sections_modified: string[];
  sfd_json: Record<string, unknown>;
}

export type Livrable = 'recette' | 'adequation' | 'jira';

export interface Fraicheur {
  a_jour: boolean;
  changements: string[];
  depuis?: string;
}

export interface Rattachement {
  workflow_id: string;
  procedure: string;
  ref: string;
  code: string;
  etape_id: string;
  etape: string;
  ecran_id: string;
  ecran: string;
  cas: string;
}

export interface GenerationJob {
  id: string;
  etat: 'en_cours' | 'termine' | 'echec';
  etape: string;
  duree: number;
  specification: SpecificationSummary | null;
  erreur: string | null;
}

// ─── API Client ───────────────────────────────────────────────────────────────

function generateForm(body: GenerateRequest): FormData {
  const fd = new FormData();
  fd.append('scope_type', body.scope_type);
  if (body.scope_id)          fd.append('scope_id', body.scope_id);
  if (body.procedure_ids)     fd.append('procedure_ids', JSON.stringify(body.procedure_ids));
  if (body.title)             fd.append('title', body.title);
  if (body.style)             fd.append('style', body.style);
  if (body.user_instructions) fd.append('user_instructions', body.user_instructions);
  if (body.source_urls?.length) fd.append('source_urls', JSON.stringify(body.source_urls));
  for (const f of body.source_files ?? []) fd.append('source_files', f);
  return fd;
}

const API = '/api/orchestration/specifications';

export const specificationsApi = {
  /** Lister les specs (allégé, sans sfd_json) */
  list(params?: { status?: SpecStatus; scope_type?: ScopeType }) {
    const qs = new URLSearchParams();
    if (params?.status)     qs.set('status', params.status);
    if (params?.scope_type) qs.set('scope_type', params.scope_type);
    const query = qs.toString() ? `?${qs}` : '';
    return fetchJSON<{ success: boolean; specifications: SpecificationSummary[] }>(
      `${API}${query}`
    );
  },

  /** Lancer la génération en arrière-plan ; l'avancement se lit avec generationStatus */
  startGeneration(body: GenerateRequest) {
    return fetchJSON<{ success: boolean; job_id: string }>(`${API}/generate/start`, {
      method: 'POST', body: generateForm(body), headers: {},
    });
  },

  generationStatus(jobId: string) {
    return fetchJSON<{ success: boolean; job: GenerationJob }>(`${API}/generate/jobs/${jobId}`);
  },

  /** Générer un nouveau SFD depuis un scope (multipart/form-data), réponse une fois enregistré */
  generate(body: GenerateRequest) {
    const fd = generateForm(body);
    const controller = new AbortController();
    // un applicatif cité par une soixantaine de procédures demande plusieurs minutes
    const tid = setTimeout(() => controller.abort(), 600_000);
    return fetch(`${BASE}${API}/generate`, { method: 'POST', body: fd, signal: controller.signal })
      .then(async res => {
        clearTimeout(tid);
        if (!res.ok) {
          const err = await res.json().catch(() => ({ detail: res.statusText }));
          throw new Error((err as any).detail ?? `Erreur ${res.status}`);
        }
        return res.json() as Promise<GenerateResponse>;
      })
      .catch(err => { clearTimeout(tid); throw err; });
  },

  /** Récupérer une spec complète (avec sfd_json) */
  get(id: string) {
    return fetchJSON<{ success: boolean; specification: Specification }>(`${API}/${id}`);
  },

  /** HTML de l'aperçu. Lu par fetch (qui porte le jeton de session) : une <iframe src> ou un
   *  lien direct vers le backend partiraient sans jeton et seraient refusés (« Connexion requise »). */
  async previewHtml(id: string): Promise<string> {
    const res = await fetch(`${BASE}${API}/${id}/preview`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error((err as any).detail ?? `Erreur ${res.status}`);
    }
    return res.text();
  },

  /** Rapport de contrôle : couverture des étapes, points à trancher, écarts */
  controle(id: string) {
    return fetchJSON<{ success: boolean; controle: Controle }>(`${API}/${id}/controle`);
  },

  /** Exporter en Word — ouvre le téléchargement */
  async exportDocx(id: string, title: string) {
    const res = await fetch(`${BASE}${API}/${id}/export`, { method: 'POST' });
    if (!res.ok) throw new Error(`Export échoué (${res.status})`);
    const blob = await res.blob();
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href     = url;
    a.download = `${title.replace(/\s+/g, '_').slice(0, 60)}.docx`;
    a.click();
    URL.revokeObjectURL(url);
  },

  /** Prototype d'écrans (HTML autonome) — ouvre le téléchargement */
  async exportPrototype(id: string, title: string) {
    const res = await fetch(`${BASE}${API}/${id}/prototype`, { method: 'POST' });
    if (!res.ok) throw new Error(`Prototype impossible (${res.status})`);
    const blob = await res.blob();
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href     = url;
    a.download = `Prototype ${title.replace(/[\\/:*?"<>|]/g, '-').slice(0, 70)}.html`;
    a.click();
    URL.revokeObjectURL(url);
  },

  /** Livrables tirés de la spécification : cahier de recette, matrice d'adéquation (Excel), backlog Jira (CSV) */
  async livrable(id: string, kind: Livrable) {
    const res = await fetch(`${BASE}${API}/${id}/livrables/${kind}`);
    if (!res.ok) throw new Error(`Téléchargement impossible (${res.status})`);
    const cd = res.headers.get('Content-Disposition') ?? '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/);
    const name = m ? decodeURIComponent(m[1]) : `${kind}`;
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement('a');
    a.href = url; a.download = name; a.click();
    URL.revokeObjectURL(url);
  },

  /** Ce qui a changé dans la fiche et les procédures depuis la génération (spécification d'applicatif) */
  fraicheur(id: string) {
    return fetchJSON<{ success: boolean; fraicheur: Fraicheur | null }>(`${API}/${id}/fraicheur`);
  },

  /** Liens étape ↔ écran établis par la spécification et absents des procédures */
  rattachements(id: string) {
    return fetchJSON<{ success: boolean; liens: Rattachement[] }>(`${API}/${id}/rattachements`);
  },

  rattacher(id: string, liens: Pick<Rattachement, 'workflow_id' | 'etape_id' | 'ecran_id'>[]) {
    return fetchJSON<{ success: boolean; enregistres: number; procedures_refusees: string[] }>(`${API}/${id}/rattachements`, {
      method: 'POST', body: JSON.stringify({ liens }),
    });
  },

  /** Chat de raffinement */
  chat(id: string, body: ChatRequest) {
    return fetchJSON<ChatResponse>(`${API}/${id}/chat`, {
      method: 'POST',
      body: JSON.stringify(body),
    });
  },

  /** Changer le thème visuel */
  updateStyle(id: string, style: string) {
    return fetchJSON<{ success: boolean; style: string }>(`${API}/${id}/style`, {
      method: 'PATCH',
      body: JSON.stringify({ style }),
    });
  },

  /** Changer le statut */
  updateStatus(id: string, status: SpecStatus) {
    return fetchJSON<{ success: boolean; status: SpecStatus }>(
      `${API}/${id}/status?status=${status}`,
      { method: 'PATCH' }
    );
  },

  /** Supprimer */
  delete(id: string) {
    return fetchJSON<{ success: boolean }>(`${API}/${id}`, { method: 'DELETE' });
  },

  /** Lister les thèmes */
  themes() {
    return fetchJSON<{ success: boolean; themes: SFDTheme[] }>(`${API}/themes`);
  },
};
