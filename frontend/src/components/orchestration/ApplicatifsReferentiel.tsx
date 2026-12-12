'use client';

// Référentiel > Applicatifs : la liste des applicatifs de l'organisation, avec leur usage dans les procédures.
// Le pilotage (admin, pilote) y unifie les écritures d'un même nom et range au référentiel les noms que des
// étapes citent sans qu'il les connaisse (procédures antérieures au référentiel, imports). Chaque applicatif
// s'ouvre sur sa fiche (écrans, codes, règles, données ; renommer, fusionner, supprimer).

import { useEffect, useMemo, useState } from 'react';
import { AlertCircle, Check, Loader2, Plus, Search, Server } from 'lucide-react';
import { toolsApi, type ToolInventory } from '@/lib/toolsApi';
import { announceToolRenamed } from '@/lib/toolRename';
import { useAuth } from '@/context/AuthContext';
import ToolDetailPanel from '@/components/orchestration/ToolDetailPanel';

const plural = (n: number, w: string) => `${n} ${w}${n > 1 ? 's' : ''}`;

export default function ApplicatifsReferentiel() {
    const { access } = useAuth();
    const steward = !!access?.can_manage_campaigns;
    const [inv, setInv] = useState<ToolInventory | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState<string | null>(null);
    const [busy, setBusy] = useState<string | null>(null);
    const [search, setSearch] = useState('');
    const [managing, setManaging] = useState<string | null>(null);

    const load = () => toolsApi.inventory().then(r => { setInv(r); setError(null); }).catch(e => setError(e.message || 'Référentiel indisponible'));
    useEffect(() => { void load(); }, []);

    const run = async (key: string, fn: () => Promise<string>) => {
        setBusy(key); setError(null); setNotice(null);
        try { setNotice(await fn()); await load(); }
        catch (e: any) { setError(e.message || 'Opération impossible'); }
        finally { setBusy(null); }
    };

    /** garde un nom du groupe : les applicatifs du référentiel fusionnent, les noms cités sont rattachés */
    const unify = (group: ToolInventory['variants'][number], keep: string) => run('v:' + keep, async () => {
        const kept = group.find(g => g.name === keep)!;
        const targetId = kept.tool_id ?? (await toolsApi.createOrGet(keep)).tool.id;
        const others = group.filter(g => g !== kept);
        for (const o of others.filter(o => o.tool_id)) await toolsApi.merge(o.tool_id!, targetId);
        const cited = others.filter(o => !o.tool_id).map(o => o.name);
        if (cited.length) await toolsApi.attach(targetId, cited);
        announceToolRenamed({ olds: others.map(o => o.name), name: keep });
        return `Unifié sous « ${keep} ».`;
    });

    const add = (name: string) => run('a:' + name, async () => {
        await toolsApi.createOrGet(name);
        return `« ${name} » ajouté au référentiel.`;
    });

    const attach = (name: string, toolId: string) => run('r:' + name, async () => {
        const res = await toolsApi.attach(toolId, [name]);
        announceToolRenamed({ olds: [name], name: res.tool.name });
        return `« ${name} » rattaché à « ${res.tool.name} » dans ${plural(res.procedures_updated, 'procédure')}.`;
    });

    const q = search.trim().toLocaleLowerCase('fr');
    const tools = useMemo(() => (inv?.tools ?? []).filter(t => !q || t.name.toLocaleLowerCase('fr').includes(q)), [inv, q]);
    const unreferenced = (inv?.unreferenced ?? []).filter(u => !q || u.name.toLocaleLowerCase('fr').includes(q));

    if (!inv && !error) return (
        <div className="flex items-center justify-center py-16 text-gray-400 text-sm"><Loader2 className="w-4 h-4 animate-spin mr-2" />Chargement des applicatifs…</div>
    );

    return (
        <div className="max-w-5xl mx-auto p-6 space-y-5">
            <div className="flex items-center gap-3">
                <div className="flex-1">
                    <h2 className="text-base font-bold text-gray-900">Applicatifs</h2>
                    <p className="text-xs text-gray-500">{plural(inv?.tools.length ?? 0, 'applicatif')} au référentiel{inv?.unreferenced.length ? `, ${plural(inv.unreferenced.length, 'nom')} cité${inv.unreferenced.length > 1 ? 's' : ''} hors référentiel` : ''}</p>
                </div>
                <div className="relative">
                    <Search className="w-3.5 h-3.5 text-gray-400 absolute left-2.5 top-1/2 -translate-y-1/2" />
                    <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Rechercher un applicatif"
                        className="pl-8 pr-3 py-1.5 text-sm border border-gray-200 rounded-lg w-64" />
                </div>
            </div>

            {notice && <p className="text-sm text-[#0B6E80] flex items-center gap-1.5"><Check className="w-4 h-4" />{notice}</p>}
            {error && <p className="text-sm text-red-700 flex items-center gap-1.5"><AlertCircle className="w-4 h-4" />{error}</p>}

            {steward && !!inv?.variants.length && (
                <section className="bg-white border border-gray-200 rounded-xl">
                    <header className="px-4 py-3 border-b border-gray-100">
                        <h3 className="text-sm font-bold text-gray-800">Écritures à unifier ({inv.variants.length})</h3>
                        <p className="text-xs text-gray-500">Mêmes lettres à la casse, aux espaces, aux accents ou à la ponctuation près. Choisissez le nom à garder : les étapes et logigrammes prennent ce nom.</p>
                    </header>
                    <ul className="divide-y divide-gray-50">
                        {inv.variants.map(g => <VariantRow key={g.map(x => x.name).join('|')} group={g} busy={busy} onUnify={unify} />)}
                    </ul>
                </section>
            )}

            {!!unreferenced.length && (
                <section className="bg-white border border-gray-200 rounded-xl">
                    <header className="px-4 py-3 border-b border-gray-100">
                        <h3 className="text-sm font-bold text-gray-800">Cités dans les étapes, absents du référentiel ({unreferenced.length})</h3>
                        <p className="text-xs text-gray-500">{steward ? 'Ajoutez-les au référentiel, ou rattachez-les à un applicatif existant quand c’est le même sous un autre nom.' : 'Le pilotage de l’organisation peut les ajouter au référentiel.'}</p>
                    </header>
                    <ul className="divide-y divide-gray-50">
                        {unreferenced.map(u => (
                            <UnreferencedRow key={u.name} item={u} steward={steward} tools={inv?.tools ?? []} busy={busy} onAdd={add} onAttach={attach} />
                        ))}
                    </ul>
                </section>
            )}

            <section className="bg-white border border-gray-200 rounded-xl overflow-hidden">
                <table className="w-full text-sm">
                    <thead className="bg-gray-50 text-[11px] uppercase tracking-wide text-gray-500">
                        <tr>
                            <th className="text-left font-semibold px-4 py-2">Applicatif</th>
                            <th className="text-right font-semibold px-3 py-2 w-24">Écrans</th>
                            <th className="text-right font-semibold px-3 py-2 w-24">Étapes</th>
                            <th className="text-right font-semibold px-4 py-2 w-28">Procédures</th>
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-50">
                        {tools.map(t => (
                            <tr key={t.id} onClick={() => setManaging(t.name)} className="cursor-pointer hover:bg-gray-50" title="Ouvrir la fiche applicatif">
                                <td className="px-4 py-2">
                                    <span className="inline-flex items-center gap-2 font-medium text-gray-800">
                                        <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: t.color || '#9ca3af' }} />{t.name}
                                    </span>
                                </td>
                                <td className="px-3 py-2 text-right text-gray-500">{t.screens || ''}</td>
                                <td className="px-3 py-2 text-right text-gray-500">{t.etapes || ''}</td>
                                <td className="px-4 py-2 text-right text-gray-500">{t.procedures || <span className="text-xs text-gray-400">aucune</span>}</td>
                            </tr>
                        ))}
                        {!tools.length && (
                            <tr><td colSpan={4} className="px-4 py-8 text-center text-sm text-gray-400">
                                <Server className="w-6 h-6 mx-auto mb-2 opacity-30" />{q ? 'Aucun applicatif ne correspond.' : 'Aucun applicatif au référentiel.'}
                            </td></tr>
                        )}
                    </tbody>
                </table>
            </section>

            {managing && <ToolDetailPanel toolName={managing} onClose={() => { setManaging(null); void load(); }} />}
        </div>
    );
}

function VariantRow({ group, busy, onUnify }: {
    group: ToolInventory['variants'][number]; busy: string | null; onUnify: (g: ToolInventory['variants'][number], keep: string) => void;
}) {
    const [keep, setKeep] = useState(group[0].name);
    return (
        <li className="px-4 py-2.5 flex items-center gap-3 flex-wrap">
            <div className="flex-1 flex flex-wrap gap-1.5 min-w-0">
                {group.map(g => (
                    <span key={g.name} className={`text-xs px-2 py-0.5 rounded-md border ${g.name === keep ? 'border-[#0B6E80] text-[#0B6E80] bg-[#0B6E80]/5' : 'border-gray-200 text-gray-600'}`}>
                        {g.name} <span className="text-gray-400">({plural(g.etapes, 'étape')}{g.tool_id ? ', au référentiel' : ''})</span>
                    </span>
                ))}
            </div>
            <select value={keep} onChange={e => setKeep(e.target.value)} aria-label="Nom à garder"
                className="text-xs border border-gray-200 rounded-lg px-2 py-1 bg-white">
                {group.map(g => <option key={g.name} value={g.name}>Garder « {g.name} »</option>)}
            </select>
            <button type="button" onClick={() => onUnify(group, keep)} disabled={!!busy}
                className="px-3 py-1 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                {busy === 'v:' + keep ? 'Unification…' : 'Unifier'}
            </button>
        </li>
    );
}

function UnreferencedRow({ item, steward, tools, busy, onAdd, onAttach }: {
    item: ToolInventory['unreferenced'][number]; steward: boolean; tools: ToolInventory['tools']; busy: string | null;
    onAdd: (name: string) => void; onAttach: (name: string, toolId: string) => void;
}) {
    const [into, setInto] = useState('');
    return (
        <li className="px-4 py-2 flex items-center gap-3">
            <span className="flex-1 min-w-0 truncate text-sm text-gray-800">{item.name}
                <span className="text-xs text-gray-400 ml-2">{plural(item.etapes, 'étape')}, {plural(item.procedures, 'procédure')}</span>
            </span>
            {steward && (
                <>
                    <button type="button" onClick={() => onAdd(item.name)} disabled={!!busy}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-[#0B6E80] border border-[#0B6E80]/40 rounded-lg hover:bg-[#0B6E80]/5 disabled:opacity-50">
                        <Plus className="w-3.5 h-3.5" />{busy === 'a:' + item.name ? 'Ajout…' : 'Ajouter'}
                    </button>
                    <select value={into} onChange={e => setInto(e.target.value)} aria-label={`Rattacher ${item.name} à`}
                        className="text-xs border border-gray-200 rounded-lg px-2 py-1 bg-white max-w-[13rem]">
                        <option value="">Rattacher à…</option>
                        {tools.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
                    </select>
                    <button type="button" onClick={() => onAttach(item.name, into)} disabled={!into || !!busy}
                        className="px-2.5 py-1 text-xs font-semibold text-white bg-[#0B6E80] hover:bg-[#095a69] rounded-lg disabled:opacity-50">
                        {busy === 'r:' + item.name ? 'Rattachement…' : 'Rattacher'}
                    </button>
                </>
            )}
        </li>
    );
}
