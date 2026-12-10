'use client';

/**
 * Messages d'accès : un message par situation, qui dit ce qui se passe et quoi faire.
 * Le serveur décide (manager/access_control.py) ; ces écrans expliquent sans jamais déduire un droit.
 * « Droits inconnus » (serveur injoignable, session expirée) n'affiche ni accès ni refus.
 *
 * Utilisés par MemberGuard (page entière) et par la barre latérale d'AppShell (version courte).
 */
import { useState } from 'react';
import Link from 'next/link';
import { Loader2 } from 'lucide-react';
import { useAuth, type Access, type AccessProblem } from '@/context/AuthContext';
import InvitationBanner from '@/components/home/InvitationBanner';

const primary = 'inline-flex items-center gap-1.5 rounded-lg bg-neutral-900 px-3.5 py-2 text-sm font-medium text-white hover:bg-neutral-700 disabled:opacity-60';
const secondary = 'rounded-lg border border-neutral-300 px-3.5 py-2 text-sm text-neutral-800 hover:bg-neutral-50';
const quiet = 'rounded-lg px-3.5 py-2 text-sm text-neutral-600 hover:text-neutral-900';

/** Se reconnecter, puis revenir sur la page en cours */
export function useReconnect() {
    const { signOut } = useAuth();
    return async () => {
        const next = window.location.pathname + window.location.search;
        await signOut();
        window.location.assign(`/auth/login/?next=${encodeURIComponent(next)}`);
    };
}

function RetryButton({ className = primary, label = 'Réessayer' }: { className?: string; label?: string }) {
    const { refreshAccess } = useAuth();
    const [busy, setBusy] = useState(false);
    return (
        <button type="button" disabled={busy} className={className}
            onClick={async () => { setBusy(true); try { await refreshAccess(); } finally { setBusy(false); } }}>
            {busy && <Loader2 className="w-3.5 h-3.5 animate-spin" />}{label}
        </button>
    );
}

function Card({ title, children, actions }: { title: string; children: React.ReactNode; actions: React.ReactNode }) {
    return (
        <div role="status" className="max-w-md w-full rounded-2xl border border-neutral-200 bg-white p-6 shadow-sm">
            <h1 className="text-lg font-semibold text-neutral-900">{title}</h1>
            <div className="mt-2 space-y-2 text-sm text-neutral-700">{children}</div>
            <div className="mt-5 flex flex-wrap gap-2">{actions}</div>
        </div>
    );
}

const ChatLinks = () => <>
    <Link href="/" className={secondary}>Aller au chat</Link>
    <Link href="/projets" className={secondary}>Mes projets</Link>
</>;

/** Droits inconnus : le serveur ne répond pas, ou ne reconnaît plus la session */
export function ProblemCard({ problem }: { problem: AccessProblem }) {
    const reconnect = useReconnect();
    if (problem === 'session_expiree') {
        return (
            <Card title="Session expirée" actions={<button type="button" className={primary} onClick={() => void reconnect()}>Se reconnecter</button>}>
                <p>Reconnectez-vous pour continuer. Vous reviendrez sur cette page.</p>
            </Card>
        );
    }
    return (
        <Card title="Serveur injoignable" actions={<RetryButton />}>
            <p>processMate ne répond pas pour le moment. Vos droits n&apos;ont pas pu être lus, ils n&apos;ont pas changé.</p>
            <p className="text-neutral-500">Le serveur redémarre parfois après une mise à jour. Réessayez dans un instant.</p>
        </Card>
    );
}

/** Compte connu du serveur, sans accès à la page demandée */
export function DeniedCard({ access, admin = false, invitationsInMenu = false }: {
    access: Access; admin?: boolean;
    /** les invitations sont déjà dans la barre latérale de la page : on y renvoie, sans second bouton */
    invitationsInMenu?: boolean;
}) {
    const { user } = useAuth();
    const reconnect = useReconnect();
    const org = access.organisation?.nom;
    const email = user?.email;

    if (access.is_platform_admin && !admin) {
        // Super-admin : n'est membre d'aucune organisation, son espace est la console
        return (
            <Card title="Vous êtes administrateur de la plateforme" actions={<>
                <Link href="/plateforme" className={primary}>Ouvrir la console</Link>
                <Link href="/" className={secondary}>Aller au chat</Link>
            </>}>
                <p>Ce compte gère les espaces des organisations ; il n&apos;accède pas à leurs procédures. Pour travailler
                    dans une organisation, utilisez un compte membre de celle-ci.</p>
            </Card>
        );
    }
    if (access.status === 'organisation_suspendue') {
        return (
            <Card title="L’espace de votre organisation est suspendu" actions={<Link href="/" className={primary}>Aller au chat</Link>}>
                <p>Rien n&apos;est supprimé. Contactez processMate pour le réactiver. Le chat et vos projets personnels restent disponibles.</p>
            </Card>
        );
    }
    if (access.member && admin) {
        return (
            <Card title="Réservé aux administrateurs" actions={<Link href="/espace" className={primary}>Retour à l’accueil</Link>}>
                <p>Cette page sert à gérer les comptes et leurs droits. Pour changer un rôle ou ajouter une personne,
                    adressez-vous à l&apos;administrateur{org ? ` de ${org}` : ' de votre organisation'}.</p>
            </Card>
        );
    }
    if (access.status === 'suspended') {
        return (
            <Card title="Votre accès est suspendu" actions={<ChatLinks />}>
                <p>Un administrateur{org ? ` de ${org}` : ''} a suspendu votre accès au référentiel. Contactez-le pour le rétablir.
                    Le chat et vos projets restent disponibles.</p>
            </Card>
        );
    }
    // Pas encore membre : la cause la plus fréquente d'une invitation non reçue est une autre adresse
    const invited = access.invitations.length > 0;
    const unconfirmed = !!user && !user.email_confirmed_at;
    return (
        <Card title={invited ? 'Une invitation vous attend' : 'Votre compte n’a pas encore accès à l’espace de l’organisation'} actions={<>
            {!invited && <ChatLinks />}
            <RetryButton className={quiet} label="Vérifier à nouveau" />
            <button type="button" className={quiet} onClick={() => void reconnect()}>Changer de compte</button>
        </>}>
            {email && <p>Vous êtes connecté avec <span className="font-medium text-neutral-900">{email}</span>.</p>}
            {invited ? (invitationsInMenu
                ? <p>Répondez-y dans le menu de gauche, sous vos conversations : Rejoindre ou Refuser.</p>
                : <InvitationBanner />)
                : access.organisation ? (
                    <p>Votre compte est rattaché à {org || 'une organisation'}. Un de ses administrateurs doit l&apos;activer.</p>
                ) : (
                    <p>Pour rejoindre l&apos;espace de votre organisation, demandez à son administrateur de vous inviter avec
                        cette adresse. Si l&apos;invitation a été envoyée à une autre adresse, connectez-vous avec celle-ci.</p>
                )}
            {!invited && unconfirmed && (
                <p className="text-neutral-500">Confirmez d&apos;abord cette adresse depuis le message reçu à l&apos;inscription :
                    les invitations n&apos;apparaissent qu&apos;ensuite.</p>
            )}
            {!invited && <p className="text-neutral-500">En attendant, le chat et vos projets restent disponibles.</p>}
        </Card>
    );
}

/** Version courte, en bandeau sous l'en-tête d'AppShell (visible aussi sur téléphone) : droits inconnus */
export function ProblemNotice({ problem }: { problem: AccessProblem }) {
    const reconnect = useReconnect();
    const link = 'inline-flex items-center gap-1.5 shrink-0 font-medium text-petrole hover:underline disabled:opacity-60';
    return (
        <div role="status" className="shrink-0 flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-neutral-200 bg-neutral-50 px-4 py-2 text-sm text-neutral-800">
            <span>
                <span className="font-medium text-neutral-900">{problem === 'session_expiree' ? 'Session expirée.' : 'Serveur injoignable.'}</span>{' '}
                {problem === 'session_expiree' ? 'Reconnectez-vous pour continuer.' : 'Vos droits n’ont pas pu être lus, ils n’ont pas changé.'}
            </span>
            {problem === 'session_expiree'
                ? <button type="button" onClick={() => void reconnect()} className={link}>Se reconnecter</button>
                : <RetryButton className={link} />}
        </div>
    );
}
