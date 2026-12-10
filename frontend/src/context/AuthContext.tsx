'use client';

import { createContext, useContext, useEffect, useRef, useState } from 'react';
import type { User, Session } from '@supabase/supabase-js';
import { supabase } from '@/lib/supabaseClient';
import { API_CONFIG } from '@/lib/api-config';
import { installApiAuth } from '@/lib/apiAuth';
import { setAccessToken } from '@/lib/authHeaders';

// Jeton ajouté à tous les appels au backend, avant le moindre rendu
installApiAuth();

// ─── Types ────────────────────────────────────────────────────

export type UserProfile = {
  id: string;
  email: string;
  full_name: string | null;
  display_name: string | null;
  avatar_url: string | null;
  phone: string | null;
  job_title: string | null;
  department: string | null;
  global_role: 'admin' | 'validator' | 'process_owner' | 'contributor' | 'viewer';
  status: string | null;
};

export type ProfileUpdates = Partial<Pick<UserProfile,
  'full_name' | 'display_name' | 'avatar_url' | 'phone' | 'job_title' | 'department'
>>;

/** Accès décidé par le backend (GET /api/me) — mêmes règles que manager/access_control.py */
export type OrgRole = 'admin' | 'pilote' | 'contributeur' | 'lecteur';

export type Access = {
  /** membre actif de l'organisation : référentiel, campagnes, orchestration */
  member: boolean;
  /** rôle dans l'organisation (vocabulaire d'organisation, quel que soit le mode) */
  role: OrgRole | null;
  /** active, invited, suspended, organisation_suspendue */
  status: string | null;
  /** administrateur de l'organisation */
  is_admin: boolean;
  can_manage_campaigns: boolean;
  read_only: boolean;
  /** super-admin processMate (console des organisations) */
  is_platform_admin: boolean;
  /** organisations activées côté backend (ORGANISATIONS_ENABLED) */
  organisations_mode: boolean;
  organisation: { id: string; nom: string | null; statut: string | null } | null;
  /** compte libre : invitations d'organisations en attente de sa réponse */
  invitations: { id: string; organisation: string | null; role: OrgRole }[];
};

/**
 * Droits impossibles à lire : ils sont inconnus, ni accordés ni refusés.
 * - injoignable : le serveur ne répond pas (redémarrage, réseau) ; Réessayer relit les droits ;
 * - session_expiree : le serveur ne reconnaît plus la session ; il faut se reconnecter.
 */
export type AccessProblem = 'injoignable' | 'session_expiree';
type MeResult = 'ok' | AccessProblem;

type AuthContextType = {
  user: User | null;
  session: Session | null;
  profile: UserProfile | null;
  /** null tant que /api/me n'a pas répondu (ou s'il n'a pas pu répondre : voir accessProblem) */
  access: Access | null;
  /** pourquoi les droits sont inconnus ; null quand ils sont lus */
  accessProblem: AccessProblem | null;
  /** relit les droits (Réessayer) */
  refreshAccess: () => Promise<void>;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<{ error: string | null }>;
  signUp: (email: string, password: string, fullName: string, jobTitle?: string, department?: string) => Promise<{ error: string | null; needsConfirmation: boolean }>;
  signOut: () => Promise<void>;
  updateProfile: (updates: ProfileUpdates) => Promise<{ error: string | null }>;
};

// ─── Context ──────────────────────────────────────────────────

const AuthContext = createContext<AuthContextType | null>(null);

// ─── Provider ─────────────────────────────────────────────────

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser]       = useState<User | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [access, setAccess] = useState<Access | null>(null);
  const [accessProblem, setAccessProblem] = useState<AccessProblem | null>(null);
  /** serveur injoignable : on relit les droits au retour sur l'onglet */
  const problemRef = useRef<AccessProblem | null>(null);
  problemRef.current = accessProblem;
  useEffect(() => {
    const retry = () => {
      if (problemRef.current !== 'injoignable' || document.visibilityState !== 'visible') return;
      void fetchMe();
    };
    window.addEventListener('focus', retry);
    document.addEventListener('visibilitychange', retry);
    // Un refus du serveur pendant le travail (manager/access_denials.py) : session expirée, ou droits
    // changés entre-temps (compte suspendu, retiré de l'organisation) qu'on relit pour afficher l'état juste
    const onDenied = (e: Event) => {
      const code = (e as CustomEvent<{ code?: string }>).detail?.code;
      if (code === 'session_expiree') { setAccess(null); setAccessProblem('session_expiree'); }
      else if (code === 'pas_membre' || code === 'compte_suspendu' || code === 'organisation_suspendue') void fetchMe();
    };
    window.addEventListener('processmate:access-denied', onDenied);
    return () => {
      window.removeEventListener('focus', retry);
      document.removeEventListener('visibilitychange', retry);
      window.removeEventListener('processmate:access-denied', onDenied);
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const [loading, setLoading] = useState(true);

  /** Profil + droits via le backend. Une réponse lue efface le problème ; sinon on dit lequel. */
  const fetchMe = async (): Promise<MeResult> => {
    try {
      const controller = new AbortController();
      const tid = setTimeout(() => controller.abort(), 6_000);
      const res = await fetch(API_CONFIG.getFullUrl('/api/me'), { signal: controller.signal });
      clearTimeout(tid);
      // 401 : le serveur répond et ne reconnaît pas la session ; toute autre erreur : il ne peut pas répondre
      if (res.status === 401) { setAccess(null); setAccessProblem('session_expiree'); return 'session_expiree'; }
      if (!res.ok) return 'injoignable';
      const me = await res.json();
      setAccess({
        member: !!me.member, role: me.role ?? null, status: me.status ?? null, is_admin: !!me.is_admin,
        can_manage_campaigns: !!me.can_manage_campaigns, read_only: !!me.read_only,
        is_platform_admin: !!me.is_platform_admin, organisations_mode: !!me.organisations_mode,
        organisation: me.organisation ?? null,
        invitations: Array.isArray(me.invitations) ? me.invitations : [],
      });
      setAccessProblem(null);
      if (me.profile) setProfile(me.profile as UserProfile);
      return 'ok';
    } catch {
      return 'injoignable';
    }
  };

  const fetchProfile = async (userId: string, email?: string): Promise<void> => {
    // Un serveur qui redémarre (mise en ligne) ou lent ne doit pas faire croire à un compte sans droits :
    // on réessaie avant de conclure, puis on relira les droits au retour sur l'onglet
    for (const wait of [0, 2_000, 5_000]) {
      if (wait) await new Promise(r => setTimeout(r, wait));
      const result = await fetchMe();
      if (result !== 'injoignable') return;
    }
    // Serveur injoignable : droits inconnus (ni accès ni refus) ; le nom vient de sa propre ligne
    setAccess(null);
    setAccessProblem('injoignable');
    const withTimeout = (p: Promise<{ data: any }>): Promise<{ data: any }> =>
      Promise.race([p, new Promise<{ data: null }>(r => setTimeout(() => r({ data: null }), 5_000))]);
    try {
      const { data: byId } = await withTimeout(
        supabase.from('user_profiles').select('*').eq('id', userId).maybeSingle(),
      );

      if (byId) {
        setProfile(byId as UserProfile);
        return;
      }

      // No profile by ID — try email fallback (pre-created profile with different ID)
      if (email) {
        const { data: byEmail } = await withTimeout(
          supabase.from('user_profiles').select('*').eq('email', email).maybeSingle(),
        );
        if (byEmail) {
          setProfile({ ...byEmail, id: userId } as UserProfile);
          return;
        }
      }
    } catch {
      // profile unavailable — continue unauthenticated
    }
  };

  useEffect(() => {
    let cancelled = false;
    // Safety net: if getSession never resolves (Supabase unreachable), unblock the app
    const fallback = setTimeout(() => {
      if (!cancelled) setLoading(false);
    }, 8_000);

    supabase.auth.getSession()
      .then(async ({ data: { session } }) => {
        if (cancelled) return;
        clearTimeout(fallback);
        setAccessToken(session?.access_token ?? null);
        setSession(session);
        setUser(session?.user ?? null);
        try {
          if (session?.user) await fetchProfile(session.user.id, session.user.email ?? undefined);
        } finally {
          if (!cancelled) setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) setLoading(false);
      });

    // Rappel SYNCHRONE : tout appel Supabase (ou au backend) fait ici attendrait le verrou de
    // session tenu pendant ce rappel → blocage. Le travail asynchrone est donc reporté.
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
      setAccessToken(session?.access_token ?? null);
      setSession(session);
      setUser(session?.user ?? null);
      setTimeout(() => {
        void (async () => {
          try {
            if (session?.user) await fetchProfile(session.user.id, session.user.email ?? undefined);
            else { setProfile(null); setAccess(null); setAccessProblem(null); }
          } finally {
            setLoading(false);
          }
        })();
      }, 0);
    });

    return () => {
      cancelled = true;
      clearTimeout(fallback);
      subscription.unsubscribe();
    };
    // Abonnement unique à la session ; fetchProfile n'utilise que des setters (stables)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const signIn = async (email: string, password: string) => {
    const { error } = await supabase.auth.signInWithPassword({ email, password });
    return { error: error?.message ?? null };
  };

  const signUp = async (email: string, password: string, fullName: string, jobTitle?: string, department?: string) => {
    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: {
        data: {
          full_name: fullName,
          job_title: jobTitle || null,
          department: department || null,
        },
      },
    });

    // Profile creation is handled server-side by a PostgreSQL trigger on auth.users

    if (!error && data.user && !data.user.email_confirmed_at) {
      return { error: null, needsConfirmation: true };
    }

    return { error: error?.message ?? null, needsConfirmation: false };
  };

  const updateProfile = async (updates: ProfileUpdates) => {
    if (!user) return { error: 'Non authentifié' };
    try {
      const res = await fetch(API_CONFIG.getFullUrl('/api/me'), {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(updates),
      });
      if (res.ok) {
        setProfile(prev => prev ? { ...prev, ...updates } : prev);
        return { error: null };
      }
      if (res.status !== 404) {
        const err = await res.json().catch(() => ({}));
        return { error: err.detail ?? `Erreur ${res.status}` };
      }
    } catch { /* backend injoignable : écriture directe ci-dessous */ }
    const { error } = await supabase
      .from('user_profiles')
      .update(updates)
      .eq('id', user.id);
    if (!error) setProfile(prev => prev ? { ...prev, ...updates } : prev);
    return { error: error?.message ?? null };
  };

  const signOut = async () => {
    await supabase.auth.signOut();
    setAccessToken(null);
    setProfile(null);
    setAccess(null);
    setAccessProblem(null);
  };

  const refreshAccess = async () => { if (user) await fetchMe(); };

  return (
    <AuthContext.Provider value={{ user, session, profile, access, accessProblem, refreshAccess, loading, signIn, signUp, signOut, updateProfile }}>
      {children}
    </AuthContext.Provider>
  );
}

// ─── Hook ─────────────────────────────────────────────────────

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside <AuthProvider>');
  return ctx;
}
