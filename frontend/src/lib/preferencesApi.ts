/** Préférences d'interface du compte (épingles de la barre latérale) — clinic/manager/preferences.py.
 *  available=false : la table n'est pas encore installée, l'interface garde ses préférences dans le navigateur. */
import { API_CONFIG } from '@/lib/api-config';

export interface Preferences { available: boolean; sidebar_pins: string[] | null }

async function call(init: RequestInit = {}): Promise<Preferences> {
    const res = await fetch(API_CONFIG.getFullUrl('/api/me/preferences'), {
        ...init, headers: { 'Content-Type': 'application/json' },
    });
    if (!res.ok) throw new Error(`Erreur ${res.status}`);
    return res.json() as Promise<Preferences>;
}

export const preferencesApi = {
    get: () => call(),
    setPins: (sidebar_pins: string[] | null) => call({ method: 'PUT', body: JSON.stringify({ sidebar_pins }) }),
};
