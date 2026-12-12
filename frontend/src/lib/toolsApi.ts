// lib/toolsApi.ts — Référentiel d'outils (voir referentiel-outils.md).
// Même conventions que orchestrationApi.ts (fetchJSON, API_CONFIG).

import { API_CONFIG } from './api-config';

const BASE = API_CONFIG.baseUrl;

// ─── Types ────────────────────────────────────────────────────

export interface Tool {
  id: string;
  name: string;
  color: string | null;
  /** Charte graphique (CSS) appliquée aux pages HTML des écrans de l'applicatif. */
  design_css?: string | null;
  // Fiche d'identité (clinic/database/tools_identite.sql) : absente tant que le script n'est pas appliqué
  description?: string | null;
  vendor?: string | null;
  business_owner?: string | null;
  it_owner?: string | null;
  lifecycle?: ToolLifecycle | null;
  criticality?: ToolCriticality | null;
}

export type ToolLifecycle = 'en_projet' | 'en_service' | 'en_remplacement' | 'retire';
export type ToolCriticality = 'haute' | 'moyenne' | 'faible';
export type ToolIdentity = Pick<Tool, 'description' | 'vendor' | 'business_owner' | 'it_owner' | 'lifecycle' | 'criticality'>;
export const LIFECYCLE_LABELS: Record<ToolLifecycle, string> = {
  en_projet: 'En projet', en_service: 'En service', en_remplacement: 'En remplacement', retire: 'Retiré',
};
export const CRITICALITY_LABELS: Record<ToolCriticality, string> = { haute: 'Haute', moyenne: 'Moyenne', faible: 'Faible' };

// case = case à cocher, fichier = dépôt de pièce, affichage = valeur affichée (non saisie)
export type ToolFieldType = 'texte' | 'nombre' | 'date' | 'liste' | 'case' | 'fichier' | 'affichage';

export interface ToolScreenField {
  id: string;
  screen_id: string;
  name: string;
  field_type: ToolFieldType;
  required: boolean;
  example_value: string | null;
  sort_order: number;
}

export interface ToolScreen {
  id: string;
  tool_id: string;
  name: string;
  description: string | null;
  screenshot_path: string | null;
  /** Page de l'écran (HTML sans script), dessinée dans la charte de l'applicatif. */
  html?: string | null;
  fields: ToolScreenField[];
  /** applicatif de l'écran, quand une étape en a plusieurs (fiches réunies) */
  tool_name?: string;
}

export type ToolCodeType = 'transaction' | 'produit' | 'erreur' | 'informatique';

export interface ToolCode {
  id: string;
  tool_id: string;
  code_type: ToolCodeType;
  code: string;
  /** Pertinent seulement pour code_type === 'informatique' (ex: SQL, COBOL, API REST). */
  language: string | null;
  description: string | null;
}

export type ToolRuleType = 'validation' | 'calcul' | 'controle' | 'autre';

export interface ToolBusinessRule {
  id: string;
  tool_id: string;
  rule: string;
  rule_type: ToolRuleType;
  description: string | null;
}

export type ToolDataNature = 'entree' | 'sortie' | 'reference';

export interface ToolDataEntity {
  id: string;
  tool_id: string;
  name: string;
  nature: ToolDataNature;
  description: string | null;
}

export interface ToolDetail {
  tool: Tool;
  screens: ToolScreen[];
  codes: ToolCode[];
  business_rules: ToolBusinessRule[];
  data_entities: ToolDataEntity[];
}

/** Une étape de procédure qui a sélectionné cet écran (TaskEnrichment.ecrans). */
export interface ScreenUsage {
  workflow_id: string;
  procedure_title: string;
  step_id: string;
  step_name: string;
}

/** Une procédure dont des étapes utilisent l'applicatif. */
export interface ToolUsage {
  workflow_id: string;
  procedure_title: string;
  tobe: boolean;
  steps: { id: string; name: string }[];
}

export interface ToolInventory {
  tools: (Tool & { screens: number; etapes: number; procedures: number })[];
  /** cités par des étapes, absents du référentiel */
  unreferenced: { name: string; etapes: number; procedures: number }[];
  /** écritures d'un même nom (casse, espaces, ponctuation, @) ; tool_id null = hors référentiel */
  variants: { name: string; tool_id: string | null; etapes: number }[][];
}

/** Les applicatifs d'une étape : « outil » en cite un ou plusieurs, séparés par une virgule (« DOCKFLOW, E-trade »).
 *  Le « / » n'est pas un séparateur ici : des noms du référentiel en contiennent (« Outil gel des avoirs / PPE »). */
export function splitToolNames(value: string | null | undefined): string[] {
  const seen = new Set<string>();
  return (value ?? '').split(/\s*[,;]\s*/).map(s => s.trim()).filter(s => {
    const k = normToolName(s);
    if (!k || seen.has(k)) return false;
    seen.add(k); return true;
  });
}

export function joinToolNames(names: string[]): string {
  return splitToolNames(names.join(', ')).join(', ');
}

/** Nom comparable : « Share  point » et « share point » désignent le même applicatif. */
export function normToolName(name: string | null | undefined): string {
  return (name ?? '').trim().split(/\s+/).filter(Boolean).join(' ').toLocaleLowerCase('fr');
}

export interface ExtractedField {
  name: string;
  field_type: ToolFieldType;
  required: boolean;
  example_value: string;
}

// ─── Fetch helper — même pattern que orchestrationApi.ts ──────

async function fetchJSON<T>(path: string, options?: RequestInit, timeoutMs = 10_000): Promise<T> {
  const controller = new AbortController();
  const tid = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
      signal: options?.signal ?? controller.signal,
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

export const toolsApi = {
  // ── Outils : recherche / chercher-ou-créer (picker) ──
  search: (q: string, limit = 20) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    return fetchJSON<{ success: boolean; tools: Tool[]; total: number }>(`/api/tools?${params}`);
  },

  createOrGet: (name: string, color?: string) =>
    fetchJSON<{ success: boolean; tool: Tool; created: boolean }>('/api/tools', {
      method: 'POST',
      body: JSON.stringify({ name, color }),
    }),

  getDetail: (toolId: string) =>
    fetchJSON<{ success: boolean } & ToolDetail>(`/api/tools/${toolId}`),

  /** L'applicatif du référentiel qui porte ce nom (aux majuscules et espaces près), sans le créer. */
  findByName: async (name: string): Promise<Tool | null> => {
    const key = normToolName(name);
    if (!key) return null;
    const pick = (tools: Tool[]) => tools.find(t => normToolName(t.name) === key) ?? null;
    const first = pick((await toolsApi.search(key, 50)).tools);
    // un nom ancien du référentiel peut garder des espaces en trop, que la recherche ne retrouve pas
    return first ?? pick((await toolsApi.search('', 500)).tools);
  },

  // ── Gérer le référentiel (pilotage) : le nom est réécrit dans toutes les procédures ──
  rename: (toolId: string, name: string) =>
    fetchJSON<{ success: boolean; tool: Tool; procedures_updated: number }>(`/api/tools/${toolId}`, {
      method: 'PUT',
      body: JSON.stringify({ name }),
    }, 60_000),

  /** Fiche d'identité : une chaîne vide efface la valeur */
  updateIdentity: (toolId: string, identity: { [K in keyof ToolIdentity]?: string }) =>
    fetchJSON<{ success: boolean; tool: Tool }>(`/api/tools/${toolId}`, {
      method: 'PUT',
      body: JSON.stringify(identity),
    }),

  usages: (toolId: string) =>
    fetchJSON<{ success: boolean; usages: ToolUsage[] }>(`/api/tools/${toolId}/usages`),

  merge: (toolId: string, intoId: string) =>
    fetchJSON<{ success: boolean; tool: Tool; procedures_updated: number }>(`/api/tools/${toolId}/merge`, {
      method: 'POST',
      body: JSON.stringify({ into_id: intoId }),
    }, 60_000),

  /** Référentiel > Applicatifs : usage de chaque applicatif, noms cités hors référentiel, écritures à unifier. */
  inventory: () =>
    fetchJSON<ToolInventory & { success: boolean }>('/api/tools/inventory', undefined, 30_000),

  /** Remplacer, dans toutes les procédures, des noms cités par celui de l'applicatif. */
  attach: (toolId: string, names: string[]) =>
    fetchJSON<{ success: boolean; tool: Tool; procedures_updated: number }>(`/api/tools/${toolId}/attach`, {
      method: 'POST',
      body: JSON.stringify({ names }),
    }, 60_000),

  remove: (toolId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/${toolId}`, { method: 'DELETE' }),

  // ── Écrans ──
  addScreen: async (toolId: string, name: string, description: string, screenshot?: File) => {
    const form = new FormData();
    form.append('name', name);
    form.append('description', description);
    if (screenshot) form.append('screenshot', screenshot);
    // Upload multipart — pas fetchJSON, qui force Content-Type: application/json et
    // casserait le boundary multipart (voir MultiDocUpload.tsx pour le même pattern).
    const res = await fetch(`${BASE}/api/tools/${toolId}/screens`, { method: 'POST', body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail ?? `Erreur ${res.status}`);
    return data as { success: boolean; screen: ToolScreen };
  },

  // Vue inverse : pour chaque écran de l'outil, les étapes qui l'utilisent
  getScreenUsages: (toolId: string) =>
    fetchJSON<{ success: boolean; usages: Record<string, ScreenUsage[]> }>(`/api/tools/${toolId}/screen-usages`),

  screenshotUrl: (screenId: string) => `${BASE}/api/tools/screens/${screenId}/screenshot`,

  deleteScreen: (screenId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/screens/${screenId}`, { method: 'DELETE' }),

  // ── Champs ──
  addField: (screenId: string, field: Omit<ToolScreenField, 'id' | 'screen_id' | 'sort_order'>) =>
    fetchJSON<{ success: boolean; field: ToolScreenField }>(`/api/tools/screens/${screenId}/fields`, {
      method: 'POST',
      body: JSON.stringify(field),
    }),

  updateField: (fieldId: string, patch: Partial<Omit<ToolScreenField, 'id' | 'screen_id'>>) =>
    fetchJSON<{ success: boolean; field: ToolScreenField }>(`/api/tools/fields/${fieldId}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  deleteField: (fieldId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/fields/${fieldId}`, { method: 'DELETE' }),

  // ── Extraction des champs assistée par IA — propose, ne sauvegarde rien ──
  // Timeout allongé (pas les 10s par défaut) : le backend peut tenter jusqu'à deux
  // modèles (GeminiModelManager, fallback Flash → Flash Lite) à 45s chacun côté
  // serveur — un timeout client à 10s abortait la requête avant toute réponse
  // possible ("signal is aborted without reason").
  extractFields: (screenId: string) =>
    fetchJSON<{ success: boolean; fields: ExtractedField[] }>(`/api/tools/screens/${screenId}/extract-fields`, {
      method: 'POST',
    }, 100_000),

  // ── Codes (catalogue par outil) ──
  addCode: (toolId: string, code: Omit<ToolCode, 'id' | 'tool_id'>) =>
    fetchJSON<{ success: boolean; code: ToolCode }>(`/api/tools/${toolId}/codes`, {
      method: 'POST',
      body: JSON.stringify(code),
    }),

  deleteCode: (codeId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/codes/${codeId}`, { method: 'DELETE' }),

  // ── Règles de gestion (ce que l'outil impose/vérifie) ──
  addRule: (toolId: string, rule: Omit<ToolBusinessRule, 'id' | 'tool_id'>) =>
    fetchJSON<{ success: boolean; rule: ToolBusinessRule }>(`/api/tools/${toolId}/rules`, {
      method: 'POST',
      body: JSON.stringify(rule),
    }),

  deleteRule: (ruleId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/rules/${ruleId}`, { method: 'DELETE' }),

  // ── Données (entités/objets métier manipulés par l'outil) ──
  addDataEntity: (toolId: string, entity: Omit<ToolDataEntity, 'id' | 'tool_id'>) =>
    fetchJSON<{ success: boolean; data_entity: ToolDataEntity }>(`/api/tools/${toolId}/data-entities`, {
      method: 'POST',
      body: JSON.stringify(entity),
    }),

  deleteDataEntity: (entityId: string) =>
    fetchJSON<{ success: boolean }>(`/api/tools/data-entities/${entityId}`, { method: 'DELETE' }),
};
