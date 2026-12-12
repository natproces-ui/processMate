'use client';

// Les applicatifs d'une étape en pastilles : deux au plus, puis « +N » (les autres au survol), pour ne pas
// noyer le tableau quand une étape en utilise plusieurs. Avec onRemove, chaque pastille a sa croix.

import { useState } from 'react';
import { X } from 'lucide-react';

export default function ToolChips({ names, max = 2, onRemove, className }: {
    names: string[];
    max?: number;
    onRemove?: (name: string) => void;
    className?: string;
}) {
    const [all, setAll] = useState(false);
    const shown = !all && names.length > max + 1 ? names.slice(0, max) : names;
    const hidden = names.slice(shown.length);
    return (
        <span className={`inline-flex flex-wrap items-center gap-1 min-w-0 ${className ?? ''}`} title={names.length > 1 ? names.join(', ') : undefined}>
            {shown.map(n => (
                <span key={n} className="inline-flex items-center gap-1 max-w-full px-1.5 py-0.5 rounded-md bg-slate-100 text-slate-700 text-xs font-medium">
                    <span className="truncate">{n}</span>
                    {onRemove && (
                        <button type="button" aria-label={`Retirer ${n}`} title={`Retirer « ${n} » de l'étape`}
                            onClick={e => { e.stopPropagation(); onRemove(n); }}
                            onDoubleClick={e => e.stopPropagation()}
                            className="text-slate-400 hover:text-slate-700 shrink-0">
                            <X className="w-3 h-3" />
                        </button>
                    )}
                </span>
            ))}
            {hidden.length > 0 && (
                <button type="button" onClick={e => { e.stopPropagation(); setAll(true); }} onDoubleClick={e => e.stopPropagation()}
                    className="px-1.5 py-0.5 rounded-md bg-slate-50 text-slate-500 text-xs font-medium border border-slate-200 hover:text-slate-700"
                    title={`Afficher aussi : ${hidden.join(', ')}`}>+{hidden.length}</button>
            )}
        </span>
    );
}
