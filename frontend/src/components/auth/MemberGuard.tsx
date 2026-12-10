'use client';

/**
 * Espace de l'organisation (référentiel, campagnes, orchestration…) : réservé aux membres
 * actifs. Un compte créé librement garde son espace personnel (chat, projets) et voit ici
 * pourquoi il n'a pas encore accès. Le backend applique la même règle (access_control.py).
 * Droits inconnus (serveur injoignable, session expirée) : ni accès ni refus, on le dit.
 */
import { Loader2 } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { DeniedCard, ProblemCard } from '@/components/auth/AccessMessages';

export default function MemberGuard({ children, admin = false }: { children: React.ReactNode; admin?: boolean }) {
    const { access, accessProblem } = useAuth();
    const frame = (card: React.ReactNode) => (
        <main className="h-screen flex items-center justify-center bg-gray-50 px-4">{card}</main>
    );

    if (accessProblem) return frame(<ProblemCard problem={accessProblem} />);
    if (access === null) {
        return (
            <div className="h-screen flex items-center justify-center bg-gray-50" role="status" aria-label="Chargement de vos droits">
                <Loader2 className="w-6 h-6 animate-spin text-petrole" />
            </div>
        );
    }
    if (admin ? access.is_admin : access.member) return <>{children}</>;
    return frame(<DeniedCard access={access} admin={admin} />);
}
