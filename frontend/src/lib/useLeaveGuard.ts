'use client';

import { useEffect, useRef } from 'react';

/**
 * Prévenir avant de quitter une page qui a des modifications non enregistrées : fermeture ou rechargement de
 * l'onglet du navigateur (message du navigateur), et clic sur un lien de l'application vers une autre page
 * (barre latérale, en-tête). Le routeur de Next ne sait pas bloquer une navigation : le clic est arrêté avant
 * lui, à la capture, et ne passe que si l'on confirme.
 */
export function useLeaveGuard(dirty: boolean, message: string) {
    const messageRef = useRef(message); messageRef.current = message;
    useEffect(() => {
        if (!dirty) return;
        const beforeUnload = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
        const onClick = (e: MouseEvent) => {
            if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
            const a = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null;
            if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download')) return;
            const to = new URL(a.href, window.location.href);
            if (to.origin !== window.location.origin) return;
            if (to.pathname === window.location.pathname && to.search === window.location.search) return;
            if (!window.confirm(messageRef.current)) { e.preventDefault(); e.stopPropagation(); }
        };
        window.addEventListener('beforeunload', beforeUnload);
        document.addEventListener('click', onClick, true);
        return () => {
            window.removeEventListener('beforeunload', beforeUnload);
            document.removeEventListener('click', onClick, true);
        };
    }, [dirty]);
}
