"""
figures.py : les figures des spécifications, dessinées en HTML/SVG et photographiées par un navigateur sans interface
(Chromium, Playwright) sur le serveur. Aucun service externe : le navigateur n'a pas accès au réseau.

Chaque figure a sa propre mise en forme, dans la charte des livrables (Arial, encre, pétrole pour l'applicatif) :
- contexte : qui utilise l'applicatif, avec quels applicatifs il échange et dans quel sens ;
- carte fonctionnelle : modules et fonctions ;
- place dans les procédures : pour chaque procédure, ses étapes dans l'ordre, celles faites dans l'applicatif marquées ;
- cas d'utilisation (UML) ;
- écrans parcourus par un cas d'utilisation, avec les maquettes de la fiche ;
- maquette d'un écran de la fiche ;
- séquence (lignes de vie, messages numérotés).
Les logigrammes restent dessinés par Graphviz (diagrams.py) : sur les décisions et leurs libellés, il place mieux.

Les maquettes de la fiche sont du HTML saisi par les utilisateurs : elles sont rendues dans un contexte où JavaScript
est désactivé. Les autres figures sont produites ici, texte échappé.

Si le navigateur n'est pas disponible, chaque figure vaut None et l'appelant garde son rendu de repli (Graphviz, tableau).
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import logging
import math
import os
import re
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from manager.tool_references import norm

logger = logging.getLogger(__name__)

ENCRE, GRIS, PETROLE, LIGNE, FILET = "#1A1A1A", "#4D4D4D", "#0B6E80", "#9A9A9A", "#E3E3E3"


def e(s) -> str:
    s = str(s or "").replace(">=", "≥").replace("<=", "≤").replace("!=", "≠")
    return _html.escape(s, quote=True)


# ─── charte commune ──────────────────────────────────────────────────────────

CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{background:#fff}}
body{{font:13px/1.4 Arial,'Liberation Sans',Helvetica,sans-serif;color:{ENCRE};padding:4px}}
.fig{{display:inline-block;background:#fff;padding:14px;position:relative}}
svg.wires{{position:absolute;left:0;top:0;pointer-events:none;overflow:visible}}
.id{{color:{PETROLE};font-weight:bold}}
.muted{{color:{GRIS}}}
.leg{{display:flex;gap:20px;font-size:11px;color:{GRIS};margin-top:14px;align-items:center;flex-wrap:wrap}}
.leg span{{display:flex;gap:6px;align-items:center}}
"""

# Liaisons tracées après la mise en page, d'après la position réelle des blocs
WIRES = """
function _b(el,root){const r=el.getBoundingClientRect(),o=root.getBoundingClientRect();return{x:r.left-o.left,y:r.top-o.top,w:r.width,h:r.height}}
function _a(b,s){return s==='l'?[b.x,b.y+b.h/2]:s==='r'?[b.x+b.w,b.y+b.h/2]:s==='t'?[b.x+b.w/2,b.y]:[b.x+b.w/2,b.y+b.h]}
function wires(root,list){
 const NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg');s.setAttribute('class','wires');
 s.setAttribute('width',root.scrollWidth);s.setAttribute('height',root.scrollHeight);
 s.innerHTML='<defs>'+[['g','%(gris)s'],['p','%(petrole)s']].map(([k,c])=>'<marker id="m'+k+'" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="'+c+'"/></marker>').join('')+'</defs>';
 for(const w of list){
  const A=document.getElementById(w.a),B=document.getElementById(w.b); if(!A||!B)continue;
  const a=_a(_b(A,root),w.sa),b=_a(_b(B,root),w.sb),p=document.createElementNS(NS,'path');let d;
  if(w.curve==='h'){const m=(a[0]+b[0])/2;d=`M${a[0]},${a[1]} C${m},${a[1]} ${m},${b[1]} ${b[0]},${b[1]}`}
  else if(w.curve==='v'){const m=(a[1]+b[1])/2;d=`M${a[0]},${a[1]} C${a[0]},${m} ${b[0]},${m} ${b[0]},${b[1]}`}
  else d=`M${a[0]},${a[1]} L${b[0]},${b[1]}`;
  p.setAttribute('d',d);p.setAttribute('fill','none');p.setAttribute('stroke',w.color||'%(gris)s');p.setAttribute('stroke-width',w.width||1.2);
  if(w.dash)p.setAttribute('stroke-dasharray','4 3');
  const m=w.color==='%(petrole)s'?'url(#mp)':'url(#mg)'; if(w.end)p.setAttribute('marker-end',m); if(w.start)p.setAttribute('marker-start',m);
  s.appendChild(p)}
 root.appendChild(s)}
""" % {"gris": GRIS, "petrole": PETROLE}


@dataclass
class Page:
    html: str
    js: bool = True                 # False : contenu saisi par un utilisateur (maquette), aucun script
    selecteur: Optional[str] = ".fig"   # None : la page entière
    largeur: int = 1400
    jpeg: bool = False


def page(corps: str, css: str = "", js: str = "", wires: Optional[list] = None, largeur: int = 1400) -> Page:
    script = WIRES + js
    if wires:
        script += f"\nwires(document.querySelector('.fig'),{json.dumps(wires)});"
    script += "\ndocument.body.dataset.ok='1';"
    doc = (f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><style>{CSS}{css}</style></head>'
           f"<body>{corps}<script>{script}</script></body></html>")
    return Page(doc, largeur=largeur)


# ─── rendu par le navigateur ─────────────────────────────────────────────────

_CACHE: "OrderedDict[str, Optional[bytes]]" = OrderedDict()
_CACHE_MAX = 300
_VERROU = threading.Lock()
_EXEC = ThreadPoolExecutor(max_workers=1, thread_name_prefix="figures")   # un seul navigateur à la fois : mémoire bornée
_INDISPONIBLE = False


def _cle(p: Page) -> str:
    return hashlib.sha256(f"{p.js}|{p.selecteur}|{p.largeur}|{p.jpeg}|{p.html}".encode("utf-8")).hexdigest()


class Session:
    """Un navigateur ouvert le temps d'un document. Hors du fil de la boucle asyncio (Playwright synchrone)."""

    def __init__(self):
        self._pw = self._nav = self._ctx_js = self._ctx_nojs = None

    def __enter__(self):
        global _INDISPONIBLE
        if _INDISPONIBLE or os.environ.get("SFD_FIGURES", "1") == "0":
            return self
        try:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._nav = self._pw.chromium.launch(args=["--disable-dev-shm-usage", "--no-sandbox"])
            self._ctx_js = self._contexte(True)
            self._ctx_nojs = self._contexte(False)
        except Exception as exc:
            logger.warning(f"[figures] navigateur indisponible : {str(exc)[:200]}")
            _INDISPONIBLE = "Executable doesn't exist" in str(exc) or isinstance(exc, ImportError)
            self.__exit__(None, None, None)
        return self

    def _contexte(self, js: bool):
        # maquettes (sans script) : 1,5x suffit à la largeur d'une page et garde le document léger
        ctx = self._nav.new_context(java_script_enabled=js, device_scale_factor=2 if js else 1.5, viewport={"width": 1400, "height": 900})
        # aucun accès au réseau : seules les ressources incluses dans la page (data:) sont lues
        ctx.route("**/*", lambda route: route.continue_() if route.request.url.startswith(("data:", "about:")) else route.abort())
        return ctx

    def __exit__(self, *exc):
        for obj, meth in ((self._nav, "close"), (self._pw, "stop")):
            try:
                if obj is not None:
                    getattr(obj, meth)()
            except Exception:
                pass
        self._pw = self._nav = self._ctx_js = self._ctx_nojs = None

    @property
    def active(self) -> bool:
        return self._nav is not None

    def png(self, p: Optional[Page]) -> Optional[bytes]:
        if p is None:
            return None
        cle = _cle(p)
        with _VERROU:
            if cle in _CACHE:
                _CACHE.move_to_end(cle)
                return _CACHE[cle]
        if not self.active:
            return None
        out = None
        pg = None
        try:
            pg = (self._ctx_js if p.js else self._ctx_nojs).new_page()
            pg.set_viewport_size({"width": p.largeur, "height": 900})
            pg.set_content(p.html, wait_until="load", timeout=20000)
            if p.js:
                pg.wait_for_function("document.body.dataset.ok==='1' || document.body.dataset.ok==='0'", timeout=20000)
                if pg.evaluate("document.body.dataset.ok") == "0":
                    raise RuntimeError("dessin refusé")
            opts = {"type": "jpeg", "quality": 88} if p.jpeg else {"type": "png"}
            if p.selecteur:
                out = pg.locator(p.selecteur).first.screenshot(timeout=20000, **opts)
            else:
                out = pg.screenshot(full_page=True, timeout=20000, **opts)
        except Exception as exc:
            logger.warning(f"[figures] rendu impossible : {str(exc)[:200]}")
        finally:
            if pg is not None:
                try:
                    pg.close()
                except Exception:
                    pass
        with _VERROU:
            _CACHE[cle] = out
            while len(_CACHE) > _CACHE_MAX:
                _CACHE.popitem(last=False)
        return out


def executer(fn: Callable[[Session], object], timeout: float = 180):
    """Exécute fn(session) dans le fil dédié au navigateur (Playwright synchrone ne tourne pas dans la boucle asyncio)."""
    def run():
        with Session() as s:
            return fn(s)
    try:
        return _EXEC.submit(run).result(timeout=timeout)
    except Exception as exc:
        logger.warning(f"[figures] figures non produites : {str(exc)[:200]}")
        return None


# ─── contexte ────────────────────────────────────────────────────────────────

_SENS = re.compile(r"\s*\((entrant|sortant|dans les deux sens)\)\s*$", re.I)


def sens_echange(x) -> str:
    """« entrant », « sortant » ou « deux sens » : champ sens, sinon la mention en fin de description (anciennes specs)."""
    s = (getattr(x, "sens", "") or "").lower()
    if not s:
        m = _SENS.search(getattr(x, "description", "") or "")
        s = m.group(1).lower() if m else ""
    if s.startswith("entr"):
        return "entrant"
    if s.startswith("sort"):
        return "sortant"
    return "deux sens" if s else ""


def sans_sens(desc: str) -> str:
    return _SENS.sub("", desc or "").strip()


def _court(s: str, n: int) -> str:
    s = (s or "").strip().rstrip(".")
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0].rstrip(",;:( ") + "…"


def _personne(taille: int = 18) -> str:
    return (f'<svg width="{taille}" height="{int(taille * 1.2)}" viewBox="0 0 18 22"><circle cx="9" cy="5.5" r="4.2" fill="none" stroke="{ENCRE}" stroke-width="1.4"/>'
            f'<path d="M1.5,21 C1.5,13 16.5,13 16.5,21" fill="none" stroke="{ENCRE}" stroke-width="1.4"/></svg>')


def contexte(sfd, app: str) -> Optional[Page]:
    ext = sfd.interfaces.interfaces_externes
    if not ext:
        return None
    voisins: Dict[str, list] = {}
    for x in ext:
        voisins.setdefault((x.systeme_tiers or x.nom or "").strip() or "Applicatif non nommé", []).append(x)
    groupes: Dict[str, list] = {"entrant": [], "sortant": [], "deux sens": []}
    inconnus = set()
    for nom, xs in voisins.items():
        ss = {sens_echange(x) for x in xs}
        if ss == {""}:
            inconnus.add(nom)       # sens non précisé : rangé en bas, trait sans flèche
            groupes["deux sens"].append((nom, xs))
            continue
        ss.discard("")
        groupes[ss.pop() if len(ss) == 1 else "deux sens"].append((nom, xs))

    systemes = {norm(n) for n in voisins}
    # l'applicatif lui-même (« Système BO Main ») n'est pas un de ses utilisateurs
    soi = lambda n: norm(n) == norm(app) or (re.match(r"(?i)syst[eè]me\b", n or "") and norm(n).endswith(norm(app)))
    personnes = [a for a in sfd.acteurs if norm(a.nom) not in systemes and not soi(a.nom)]
    k, cols, wl = 0, {}, []
    for g in groupes:
        h = []
        for nom, xs in groupes[g]:
            flux = "".join(
                f'<div class="fl"><span class="id">{e(x.id)}</span> {e(_court(sans_sens(x.description), 80))}'
                + (f'<div class="fmt">{e(x.format_echange)}</div>' if x.format_echange and "préciser" not in x.format_echange.lower() else "")
                + "</div>" for x in xs)
            h.append(f'<div class="sys" id="s{k}"><div class="nm">{e(nom)}</div>{flux}</div>')
            wl.append({"entrant": dict(a=f"s{k}", sa="r", b="app", sb="l", end=1, curve="h"),
                       "sortant": dict(a="app", sa="r", b=f"s{k}", sb="l", end=1, curve="h"),
                       "deux sens": dict(a="app", sa="b", b=f"s{k}", sb="t", curve="v",
                                         **({} if nom in inconnus else dict(end=1, start=1)))}[g])
            k += 1
        cols[g] = "".join(h)
    acts = "".join(f'<div class="act" id="a{i}">{_personne()}<div><div class="an">{e(a.nom)}</div>'
                   f'<div class="muted" style="font-size:10.5px">{e((a.type or "").capitalize())}</div></div></div>'
                   for i, a in enumerate(personnes))
    wl += [dict(a=f"a{i}", sa="b", b="app", sb="t", color=LIGNE, width=1, curve="v") for i in range(len(personnes))]
    nb_f = sum(len(m.fonctions) for m in sfd.modules)
    pl = lambda n, mot: f"{n} {mot}{'s' if n > 1 else ''}"
    sous_titre = ", ".join(t for t in [pl(len(sfd.modules), "module") if sfd.modules else "", pl(nb_f, "fonction") if nb_f else ""] if t)
    gauche = f'<div class="col"><div class="colh">Envoient à {e(app)}</div>{cols["entrant"]}</div>' if cols["entrant"] else "<div></div>"
    droite = f'<div class="col"><div class="colh dr">Reçoivent de {e(app)}</div>{cols["sortant"]}</div>' if cols["sortant"] else "<div></div>"
    n_inc, n_bas = len(inconnus), len(groupes["deux sens"])
    titre_bas = (f"Échangent avec {e(app)} dans les deux sens" if not n_inc else
                 "Sens de l'échange non précisé" if n_inc == n_bas else
                 "Dans les deux sens (flèche double) ou sens non précisé (trait simple)")
    # intitulé sous les boîtes du bas : aucune liaison ne le traverse
    bas = f'<div class="both">{cols["deux sens"]}</div><div class="colh bh">{titre_bas}</div>' if n_bas else ""
    css = f"""
.ctx{{display:grid;grid-template-columns:260px 190px 260px;column-gap:44px;row-gap:40px;align-items:center}}
.acts{{grid-column:1/4;display:flex;justify-content:center;gap:12px;flex-wrap:wrap}}
.act{{display:flex;gap:7px;align-items:center;border:1px solid {LIGNE};border-radius:4px;padding:6px 10px;background:#fff}}
.an{{font-weight:bold;font-size:13px}}
.col{{display:flex;flex-direction:column;gap:14px}}
.colh{{font-size:12.5px;color:{GRIS};margin-bottom:-6px;align-self:flex-start;position:relative;z-index:1;background:#fff;padding:0 4px 0 0}}
.colh.dr{{align-self:flex-end;padding:0 0 0 4px}}
.bh{{grid-column:1/4;justify-self:center;margin:-28px 0 0;padding:0}}
#app{{border:2.4px solid {PETROLE};border-radius:8px;padding:22px 16px;text-align:center;background:#fff}}
#app .t{{font-size:23px;font-weight:bold;color:{PETROLE}}}#app .s{{font-size:12.5px;color:{GRIS};margin-top:4px}}
.sys{{border:1.2px solid {ENCRE};border-radius:6px;padding:9px 11px;background:#fff}}
.sys .nm{{font-weight:bold;font-size:14px;margin-bottom:4px}}
.fl{{font-size:12.5px;margin-top:4px;line-height:1.35}}
.fmt{{font-size:12px;color:{GRIS};margin-top:2px}}
.both{{grid-column:1/4;margin-top:34px;display:flex;justify-content:center;gap:18px;flex-wrap:wrap}}.both .sys{{width:250px}}
"""
    corps = (f'<div class="fig"><div class="ctx">{f"<div class=acts>{acts}</div>" if acts else ""}{gauche}'
             f'<div id="app"><div class="t">{e(app)}</div>{f"<div class=s>{e(sous_titre)}</div>" if sous_titre else ""}</div>'
             f"{droite}{bas}</div></div>")
    return page(corps, css, wires=wl)


# ─── carte fonctionnelle ─────────────────────────────────────────────────────

def carte_fonctionnelle(sfd) -> Optional[Page]:
    mods = [m for m in sfd.modules if m.fonctions]
    if not mods:
        return None
    par_ligne = min(len(mods), 3)
    cols = []
    for m in mods:
        # priorité critique écrite en toutes lettres sur la ligne de l'identifiant (pas de trait de couleur)
        fs = "".join(f'<div class="fn{" prop" if f.origine == "proposé" else ""}"><div class="fl"><span class="id">{e(f.id)}</span>'
                     + ('<span class="pr">Critique</span>' if (f.priorite or "").lower().startswith("crit") else "")
                     + f'</div>{e(f.nom)}</div>' for f in m.fonctions)
        cols.append(f'<div class="mod"><div class="mh"><span class="id fid">{e(m.id)}</span><div class="mn">{e(m.nom)}</div>'
                    f'<div class="muted mc">{len(m.fonctions)} fonction{"s" if len(m.fonctions) > 1 else ""}</div></div>{fs}</div>')
    prop = any(f.origine == "proposé" for m in mods for f in m.fonctions)
    leg = "".join([f'<span><i class="lg prop"></i>Fonction proposée, à confirmer en atelier</span>' if prop else ""])
    css = f"""
.map{{display:grid;grid-template-columns:repeat({par_ligne},256px);gap:14px;align-items:start}}
.mod{{border:1.4px solid {ENCRE};border-radius:6px;padding:10px;display:flex;flex-direction:column;gap:7px}}
.mh{{border-bottom:2px solid {PETROLE};padding-bottom:8px;margin-bottom:2px}}
.mn{{font-weight:bold;font-size:14px;margin-top:2px}}.mc{{font-size:12px;margin-top:2px}}
.fid{{display:block;font-size:11.5px}}
.fn{{border:1px solid {LIGNE};border-radius:4px;padding:6px 8px;font-size:12.5px;line-height:1.3}}
.fn.prop{{border-style:dashed}}
.fl{{display:flex;justify-content:space-between;font-size:11.5px}}.pr{{color:{PETROLE};font-weight:bold}}
i.lg{{display:inline-block;width:22px;height:14px;border:1px solid {LIGNE};border-radius:3px}}
i.lg.prop{{border-style:dashed}}
"""
    return page(f'<div class="fig"><div class="map">{"".join(cols)}</div>{f"<div class=leg>{leg}</div>" if leg else ""}</div>', css)


# ─── place de l'applicatif dans les procédures ───────────────────────────────

def participation(faits, par_figure: int = 20) -> List[Page]:
    procs = [p for p in faits.procedures if p.deroule]
    if not procs:
        return []
    procs.sort(key=lambda p: (-sum(1 for _, u in p.deroule if u), p.code or p.titre))
    app = faits.applicatif
    css = f"""
.hd,.r{{display:grid;grid-template-columns:38px 270px 390px 58px;gap:10px;align-items:center}}
.hd{{font-size:12px;color:{GRIS};padding-bottom:6px;border-bottom:1.4px solid {ENCRE}}}
.r{{padding:6px 0;border-bottom:1px solid {FILET}}}
.pc{{font-weight:bold;color:{PETROLE};font-size:13px}}.pt{{font-size:13px}}.pt small{{display:block;color:{GRIS};font-size:11.5px}}
.st{{display:flex;gap:2px;flex-wrap:wrap}}
.st i,.leg i{{display:block;width:11px;height:16px;border:1px solid {LIGNE};border-radius:2px}}
.st i.on,.leg i.on{{background:{PETROLE};border-color:{PETROLE}}}
.st i.gw,.leg i.gw{{width:10px;height:10px;transform:rotate(45deg);margin:3px 2px}}
.st i.gw.on{{background:{PETROLE}}}
.n{{font-size:12.5px;color:{GRIS};text-align:right}}.n b{{color:{ENCRE}}}
"""
    pages = []
    # parts égales : 61 procédures donnent 16, 15, 15, 15 et non 20, 20, 20, 1
    taille = -(-len(procs) // -(-len(procs) // par_figure)) if procs else par_figure
    for debut in range(0, len(procs), taille):
        lignes = []
        for p in procs[debut:debut + taille]:
            n = sum(1 for _, u in p.deroule if u)
            cells = "".join(f'<i class="{("gw " if k == "decision" else "") + ("on" if u else "")}"></i>' for k, u in p.deroule)
            lignes.append(f'<div class="r"><div class="pc">{e(p.code)}</div><div class="pt">{e(p.titre)}'
                          f'{f"<small>{e(p.ref)}</small>" if p.ref else ""}</div><div class="st">{cells}</div>'
                          f'<div class="n"><b>{n}</b> / {len(p.deroule)}</div></div>')
        corps = (f'<div class="fig"><div class="hd"><div>Réf.</div><div>Procédure</div><div>Étapes dans l\'ordre du déroulé</div>'
                 f'<div style="text-align:right">{e(app)}</div></div>{"".join(lignes)}'
                 f'<div class="leg"><span><i class="on"></i>Étape réalisée dans {e(app)}</span><span><i></i>Autre étape</span>'
                 f'<span><i class="gw"></i>Décision</span></div></div>')
        pages.append(page(corps, css))
    return pages


# ─── cas d'utilisation ───────────────────────────────────────────────────────

def cas_utilisation(sfd, app: str) -> Optional[Page]:
    ucs = sfd.cas_utilisation
    if not ucs:
        return None
    acts = {a.id: a.nom for a in sfd.acteurs}
    nom = lambda aid: acts.get(aid, aid)
    prim = list(dict.fromkeys(u.acteur_principal for u in ucs if u.acteur_principal))
    ovales = []
    for u in ucs:
        autres = [nom(a) for a in u.acteurs_secondaires if a and a != u.acteur_principal]
        ovales.append(f'<div class="uc" id="u{len(ovales)}"><span class="id fid">{e(u.id)}</span>{e(u.nom)}'
                      + (f'<div class="avec">avec {e(", ".join(autres))}</div>' if autres else "") + "</div>")
    figs = "".join(f'<div class="ac" id="a{i}"><svg width="30" height="46" viewBox="0 0 30 46"><circle cx="15" cy="8" r="6.5" fill="none" stroke="{ENCRE}" stroke-width="1.4"/>'
                   f'<path d="M15,15 V30 M3,21 H27 M15,30 L5,44 M15,30 L25,44" fill="none" stroke="{ENCRE}" stroke-width="1.4"/></svg><div>{e(nom(a))}</div></div>'
                   for i, a in enumerate(prim))
    wl = [dict(a=f"a{prim.index(u.acteur_principal)}", sa="r", b=f"u{j}", sb="l", width=1.2) for j, u in enumerate(ucs) if u.acteur_principal]
    css = f"""
.uml{{display:grid;grid-template-columns:140px 560px;gap:70px;align-items:center}}
.side{{display:flex;flex-direction:column;gap:40px;align-items:center}}
.ac{{display:flex;flex-direction:column;align-items:center;text-align:center;font-size:13px;font-weight:bold;gap:3px}}
.bd{{border:1.6px solid {PETROLE};border-radius:6px;padding:36px 26px 22px;position:relative;display:flex;flex-direction:column;gap:12px}}
.bt{{position:absolute;top:9px;left:12px;font-weight:bold;color:{PETROLE};font-size:14px}}
.uc{{border:1.2px solid {ENCRE};border-radius:50%;padding:12px 34px;text-align:center;font-size:13px;background:#fff}}
.fid{{display:block;font-size:12px}}
.avec{{font-size:12px;color:{GRIS};margin-top:2px}}
"""
    corps = (f'<div class="fig"><div class="uml"><div class="side">{figs}</div>'
             f'<div class="bd"><div class="bt">{e(app)}</div>{"".join(ovales)}</div></div>'
             f'<div class="leg"><span>Trait plein : acteur principal du cas</span><span>« avec » : autres acteurs du cas</span></div></div>')
    return page(corps, css, wires=wl)


# ─── maquettes et écrans parcourus ───────────────────────────────────────────

def maquette(html_ecran: str, design_css: str) -> Optional[Page]:
    """Maquette d'un écran de la fiche, telle que l'applicatif l'affiche (1280 px). Saisie utilisateur : aucun script."""
    if not (html_ecran or "").strip():
        return None
    doc = (f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{design_css or ""}</style>'
           f'<style>html,body{{overflow:hidden}}</style></head><body>{html_ecran}</body></html>')
    return Page(doc, js=False, selecteur=None, largeur=1280, jpeg=True)


def ecrans_parcourus(uc, faits, vignette: Callable[[str], Optional[bytes]]) -> Optional[Page]:
    """Écrans du déroulé nominal, dans l'ordre, avec la vignette de leur maquette (fiche) ou de leur esquisse.
    Aucun écran à montrer : pas de figure, plutôt qu'une suite de cases vides."""
    import base64
    ordre: List[list] = []
    for st in uc.flux_nominal:
        if st.ecran:
            if not ordre or norm(ordre[-1][0]) != norm(st.ecran):
                ordre.append([st.ecran, []])
            ordre[-1][1].append(st.numero)
    if len(ordre) < 2:
        return None     # un seul écran : sa maquette figure déjà en partie Interfaces
    cartes, wl, vus = [], [], []
    for i, (nom, nums) in enumerate(ordre):
        ec = faits.ecran(nom) if faits is not None else None
        img = vignette(nom)
        vus.append(bool(img))
        if img:
            mime = "image/jpeg" if img[:2] == b"\xff\xd8" else "image/png"
            vis = f'<div class="th"><img src="data:{mime};base64,{base64.b64encode(img).decode()}"></div>'
        elif ec is not None:
            vis = '<div class="th none">Écran de la fiche<br>sans maquette</div>'
        else:
            vis = '<div class="th none">Écran proposé<br>maquette à concevoir</div>'
        etapes = (f"Étapes {', '.join(map(str, nums[:-1]))} et {nums[-1]}" if len(nums) > 1 else f"Étape {nums[0]}")
        cartes.append(f'<div class="sc" id="c{i}">{vis}<div class="sn">{e(nom)}</div><div class="muted se">{etapes}</div></div>')
        if i:
            wl.append(dict(a=f"c{i - 1}", sa="r", b=f"c{i}", sb="l", end=1, color=PETROLE, width=1.6))
    if not any(vus):
        return None
    par_ligne = min(len(ordre), 3)
    css = f"""
.flow{{display:grid;grid-template-columns:repeat({par_ligne},320px);column-gap:54px;row-gap:30px;align-items:start}}
.th{{width:320px;height:200px;border:1px solid {ENCRE};border-radius:4px;overflow:hidden;background:#fff}}
.th img{{width:320px;display:block}}
.th.none{{display:flex;align-items:center;justify-content:center;text-align:center;border-style:dashed;color:{GRIS};font-size:12px}}
.sn{{font-weight:bold;font-size:14px;margin-top:8px}}.se{{font-size:13px;margin-top:2px}}
"""
    # retour à la ligne : la liaison descend vers l'écran suivant
    for w in wl:
        j = int(w["b"][1:])
        if j % par_ligne == 0:
            w.update(sa="b", sb="t", curve="v")
    return page(f'<div class="fig"><div class="flow">{"".join(cartes)}</div></div>', css, wires=wl)


# ─── séquence ────────────────────────────────────────────────────────────────

def sequence(sch, app: str, personnes: Sequence[str] = ()) -> Optional[Page]:
    msgs = list(getattr(sch, "messages", None) or [])
    if not msgs:
        return None
    parts = list(dict.fromkeys(list(sch.participants or []) + [x for m in msgs for x in (m.de, m.vers)]))
    idx = {p: i for i, p in enumerate(parts)}
    CAR, LIGNE_TXT, HEAD, BOUCLE = 6.6, 16.5, 70, 40   # ≈ 6,6 px par caractère à 12,5 px

    # écart entre deux lignes de vie : assez pour que le plus long message direct tienne sur trois lignes environ
    voisins = [len(m.texte) for m in msgs if m.de != m.vers and abs(idx[m.de] - idx[m.vers]) == 1]
    W = int(min(300, max(170, (max(voisins) * CAR / 3 + 40) if voisins else 170)))
    BOITE = min(W - 16, 190)
    SOI = 230                                        # libellé d'un message vers soi-même, à droite de la boucle
    X0 = BOITE / 2 + 12
    xs = [X0 + i * W for i in range(len(parts))]
    # un libellé vers soi-même déborde à droite de sa boucle : la figure s'élargit s'il dépasse la dernière colonne
    fin_soi = max((xs[idx[m.de]] + BOUCLE + 10 + SOI + 10 for m in msgs if m.de == m.vers), default=0)
    largeur = max(xs[-1] + X0, fin_soi)

    def place(m) -> Tuple[float, float]:
        a, b = xs[idx[m.de]], xs[idx[m.vers]]
        if a == b:   # libellé sur fond blanc : il peut passer sur les lignes de vie voisines, jamais être coupé
            return a + BOUCLE + 10, SOI
        return min(a, b) + 14, abs(b - a) - 28

    def nb_lignes(texte: str, larg: float) -> int:
        """Lignes du libellé coupé aux mots, comme le navigateur (largeur moyenne d'un caractère majorée)."""
        n, cur, utile = 1, 0.0, larg - 8
        for mot in texte.split():
            w = len(mot) * 7.0
            if cur and cur + 4 + w > utile:
                n, cur = n + 1, w
            else:
                cur += (4 if cur else 0) + w
            while cur > utile:   # mot plus long que la ligne
                n, cur = n + 1, cur - utile
        return n

    rangs, y = [], HEAD + 14
    for m in msgs:
        larg = place(m)[1]
        lignes = nb_lignes(m.texte, larg)
        if m.de == m.vers:                           # libellé à côté de la boucle : il prend sa hauteur propre
            y += max(26, lignes * LIGNE_TXT + 4)
        else:
            y += 18 + lignes * LIGNE_TXT
        rangs.append((y, lignes))
        y += 14
    hauteur = y + 14
    pers = {norm(p) for p in personnes}
    na = norm(app)
    svg, labels = [], []
    for i, p in enumerate(parts):
        x = xs[i]
        code = re.search(r"\(?ACT\d+\)?\s*:?", p)
        lib = re.sub(r"\s*\(ACT\d+\)|^\s*ACT\d+\s*:\s*", "", p).strip() or p
        systeme = bool(re.match(r"(?i)syst[eè]me\b", lib))
        est_app = bool(na) and (norm(lib) == na or systeme and norm(lib).endswith(na))
        est_pers = not est_app and not systeme and (bool(code) or norm(lib) in pers)
        svg.append(f'<line x1="{x}" y1="{HEAD}" x2="{x}" y2="{hauteur - 8}" stroke="{LIGNE}" stroke-dasharray="4 3"/>')
        if est_pers:
            labels.append(f'<div class="pp" style="left:{x - BOITE / 2}px;width:{BOITE}px;top:0;height:{HEAD - 6}px">'
                          f'{_personne(15)}<div>{e(lib)}</div></div>')
        else:
            labels.append(f'<div class="pb{" app" if est_app else ""}" style="left:{x - BOITE / 2}px;width:{BOITE}px;top:6px;height:{HEAD - 14}px">'
                          f"<div>{e(lib)}</div></div>")
    for k, m in enumerate(msgs):
        y, lignes = rangs[k]
        a, b = xs[idx[m.de]], xs[idx[m.vers]]
        coul = GRIS if m.retour else ENCRE
        dash = ' stroke-dasharray="5 3"' if m.retour else ""
        gauche, larg = place(m)
        h = lignes * LIGNE_TXT + 4
        if a == b:
            svg.append(f'<path d="M{a},{y - 18} h{BOUCLE} v18 h-{BOUCLE - 4}" fill="none" stroke="{coul}" stroke-width="1.2"{dash} marker-end="url(#f)"/>')
            labels.append(f'<div class="msg soi" style="left:{gauche}px;width:{larg}px;top:{y - 9 - h / 2}px;height:{h}px">'
                          f"<div>{e(m.texte)}</div></div>")
        else:
            svg.append(f'<line x1="{a}" y1="{y}" x2="{b + (-4 if b > a else 4)}" y2="{y}" stroke="{coul}" stroke-width="1.2"{dash} marker-end="url(#f)"/>')
            labels.append(f'<div class="msg" style="left:{gauche}px;width:{larg}px;top:{y - 6 - h}px;height:{h}px">'
                          f"<div>{e(m.texte)}</div></div>")
        svg.append(f'<circle cx="{a}" cy="{y if a != b else y - 18}" r="9" fill="{PETROLE}"/><text x="{a}" y="{(y if a != b else y - 18) + 3.6}" '
                   f'text-anchor="middle" font-size="10" font-weight="bold" fill="#fff" font-family="Arial">{k + 1}</text>')
    css = f"""
.seq{{position:relative;width:{largeur}px;height:{hauteur}px}}
.seq > svg{{position:absolute;left:0;top:0}}
.pb,.pp,.msg{{position:absolute;display:flex;justify-content:center;text-align:center}}
.pb{{border:1.2px solid {ENCRE};border-radius:5px;align-items:center;font-size:12.5px;font-weight:bold;padding:0 6px;background:#fff}}
.pb.app{{border:2.2px solid {PETROLE};color:{PETROLE}}}
.pp{{flex-direction:column;align-items:center;justify-content:flex-end;font-size:12.5px;font-weight:bold;gap:2px;line-height:1.2}}
.msg{{align-items:flex-end;font-size:12.5px;line-height:{LIGNE_TXT}px}}
.msg.soi{{justify-content:flex-start;text-align:left;align-items:center}}
.msg div{{background:#fff;padding:0 4px}}
"""
    marker = (f'<defs><marker id="f" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
              f'<path d="M0,0 L10,5 L0,10 z" fill="{ENCRE}"/></marker></defs>')
    corps = (f'<div class="fig"><div class="seq"><svg width="{largeur}" height="{hauteur}">{marker}{"".join(svg)}</svg>'
             f'{"".join(labels)}</div></div>')
    return page(corps, css, largeur=max(1400, int(largeur) + 60))


# ─── écran sans maquette : esquisse d'après les éléments de la spécification ──

def _controle(el) -> str:
    t = norm(el.type or "")
    opts = [o for o in (el.options or []) if o]
    if "bouton" in t or "action" in t:
        return ""
    if "liste" in t or "choix" in t or "select" in t:
        return f'<div class="in sel"><span>{e(opts[0]) if opts else ""}</span><b>&#9662;</b></div>'
    if "case" in t or "bool" in t or "coche" in t:
        return '<div class="chk"></div>'
    if "date" in t:
        return '<div class="in"><span class="ph">jj/mm/aaaa</span></div>'
    if "zone" in t or "comment" in t or "multi" in t:
        return '<div class="in ta"></div>'
    if any(k in t for k in ("affich", "lecture", "calcul")):
        return '<div class="ro"></div>'
    if any(k in t for k in ("montant", "nombre", "numer", "taux", "decimal")):
        return '<div class="in num"></div>'
    return '<div class="in"></div>'


def ecran_esquisse(ui) -> Optional[Page]:
    """Esquisse d'un écran que la fiche ne dessine pas : ses éléments, rangés en formulaire, boutons en bas."""
    els = [x for x in (ui.elements or []) if x.nom]
    if len(els) < 2:
        return None
    champs, boutons = [], []
    for x in els:
        t = norm(x.type or "")
        if "bouton" in t or "action" in t:
            boutons.append(f'<div class="btn">{e(x.nom)}</div>')
            continue
        large = any(k in t for k in ("zone", "comment", "multi"))
        champs.append(f'<div class="ch{" w2" if large else ""}"><label>{e(x.nom)}{" <i>*</i>" if x.obligatoire else ""}</label>{_controle(x)}</div>')
    propose = (ui.origine or "") == "proposé"
    css = f"""
.win{{width:760px;border:1.4px solid {ENCRE};border-radius:6px;overflow:hidden;background:#fff}}
.bar{{display:flex;justify-content:space-between;align-items:center;padding:10px 16px;border-bottom:1.4px solid {ENCRE}}}
.bar b{{font-size:15px}}.bar span{{font-size:11.5px;color:{GRIS}}}
.form{{display:grid;grid-template-columns:1fr 1fr;gap:14px 22px;padding:18px 18px 8px}}
.ch label{{display:block;font-size:12.5px;font-weight:bold;margin-bottom:5px}}.ch label i{{color:{PETROLE};font-style:normal}}
.ch.w2{{grid-column:1 / span 2}}
.in{{height:32px;border:1.2px solid {LIGNE};border-radius:4px;display:flex;align-items:center;justify-content:space-between;padding:0 10px;font-size:12.5px}}
.in.num{{justify-content:flex-end}}.in.ta{{height:64px}}.in.sel b{{color:{GRIS};font-size:12px}}.ph{{color:{GRIS}}}
.ro{{height:32px;border-bottom:1.2px dashed {LIGNE}}}
.chk{{width:18px;height:18px;border:1.2px solid {LIGNE};border-radius:3px}}
.foot{{display:flex;justify-content:flex-end;gap:10px;padding:14px 18px 16px}}
.btn{{border:1.4px solid {PETROLE};color:{PETROLE};border-radius:4px;padding:7px 16px;font-size:12.5px;font-weight:bold}}
.btn:last-child{{background:{PETROLE};color:#fff}}
"""
    corps = (f'<div class="fig"><div class="win"><div class="bar"><b>{e(ui.nom_ecran)}</b>'
             f'<span>{"Esquisse proposée, à valider en atelier" if propose else "Esquisse d&#39;après la spécification"}</span></div>'
             f'<div class="form">{"".join(champs)}</div>'
             + (f'<div class="foot">{"".join(boutons)}</div>' if boutons else '<div style="height:10px"></div>')
             + '</div><div class="leg"><span><b style="color:' + PETROLE + '">*</b> champ obligatoire</span>'
             '<span>trait pointillé : valeur affichée, non saisie</span></div></div>')
    return page(corps, css)


# ─── modèle de données ───────────────────────────────────────────────────────

# Liaisons du modèle de données : à angles droits, uniquement dans les marges entre colonnes et entre rangées,
# chacune sur sa voie ; elles ne traversent jamais une entité.
MDL_JS = """
function mdl(liens,n,cols){
 const root=document.querySelector('.fig'),R=i=>_b(document.getElementById('e'+i),root);
 const bx=[...Array(n).keys()].map(R),rows=Math.ceil(n/cols),rc=i=>[Math.floor(i/cols),i%%cols];
 const cl=[],cr=[],rt=[],rb=[];
 bx.forEach((b,i)=>{const[r,c]=rc(i);cl[c]=Math.min(cl[c]??1e9,b.x);cr[c]=Math.max(cr[c]??-1e9,b.x+b.w);
   rt[r]=Math.min(rt[r]??1e9,b.y);rb[r]=Math.max(rb[r]??-1e9,b.y+b.h)});
 // marge g : à gauche de la colonne g (g = cols : à droite de la dernière) ; espace k : au-dessus de la rangée k
 const gx=g=>g===0?cl[0]-24:g===cols?cr[cols-1]+24:(cr[g-1]+cl[g])/2;
 const gy=k=>k===0?rt[0]-14:k===rows?rb[rows-1]+16:(rb[k-1]+rt[k])/2;
 // une voie par attribut dans chaque marge : les liaisons d'un même attribut s'y rejoignent en un seul tronc
 const voies={},prises={},voie=(k,at)=>{const c=k+'|'+at;if(c in prises)return prises[c];voies[k]=(voies[k]||0)+1;
   const v=voies[k]-1;return prises[c]=(v%%2?1:-1)*Math.ceil(v/2)*7};
 const NS='http://www.w3.org/2000/svg',s=document.createElementNS(NS,'svg');s.setAttribute('class','wires');
 s.setAttribute('width',root.scrollWidth);s.setAttribute('height',root.scrollHeight);
 for(const l of liens){
  const A=_b(document.getElementById(l.a),root),B=_b(document.getElementById(l.b),root);
  const[ra,ca]=rc(l.ia),[rb_,cb]=rc(l.ib);
  const sa=cb>ca?'r':'l',sb=cb>ca?'l':cb<ca?'r':'l';
  const ga=sa==='r'?ca+1:ca,gb=sb==='r'?cb+1:cb;
  const ax=sa==='r'?bx[l.ia].x+bx[l.ia].w:bx[l.ia].x,bxx=sb==='r'?bx[l.ib].x+bx[l.ib].w:bx[l.ib].x;
  const ay=A.y+A.h/2,by=B.y+B.h/2,xa=gx(ga)+voie('g'+ga,l.at);
  let pts=[[ax,ay],[xa,ay]];
  if(ga===gb){pts.push([xa,by])}
  else{const k=rb_>ra?rb_:rb_+1,y=gy(k)+voie('r'+k,l.at),xb=gx(gb)+voie('g'+gb,l.at);pts.push([xa,y],[xb,y],[xb,by])}
  pts.push([bxx,by]);
  const p=document.createElementNS(NS,'path');p.setAttribute('d','M'+pts.map(q=>q.join(',')).join(' L'));
  p.setAttribute('fill','none');p.setAttribute('stroke','%(petrole)s');p.setAttribute('stroke-width',1.6);
  p.setAttribute('stroke-linejoin','round');s.appendChild(p);
  for(const[x,y]of[pts[0],pts[pts.length-1]]){const c=document.createElementNS(NS,'circle');
   c.setAttribute('cx',x);c.setAttribute('cy',y);c.setAttribute('r',3.2);c.setAttribute('fill','%(petrole)s');s.appendChild(c)}}
 root.appendChild(s)}
""" % {"petrole": PETROLE}


def modele_donnees(sfd) -> Optional[Page]:
    """Entités et leurs attributs ; un attribut présent dans deux entités les relie (il est marqué et tracé)."""
    ents = [x for x in sfd.specifications_donnees if x.entite and x.attributs]
    if not ents:
        return None
    occ: Dict[str, List[int]] = {}
    for i, x in enumerate(ents):
        for a in dict.fromkeys(norm(a) for a in x.attributs):
            occ.setdefault(a, []).append(i)
    communs = {a for a, l in occ.items() if len(l) > 1}
    boites, wl = [], []
    for i, x in enumerate(ents):
        lignes = "".join(f'<div class="at{" lk" if norm(a) in communs else ""}" id="a{i}_{k}">{e(a)}</div>'
                         for k, a in enumerate(x.attributs))
        fn = f'<div class="fn">{e(", ".join(x.flux_associes))}</div>' if x.flux_associes else ""
        boites.append(f'<div class="en" id="e{i}"><div class="eh">{e(x.entite)}</div><div class="ab">{lignes}</div>{fn}</div>')
    par_ligne = min(3, len(ents))
    # une liaison par attribut commun, entre ses deux premières entités, d'une ligne d'attribut à l'autre
    liens = []
    pos = lambda i: (i // par_ligne, i % par_ligne)
    dist = lambda i, j: abs(pos(i)[0] - pos(j)[0]) + abs(pos(i)[1] - pos(j)[1])
    for a in sorted(communs):
        l = occ[a]
        # chaque entité rejoint la plus proche de celles déjà reliées : une chaîne courte plutôt qu'une étoile
        relies = [l[0]]
        for j in l[1:]:
            i = min(relies, key=lambda r: (dist(r, j), r))
            relies.append(j)
            ka = next(k for k, v in enumerate(ents[i].attributs) if norm(v) == a)
            kb = next(k for k, v in enumerate(ents[j].attributs) if norm(v) == a)
            liens.append(dict(a=f"a{i}_{ka}", b=f"a{j}_{kb}", ia=i, ib=j, at=a))
    css = f"""
.mdl{{display:grid;grid-template-columns:repeat({par_ligne},250px);column-gap:110px;row-gap:56px;align-items:start;padding:26px 44px 30px}}
.en{{border:1.4px solid {ENCRE};border-radius:4px;background:#fff}}
.eh{{font-weight:bold;font-size:14px;padding:9px 12px;border-bottom:1.4px solid {ENCRE}}}
.ab{{padding:6px 0}}.at{{font:12.5px/1.25 Consolas,'Liberation Mono',monospace;padding:3px 12px}}
.at.lk{{color:{PETROLE};font-weight:bold}}
.fn{{border-top:1px solid {LIGNE};padding:6px 12px;font-size:11.5px;color:{GRIS}}}
"""
    leg = (f'<div class="leg"><span><b style="color:{PETROLE};font-family:Consolas,monospace">attribut</b> commun à plusieurs entités, '
           'qui les relie</span><span>en pied de chaque entité : les fonctions qui l&#39;utilisent</span></div>') if communs else \
          '<div class="leg"><span>en pied de chaque entité : les fonctions qui l&#39;utilisent</span></div>'
    js = MDL_JS + f"\nmdl({json.dumps(liens)},{len(ents)},{par_ligne});" if liens else ""
    return page(f'<div class="fig"><div class="mdl">{"".join(boites)}</div>{leg}</div>', css, js=js)


# ─── matrice de traçabilité ──────────────────────────────────────────────────

def matrice(groupes: Sequence[Tuple[str, Sequence[Tuple[str, str, Sequence[str]]]]], fonctions: Sequence[Tuple[str, str]],
            par_figure: Optional[int] = None) -> List[Page]:
    """Étapes des procédures en lignes (regroupées par procédure), fonctions en colonnes, une marque à chaque
    étape reprise par la fonction. Une étape reprise par aucune fonction le dit en toutes lettres.
    Découpée en plusieurs figures à la hauteur d'une page (par_figure : nombre fixe d'étapes) ; les colonnes
    restent les mêmes d'une figure à l'autre."""
    cols = [f for f in fonctions if any(f[0] in fs for _, et in groupes for _, _, fs in et)]
    if not cols or not groupes:
        return []
    # découpe d'après la hauteur que prendra chaque ligne : chaque figure remplit la largeur de la page portrait
    # sans dépasser sa hauteur ; la première laisse la place au titre de la partie et à son chapeau
    larg = 334 + 22 * len(cols)
    px_cm, haut_cm = max(larg, 830) / 17, 24.0
    cpl = max(20, ((larg - 36) / 3 - 18) / 6.1)
    lg = [len(fid) + 1 + len(_court(nom, 58)) for fid, nom in cols]
    leg_px = 12 + sum(max(-(-c // cpl) for c in lg[i:i + 3]) * 15 + 3 for i in range(0, len(lg), 3))
    ligne_px = lambda lib: 9 + 15.6 * max(1, -(-len(lib) // 39))
    def budget(k):
        return (haut_cm - (3.5 if k == 0 else 0)) * px_cm - 70 - 40 - leg_px
    pages, cur, h, vus = [], [], 0.0, set()
    for titre, etapes in groupes:
        etapes = list(etapes)
        while etapes:
            if par_figure:
                place = par_figure - sum(len(x) for _, x in cur)
            else:
                reste, place = budget(len(pages)) - h - 31, 0
                while place < len(etapes) and reste >= ligne_px(etapes[place][1]):
                    reste -= ligne_px(etapes[place][1]); place += 1
            if place < min(len(etapes), 4) and cur:
                pages.append(cur); cur, h = [], 0.0
                continue
            place = max(place, 1)
            part, etapes = etapes[:place], etapes[place:]
            cur.append((titre + (" (suite)" if titre in vus else ""), part)); vus.add(titre)
            h += 31 + sum(ligne_px(lib) for _, lib, _ in part)
    if cur:
        pages.append(cur)
    ids = [f[0] for f in cols]
    tete = "".join(f'<th class="v"><div>{e(fid)}</div></th>' for fid in ids)
    leg = "".join(f'<div><b>{e(fid)}</b> {e(_court(nom, 58))}</div>' for fid, nom in cols)
    css = f"""
table.mx{{border-collapse:collapse;font-size:12.5px}}
.mx th,.mx td{{border:1px solid #A9C6CC;padding:0}}
.mx th.v{{height:64px;width:22px;vertical-align:bottom;background:{PETROLE};color:#fff;border-color:{PETROLE}}}
.mx th.v div{{writing-mode:vertical-rl;transform:rotate(180deg);font-size:11.5px;font-weight:bold;padding:6px 0;margin:0 auto}}
.mx th.h{{background:{PETROLE};color:#fff;text-align:left;padding:6px 9px;font-size:12px;border-color:{PETROLE};vertical-align:bottom}}
.mx td.p{{font-weight:bold;padding:7px 9px 5px;background:#E4F2F4}}
.mx td.n{{text-align:right;padding:4px 8px;width:34px;color:{GRIS}}}
.mx td.l{{padding:4px 9px;width:260px;line-height:1.25}}
.mx td.c{{text-align:center;width:22px}}
.mx i{{display:inline-block;width:10px;height:10px;border-radius:50%;background:{PETROLE}}}
.mx .ac{{font-weight:bold}}
.lg2{{display:grid;grid-template-columns:repeat(3,1fr);gap:3px 18px;font-size:11.5px;margin-top:12px;max-width:{334 + 22 * len(ids)}px}}
.lg2 b{{color:{PETROLE}}}
"""
    out = []
    for bloc in pages:
        lignes = []
        for titre, etapes in bloc:
            lignes.append(f'<tr><td class="p" colspan="{2 + len(ids)}">{e(titre)}</td></tr>')
            for num, lib, fs in etapes:
                marques = "".join(f'<td class="c">{"<i></i>" if fid in fs else ""}</td>' for fid in ids)
                lib_h = e(_court(lib, 90)) + ("" if fs else ' <span class="ac">(à couvrir)</span>')
                lignes.append(f'<tr><td class="n">{e(num)}</td><td class="l">{lib_h}</td>{marques}</tr>')
        corps = (f'<div class="fig"><table class="mx"><thead><tr><th class="h">Étape</th><th class="h">Libellé</th>{tete}</tr></thead>'
                 f'<tbody>{"".join(lignes)}</tbody></table><div class="lg2">{leg}</div></div>')
        out.append(page(corps, css))
    return out


# ─── logigramme (arbre de décision, flux) : disposé par ELK ──────────────────

_ELK: Optional[str] = None


def _elk() -> str:
    """Moteur de disposition ELK (elkjs 0.9.3, EPL-2.0, sfd/vendor), inclus dans la page : aucun accès au réseau."""
    global _ELK
    if _ELK is None:
        with open(os.path.join(os.path.dirname(__file__), "vendor", "elk.bundled.js"), encoding="utf-8") as f:
            _ELK = f.read().replace("</script", "<\\/script")
    return _ELK


_OUI = re.compile(r"^\s*(oui|yes|ok|conforme|valid|accept|suffisant|favorable)", re.I)

ARBRE_JS = r"""
(async () => {
 const D = JSON.parse(document.getElementById('data').textContent);
 const mes = document.getElementById('mes'), taille = {};
 for (const n of D.noeuds) {
   const el = document.createElement('div'); el.className = 'tx ' + n.forme; el.textContent = n.libelle; mes.appendChild(el);
   const r = el.getBoundingClientRect(); let w = Math.ceil(r.width) + 26, h = Math.ceil(r.height) + 18;
   if (n.forme === 'decision') { w = Math.ceil(r.width * 1.55) + 30; h = Math.ceil(r.height * 1.6) + 30; }
   taille[n.id] = [w, h];
 }
 const lab = t => { if (!t) return []; const el = document.createElement('span'); el.className = 'lb'; el.textContent = t; mes.appendChild(el);
   const r = el.getBoundingClientRect();
   // libellé au départ de la liaison, place réservée par ELK (pas de chevauchement avec les nœuds voisins)
   return [{text: t, width: Math.ceil(r.width) + 6, height: Math.ceil(r.height) + 2,
            layoutOptions: {'elk.edgeLabels.placement': 'TAIL', 'elk.edgeLabels.inline': 'false'}}]; };
 const sorties = {};
 for (const l of D.liens) (sorties[l.de] = sorties[l.de] || []).push(l);
 const ports = {}, bout = {};
 for (const n of D.noeuds) {
   if (n.forme !== 'decision') continue;
   const [w, h] = taille[n.id];
   ports[n.id] = [{id: n.id + '_N', x: w / 2, y: 0, layoutOptions: {'elk.port.side': 'NORTH'}},
                  {id: n.id + '_S', x: w / 2, y: h, layoutOptions: {'elk.port.side': 'SOUTH'}},
                  {id: n.id + '_E', x: w, y: h / 2, layoutOptions: {'elk.port.side': 'EAST'}},
                  {id: n.id + '_W', x: 0, y: h / 2, layoutOptions: {'elk.port.side': 'WEST'}}];
   const out = (sorties[n.id] || []).slice().sort((a, b) => b.principal - a.principal);
   out.forEach((l, i) => { bout[l.k + 's'] = n.id + ['_S', '_E', '_W', '_S'][Math.min(i, 3)]; });
 }
 for (const l of D.liens) if (ports[l.vers]) bout[l.k + 't'] = l.vers + '_N';
 const g = {id: 'g', layoutOptions: {
   'elk.algorithm': 'layered', 'elk.direction': 'DOWN', 'elk.edgeRouting': 'ORTHOGONAL',
   'elk.layered.spacing.nodeNodeBetweenLayers': '44', 'elk.spacing.nodeNode': '30', 'elk.spacing.edgeNode': '16',
   'elk.layered.spacing.edgeNodeBetweenLayers': '20', 'elk.spacing.edgeLabel': '3', 'elk.spacing.edgeEdge': '14',
   'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF', 'elk.layered.nodePlacement.bk.fixedAlignment': 'BALANCED',
   'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES', 'elk.padding': '[top=6,left=6,bottom=6,right=6]'},
  children: D.noeuds.map(n => ({id: n.id, width: taille[n.id][0], height: taille[n.id][1],
     ports: ports[n.id] || [], layoutOptions: ports[n.id] ? {'elk.portConstraints': 'FIXED_POS'} : {}})),
  edges: D.liens.map(l => ({id: 'e' + l.k, sources: [bout[l.k + 's'] || l.de], targets: [bout[l.k + 't'] || l.vers],
     labels: lab(l.libelle), layoutOptions: {'elk.layered.priority.straightness': l.principal ? '20' : '1',
     'elk.layered.priority.direction': l.principal ? '10' : '1'}}))};
 const res = await new ELK().layout(g);
 // cadre au plus juste de ce qui est dessiné (ELK peut réserver de la place inutilisée à droite)
 let mx = 0;
 for (const c of res.children) mx = Math.max(mx, c.x + c.width);
 for (const e of res.edges) {
   for (const l of e.labels || []) mx = Math.max(mx, l.x + l.width);
   for (const s of e.sections || []) for (const p of [s.startPoint, ...(s.bendPoints || []), s.endPoint]) mx = Math.max(mx, p.x);
 }
 const NS = 'http://www.w3.org/2000/svg', W = Math.min(res.width, mx + 8) + 12, H = res.height + 12;
 let svg = `<svg xmlns="${NS}" width="${W}" height="${H}" viewBox="-6 -6 ${W} ${H}" style="position:absolute;left:0;top:0"><defs><marker id="f" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="${D.encre}"/></marker></defs>`;
 const esc = t => t.replace(/&/g, '&amp;').replace(/</g, '&lt;');
 for (const e of res.edges) for (const s of e.sections || []) {
   const pts = [s.startPoint, ...(s.bendPoints || []), s.endPoint].map(p => p.x + ',' + p.y).join(' ');
   svg += `<polyline points="${pts}" fill="none" stroke="${D.encre}" stroke-width="1.3" marker-end="url(#f)"/>`;
 }
 let html = '';
 for (const c of res.children) {
   const n = D.noeuds.find(x => x.id === c.id);
   if (n.forme === 'decision') svg += `<polygon points="${c.x + c.width / 2},${c.y} ${c.x + c.width},${c.y + c.height / 2} ${c.x + c.width / 2},${c.y + c.height} ${c.x},${c.y + c.height / 2}" fill="#fff" stroke="${D.petrole}" stroke-width="1.8"/>`;
   html += `<div class="nd ${n.forme}" style="left:${c.x + 6}px;top:${c.y + 6}px;width:${c.width}px;height:${c.height}px"><div class="tx ${n.forme}">${esc(n.libelle)}</div></div>`;
 }
 for (const e of res.edges) for (const l of e.labels || [])
   html += `<span class="lb" style="left:${l.x + 6}px;top:${l.y + 6}px">${esc(l.text)}</span>`;
 const z = document.getElementById('zone'); z.style.width = W + 'px'; z.style.height = H + 'px';
 z.innerHTML = svg + '</svg>' + html;
 mes.remove();
 document.body.dataset.ok = '1';
})().catch(() => { document.body.dataset.ok = '0'; });
"""


def arbre(sch) -> Optional[Page]:
    """Logigramme d'un schéma à nœuds (début, action, décision, fin) disposé par ELK : chemin principal droit,
    autres sorties d'une décision sur ses pointes, liaisons à angles droits, libellés Oui / Non lisibles."""
    noeuds = [n for n in (getattr(sch, "noeuds", None) or []) if n.id]
    ids = {n.id for n in noeuds}
    liens = [l for l in (getattr(sch, "liens", None) or []) if l.de in ids and l.vers in ids]
    if len(noeuds) < 2 or not liens or len(noeuds) > 60:
        return None
    formes = {"debut", "fin", "decision", "action"}
    par_source: Dict[str, list] = {}
    for l in liens:
        par_source.setdefault(l.de, []).append(l)
    sym = lambda t: str(t or "").replace(">=", "≥").replace("<=", "≤").replace("!=", "≠")
    data_liens = []
    for k, l in enumerate(liens):
        freres = par_source[l.de]
        # sortie principale : « Oui » ou équivalent, sinon la première ; une sortie unique l'est toujours
        principal = len(freres) == 1 or bool(_OUI.match(l.libelle or "")) or (
            not any(_OUI.match(x.libelle or "") for x in freres) and l is freres[0])
        data_liens.append({"k": k, "de": l.de, "vers": l.vers, "libelle": sym(l.libelle), "principal": principal})
    data = {"noeuds": [{"id": n.id, "forme": n.forme if n.forme in formes else "action", "libelle": sym(n.libelle)} for n in noeuds],
            "liens": data_liens, "encre": ENCRE, "petrole": PETROLE}
    css = f"""
#zone{{position:relative}}
#mes{{position:absolute;left:-9999px;top:0}}
.tx{{font-size:12.5px;line-height:1.3;text-align:center;max-width:210px;display:inline-block}}
.tx.decision{{max-width:150px}}.tx.debut,.tx.fin{{max-width:200px}}
.nd{{position:absolute;display:flex;align-items:center;justify-content:center}}
.nd.action{{border:1.3px solid {ENCRE};border-radius:4px;background:#fff}}
.nd.debut{{border:2px solid {PETROLE};border-radius:999px;background:#fff}}
.nd.fin{{border:1.3px solid {ENCRE};border-radius:999px;background:#fff;outline:1.3px solid {ENCRE};outline-offset:2px}}
.nd .tx{{display:block}}
.lb{{position:absolute;font-size:11.5px;font-weight:bold;color:{ENCRE};background:#fff;padding:0 3px;white-space:nowrap}}
"""
    # libellés passés en JSON et posés en texte : jamais interprétés comme du HTML
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    corps = f'<div class="fig"><div id="zone"></div><div id="mes"></div></div><script type="application/json" id="data">{blob}</script>'
    doc = (f'<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><style>{CSS}{css}</style></head>'
           f"<body>{corps}<script>{_elk()}</script><script>{ARBRE_JS}</script></body></html>")
    return Page(doc)


def largeur_cm(img: Optional[bytes], maxi: float = 17.0) -> float:
    """Largeur d'impression d'une figure : 830 px de mise en page = 17 cm ; une petite figure n'est pas agrandie."""
    try:
        import io
        from PIL import Image
        w = Image.open(io.BytesIO(img)).size[0] / (1.5 if img[:2] == b"\xff\xd8" else 2)
    except Exception:
        return maxi
    return round(min(maxi, max(6.0, w * 17 / 830)), 2)
