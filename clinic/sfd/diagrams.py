"""
diagrams.py : les schémas des spécifications dessinés sur le serveur par Graphviz (installé dans l'image Docker),
sans service externe. Charte des livrables : Arial, traits encre, l'applicatif ou le point de décision en pétrole,
pas d'aplat.

- mermaid_png(code) : flowchart / graph (nœuds, décisions, libellés de flèches, sous-graphes) et sequenceDiagram
  (vrai diagramme de séquence : lignes de vie et messages numérotés).
- carte_echanges_png(applicatif, echanges) : l'applicatif au centre et les applicatifs avec lesquels il échange.
Chaque fonction renvoie None si le schéma ne peut pas être dessiné : l'appelant le dit dans le document.
"""
from __future__ import annotations

import math
import logging
import re
from typing import Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

ENCRE, GRIS, PETROLE, LIGNE = "#1A1A1A", "#4D4D4D", "#0B6E80", "#9A9A9A"
FONT = "Arial"


def _q(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _wrap(s: str, width: int = 26) -> str:
    """Retour à la ligne des libellés longs (Graphviz ne le fait pas seul)."""
    s = str(s).replace(">=", "≥").replace("<=", "≤").replace("!=", "≠")
    words, lines, cur = s.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\\n".join(l.replace("\\", "\\\\").replace('"', '\\"') for l in lines)


def _png(dot: str) -> Optional[bytes]:
    try:
        import graphviz
        return graphviz.Source(dot).pipe(format="png")
    except Exception as exc:   # binaire absent, syntaxe refusée
        logger.warning(f"[diagrams] Graphviz : {str(exc)[:200]}")
        return None


_GRAPH = (f'fontname="{FONT}"; bgcolor="white"; pad=0.25; nodesep=0.45; ranksep=0.5; dpi=200;\n'
          f'node [fontname="{FONT}", fontsize=11, color="{ENCRE}", fontcolor="{ENCRE}", penwidth=1.1, margin="0.18,0.08"];\n'
          f'edge [fontname="{FONT}", fontsize=9.5, color="{GRIS}", fontcolor="{GRIS}", arrowsize=0.7, penwidth=1];\n')


# ─── flowchart / graph ───────────────────────────────────────────────────────

_NODE = re.compile(r'^([A-Za-z0-9_À-ÿ]+)\s*(\(\[.*\]\)|\(\(.*\)\)|\[\[.*\]\]|\{\{.*\}\}|\{.*\}|\[\(.*\)\]|\[/.*/\]|\[.*\]|\(.*\)|>.*\])?\s*$', re.S)
_EDGE = re.compile(r'\s*(<?(?:-->|---|-\.->|-\.-|==>|===|--[^-|>][^|>]*?-->|-\.[^.]+?\.->|==[^=]+?==>)|--o|--x)\s*(?:\|([^|]*)\|)?\s*')


def _label(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        raw = raw[1:-1]
    return re.sub(r"<br\s*/?>", " ", raw).strip()


def _node(tok: str, nodes: Dict[str, Tuple[str, str]]) -> Optional[str]:
    m = _NODE.match(tok.strip())
    if not m:
        return None
    nid, shape = m.group(1), m.group(2)
    if shape:
        inner = shape
        kind = "box"
        for o, c, k in (("([", "])", "stadium"), ("((", "))", "circle"), ("[[", "]]", "box"), ("{{", "}}", "hexagon"),
                        ("[(", ")]", "cylinder"), ("{", "}", "diamond"), ("[/", "/]", "parallelogram"), ("[", "]", "box"),
                        ("(", ")", "rounded"), (">", "]", "box")):
            if shape.startswith(o) and shape.endswith(c):
                inner, kind = shape[len(o):len(shape) - len(c)], k
                break
        nodes[nid] = (_label(inner), kind)
    else:
        nodes.setdefault(nid, (nid, "box"))
    return nid


def _flowchart(lines: List[str], head: str) -> Optional[str]:
    rankdir = {"TD": "TB", "TB": "TB", "BT": "BT", "LR": "LR", "RL": "RL"}.get((head.split() + ["TD"])[1].upper(), "TB")
    nodes: Dict[str, Tuple[str, str]] = {}
    edges: List[Tuple[str, str, str, str]] = []
    clusters: List[Tuple[str, List[str]]] = []
    stack: List[Tuple[str, List[str]]] = []
    for line in lines:
        line = line.strip().rstrip(";")
        if not line or line.startswith(("%%", "classDef", "class ", "style ", "linkStyle", "click ", "direction ")):
            continue
        if line.startswith("subgraph"):
            title = line[len("subgraph"):].strip()
            mm = re.match(r'([A-Za-z0-9_]+)\s*\[(.*)\]$', title)
            stack.append((_label(mm.group(2)) if mm else _label(title), []))
            continue
        if line == "end":
            if stack:
                clusters.append(stack.pop())
            continue
        parts = _EDGE.split(line)
        # parts : nœud, opérateur, libellé, nœud, opérateur, libellé, nœud…
        prev = None
        for i in range(0, len(parts), 3):
            for tok in re.split(r"\s+&\s+", parts[i]):
                nid = _node(tok, nodes)
                if nid is None:
                    continue
                if stack:
                    stack[-1][1].append(nid)
                if prev is not None and i >= 3:
                    op, lab = parts[i - 2] or "", parts[i - 1] or ""
                    inline = re.match(r"^(?:--|-\.|==)\s*(.+?)\s*(?:-->|\.->|==>)$", op)
                    edges.append((prev, nid, _label(lab) or (_label(inline.group(1)) if inline else ""),
                                  "dashed" if "." in op else ("bold" if "=" in op else "solid")))
            ids = [n for n in (_node(t, {}) for t in re.split(r"\s+&\s+", parts[i])) if n]
            prev = ids[-1] if ids else prev
    if not nodes:
        return None
    out = [f"digraph G {{ rankdir={rankdir};\n{_GRAPH}"]
    in_cluster = {n for _, ns in clusters for n in ns}
    shapes = {"box": 'shape=box, style="rounded"', "rounded": 'shape=box, style="rounded"', "stadium": 'shape=box, style="rounded"',
              "circle": "shape=circle", "hexagon": "shape=hexagon", "cylinder": "shape=cylinder",
              "parallelogram": "shape=parallelogram", "diamond": f'shape=diamond, color="{PETROLE}", fontcolor="{ENCRE}"'}

    def node_line(nid: str) -> str:
        lab, kind = nodes[nid]
        width = 18 if kind == "diamond" else 26
        return f'  {_q(nid)} [label="{_wrap(lab, width)}", {shapes.get(kind, shapes["box"])}];'

    for k, (title, ns) in enumerate(clusters):
        out.append(f'  subgraph cluster_{k} {{ label="{_wrap(title, 40)}"; fontsize=10; fontcolor="{GRIS}"; color="{LIGNE}"; style="rounded";')
        out += ["  " + node_line(n) for n in dict.fromkeys(ns) if n in nodes]
        out.append("  }")
    out += [node_line(n) for n in nodes if n not in in_cluster]
    for a, b, lab, style in edges:
        out.append(f'  {_q(a)} -> {_q(b)} [{f"label=" + chr(34) + _wrap(lab, 22) + chr(34) + ", " if lab else ""}style={style}];')
    out.append("}")
    return "\n".join(out)


# ─── sequenceDiagram ─────────────────────────────────────────────────────────

_MSG = re.compile(r'^\s*([^-+>\s][^->]*?)\s*(-{1,2}>>|-{1,2}>|-{1,2}x|-{1,2}\))\s*[+-]?\s*([^:]+?)\s*:\s*(.*)$')


def _sequence(lines: List[str]) -> Optional[str]:
    parts: List[str] = []
    labels: Dict[str, str] = {}
    msgs: List[Tuple[str, str, str, bool]] = []
    for line in lines:
        s = line.strip()
        m = re.match(r'^(participant|actor)\s+(\S+?)(?:\s+as\s+(.+))?$', s)
        if m:
            if m.group(2) not in parts:
                parts.append(m.group(2))
            labels[m.group(2)] = _label(m.group(3) or m.group(2))
            continue
        m = _MSG.match(s)
        if m:
            a, b = m.group(1).strip(), m.group(3).strip()
            for x in (a, b):
                if x not in parts:
                    parts.append(x); labels.setdefault(x, x)
            msgs.append((a, b, _label(m.group(4)), m.group(2).startswith("--")))
    if not parts or not msgs:
        return None
    idx = {p: i for i, p in enumerate(parts)}
    out = [f"digraph S {{ rankdir=TB; newrank=true; splines=line; forcelabels=true;\n{_GRAPH}"
           f'  node [shape=box, style="rounded"]; edge [arrowhead=none];']
    out.append("  { rank=same; " + " ".join(f'h{i} [label="{_wrap(labels[p], 16)}"];' for i, p in enumerate(parts)) + " }")
    out += [f"  h{i} -> h{i + 1} [style=invis];" for i in range(len(parts) - 1)]
    for k in range(len(msgs) + 1):
        out.append("  { rank=same; " + " ".join(f'r{k}_{i} [shape=point, width=0.01, height=0.01, label=""];' for i in range(len(parts))) + " }")
        out += [f"  r{k}_{i} -> r{k}_{i + 1} [style=invis];" for i in range(len(parts) - 1)]
    for i in range(len(parts)):   # lignes de vie
        chain = [f"h{i}"] + [f"r{k}_{i}" for k in range(len(msgs) + 1)]
        out += [f'  {a} -> {b} [style=dashed, color="{LIGNE}", weight=100];' for a, b in zip(chain, chain[1:])]
    for k, (a, b, text, reply) in enumerate(msgs):
        lab = _wrap(f"{k + 1}. {text}", 30)
        if a == b:
            out.append(f'  r{k}_{idx[a]} -> r{k + 1}_{idx[a]} [xlabel="{lab}", color="{ENCRE}", fontcolor="{ENCRE}", constraint=false];')
            continue
        # xlabel : le libellé se pose au-dessus de la flèche sans la tordre
        out.append(f'  r{k}_{idx[a]} -> r{k}_{idx[b]} [xlabel="{lab}", arrowhead=vee, constraint=false, '
                   f'color="{GRIS if reply else ENCRE}", fontcolor="{ENCRE}"{", style=dashed" if reply else ""}];')
    out.append("}")
    return "\n".join(out)


def mermaid_dot(code: str) -> Optional[str]:
    lines = [l for l in (code or "").replace("\r", "").split("\n") if l.strip() and not l.strip().startswith("%%")]
    if not lines:
        return None
    head = lines[0].strip()
    if head.startswith("sequenceDiagram"):
        return _sequence(lines[1:])
    if head.startswith(("flowchart", "graph")):
        return _flowchart(lines[1:], head)
    return None


def structure_dot(sch) -> Optional[str]:
    """Schéma structuré (spécifications récentes) : séquence (participants, messages) ou arbre (noeuds, liens)."""
    if getattr(sch, "messages", None):
        parts = list(dict.fromkeys(list(sch.participants) + [x for m in sch.messages for x in (m.de, m.vers)]))
        ids = {p: f"p{i}" for i, p in enumerate(parts)}
        lines = [f"participant {ids[p]} as {p}" for p in parts]
        lines += [f"{ids[m.de]}{'-->>' if m.retour else '->>'}{ids[m.vers]}: {m.texte}" for m in sch.messages]
        return _sequence(lines)
    if getattr(sch, "noeuds", None):
        out = [f"digraph G {{ rankdir=TB;\n{_GRAPH}"]
        for n in sch.noeuds:
            forme = (n.forme or "").lower()
            style = (f'shape=diamond, color="{PETROLE}"' if forme == "decision" else
                     'shape=box, style="rounded,bold"' if forme in ("debut", "fin") else 'shape=box, style="rounded"')
            out.append(f'  {_q(n.id)} [label="{_wrap(n.libelle, 18 if forme == "decision" else 26)}", {style}];')
        known = {n.id for n in sch.noeuds}
        for l in sch.liens:
            if l.de in known and l.vers in known:
                lab = f'label="{_wrap(l.libelle, 22)}", ' if l.libelle else ""
                out.append(f"  {_q(l.de)} -> {_q(l.vers)} [{lab}style=solid];")
        out.append("}")
        return "\n".join(out)
    return None


def schema_png(sch) -> Optional[bytes]:
    dot = structure_dot(sch) or mermaid_dot(getattr(sch, "mermaid_code", "") or "")
    return _png(dot) if dot else None


def mermaid_png(code: str) -> Optional[bytes]:
    dot = mermaid_dot(code)
    return _png(dot) if dot else None


# ─── carte des échanges ──────────────────────────────────────────────────────

def carte_echanges_png(applicatif: str, echanges: Sequence[Tuple[str, str]]) -> Optional[bytes]:
    """echanges : (référence de l'échange, applicatif voisin). Un voisin cité par plusieurs échanges n'apparaît qu'une fois."""
    voisins: Dict[str, List[str]] = {}
    for ref, nom in echanges:
        if nom and nom.strip():
            voisins.setdefault(nom.strip(), []).append(ref)
    if not voisins:
        return None
    # voisins posés en couronne autour de l'applicatif (ellipse plus large que haute, rayon selon leur nombre) :
    # la carte reste compacte et ses libellés lisibles une fois la figure mise à la largeur de la page
    n = len(voisins)
    rx, ry = max(2.2, 0.5 * n), max(1.4, 0.32 * n)
    out = [f"graph C {{ layout=neato; splines=line;\n{_GRAPH}"
           f'  center [label="{_wrap(applicatif, 18)}", shape=box, style="rounded,bold", color="{PETROLE}", penwidth=2.2, fontsize=13, pos="0,0!"];']
    for i, (nom, refs) in enumerate(sorted(voisins.items())):
        refs_html = ", ".join(refs).replace("&", "&amp;").replace("<", "&lt;")
        nom_html = _wrap(nom, 18).replace("\\n", "<BR/>").replace("&", "&amp;")
        angle = math.pi / 2 - 2 * math.pi * i / n
        out.append(f'  v{i} [label=<{nom_html}<BR/><FONT POINT-SIZE="9" COLOR="{GRIS}">{refs_html}</FONT>>, shape=box, style="rounded", '
                   f'pos="{rx * math.cos(angle):.2f},{ry * math.sin(angle):.2f}!"];')
        out.append(f'  center -- v{i};')
    out.append("}")
    return _png("\n".join(out))
