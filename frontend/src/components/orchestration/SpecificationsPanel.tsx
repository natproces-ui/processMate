'use client';

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookOpen, Clock, Download, Eye,
  Loader2, MessageSquare, RefreshCw, Search, Sparkles,
  Trash2, X, AlertCircle, Send,
  Link, Paperclip, Plus, ListChecks, ChevronDown,
} from 'lucide-react';
import { useSearchParams } from 'next/navigation';
import {
  specificationsApi,
  type GenerateRequest,
  type Specification,
  type SpecificationSummary,
  type SpecStatus,
  type ScopeType,
  type ChatMessage,
  type SFDTheme,
  type Controle,
  type Fraicheur,
  type Livrable,
  type Rattachement,
} from '@/lib/specificationsApi';
import { taxonomyApi, type TaxonomyFlat } from '@/lib/taxonomyApi';
import { useProceduresStore } from '@/store/proceduresStore';
import TaxonomyProcedureSelector from '@/components/orchestration/TaxonomyProcedureSelector';
import { toolsApi, type Tool } from '@/lib/toolsApi';

// ─── UTILITAIRES ──────────────────────────────────────────────────────────────

const SCOPE_LABELS: Record<ScopeType, string> = {
  theme: 'Thème',
  category: 'Catégorie',
  subcategory: 'Sous-catégorie',
  procedures: 'Procédures',
  applicatif: 'Applicatif',
};

const STATUS_STYLES: Record<SpecStatus, { bg: string; text: string; label: string }> = {
  draft:     { bg: 'bg-amber-50',  text: 'text-amber-700',  label: 'Brouillon' },
  validated: { bg: 'bg-green-50',  text: 'text-green-700',  label: 'Validé' },
  archived:  { bg: 'bg-gray-100',  text: 'text-gray-500',   label: 'Archivé' },
};

function StatusBadge({ status }: { status: SpecStatus }) {
  const s = STATUS_STYLES[status] ?? STATUS_STYLES.draft;
  return (
    <span className={`inline-flex items-center text-xs font-semibold px-2.5 py-1 rounded-full ${s.bg} ${s.text}`}>
      {s.label}
    </span>
  );
}

function ScopeBadge({ scope }: { scope: ScopeType }) {
  return (
    <span className="inline-flex items-center text-xs font-medium px-2 py-0.5 rounded bg-blue-50 text-blue-700">
      {SCOPE_LABELS[scope] ?? scope}
    </span>
  );
}

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', year: 'numeric' });
}

// ─── ONGLETS ──────────────────────────────────────────────────────────────────

type SubTab = 'generate' | 'library';

function TabBar({ active, onChange }: { active: SubTab; onChange: (t: SubTab) => void }) {
  const tabs: { id: SubTab; label: string; icon: React.ElementType }[] = [
    { id: 'generate', label: 'Générer',      icon: Sparkles },
    { id: 'library',  label: 'Bibliothèque', icon: BookOpen },
  ];
  return (
    <div className="flex border-b border-gray-200 bg-white px-4">
      {tabs.map(t => {
        const Icon = t.icon;
        const isActive = active === t.id;
        return (
          <button
            key={t.id}
            type="button"
            onClick={() => onChange(t.id)}
            className={`flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 -mb-px transition-colors ${
              isActive
                ? 'border-amber-500 text-amber-700'
                : 'border-transparent text-gray-500 hover:text-gray-700'
            }`}
          >
            <Icon className="w-4 h-4" />
            {t.label}
          </button>
        );
      })}
    </div>
  );
}

// ─── MODAL PREVIEW ────────────────────────────────────────────────────────────

interface SFDPreviewModalProps {
  summary: SpecificationSummary;
  onClose: () => void;
  onDeleted?: () => void;
  onRegenerate?: (summary: SpecificationSummary) => void;
}

function SFDPreviewModal({ summary, onClose, onDeleted, onRegenerate }: SFDPreviewModalProps) {
  const [spec, setSpec]               = useState<Specification | null>(null);
  const [loading, setLoading]         = useState(true);
  const [previewKey, setPreviewKey]   = useState(0);
  const [chatInput, setChatInput]     = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [chatHistory, setChatHistory] = useState<ChatMessage[]>([]);
  const [panel, setPanel]             = useState<'preview' | 'chat' | 'controle'>('preview');
  const [controle, setControle]       = useState<Controle | null>(null);
  const [exporting, setExporting]     = useState(false);
  const [html, setHtml]               = useState('');
  const [htmlError, setHtmlError]     = useState('');
  const [fraicheur, setFraicheur]     = useState<Fraicheur | null>(null);

  useEffect(() => {
    if (summary.scope_type !== 'applicatif') return;
    let alive = true;
    specificationsApi.fraicheur(summary.id).then(r => { if (alive) setFraicheur(r.fraicheur); }).catch(() => {});
    return () => { alive = false; };
  }, [summary.id, summary.scope_type]);

  useEffect(() => {
    setLoading(true);
    specificationsApi.get(summary.id)
      .then(r => {
        setSpec(r.specification);
        setChatHistory(r.specification.chat_history ?? []);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [summary.id]);

  // Close on Escape
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onClose]);

  const handleChat = async () => {
    if (!spec || !chatInput.trim()) return;
    const msg = chatInput.trim();
    setChatInput('');
    setChatLoading(true);
    const newHistory: ChatMessage[] = [...chatHistory, { role: 'user', content: msg }];
    setChatHistory(newHistory);
    try {
      const res = await specificationsApi.chat(spec.id, { message: msg, chat_history: newHistory });
      setChatHistory(h => [...h, { role: 'assistant', content: res.agent_message }]);
      setSpec(s => s ? { ...s, sfd_json: res.sfd_json } : s);
      setPreviewKey(k => k + 1);
    } catch (e: any) {
      setChatHistory(h => [...h, { role: 'assistant', content: `Erreur : ${e.message}` }]);
    } finally {
      setChatLoading(false);
    }
  };

  // Aperçu lu avec le jeton de session, puis affiché en srcDoc (une iframe src partirait sans jeton)
  const specId = spec?.id;
  useEffect(() => {
    if (!specId) return;
    let alive = true;
    setHtmlError('');
    specificationsApi.previewHtml(specId)
      .then(h => { if (alive) setHtml(h); })
      .catch((e: Error) => { if (alive) setHtmlError(e.message); });
    return () => { alive = false; };
  }, [specId, previewKey]);

  useEffect(() => {
    if (!specId || panel !== 'controle') return;
    let alive = true;
    specificationsApi.controle(specId).then(r => { if (alive) setControle(r.controle); }).catch(() => {});
    return () => { alive = false; };
  }, [specId, panel, previewKey]);

  const openFullScreen = () => {
    if (!html) return;
    const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  return (
    /* backdrop */
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm sm:p-4"
      onClick={onClose}
    >
      {/* panel — stop propagation so clicks inside don't close ; plein écran sur téléphone */}
      <div
        className="relative bg-white sm:rounded-2xl shadow-2xl flex flex-col overflow-hidden w-full h-full sm:w-[90vw] sm:h-[90vh] max-w-[1400px]"
        onClick={e => e.stopPropagation()}
      >
        {/* ── header : titre puis actions, sur deux lignes en dessous de md ── */}
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 px-3 sm:px-5 py-2.5 sm:py-3 border-b border-gray-100 shrink-0">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0 flex-1 basis-full md:basis-0">
            <StatusBadge status={summary.status} />
            <ScopeBadge scope={summary.scope_type} />
            <span className="font-semibold text-gray-800 truncate text-sm">{summary.title}</span>
            <span className="text-xs text-gray-400 shrink-0 hidden lg:block">{summary.scope_name}</span>
          </div>
          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0 w-full md:w-auto">
            {/* panel toggle */}
            <div className="flex rounded-lg border border-gray-200 overflow-hidden text-xs">
              <button
                type="button"
                onClick={() => setPanel('preview')}
                title="Aperçu"
                className={`flex items-center gap-1.5 px-3 py-1.5 font-medium transition-colors ${
                  panel === 'preview' ? 'bg-amber-50 text-amber-700' : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Aperçu</span>
              </button>
              <button
                type="button"
                onClick={() => setPanel('chat')}
                title="Chat"
                className={`flex items-center gap-1.5 px-3 py-1.5 font-medium border-l border-gray-200 transition-colors ${
                  panel === 'chat' ? 'bg-amber-50 text-amber-700' : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                <MessageSquare className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Chat</span>
                {chatHistory.length > 0 && (
                  <span className="bg-amber-500 text-white text-[10px] rounded-full w-4 h-4 flex items-center justify-center">
                    {Math.floor(chatHistory.length / 2)}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setPanel('controle')}
                title="Contrôle : couverture des étapes, points à trancher, écarts"
                className={`flex items-center gap-1.5 px-3 py-1.5 font-medium border-l border-gray-200 transition-colors ${
                  panel === 'controle' ? 'bg-[#0B6E80]/10 text-[#0B6E80]' : 'text-gray-500 hover:text-gray-700'
                }`}
              >
                <ListChecks className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">Contrôle</span>
              </button>
            </div>

            <LivrablesMenu spec={spec} busy={exporting} setBusy={setExporting} />

            {/* full-screen */}
            {spec && (
              <button
                type="button"
                onClick={openFullScreen}
                disabled={!html}
                title="Ouvrir l'aperçu dans un nouvel onglet"
                className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-gray-50 text-gray-600 rounded-lg hover:bg-gray-100 disabled:opacity-50 transition-colors"
              >
                <Eye className="w-3.5 h-3.5" />
                Plein écran
              </button>
            )}

            {/* close */}
            <button
              type="button"
              onClick={onClose}
              title="Fermer"
              className="ml-auto md:ml-0 p-1.5 rounded-lg hover:bg-gray-100 text-gray-400 hover:text-gray-700 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {fraicheur && !fraicheur.a_jour && (
          <FraicheurBandeau fraicheur={fraicheur} onRegenerate={onRegenerate && spec ? () => onRegenerate(summary) : undefined} />
        )}

        {/* ── body ── */}
        <div className="flex-1 overflow-hidden">
          {loading ? (
            <div className="flex items-center justify-center h-full">
              <Loader2 className="w-6 h-6 animate-spin text-amber-400" />
            </div>
          ) : !spec ? (
            <div className="flex flex-col items-center justify-center h-full text-red-400 gap-2">
              <AlertCircle className="w-8 h-8" />
              <p className="text-sm">Impossible de charger la spécification</p>
            </div>
          ) : panel === 'controle' ? (
            <ControlePanel controle={controle} specId={spec.id} onLinked={() => setPreviewKey(k => k + 1)} />
          ) : panel === 'preview' ? (
            htmlError ? (
              <div className="flex flex-col items-center justify-center h-full text-red-400 gap-2 px-6 text-center">
                <AlertCircle className="w-8 h-8" />
                <p className="text-sm">Aperçu indisponible : {htmlError}</p>
              </div>
            ) : !html ? (
              <div className="flex items-center justify-center h-full">
                <Loader2 className="w-6 h-6 animate-spin text-amber-400" />
              </div>
            ) : (
              <iframe
                srcDoc={html}
                sandbox="allow-scripts allow-popups"
                className="w-full h-full border-0"
                title={spec.title}
              />
            )
          ) : (
            /* chat */
            <div className="flex flex-col h-full max-w-2xl mx-auto">
              <div className="flex-1 overflow-y-auto p-5 space-y-3">
                {chatHistory.length === 0 ? (
                  <div className="text-center py-12 text-gray-400">
                    <MessageSquare className="w-8 h-8 mx-auto mb-3 opacity-30" />
                    <p className="text-sm">Demandez une modification ou posez une question sur le SFD</p>
                  </div>
                ) : chatHistory.map((m, i) => (
                  <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                    <div className={`max-w-[80%] px-4 py-2.5 rounded-2xl text-sm ${
                      m.role === 'user'
                        ? 'bg-amber-600 text-white rounded-br-sm'
                        : 'bg-white border border-gray-200 text-gray-800 rounded-bl-sm'
                    }`}>
                      <p className="whitespace-pre-wrap">{m.content}</p>
                    </div>
                  </div>
                ))}
                {chatLoading && (
                  <div className="flex justify-start">
                    <div className="bg-white border border-gray-200 rounded-2xl rounded-bl-sm px-4 py-3">
                      <Loader2 className="w-4 h-4 animate-spin text-amber-400" />
                    </div>
                  </div>
                )}
              </div>
              <div className="p-4 border-t border-gray-100">
                <div className="flex items-end gap-2">
                  <textarea
                    value={chatInput}
                    onChange={e => setChatInput(e.target.value)}
                    onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleChat(); } }}
                    placeholder="Demandez une modification… (Entrée pour envoyer)"
                    rows={2}
                    className="flex-1 px-3 py-2 border border-gray-200 rounded-xl text-sm resize-none focus:outline-none focus:ring-2 focus:ring-amber-400"
                  />
                  <button
                    type="button"
                    onClick={handleChat}
                    disabled={!chatInput.trim() || chatLoading}
                    title="Envoyer"
                    className="p-2.5 bg-amber-600 text-white rounded-xl hover:bg-amber-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                  >
                    <Send className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ─── CONTRÔLE ────────────────────────────────────────────────────────────────

const LIVRABLES: { k: 'docx' | 'prototype' | Livrable; titre: string; aide: string }[] = [
  { k: 'docx', titre: 'Spécification (Word)', aide: 'Le document complet, à la charte' },
  { k: 'prototype', titre: "Prototype d'écrans (HTML)", aide: "Maquettes saisissables, règles, mode atelier" },
  { k: 'recette', titre: 'Cahier de recette (Excel)', aide: 'Cas de test des déroulés, variantes et règles' },
  { k: 'adequation', titre: "Matrice d'adéquation (Excel)", aide: 'À remplir face au progiciel cible' },
  { k: 'jira', titre: 'Backlog Jira (CSV)', aide: 'Un epic par module, une story par fonction' },
];

function LivrablesMenu({ spec, busy, setBusy }: { spec: Specification | null; busy: boolean; setBusy: (b: boolean) => void }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    window.addEventListener('click', close);
    return () => window.removeEventListener('click', close);
  }, [open]);
  const go = async (k: (typeof LIVRABLES)[number]['k']) => {
    if (!spec) return;
    setOpen(false); setBusy(true);
    try {
      if (k === 'docx') await specificationsApi.exportDocx(spec.id, spec.title);
      else if (k === 'prototype') await specificationsApi.exportPrototype(spec.id, spec.title);
      else await specificationsApi.livrable(spec.id, k);
    } catch (e: any) { alert(e.message); }
    finally { setBusy(false); }
  };
  return (
    <div className="relative">
      <button type="button" onClick={e => { e.stopPropagation(); setOpen(o => !o); }} disabled={busy || !spec}
        aria-haspopup="menu" aria-expanded={open} title="Télécharger un livrable"
        className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-[#0B6E80] text-[#0B6E80] rounded-lg hover:bg-[#0B6E80]/5 disabled:opacity-50 transition-colors">
        {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Download className="w-3.5 h-3.5" />}
        Télécharger <ChevronDown className="w-3 h-3" />
      </button>
      {open && (
        <div role="menu" onClick={e => e.stopPropagation()}
          className="absolute right-0 mt-1 w-72 z-20 bg-white border border-gray-200 rounded-lg shadow-lg py-1">
          {LIVRABLES.map(l => (
            <button key={l.k} type="button" role="menuitem" onClick={() => go(l.k)}
              className="w-full text-left px-3 py-2 hover:bg-gray-50">
              <span className="block text-sm text-gray-900">{l.titre}</span>
              <span className="block text-xs text-gray-600">{l.aide}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function FraicheurBandeau({ fraicheur, onRegenerate }: { fraicheur: Fraicheur; onRegenerate?: () => void }) {
  const [tout, setTout] = useState(false);
  const liste = tout ? fraicheur.changements : fraicheur.changements.slice(0, 3);
  return (
    <div role="status" className="shrink-0 px-3 sm:px-5 py-2.5 border-b border-[#0B6E80]/30 border-l-4 border-l-[#0B6E80] flex flex-wrap items-start gap-x-4 gap-y-2">
      <div className="flex-1 min-w-0 text-xs text-gray-800">
        <p className="font-semibold text-[#0B6E80]">À mettre à jour{fraicheur.depuis ? ` : la fiche ou les procédures ont changé depuis la génération du ${fraicheur.depuis}` : ''}</p>
        <ul className="mt-1 space-y-0.5">{liste.map((c, i) => <li key={i}>{c}</li>)}</ul>
        {fraicheur.changements.length > 3 && (
          <button type="button" onClick={() => setTout(t => !t)} className="mt-1 text-[#0B6E80] underline">
            {tout ? 'Moins' : `Voir les ${fraicheur.changements.length - 3} autres`}
          </button>
        )}
      </div>
      {onRegenerate && (
        <button type="button" onClick={onRegenerate}
          title="Nouvelle génération à partir de la fiche et des procédures actuelles (de 2 à 6 minutes) ; cette version reste dans la bibliothèque"
          className="shrink-0 px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg">
          Régénérer
        </button>
      )}
    </div>
  );
}

function Rattachements({ specId, onLinked }: { specId: string; onLinked: () => void }) {
  const [liens, setLiens] = useState<Rattachement[] | null>(null);
  const [choix, setChoix] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const charger = useCallback(() => {
    specificationsApi.rattachements(specId)
      .then(r => { setLiens(r.liens); setChoix(new Set(r.liens.map((_, i) => i))); })
      .catch(() => setLiens([]));
  }, [specId]);
  useEffect(() => { charger(); }, [charger]);
  if (!liens || !liens.length) return null;
  const groupes = new Map<string, number[]>();
  liens.forEach((l, i) => { const k = `${l.code} ${l.procedure}`; groupes.set(k, [...(groupes.get(k) ?? []), i]); });
  const basculer = (i: number) => setChoix(c => { const n = new Set(c); if (n.has(i)) n.delete(i); else n.add(i); return n; });
  const enregistrer = async () => {
    setBusy(true); setMsg('');
    try {
      const r = await specificationsApi.rattacher(specId, liens.filter((_, i) => choix.has(i)).map(l => ({ workflow_id: l.workflow_id, etape_id: l.etape_id, ecran_id: l.ecran_id })));
      setMsg(`${r.enregistres} lien${r.enregistres > 1 ? 's' : ''} enregistré${r.enregistres > 1 ? 's' : ''} dans les procédures.`
        + (r.procedures_refusees.length ? ` Non enregistrés, faute de droit sur : ${r.procedures_refusees.join(', ')}.` : ''));
      charger(); onLinked();
    } catch (e: any) { setMsg(e.message); }
    finally { setBusy(false); }
  };
  return (
    <section className="mt-8">
      <h3 className="text-sm font-semibold text-gray-900">Relier les étapes aux écrans de la fiche ({liens.length})</h3>
      <p className="text-xs text-gray-600 mt-0.5">
        Les cas d'utilisation nomment l'écran où se fait chaque étape. Enregistrés dans les procédures, ces liens servent
        aux fiches, au prototype et aux prochaines spécifications. Chaque procédure garde une version de l'état précédent.
      </p>
      <div className="mt-2 border-t border-gray-200 divide-y divide-gray-200">
        {[...groupes.entries()].map(([titre, idx]) => (
          <div key={titre} className="py-2">
            <p className="text-xs font-semibold text-gray-800">{titre}</p>
            <ul className="mt-1 space-y-1">
              {idx.map(i => (
                <li key={i}>
                  <label className="flex items-start gap-2 text-sm">
                    <input type="checkbox" checked={choix.has(i)} onChange={() => basculer(i)} className="mt-1 accent-[#0B6E80]" />
                    <span><span className="text-gray-600">Étape {liens[i].etape_id}</span> {liens[i].etape} <span className="text-gray-600">: écran</span> {liens[i].ecran}</span>
                  </label>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" onClick={enregistrer} disabled={busy || !choix.size}
          className="px-3 py-1.5 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
          {busy ? 'Enregistrement…' : `Enregistrer ${choix.size} lien${choix.size > 1 ? 's' : ''} dans les procédures`}
        </button>
        {msg && <p role="status" className="text-xs text-gray-800">{msg}</p>}
      </div>
    </section>
  );
}

function ControlePanel({ controle, specId, onLinked }: { controle: Controle | null; specId: string; onLinked: () => void }) {
  if (!controle) {
    return <div className="flex items-center justify-center h-full"><Loader2 className="w-6 h-6 animate-spin text-[#0B6E80]" /></div>;
  }
  const groups: { nature: string; titre: string; aide: string }[] = [
    { nature: 'Écart', titre: 'Écarts', aide: 'Incohérences à corriger dans la spécification ou dans la fiche.' },
    { nature: 'À trancher', titre: 'Points à trancher en atelier', aide: 'Ce que les sources ne disent pas ou que la spécification propose. Repris dans le document.' },
    { nature: 'Information', titre: 'Informations', aide: '' },
  ];
  const figures = [
    controle.couverture !== null ? [`${controle.couverture} %`, `des étapes couvertes (${controle.etapes_couvertes} sur ${controle.etapes_total})`] : null,
    controle.champs_fiche ? [String(controle.champs_fiche), 'champs repris de la fiche'] : null,
    [String(controle.points.filter(p => p.nature === 'À trancher').length), 'points à trancher'],
    [String(controle.points.filter(p => p.nature === 'Écart').length), 'écarts'],
  ].filter(Boolean) as string[][];
  return (
    <div className="h-full overflow-y-auto">
      <div className="max-w-4xl mx-auto px-4 sm:px-8 py-6">
        <div className="flex flex-wrap gap-x-8 gap-y-3 pb-5 border-b border-gray-200">
          {figures.map(([v, l]) => (
            <div key={l}><p className="text-2xl text-gray-900">{v}</p><p className="text-xs text-gray-600">{l}</p></div>
          ))}
        </div>
        {!controle.sources && (
          <p className="mt-4 text-sm text-gray-600">Spécification hors périmètre applicatif : seuls les contrôles internes au document sont faits.</p>
        )}
        {groups.map(g => {
          const items = controle.points.filter(p => p.nature === g.nature);
          if (!items.length) return null;
          return (
            <section key={g.nature} className="mt-6">
              <h3 className={`text-sm font-semibold ${g.nature === 'Écart' ? 'text-amber-700' : 'text-gray-900'}`}>{g.titre} ({items.length})</h3>
              {g.aide && <p className="text-xs text-gray-600 mt-0.5">{g.aide}</p>}
              <ol className="mt-2 divide-y divide-gray-200 border-t border-gray-200">
                {items.map((p, i) => (
                  <li key={i} className="py-2 text-sm grid sm:grid-cols-[9rem_1fr] gap-x-4">
                    <span className="text-xs text-gray-600">{p.partie}</span>
                    <span>
                      <span className="text-gray-900">{p.texte}</span>
                      {p.source && <span className="block text-xs text-gray-600 mt-0.5">{p.source}</span>}
                    </span>
                  </li>
                ))}
              </ol>
            </section>
          );
        })}
        {!controle.points.length && <p className="mt-6 text-sm text-gray-700">Rien à signaler : tout le document est tiré des sources.</p>}
        {controle.sources && <Rattachements specId={specId} onLinked={onLinked} />}
      </div>
    </div>
  );
}

// ─── ONGLET GÉNÉRER ───────────────────────────────────────────────────────────

const JOB_KEY = 'processmate:spec-generation';

function GenerateTab({ onGenerated, initialToolId }: { onGenerated: (spec: SpecificationSummary) => void; initialToolId?: string }) {
  const { procedures, fetchProcedures } = useProceduresStore();
  const [procedureIds, setProcIds]      = useState<string[]>([]);
  const [title, setTitle]               = useState('');
  const [style, setStyle]               = useState('corporate_blue');
  const [themes, setThemes]             = useState<SFDTheme[]>([]);
  const [taxonomy, setTaxonomy]         = useState<TaxonomyFlat[]>([]);
  const [loading, setLoading]           = useState(false);
  const [error, setError]               = useState('');
  // ── Périmètre : des procédures, ou un applicatif (ses usages dans toutes les procédures) ──
  const [mode, setMode]                 = useState<'procedures' | 'applicatif'>(initialToolId ? 'applicatif' : 'procedures');
  const [tools, setTools]               = useState<Tool[]>([]);
  const [toolId, setToolId]             = useState(initialToolId ?? '');
  const [toolQuery, setToolQuery]       = useState('');

  // ── Sources enrichies ──
  const [userInstructions, setInstructions] = useState('');
  const [sourceFiles, setSourceFiles]       = useState<File[]>([]);
  const [sourceUrls, setSourceUrls]         = useState<string[]>([]);
  const [urlInput, setUrlInput]             = useState('');

  // ── Génération en arrière-plan : la tâche survit au changement d'onglet (reprise via sessionStorage) ──
  const [jobId, setJobId]   = useState<string | null>(() =>
    typeof window === 'undefined' ? null : sessionStorage.getItem(JOB_KEY));
  const [etape, setEtape]   = useState('');
  const [duree, setDuree]   = useState(0);

  useEffect(() => {
    if (!jobId) return;
    setLoading(true);
    let stop = false;
    const fin = () => { stop = true; sessionStorage.removeItem(JOB_KEY); setJobId(null); setLoading(false); };
    const suivre = async () => {
      try {
        const { job } = await specificationsApi.generationStatus(jobId);
        if (stop) return;
        setEtape(job.etape); setDuree(job.duree);
        if (job.etat === 'termine' && job.specification) { fin(); onGenerated(job.specification); return; }
        if (job.etat === 'echec') { fin(); setError(job.erreur ?? 'Erreur de génération'); return; }
      } catch (e: any) {
        if (stop) return;
        fin(); setError(e.message ?? 'Suivi de la génération interrompu'); return;
      }
      setTimeout(() => { if (!stop) void suivre(); }, 3000);
    };
    void suivre();
    return () => { stop = true; };
  }, [jobId, onGenerated]);

  useEffect(() => {
    fetchProcedures();
    taxonomyApi.getFlat().then(r => setTaxonomy(r.nodes ?? [])).catch(() => {});
    specificationsApi.themes().then(r => setThemes(r.themes)).catch(() => {});
  }, [fetchProcedures]);

  useEffect(() => {
    if (mode !== 'applicatif' || tools.length) return;
    toolsApi.search('', 500).then(r => setTools([...r.tools].sort((a, b) => a.name.localeCompare(b.name, 'fr')))).catch(() => {});
  }, [mode, tools.length]);
  const tool = tools.find(t => t.id === toolId);

  // ─── Résolution auto du scope ───
  const childrenMap = useMemo(() => {
    const map: Record<string, TaxonomyFlat[]> = {};
    taxonomy.forEach(n => {
      const pid = n.parent_id || '__root__';
      if (!map[pid]) map[pid] = [];
      map[pid].push(n);
    });
    return map;
  }, [taxonomy]);

  const procsByTaxId = useMemo(() => {
    const map: Record<string, string[]> = {};
    procedures.forEach(p => {
      if (!p.taxonomy_id) return;
      if (!map[p.taxonomy_id]) map[p.taxonomy_id] = [];
      map[p.taxonomy_id].push(p.id);
    });
    return map;
  }, [procedures]);

  const getProcsUnder = useCallback((nodeId: string): string[] => {
    const direct = procsByTaxId[nodeId] || [];
    const nested = (childrenMap[nodeId] || []).flatMap(c => getProcsUnder(c.id));
    return [...direct, ...nested];
  }, [procsByTaxId, childrenMap]);

  const resolveScope = useCallback((): { scope_type: ScopeType; scope_id?: string; scope_name: string } => {
    const selSet = new Set(procedureIds);
    for (const level of ['subcategory', 'category', 'theme'] as const) {
      for (const node of taxonomy.filter(n => n.level === level)) {
        const under = getProcsUnder(node.id);
        if (under.length > 0 && under.length === selSet.size && under.every(id => selSet.has(id))) {
          return { scope_type: level, scope_id: node.id, scope_name: node.name };
        }
      }
    }
    return { scope_type: 'procedures', scope_name: 'Sélection de procédures' };
  }, [procedureIds, taxonomy, getProcsUnder]);

  const scopePreview = resolveScope();

  const addUrl = () => {
    const u = urlInput.trim();
    if (u && !sourceUrls.includes(u)) setSourceUrls(s => [...s, u]);
    setUrlInput('');
  };

  const handleFileDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const files = Array.from(e.dataTransfer.files);
    setSourceFiles(s => [...s, ...files]);
  };

  const handleGenerate = async () => {
    setLoading(true);
    setError('');
    try {
      const scope = mode === 'applicatif' && tool
        ? { scope_type: 'applicatif' as ScopeType, scope_id: tool.id, scope_name: tool.name }
        : resolveScope();
      const body: GenerateRequest = {
        scope_type:        scope.scope_type,
        scope_id:          scope.scope_id,
        procedure_ids:     scope.scope_type === 'procedures' ? procedureIds : undefined,
        title,
        style,
        user_instructions: userInstructions || undefined,
        source_files:      sourceFiles.length  ? sourceFiles  : undefined,
        source_urls:       sourceUrls.length   ? sourceUrls   : undefined,
      };
      const { job_id } = await specificationsApi.startGeneration(body);
      sessionStorage.setItem(JOB_KEY, job_id);
      setEtape('Démarrage'); setDuree(0);
      setJobId(job_id);
    } catch (e: any) {
      setError(e.message ?? 'Erreur de génération');
      setLoading(false);
    }
  };

  const hasExtras = userInstructions.trim() || sourceFiles.length > 0 || sourceUrls.length > 0;

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Compact header */}
      <div className="shrink-0 px-4 py-2 border-b border-gray-100 flex items-center gap-2">
        <Sparkles className="w-3.5 h-3.5 text-amber-500 shrink-0" />
        <span className="text-xs font-semibold text-gray-700">
          {mode === 'applicatif'
            ? 'Choisissez l’applicatif à spécifier'
            : 'Sélectionnez les procédures : cochez un nœud pour tout inclure, ou dépliez pour affiner'}
        </span>
      </div>

      {/* Deux colonnes ; empilées et défilant d'un seul tenant sur téléphone */}
      <div className="flex-1 overflow-y-auto md:overflow-hidden flex flex-col md:flex-row">

        {/* ── Colonne gauche : sélecteur taxonomique ── */}
        <div className="md:flex-1 min-w-0 border-b md:border-b-0 md:border-r border-gray-100 p-3 md:overflow-y-auto">
          <div role="tablist" aria-label="Périmètre de la spécification" className="mb-3 inline-flex rounded-lg border border-gray-200 p-0.5 text-xs">
            {([['procedures', 'Par procédures'], ['applicatif', 'Par applicatif']] as const).map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => setMode(k)}
                className={`rounded-md px-3 py-1 font-medium ${mode === k ? 'bg-[#0B6E80] text-white' : 'text-gray-600 hover:bg-gray-50'}`}>
                {label}
              </button>
            ))}
          </div>
          {mode === 'procedures' ? (
            <TaxonomyProcedureSelector
              procedures={procedures}
              selected={procedureIds}
              onChange={setProcIds}
              maxHeight="calc(100vh - 290px)"
            />
          ) : (
            <div>
              <p className="mb-2 text-xs text-gray-500">
                La spécification décrit ce que l’applicatif doit permettre, d’après sa fiche et les étapes de toutes les procédures qui l’utilisent.
              </p>
              <input value={toolQuery} onChange={e => setToolQuery(e.target.value)} placeholder="Chercher un applicatif"
                aria-label="Chercher un applicatif"
                className="mb-2 w-full rounded-lg border border-gray-200 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-[#0B6E80]/30" />
              <ul aria-label="Applicatifs" className="space-y-0.5 overflow-y-auto max-h-72 md:max-h-[calc(100vh-340px)]">
                {tools.filter(t => t.name.toLowerCase().includes(toolQuery.trim().toLowerCase())).map(t => (
                  <li key={t.id}>
                    <button type="button" onClick={() => setToolId(t.id)} aria-pressed={toolId === t.id}
                      className={`w-full rounded-md px-2.5 py-1.5 text-left text-xs ${toolId === t.id ? 'bg-[#0B6E80]/10 font-semibold text-[#0B6E80]' : 'text-gray-700 hover:bg-gray-50'}`}>
                      {t.name}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {/* ── Colonne droite : options ── */}
        <div className="w-full md:w-72 shrink-0 flex flex-col p-4 gap-3 md:overflow-y-auto">

          {/* Scope détecté */}
          <div className={`rounded-lg px-3 py-2.5 border transition-all ${
            (mode === 'applicatif' ? !!tool : procedureIds.length > 0) ? 'border-amber-200 bg-amber-50' : 'border-gray-100 bg-gray-50'
          }`}>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-1">Périmètre détecté</p>
            {mode === 'applicatif' ? (
              tool ? (
                <>
                  <p className="text-xs font-semibold text-amber-800">Applicatif</p>
                  <p className="text-xs text-gray-600 truncate">{tool.name}</p>
                </>
              ) : <p className="text-xs text-gray-400 italic">Aucun applicatif choisi</p>
            ) : procedureIds.length === 0 ? (
              <p className="text-xs text-gray-400 italic">Aucune sélection</p>
            ) : (
              <>
                <p className="text-xs font-semibold text-amber-800">{SCOPE_LABELS[scopePreview.scope_type]}</p>
                <p className="text-xs text-gray-600 truncate">{scopePreview.scope_name}</p>
                <p className="text-[10px] text-gray-400 mt-0.5">{procedureIds.length} procédure{procedureIds.length > 1 ? 's' : ''}</p>
              </>
            )}
          </div>

          {/* Instructions */}
          <div>
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1.5">
              Instructions <span className="font-normal normal-case text-gray-400">(optionnel)</span>
            </label>
            <textarea
              value={userInstructions}
              onChange={e => setInstructions(e.target.value)}
              placeholder="Ex : focalise sur les règles métier, inclus les cas d'erreur, adapte au contexte bancaire…"
              rows={3}
              className="w-full px-2.5 py-1.5 border border-gray-200 rounded-lg text-xs resize-none focus:outline-none focus:ring-2 focus:ring-amber-400"
            />
          </div>

          {/* Sources — fichiers */}
          <div>
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1.5">
              Sources <span className="font-normal normal-case text-gray-400">(PDF, image, Excel)</span>
            </label>
            <div
              onDrop={handleFileDrop}
              onDragOver={e => e.preventDefault()}
              className="border border-dashed border-gray-300 rounded-lg p-2 text-center cursor-pointer hover:border-amber-400 hover:bg-amber-50 transition-colors"
              onClick={() => document.getElementById('sfd-file-input')?.click()}
            >
              <Paperclip className="w-4 h-4 text-gray-400 mx-auto mb-1" />
              <p className="text-[10px] text-gray-400">Glisser ou cliquer pour ajouter</p>
              <input
                id="sfd-file-input"
                type="file"
                multiple
                accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.xlsx,.xls,.xlsm"
                className="hidden"
                aria-label="Ajouter des fichiers sources"
                onChange={e => setSourceFiles(s => [...s, ...Array.from(e.target.files ?? [])])}
              />
            </div>
            {sourceFiles.length > 0 && (
              <div className="mt-1.5 space-y-1">
                {sourceFiles.map((f, i) => (
                  <div key={i} className="flex items-center gap-1.5 px-2 py-1 bg-gray-50 rounded text-xs text-gray-700">
                    <Paperclip className="w-3 h-3 text-gray-400 shrink-0" />
                    <span className="flex-1 truncate">{f.name}</span>
                    <button type="button" title="Retirer ce fichier" onClick={() => setSourceFiles(s => s.filter((_, j) => j !== i))}
                      className="text-gray-400 hover:text-red-500 shrink-0">
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Sources — URLs */}
          <div>
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1.5">
              URLs <span className="font-normal normal-case text-gray-400">(optionnel)</span>
            </label>
            <div className="flex gap-1">
              <input
                value={urlInput}
                onChange={e => setUrlInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); addUrl(); } }}
                placeholder="https://…"
                className="flex-1 px-2.5 py-1.5 border border-gray-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-amber-400"
              />
              <button type="button" title="Ajouter cette URL" onClick={addUrl}
                className="px-2 py-1.5 bg-gray-100 hover:bg-gray-200 rounded-lg text-gray-600 transition-colors">
                <Plus className="w-3.5 h-3.5" />
              </button>
            </div>
            {sourceUrls.length > 0 && (
              <div className="mt-1.5 space-y-1">
                {sourceUrls.map((u, i) => (
                  <div key={i} className="flex items-center gap-1.5 px-2 py-1 bg-gray-50 rounded text-xs text-gray-700">
                    <Link className="w-3 h-3 text-gray-400 shrink-0" />
                    <span className="flex-1 truncate">{u}</span>
                    <button type="button" title="Retirer cette URL" onClick={() => setSourceUrls(s => s.filter((_, j) => j !== i))}
                      className="text-gray-400 hover:text-red-500 shrink-0">
                      <X className="w-3 h-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Titre */}
          <div>
            <label className="block text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1.5">
              Titre <span className="font-normal normal-case text-gray-400">(optionnel)</span>
            </label>
            <input
              value={title}
              onChange={e => setTitle(e.target.value)}
              placeholder={scopePreview.scope_name || 'Titre du SFD…'}
              className="w-full px-2.5 py-1.5 border border-gray-200 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-amber-400"
            />
          </div>

          {/* spacer */}
          <div className="flex-1" />

          {/* Erreur */}
          {error && (
            <div className="flex items-start gap-2 px-3 py-2 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">
              <AlertCircle className="w-3.5 h-3.5 mt-0.5 shrink-0" />
              {error}
            </div>
          )}

          {/* Bouton */}
          <button
            type="button"
            onClick={handleGenerate}
            disabled={(mode === 'applicatif' ? !tool : procedureIds.length === 0) || loading}
            className="w-full flex items-center justify-center gap-2 px-4 py-2.5 bg-amber-600 text-white rounded-lg font-semibold text-sm hover:bg-amber-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
          >
            {loading ? (
              <><Loader2 className="w-4 h-4 animate-spin" />Génération…</>
            ) : (
              <><Sparkles className="w-4 h-4" />Générer le SFD</>
            )}
          </button>

          {loading && (
            <div role="status" aria-live="polite" className="text-xs text-gray-600 text-center space-y-1">
              {etape && <p className="font-medium text-[#0B6E80]">{etape}{duree > 0 ? ` (${Math.floor(duree / 60)} min ${String(duree % 60).padStart(2, '0')} s)` : ''}</p>}
              <p className="text-[11px] text-gray-500">
                {mode === 'applicatif' ? 'De 2 à 6 minutes selon le nombre de procédures' : '30 à 90 s selon le périmètre'}{hasExtras ? ' et les sources' : ''}.
                {' '}Vous pouvez quitter cet écran : la spécification arrivera dans la bibliothèque.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ─── ONGLET BIBLIOTHÈQUE ──────────────────────────────────────────────────────

function LibraryTab({ onPreview }: { onPreview: (spec: SpecificationSummary) => void }) {
  const [specs, setSpecs]     = useState<SpecificationSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch]   = useState('');
  const [filter, setFilter]   = useState<SpecStatus | 'all'>('all');

  const load = useCallback(() => {
    setLoading(true);
    specificationsApi.list()
      .then(r => setSpecs(r.specifications))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const handleDelete = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    if (!confirm('Supprimer cette spécification ?')) return;
    await specificationsApi.delete(id);
    setSpecs(s => s.filter(x => x.id !== id));
  };

  const filtered = specs.filter(s => {
    const matchSearch = s.title.toLowerCase().includes(search.toLowerCase()) ||
                        s.scope_name.toLowerCase().includes(search.toLowerCase());
    const matchFilter = filter === 'all' || s.status === filter;
    return matchSearch && matchFilter;
  });

  return (
    <div className="flex flex-col h-full">
      {/* Toolbar */}
      <div className="px-4 py-3 border-b border-gray-100 flex items-center gap-3">
        <div className="relative flex-1">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            value={search}
            onChange={e => setSearch(e.target.value)}
            placeholder="Rechercher…"
            className="w-full pl-9 pr-3 py-2 border border-gray-200 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-amber-400"
          />
        </div>
        <select
          value={filter}
          onChange={e => setFilter(e.target.value as any)}
          aria-label="Filtrer par statut"
          className="border border-gray-200 rounded-lg px-2 py-2 text-sm text-gray-600"
        >
          <option value="all">Tous les statuts</option>
          <option value="draft">Brouillon</option>
          <option value="validated">Validé</option>
          <option value="archived">Archivé</option>
        </select>
        <button type="button" onClick={load} title="Actualiser" className="p-2 rounded-lg hover:bg-gray-100 text-gray-500 transition-colors">
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>

      {/* Liste */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {loading ? (
          <div className="flex items-center justify-center h-32">
            <Loader2 className="w-6 h-6 animate-spin text-amber-400" />
          </div>
        ) : filtered.length === 0 ? (
          <div className="text-center py-12 text-gray-400">
            <BookOpen className="w-10 h-10 mx-auto mb-3 opacity-30" />
            <p className="text-sm">Aucune spécification</p>
            <p className="text-xs mt-1">Générez votre premier SFD depuis l'onglet Générer</p>
          </div>
        ) : filtered.map(spec => (
          <button
            key={spec.id}
            type="button"
            onClick={() => onPreview(spec)}
            className="w-full text-left bg-white border border-gray-200 rounded-xl p-4 hover:border-amber-300 hover:shadow-sm transition-all group"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap mb-1">
                  <StatusBadge status={spec.status} />
                  <ScopeBadge scope={spec.scope_type} />
                </div>
                <p className="font-semibold text-gray-800 truncate">{spec.title}</p>
                <p className="text-xs text-gray-500 mt-0.5">{spec.scope_name}</p>
                <div className="flex items-center gap-3 mt-2 text-xs text-gray-400">
                  <span className="flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    {formatDate(spec.created_at)}
                  </span>
                  <span>{spec.procedure_ids?.length ?? 0} procédure{(spec.procedure_ids?.length ?? 0) > 1 ? 's' : ''}</span>
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <span className="text-xs text-gray-400 group-hover:text-amber-600 transition-colors hidden sm:block">Aperçu</span>
                <Eye className="w-4 h-4 text-gray-300 group-hover:text-amber-500 transition-colors" />
                <button
                  type="button"
                  onClick={e => handleDelete(spec.id, e)}
                  title="Supprimer cette spécification"
                  className="p-1.5 rounded-lg hover:bg-red-50 text-gray-300 hover:text-red-500 transition-colors ml-1"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

// ─── COMPOSANT PRINCIPAL ──────────────────────────────────────────────────────

export default function SpecificationsPanel({ onOpenMockups }: { onOpenMockups?: () => void }) {
  const params = useSearchParams();
  const [activeTab, setActiveTab]         = useState<SubTab>('generate');
  const [previewSpec, setPreviewSpec]     = useState<SpecificationSummary | null>(null);
  // l'onglet Générer est remonté (clé) pour reprendre une génération relancée ou un applicatif choisi ailleurs
  const [gen, setGen] = useState<{ key: number; toolId?: string }>(() => ({ key: 0, toolId: params.get('applicatif') ?? undefined }));

  // lien depuis une fiche applicatif alors que le panneau est déjà ouvert
  const applicatifDemande = params.get('applicatif');
  useEffect(() => {
    if (!applicatifDemande) return;
    setGen(g => g.toolId === applicatifDemande ? g : { key: g.key + 1, toolId: applicatifDemande });
    setActiveTab('generate');
  }, [applicatifDemande]);

  const handleRegenerate = useCallback(async (s: SpecificationSummary) => {
    if (!s.scope_id) return;
    try {
      const { job_id } = await specificationsApi.startGeneration({ scope_type: 'applicatif', scope_id: s.scope_id, title: s.title });
      sessionStorage.setItem(JOB_KEY, job_id);
      setPreviewSpec(null);
      setGen(g => ({ key: g.key + 1, toolId: s.scope_id ?? undefined }));
      setActiveTab('generate');
    } catch (e: any) { alert(e.message); }
  }, []);

  const handleGenerated = useCallback((spec: SpecificationSummary) => setPreviewSpec(spec), []);

  return (
    <div className="flex flex-col h-full bg-gray-50">
      {/* Header */}
      <div className="bg-white border-b border-gray-200 px-6 py-3">
        <div className="flex flex-wrap items-center gap-3">
          <div className="w-7 h-7 rounded-lg bg-amber-100 flex items-center justify-center">
            <BookOpen className="w-3.5 h-3.5 text-amber-700" />
          </div>
          <div>
            <h1 className="text-sm font-semibold text-gray-900">Spécifications fonctionnelles</h1>
            <p className="text-xs text-gray-400">SFD générés depuis les procédures ProcessMate</p>
          </div>
          {onOpenMockups && (
            <button type="button" onClick={onOpenMockups} className="ml-auto px-3 py-1.5 text-xs font-medium rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50">
              Maquettes
            </button>
          )}
        </div>
      </div>

      {/* Tabs */}
      <TabBar active={activeTab} onChange={setActiveTab} />

      {/* Content */}
      <div className="flex-1 overflow-hidden">
        {activeTab === 'generate' && <GenerateTab key={gen.key} initialToolId={gen.toolId} onGenerated={handleGenerated} />}
        {activeTab === 'library'  && <LibraryTab  onPreview={setPreviewSpec} />}
      </div>

      {/* Modal preview */}
      {previewSpec && (
        <SFDPreviewModal
          summary={previewSpec}
          onClose={() => setPreviewSpec(null)}
          onRegenerate={handleRegenerate}
        />
      )}
    </div>
  );
}
