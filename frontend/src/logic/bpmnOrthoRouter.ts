// src/logic/bpmnOrthoRouter.ts
//
// Routage orthogonal des flèches d'un logigramme, qui contourne les obstacles.
//
// Chaque flèche suit le chemin à angles droits le moins coûteux sur une grille dont les lignes passent
// le long des étapes, des outils et dans les couloirs qui les séparent : longueur + pénalité par coude,
// + pénalité quand elle croise une flèche déjà tracée, + forte pénalité quand elle en longe une
// (sauf deux flèches qui rejoignent la même étape : elles fusionnent). Elle ne traverse jamais une
// étape, une passerelle, un événement ni l'étiquette d'un outil.
//
// Les côtés des formes servent de ports : une passerelle n'envoie qu'une flèche par pointe, et un côté
// qui reçoit ne sert pas aussi à sortir. Les libellés (Oui / Non, question d'une passerelle, nom d'un
// événement) sont posés ensuite, du côté où ils ne touchent ni forme, ni flèche, ni autre libellé.
//
// Module pur (aucun DOM) : testable hors navigateur.

export type Side = 'top' | 'bottom' | 'left' | 'right';
export type Pt = [number, number];

export interface Rect { x: number; y: number; w: number; h: number }

export interface RNode {
    id: string;
    rect: Rect;
    kind: 'task' | 'gateway' | 'event';
    bottomPortX?: number;      // sortie basse décalée (étiquette d'outil sous le milieu de l'étape)
    leftBusy?: boolean;        // côté gauche pris par le crochet qui relie l'étape à son outil
    label?: string;            // libellé extérieur (passerelle, événement) à poser
}

export interface REdge { id: string; src: string; tgt: string; label: string }

export interface RObstacle { rect: Rect; pad: number }

export interface RouterInput {
    nodes: RNode[];
    obstacles: RObstacle[];    // étiquettes d'outil, etc.
    edges: REdge[];
    area: Rect;                // zone utile (couloirs, sous les en-têtes)
    avoidX: number[];          // traits des couloirs : on ne trace pas dessus
}

export interface RouterOutput {
    routes: Map<string, Pt[]>;
    edgeLabels: Map<string, Rect>;
    nodeLabels: Map<string, Rect>;
}

const PAD = 14;            // marge autour d'une forme
const STUB = PAD + 6;      // premier segment, perpendiculaire au côté
const BEND = 55;           // coût d'un coude
const CROSS = 70;          // coût d'un croisement avec une flèche déjà tracée
const ALONG = 8;           // coût par px quand on longe une autre flèche
const LABEL_W = 90;        // largeur de texte d'un libellé extérieur (bpmn-js)
const CHAR_W = 5.9;        // largeur moyenne d'un caractère à 11 px
const LINE_H = 13.5;

const DIRS: Pt[] = [[1, 0], [0, 1], [-1, 0], [0, -1]];   // droite, bas, gauche, haut
const SIDE_DIR: Record<Side, number> = { right: 0, bottom: 1, left: 2, top: 3 };

const SRC_COST: Record<RNode['kind'], Partial<Record<Side, number>>> = {
    task: { bottom: 0, right: 20, left: 20, top: 140 },
    event: { bottom: 0, right: 15, left: 15, top: 140 },
    gateway: { bottom: 0, right: 0, left: 0, top: 160 },
};
const TGT_COST: Partial<Record<Side, number>> = { top: 0, left: 75, right: 75, bottom: 130 };

function port(n: RNode, s: Side): Pt {
    const r = n.rect;
    if (s === 'top') return [r.x + r.w / 2, r.y];
    if (s === 'bottom') return [n.bottomPortX ?? r.x + r.w / 2, r.y + r.h];
    if (s === 'left') return [r.x, r.y + r.h / 2];
    return [r.x + r.w, r.y + r.h / 2];
}

function stub(n: RNode, s: Side): Pt {
    const [x, y] = port(n, s);
    const [dx, dy] = DIRS[SIDE_DIR[s]];
    return [x + dx * STUB, y + dy * STUB];
}

function inflate(r: Rect, p: number): Rect {
    return { x: r.x - p, y: r.y - p, w: r.w + 2 * p, h: r.h + 2 * p };
}

function inside(r: Rect, x: number, y: number): boolean {
    return x > r.x + 0.01 && x < r.x + r.w - 0.01 && y > r.y + 0.01 && y < r.y + r.h - 0.01;
}

export function overlap(a: Rect, b: Rect): number {
    const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
    const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
    return w > 0 && h > 0 ? w * h : 0;
}

function segHitsRect(a: Pt, b: Pt, r: Rect): boolean {
    const x1 = Math.min(a[0], b[0]), x2 = Math.max(a[0], b[0]);
    const y1 = Math.min(a[1], b[1]), y2 = Math.max(a[1], b[1]);
    return x2 > r.x && x1 < r.x + r.w && y2 > r.y && y1 < r.y + r.h;
}

/** Lignes d'un libellé coupé aux mots, sur la largeur d'un libellé bpmn-js. */
export function labelLines(text: string, width = LABEL_W): number {
    let n = 1, cur = 0;
    for (const w of (text || '').split(/\s+/).filter(Boolean)) {
        const lw = w.length * CHAR_W;
        if (cur && cur + CHAR_W + lw > width) { n++; cur = lw; } else cur += (cur ? CHAR_W : 0) + lw;
    }
    return n;
}

export function labelBox(text: string): { w: number; h: number } {
    const one = (text || '').length * CHAR_W;
    const w = Math.min(LABEL_W, Math.max(18, one + 4));
    return { w, h: labelLines(text) * LINE_H + 2 };
}

// ─── Tas binaire (A*) ────────────────────────────────────────────────────────

class Heap {
    private k: number[] = [];
    private v: number[] = [];
    get size() { return this.k.length; }
    push(key: number, val: number) {
        const k = this.k, v = this.v;
        k.push(key); v.push(val);
        let i = k.length - 1;
        while (i > 0) {
            const p = (i - 1) >> 1;
            if (k[p] <= k[i]) break;
            [k[p], k[i]] = [k[i], k[p]]; [v[p], v[i]] = [v[i], v[p]]; i = p;
        }
    }
    pop(): number {
        const k = this.k, v = this.v;
        const top = v[0];
        const lk = k.pop()!, lv = v.pop()!;
        if (k.length) {
            k[0] = lk; v[0] = lv;
            let i = 0;
            for (;;) {
                const l = 2 * i + 1, r = l + 1;
                let m = i;
                if (l < k.length && k[l] < k[m]) m = l;
                if (r < k.length && k[r] < k[m]) m = r;
                if (m === i) break;
                [k[m], k[i]] = [k[i], k[m]]; [v[m], v[i]] = [v[i], v[m]]; i = m;
            }
        }
        return top;
    }
}

// ─── Routeur ─────────────────────────────────────────────────────────────────

export function routeDiagram(input: RouterInput): RouterOutput {
    const nodes = new Map(input.nodes.map(n => [n.id, n]));
    const blocks: Rect[] = [
        ...input.nodes.map(n => inflate(n.rect, PAD)),
        ...input.obstacles.map(o => inflate(o.rect, o.pad)),
    ];
    const A = input.area;

    // Coordonnées de la grille : bords des obstacles, ports, amorces, milieux des couloirs
    const xsRaw: number[] = [A.x + 6, A.x + A.w - 6];
    const ysRaw: number[] = [A.y + 6, A.y + A.h - 6];
    for (const b of blocks) { xsRaw.push(b.x, b.x + b.w); ysRaw.push(b.y, b.y + b.h); }
    for (const n of input.nodes) {
        for (const s of ['top', 'bottom', 'left', 'right'] as Side[]) {
            const p = port(n, s), t = stub(n, s);
            if (s === 'top' || s === 'bottom') { xsRaw.push(p[0]); ysRaw.push(t[1]); }
            else { ysRaw.push(p[1]); xsRaw.push(t[0]); }
        }
    }
    const avoid = input.avoidX;
    const uniq = (v: number[]) => {
        const s = [...v].filter(Number.isFinite).sort((a, b) => a - b);
        const out: number[] = [];
        for (const x of s) if (!out.length || x - out[out.length - 1] > 0.5) out.push(x);
        return out;
    };
    const withMid = (v: number[]) => {
        const u = uniq(v), out = [...u];
        for (let i = 0; i + 1 < u.length; i++) if (u[i + 1] - u[i] > 8) out.push((u[i] + u[i + 1]) / 2);
        return uniq(out);
    };
    const X = withMid(xsRaw).filter(x => x >= A.x && x <= A.x + A.w && !avoid.some(a => Math.abs(a - x) < 4));
    const Y = withMid(ysRaw).filter(y => y >= A.y && y <= A.y + A.h);
    const nx = X.length, ny = Y.length;
    const xi = new Map(X.map((x, i) => [x, i]));
    const yi = new Map(Y.map((y, i) => [y, i]));
    const nearest = (arr: number[], v: number) => {
        let best = 0;
        for (let i = 1; i < arr.length; i++) if (Math.abs(arr[i] - v) < Math.abs(arr[best] - v)) best = i;
        return best;
    };
    const idxX = (x: number) => xi.get(x) ?? nearest(X, x);
    const idxY = (y: number) => yi.get(y) ?? nearest(Y, y);

    // Passages libres entre deux points voisins de la grille (milieu hors de tout obstacle)
    const blockedAt = (x: number, y: number) => blocks.some(b => inside(b, x, y));
    const hFree = new Uint8Array(nx * ny);   // (i,j) -> (i+1,j)
    const vFree = new Uint8Array(nx * ny);   // (i,j) -> (i,j+1)
    const pFree = new Uint8Array(nx * ny);
    for (let j = 0; j < ny; j++) {
        for (let i = 0; i < nx; i++) {
            const k = j * nx + i;
            pFree[k] = blockedAt(X[i], Y[j]) ? 0 : 1;
            if (i + 1 < nx) hFree[k] = blockedAt((X[i] + X[i + 1]) / 2, Y[j]) ? 0 : 1;
            if (j + 1 < ny) vFree[k] = blockedAt(X[i], (Y[j] + Y[j + 1]) / 2) ? 0 : 1;
        }
    }

    // Flèches déjà tracées : par point de la grille, cibles des flèches qui y passent (horizontales / verticales)
    const hOwn = new Map<number, Set<string>>();
    const vOwn = new Map<number, Set<string>>();
    const own = (m: Map<number, Set<string>>, k: number, t: string) => { let s = m.get(k); if (!s) m.set(k, s = new Set()); s.add(t); };
    const others = (m: Map<number, Set<string>>, k: number, t: string) => { const s = m.get(k); return !!s && (s.size > 1 || !s.has(t)); };

    // Ports pris
    const outUsed = new Map<string, Map<Side, number>>();
    const inUsed = new Map<string, Map<Side, number>>();
    const use = (m: Map<string, Map<Side, number>>, n: string, s: Side) => {
        let x = m.get(n); if (!x) m.set(n, x = new Map()); x.set(s, (x.get(s) ?? 0) + 1);
    };
    const used = (m: Map<string, Map<Side, number>>, n: string, s: Side) => m.get(n)?.get(s) ?? 0;

    const routes = new Map<string, Pt[]>();
    const segs: { a: Pt; b: Pt; edge: string }[] = [];

    // Ordre : de haut en bas, les sorties de passerelle d'abord à rang égal ; les retours en arrière à la fin
    const order = [...input.edges].sort((e1, e2) => {
        const s1 = nodes.get(e1.src)!, t1 = nodes.get(e1.tgt)!, s2 = nodes.get(e2.src)!, t2 = nodes.get(e2.tgt)!;
        const up1 = t1.rect.y < s1.rect.y - 5 ? 1 : 0, up2 = t2.rect.y < s2.rect.y - 5 ? 1 : 0;
        if (up1 !== up2) return up1 - up2;
        if (s1.rect.y !== s2.rect.y) return s1.rect.y - s2.rect.y;
        const g1 = s1.kind === 'gateway' ? 0 : 1, g2 = s2.kind === 'gateway' ? 0 : 1;
        if (g1 !== g2) return g1 - g2;
        return Math.abs(t1.rect.x - s1.rect.x) - Math.abs(t2.rect.x - s2.rect.x);
    });

    for (const e of order) {
        const S = nodes.get(e.src), T = nodes.get(e.tgt);
        if (!S || !T || S === T) continue;

        // Côtés permis ; en second essai (passerelle à plus de trois sorties, impasse), les règles
        // deviennent des pénalités plutôt que des interdits : mieux vaut un port partagé qu'une flèche absente.
        const sides = (relaxed: boolean) => {
            const starts: { side: Side; cost: number }[] = [];
            for (const [side, c] of Object.entries(SRC_COST[S.kind]) as [Side, number][]) {
                const recv = used(inUsed, S.id, side);                     // un côté qui reçoit ne sort pas
                const taken = used(outUsed, S.id, side);                   // une flèche par pointe de passerelle
                const hook = side === 'left' && S.leftBusy ? 1 : 0;
                if (!relaxed && (recv || hook || (taken && S.kind === 'gateway'))) continue;
                starts.push({ side, cost: c + taken * (S.kind === 'gateway' ? 250 : 60) + (recv + hook) * 250 });
            }
            const ends: { side: Side; cost: number }[] = [];
            for (const [side, c] of Object.entries(TGT_COST) as [Side, number][]) {
                const out = used(outUsed, T.id, side);
                const shared = T.kind === 'gateway' && side !== 'top' ? used(inUsed, T.id, side) : 0;
                const hook = side === 'left' && T.leftBusy ? 1 : 0;
                if (!relaxed && (out || shared || hook)) continue;
                ends.push({ side, cost: c! + (out + shared + hook) * 250 });
            }
            return { starts, ends };
        };

        let sd = sides(false);
        let path = astar(e, S, T, sd.starts, sd.ends);
        if (!path) { sd = sides(true); path = astar(e, S, T, sd.starts, sd.ends); }
        if (!path) continue;
        const pts = simplify(path.pts);
        routes.set(e.id, pts);
        use(outUsed, S.id, path.from); use(inUsed, T.id, path.to);
        for (let k = 0; k + 1 < pts.length; k++) segs.push({ a: pts[k], b: pts[k + 1], edge: e.id });
        // marque les points de grille parcourus (hors amorces)
        for (let k = 1; k + 2 < pts.length; k++) markSeg(pts[k], pts[k + 1], e.tgt);
    }

    function markSeg(a: Pt, b: Pt, tgt: string) {
        if (a[1] === b[1]) {
            const j = idxY(a[1]); let i1 = idxX(a[0]), i2 = idxX(b[0]);
            if (i1 > i2) [i1, i2] = [i2, i1];
            for (let i = i1; i <= i2; i++) own(hOwn, j * nx + i, tgt);
        } else {
            const i = idxX(a[0]); let j1 = idxY(a[1]), j2 = idxY(b[1]);
            if (j1 > j2) [j1, j2] = [j2, j1];
            for (let j = j1; j <= j2; j++) own(vOwn, j * nx + i, tgt);
        }
    }

    function astar(e: REdge, S: RNode, T: RNode, starts: { side: Side; cost: number }[], ends: { side: Side; cost: number }[]) {
        const N = nx * ny * 4;
        const g = new Float64Array(N).fill(Infinity);
        const prev = new Int32Array(N).fill(-1);
        const startSide = new Map<number, Side>();
        const heap = new Heap();
        const goals = new Map<number, { side: Side; cost: number }>();
        for (const en of ends) {
            const t = stub(T, en.side);
            const i = xi.get(t[0]), j = yi.get(t[1]);
            if (i === undefined || j === undefined || !pFree[j * nx + i]) continue;
            goals.set(j * nx + i, en);
        }
        if (!goals.size) return null;
        const goalPts = [...goals.keys()].map(k => [X[k % nx], Y[Math.floor(k / nx)]] as Pt);
        const h = (i: number, j: number) => {
            let best = Infinity;
            for (const [gx, gy] of goalPts) best = Math.min(best, Math.abs(gx - X[i]) + Math.abs(gy - Y[j]));
            return best;
        };
        for (const st of starts) {
            const s = stub(S, st.side);
            const i = xi.get(s[0]), j = yi.get(s[1]);
            if (i === undefined || j === undefined || !pFree[j * nx + i]) continue;
            const d = SIDE_DIR[st.side];
            const id = ((j * nx + i) << 2) | d;
            const c = st.cost + STUB;
            if (c < g[id]) { g[id] = c; startSide.set(id, st.side); heap.push(c + h(i, j), id); }
        }
        let best = -1, bestCost = Infinity, bestEnd: Side = 'top';
        while (heap.size) {
            const id = heap.pop();
            const gc = g[id];
            if (gc >= bestCost) break;
            const p = id >> 2, d = id & 3, i = p % nx, j = (p - i) / nx;
            const goal = goals.get(p);
            if (goal) {
                const inward = (SIDE_DIR[goal.side] + 2) % 4;
                const total = gc + goal.cost + (d === inward ? 0 : BEND);
                if (d !== SIDE_DIR[goal.side] && total < bestCost) { bestCost = total; best = id; bestEnd = goal.side; }
            }
            for (let nd = 0; nd < 4; nd++) {
                if (nd === ((d + 2) & 3)) continue;   // pas de demi-tour
                let ni = i, nj = j, free = 0;
                if (nd === 0 && i + 1 < nx) { ni = i + 1; free = hFree[j * nx + i]; }
                else if (nd === 2 && i > 0) { ni = i - 1; free = hFree[j * nx + ni]; }
                else if (nd === 1 && j + 1 < ny) { nj = j + 1; free = vFree[j * nx + i]; }
                else if (nd === 3 && j > 0) { nj = j - 1; free = vFree[nj * nx + i]; }
                if (!free) continue;
                const q = nj * nx + ni;
                if (!pFree[q]) continue;
                const len = Math.abs(X[ni] - X[i]) + Math.abs(Y[nj] - Y[j]);
                let c = gc + len + (nd !== d ? BEND : 0);
                const horiz = nd === 0 || nd === 2;
                // croise une flèche déjà tracée
                if (horiz ? others(vOwn, q, '') : others(hOwn, q, '')) c += CROSS;
                // longe une flèche qui ne va pas au même endroit
                if (horiz ? (others(hOwn, p, e.tgt) && others(hOwn, q, e.tgt)) : (others(vOwn, p, e.tgt) && others(vOwn, q, e.tgt))) c += ALONG * len + 40;
                const nid = (q << 2) | nd;
                if (c < g[nid]) { g[nid] = c; prev[nid] = id; heap.push(c + h(ni, nj), nid); }
            }
        }
        if (best < 0) return null;
        const chain: number[] = [];
        for (let id = best; id >= 0; id = prev[id]) chain.push(id);
        chain.reverse();
        const from = startSide.get(chain[0])!;
        const pts: Pt[] = [port(S, from)];
        for (const id of chain) { const p = id >> 2; pts.push([X[p % nx], Y[Math.floor(p / nx)]]); }
        pts.push(port(T, bestEnd));
        return { pts, from, to: bestEnd };
    }

    // ─── Libellés ────────────────────────────────────────────────────────
    const placed: Rect[] = [];
    const shapes = [...input.nodes.map(n => n.rect), ...input.obstacles.map(o => o.rect)];
    const score = (r: Rect, ownEdge?: string) => {
        let s = 0;
        if (r.x < A.x + 2 || r.x + r.w > A.x + A.w - 2 || r.y < A.y + 2) s += 5000;
        for (const sh of shapes) s += overlap(r, sh) * 4;
        for (const p of placed) s += overlap(r, p) * 6;
        for (const sg of segs) if (segHitsRect(sg.a, sg.b, r)) s += sg.edge === ownEdge ? 60 : 900;
        for (const a of avoid) if (r.x < a && r.x + r.w > a) s += 150;
        return s;
    };

    const edgeLabels = new Map<string, Rect>();
    for (const e of input.edges) {
        const pts = routes.get(e.id);
        if (!e.label || !pts || pts.length < 2) continue;
        const { w, h } = labelBox(e.label);
        const cands: Rect[] = [];
        // le long des deux premiers segments, au plus près de la passerelle
        for (let k = 0; k + 1 < Math.min(pts.length, 3); k++) {
            const [a, b] = [pts[k], pts[k + 1]];
            const len = Math.abs(b[0] - a[0]) + Math.abs(b[1] - a[1]);
            for (const t of [6, 22, 40, 64, Math.max(6, len / 2 - (a[0] === b[0] ? h : w) / 2)]) {
                if (t > len - 4) continue;
                if (a[0] === b[0]) {               // vertical
                    const dir = Math.sign(b[1] - a[1]) || 1;
                    const y = dir > 0 ? a[1] + t : a[1] - t - h;
                    cands.push({ x: a[0] + 5, y, w, h }, { x: a[0] - 5 - w, y, w, h });
                } else {                            // horizontal
                    const dir = Math.sign(b[0] - a[0]) || 1;
                    const x = dir > 0 ? a[0] + t : a[0] - t - w;
                    cands.push({ x, y: a[1] - h - 3, w, h }, { x, y: a[1] + 3, w, h });
                }
            }
        }
        if (!cands.length) continue;
        let best = cands[0], bs = Infinity;
        cands.forEach((c, k) => { const s = score(c, e.id) + k; if (s < bs) { bs = s; best = c; } });
        edgeLabels.set(e.id, best);
        placed.push(best);
    }

    const nodeLabels = new Map<string, Rect>();
    for (const n of input.nodes) {
        if (!n.label || n.kind === 'task') continue;
        const { w, h } = labelBox(n.label);
        const r = n.rect, cx = r.x + r.w / 2, cy = r.y + r.h / 2;
        const cands: Rect[] = [
            { x: r.x - 6 - w, y: cy - h / 2, w, h },                   // à gauche
            { x: r.x + r.w + 6, y: cy - h / 2, w, h },                 // à droite
            { x: r.x - w + 4, y: r.y - h - 2, w, h },                  // en haut à gauche
            { x: r.x + r.w - 4, y: r.y - h - 2, w, h },                // en haut à droite
            { x: cx - w / 2, y: r.y + r.h + 4, w, h },                 // dessous
            { x: r.x - w + 4, y: r.y + r.h + 2, w, h },                // en bas à gauche
            { x: r.x + r.w - 4, y: r.y + r.h + 2, w, h },              // en bas à droite
            { x: cx - w / 2, y: r.y - h - 4, w, h },                   // dessus
        ];
        // si les abords immédiats sont pris (passerelle à plusieurs sorties), on s'écarte un peu, de part et d'autre
        for (const dx of [30, 60, 95, 130]) {
            for (const y of [r.y - h - 2, r.y + r.h + 2, cy - h - 4, cy + 4]) {
                cands.push({ x: r.x - w + 4 - dx, y, w, h }, { x: r.x + r.w - 4 + dx, y, w, h });
            }
        }
        let best = cands[0], bs = Infinity;
        cands.forEach((c, k) => {
            const s = score(c) + (k < 8 ? k * 2 : 20 + Math.abs(c.x + c.w / 2 - cx) * 0.3);
            if (s < bs) { bs = s; best = c; }
        });
        nodeLabels.set(n.id, best);
        placed.push(best);
    }

    return { routes, edgeLabels, nodeLabels };
}

function simplify(pts: Pt[]): Pt[] {
    const out: Pt[] = [];
    for (const p of pts) {
        const q = [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10] as Pt;
        if (out.length && out[out.length - 1][0] === q[0] && out[out.length - 1][1] === q[1]) continue;
        if (out.length >= 2) {
            const a = out[out.length - 2], b = out[out.length - 1];
            if ((a[0] === b[0] && b[0] === q[0]) || (a[1] === b[1] && b[1] === q[1])) { out[out.length - 1] = q; continue; }
        }
        out.push(q);
    }
    return out;
}
