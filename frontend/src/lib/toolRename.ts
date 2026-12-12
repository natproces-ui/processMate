'use client';

// Renommer ou fusionner un applicatif du référentiel réécrit son nom dans toutes les procédures, côté serveur
// (clinic/manager/tool_references.py). Une procédure ouverte dans un éditeur garde, elle, l'ancien nom dans sa
// copie : sans cette annonce, l'enregistrement suivant le remettrait et l'étape perdrait son applicatif.

import { useEffect, useRef } from 'react';
import type { Table1Row } from '@/logic/types';
import type { TaskEnrichment } from '@/logic/bpmnTypes';
import { normToolName } from '@/lib/toolsApi';

export interface ToolRenamed { olds: string[]; name: string }

const EVENT = 'processmate:tool-renamed';

export function announceToolRenamed(detail: ToolRenamed) {
    window.dispatchEvent(new CustomEvent<ToolRenamed>(EVENT, { detail }));
}

export function useToolRenamed(handler: (r: ToolRenamed) => void) {
    const ref = useRef(handler); ref.current = handler;
    useEffect(() => {
        const on = (e: Event) => ref.current((e as CustomEvent<ToolRenamed>).detail);
        window.addEventListener(EVENT, on);
        return () => window.removeEventListener(EVENT, on);
    }, []);
}


// Même règle que clinic/manager/tool_references.py : une étape peut citer plusieurs applicatifs
// (« DOCFLOW, E-trade ») ; la valeur entière est essayée d'abord (« Outil gel des avoirs / PPE » est un seul nom).
const SPLIT = /(\s*[,;/]\s*|\s+\+\s+)/;

function mentions(value: string | null | undefined, keys: Set<string>): boolean {
    if (!value) return false;
    if (keys.has(normToolName(value))) return true;
    return value.split(SPLIT).filter((_, i) => i % 2 === 0).some(p => keys.has(normToolName(p)));
}

function renameValue(value: string, keys: Set<string>, name: string): string {
    if (keys.has(normToolName(value))) return name;
    const bits = value.split(SPLIT);
    const out: string[] = []; const seen = new Set<string>();
    bits.forEach((b, i) => {
        if (i % 2) return;
        const n = keys.has(normToolName(b)) ? name : b;
        if (seen.has(normToolName(n))) return;
        seen.add(normToolName(n));
        if (out.length) out.push(bits[i - 1]);
        out.push(n);
    });
    return out.join('');
}

const renamer = ({ olds, name }: ToolRenamed) => {
    const keys = new Set(olds.map(normToolName));
    return (v: string | null | undefined): string | null => {
        if (!mentions(v, keys)) return null;
        const next = renameValue(v as string, keys, name);
        return next !== v ? next : null;
    };
};

export function renameToolInRows(rows: Table1Row[], r: ToolRenamed): Table1Row[] {
    const ren = renamer(r);
    return rows.some(x => ren(x.outil)) ? rows.map(x => { const n = ren(x.outil); return n ? { ...x, outil: n } : x; }) : rows;
}

export function renameToolInEnrichments(enr: Map<string, TaskEnrichment>, r: ToolRenamed): Map<string, TaskEnrichment> {
    const ren = renamer(r);
    if (![...enr.values()].some(e => ren(e.applicatif))) return enr;
    return new Map([...enr].map(([k, e]) => { const n = ren(e.applicatif); return [k, n ? { ...e, applicatif: n } : e]; }));
}

const escapeAttr = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
const unescapeAttr = (s: string) => s.replace(/&quot;/g, '"').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');

/** Les formes d'applicatif du logigramme (id Tool_…). */
export function renameToolInXml(xml: string | null, r: ToolRenamed): string | null {
    if (!xml) return xml;
    const ren = renamer(r);
    return xml.replace(/<(?:bpmn:)?serviceTask\b[^>]*>/g, tag => (!tag.includes('id="Tool_') ? tag
        : tag.replace(/\bname="([^"]*)"/, (m, v) => { const n = ren(unescapeAttr(v)); return n ? `name="${escapeAttr(n)}"` : m; })));
}
