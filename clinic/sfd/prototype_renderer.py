"""
prototype_renderer.py : prototype d'écrans cliquable tiré d'une spécification (SFDDocument), en un seul fichier HTML.

Pour un atelier : on montre les écrans connus avec leurs champs, les contrôles de saisie (champs obligatoires),
les règles de gestion qui les concernent, et le déroulé de chaque cas d'utilisation pas à pas, avec l'écran
de l'étape quand la spécification le nomme. Aucune intelligence artificielle ni donnée inventée : tout vient de
la spécification. Le fichier s'ouvre hors ligne dans un navigateur (pas de dépendance externe).
"""
import html
import json
import re
from typing import Dict, List, Optional

from manager.tool_references import norm

from .schema import SFDDocument
from .sources import Faits

from .regles_ecrans import key as _key, mentions as _mentions, procedures_ecrans, regles_ecran, words as _words


def _screen_for_step(text: str, screens: List[Dict], previous: Optional[int]) -> Optional[int]:
    best, best_len = None, 0
    for i, s in enumerate(screens):
        if _mentions(text, s["nom"]) and len(_words(s["nom"])) > best_len:
            best, best_len = i, len(_words(s["nom"]))
    if best is None and previous is not None:
        # l'étape continue sur l'écran précédent si elle en cite un champ
        if any(_mentions(text, f["nom"]) for f in screens[previous]["champs"]):
            return previous
        # ou si elle valide, contrôle ou vérifie ce qui vient d'y être saisi
        if re.search(r"\b(valid|control|verifi)", _key(text)):
            return previous
    return best


def _options(element) -> List[str]:
    """Valeurs proposées d'une liste : celles que la description énumère (« (En cours, Réglée, Contestée) »,
    « valeurs : A, B ou C ») ou donne en exemple (« ex. MT103 »), sinon aucune."""
    desc = element.description or ""
    chunks = re.findall(r"(?:ex\.|exemple|par exemple|valeurs?(?: possibles)?|choix)\s*:?\s*([^)\n;]+)", desc, flags=re.I)
    chunks += [c for c in re.findall(r"\(([^()]+)\)", desc) if re.search(r",| ou ", c)]
    # « Classification du concours : A, B, C ou D. »
    chunks += [c for c in re.findall(r":\s*([^:()\n]+?)\.?\s*$", desc) if re.search(r",| ou ", c)]
    vals: List[str] = []
    for chunk in chunks:
        for v in re.split(r",| ou ", chunk):
            v = v.strip(" .…")
            if v and len(v) <= 40 and v not in vals:
                vals.append(v)
    return vals[:12]


def _css_maquette(css: str) -> str:
    """Feuille de style de l'applicatif posée dans l'ombre de la maquette : ses règles de page (:root, html, body)
    s'appliquent à l'hôte, rien ne déborde sur le prototype."""
    css = re.sub(r":root\b", ":host", css or "")
    css = re.sub(r"(?<![\w.#-])html\s*,\s*body(?![\w-])", ":host", css)
    return re.sub(r"(?<![\w.#-])(?:html|body)(?=\s*[{,:])", ":host", css)


def _largeur(css: str) -> int:
    m = re.search(r":host\s*\{[^}]*?(?<![\w-])width\s*:\s*(\d+)px", css)
    return int(m.group(1)) if m else 1280


def _cond(r) -> Optional[Dict]:
    c = r.condition
    if not c or not c.champ.strip() or not c.operateur.strip():
        return None   # règle sans forme exécutable : affichée, pas animée
    return {"champ": c.champ, "operateur": c.operateur, "valeur": c.valeur, "unite": c.unite, "effet": c.effet,
            "champ_cible": c.champ_cible}


def _automatique(texte: str, app: str, humains: List[str]) -> bool:
    """Étape réalisée par l'applicatif : il en est le sujet (« TI+ génère… », « Le système… »), ou elle se fait
    « automatiquement » sans qu'un acteur humain en soit le sujet."""
    t = texte or ""
    if re.match(rf"\s*(le système|l['’]applicatif|{app})(?![\w+])", t, re.I):
        return True
    if any(_mentions(t, h) for h in humains):
        return False   # un acteur humain agit dans l'étape, même si une partie se fait automatiquement
    return bool(re.search(r"\bautomatique(ment)?\b", t, re.I))


def build_model(sfd: SFDDocument, faits: Optional[Faits] = None) -> Dict:
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    screens = []
    for s in sfd.interfaces.interfaces_ui:
        champs = [{"nom": e.nom, "type": (e.type or "texte").lower(), "description": e.description,
                   "obligatoire": bool(e.obligatoire), "options": list(e.options) or _options(e),
                   "propose": e.origine == "proposé"} for e in s.elements]
        screens.append({"id": s.id, "nom": s.nom_ecran, "description": s.description, "propose": s.origine == "proposé",
                        "acteur": acteurs.get(s.acteur, s.acteur), "champs": champs})
    maquettes = {norm(e.nom): e.html for e in (faits.ecrans if faits else []) if e.html}
    css = _css_maquette(faits.design_css) if faits and maquettes else ""
    procs = procedures_ecrans(sfd, faits)
    app = re.escape(faits.applicatif) if faits else r"(?!x)x"
    tiers = {norm(x.systeme_tiers or x.nom) for x in sfd.interfaces.interfaces_externes}
    humains = [a.nom for a in sfd.acteurs if norm(a.nom) not in tiers and not (faits and norm(a.nom) == norm(faits.applicatif))]
    for s in screens:
        s["maquette"] = maquettes.get(norm(s["nom"]), "") if css else ""
        noms = [f["nom"] for f in s["champs"]]
        if s["maquette"]:   # libellés de la maquette : une règle peut porter sur un champ qu'elle seule montre
            noms += [html.unescape(re.sub(r"<[^>]+>", "", m)).strip() for m in re.findall(r"<label[^>]*>(.*?)</label>", s["maquette"], re.S)]
        s["regles"] = [{"id": r.id, "texte": r.description, "cond": _cond(r)}
                       for r in regles_ecran(sfd, s["nom"], noms, procs.get(norm(s["nom"]), set()))]
    cas = []
    for uc in sfd.cas_utilisation:
        steps, prev = [], None
        noms = {_key(s["nom"]).strip(): i for i, s in enumerate(screens)}
        for st in uc.flux_nominal:
            # écran nommé par la rédaction (spécifications récentes), sinon rapprochement sur le texte
            idx = noms.get(_key(st.ecran).strip()) if st.ecran else None
            if idx is None:
                idx = _screen_for_step(st.description, screens, prev)
            prev = idx if idx is not None else prev
            steps.append({"n": st.numero, "texte": st.description, "ecran": idx,
                          "systeme": _automatique(st.description, app, humains)})
        cas.append({"id": uc.id, "nom": uc.nom, "acteur": acteurs.get(uc.acteur_principal, uc.acteur_principal),
                    "preconditions": uc.preconditions, "postconditions": uc.postconditions,
                    "variantes": uc.flux_alternatifs + uc.flux_erreur, "etapes": steps})
    return {"titre": sfd.meta.nom_projet, "ecrans": screens, "cas": cas, "css": css, "largeur": _largeur(css),
            "regles": [{"id": r.id, "texte": r.description, "cond": _cond(r)} for r in sfd.regles_gestion]}


_CSS = """
*{box-sizing:border-box}body{margin:0;font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#1A1A1A;background:#fff}
header{display:flex;align-items:baseline;gap:16px;padding:14px 24px;border-bottom:2px solid #0B6E80}
header h1{margin:0;font-size:18px}header .sub{color:#4D4D4D;font-size:13px}
.note{margin-left:auto;font-size:12px;color:#4D4D4D}
.wrap{display:flex;height:calc(100vh - 54px)}
nav{width:300px;border-right:1px solid #CFCFCF;overflow-y:auto;padding:12px 0}
nav h2{font-size:12px;font-weight:bold;color:#4D4D4D;margin:14px 20px 6px}
nav button{display:block;width:100%;text-align:left;border:0;background:none;padding:7px 20px;font:inherit;color:#1A1A1A;cursor:pointer}
nav button:hover{background:#F2F2F2}nav button.on{color:#0B6E80;font-weight:bold;box-shadow:inset 3px 0 #0B6E80}
main{flex:1;overflow-y:auto;padding:24px 32px}
main h2{margin:0 0 4px;font-size:20px}.desc{color:#4D4D4D;margin:0 0 18px;max-width:900px}
.cols{display:flex;gap:32px;align-items:flex-start}.form{flex:1;max-width:620px}
.field{margin-bottom:14px}.field label{display:block;font-weight:bold;margin-bottom:4px}
.field .req{color:#0B6E80;margin-left:2px}.field .hint{font-size:12px;color:#4D4D4D;margin-top:3px}
input,select{width:100%;padding:7px 9px;border:1px solid #9A9A9A;border-radius:3px;font:inherit;background:#fff}
input:focus,select:focus{outline:2px solid #0B6E80;outline-offset:-1px}input[readonly]{background:#F2F2F2}
.field.err input,.field.err select{border-color:#B45309}.field .msg{color:#B45309;font-size:12px;margin-top:3px;display:none}.field.err .msg{display:block}
.bar{display:flex;gap:10px;margin-top:20px}.btn{padding:8px 16px;border-radius:3px;font:inherit;cursor:pointer;border:1px solid #0B6E80;background:#fff;color:#0B6E80}
.btn.main{background:#0B6E80;color:#fff}.ok{margin-top:14px;padding:10px 12px;border-left:3px solid #0B6E80;display:none}
aside{width:340px}aside h3{font-size:13px;margin:0 0 8px;padding-bottom:6px;border-bottom:1px solid #CFCFCF}
aside li{margin-bottom:8px;font-size:13px}aside ul{padding-left:18px;margin:0}
.steps{list-style:none;padding:0;margin:0 0 20px;max-width:900px}.steps li{display:flex;gap:12px;padding:9px 0;border-bottom:1px solid #CFCFCF;cursor:pointer}
.steps li .n{width:26px;font-weight:bold;color:#4D4D4D}.steps li.on .n,.steps li.on .t{color:#0B6E80;font-weight:bold}
.tag{font-size:11px;color:#4D4D4D;border:1px solid #CFCFCF;border-radius:3px;padding:1px 6px;margin-left:8px;white-space:nowrap}
.panel{border-top:1px solid #CFCFCF;padding-top:16px;margin-top:8px}
.facts{display:grid;grid-template-columns:150px 1fr;gap:6px 14px;margin:0 0 18px;max-width:900px}.facts dt{color:#4D4D4D}.facts dd{margin:0}
.muted{color:#4D4D4D}.small{font-size:12px}
header .outils{display:flex;align-items:center;gap:10px}header .btn{padding:5px 12px;font-size:13px}
#modeAtelier[aria-pressed="true"]{background:#0B6E80;color:#fff}.btn:disabled{opacity:.45;cursor:default}
.vues{display:inline-flex;border:1px solid #9A9A9A;border-radius:3px;margin:0 0 14px}.vues button{border:0;background:#fff;padding:6px 12px;font:inherit;cursor:pointer;color:#1A1A1A}
.vues button.on{background:#0B6E80;color:#fff}
.cols .zone{flex:1;min-width:0}.cols.large{flex-direction:column;align-items:stretch;gap:18px}.cols.large .zone{width:100%}.cols.large aside{width:auto;max-width:1100px}
.cols.large #regles{columns:2;column-gap:32px}.cols.large #regles li{break-inside:avoid}.cols:not(.large) .zone{max-width:620px}.mq-cadre{border:1px solid #CFCFCF;overflow-x:auto}.mq{display:block;transform-origin:0 0}
#regles li.vraie{color:#0B6E80}#regles .etat{display:block;font-size:12px;font-weight:bold}.cond{font-size:12px;color:#4D4D4D;margin-top:2px}
.effet{margin-top:4px;padding:3px 6px;border-left:3px solid #0B6E80;color:#0B6E80;font-size:12px}
#atelier:empty{display:none}#atelier{position:sticky;bottom:0;margin-top:22px;padding:12px 16px;border:1px solid #0B6E80;max-width:1100px;background:#fff}#atelier h3{margin:0 0 10px;font-size:14px}
.avis{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}.avis button{border:1px solid #9A9A9A;background:#fff;border-radius:3px;padding:5px 12px;font:inherit;cursor:pointer}
.avis button.on{border-color:#0B6E80;background:#0B6E80;color:#fff}#atelier textarea{width:100%;padding:7px 9px;border:1px solid #9A9A9A;border-radius:3px;font:inherit}
@media (max-width:760px){
 header{flex-wrap:wrap;padding:12px 14px}.note{margin-left:0;width:100%}header .outils{flex-wrap:wrap}
 .wrap{flex-direction:column;height:auto}nav{width:100%;max-height:38vh;border-right:0;border-bottom:1px solid #CFCFCF}
 main{padding:16px 14px}.cols{flex-direction:column;gap:18px}aside{width:auto}.facts{grid-template-columns:1fr}
}
"""

_JS = r"""
const M = JSON.parse(document.getElementById('model').textContent);
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const key = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
const vue = {};          // écran -> 'maquette' ou 'formulaire'
let courant = null;      // vue affichée, pour les remarques d'atelier

// ── Règles exécutables : « si Montant >= 100 000 alors … » ──
function nombre(v){
  const m = String(v ?? '').replace(/[\s\u00a0\u202f]/g, '').replace(',', '.').match(/^[-+]?\d+(\.\d+)?/);
  if (!m) return null;
  let n = parseFloat(m[0]); const suite = String(v).toLowerCase();
  if (/\d\s*(m\b|millions?)/.test(suite)) n *= 1e6; else if (/\d\s*k\b/.test(suite)) n *= 1e3;
  return n;
}
function vraie(c, v){
  const op = (c.operateur || '').trim().toLowerCase(), s = String(v ?? '').trim();
  if (op.startsWith('renseign')) return s !== '';
  if (op === 'vide') return s === '';
  if (s === '') return null;
  const a = nombre(s), b = nombre(c.valeur);
  if (a !== null && b !== null) {
    if (op === '>=' || op === '≥') return a >= b; if (op === '>') return a > b;
    if (op === '<=' || op === '≤') return a <= b; if (op === '<') return a < b;
    if (op === '=' || op === '==') return a === b; if (op === '≠' || op === '!=' || op === '<>') return a !== b;
  }
  if (op === '=' || op === '==') return key(s) === key(c.valeur);
  if (op === '≠' || op === '!=' || op === '<>') return key(s) !== key(c.valeur);
  return null;
}
const designe = (champ, nom) => { const a = key(champ), b = key(nom); return !!a && !!b && (a === b || (' ' + b + ' ').includes(' ' + a + ' ')); };
// valeurs : [[nom du champ, valeur saisie]] ; renvoie les règles de l'écran avec leur état (même logique que
// sfd/regles_ecrans.py) : un seuil en MAD se compare à la contre-valeur, sinon la règle est non évaluable
function evaluer(i, valeurs){
  return M.ecrans[i].regles.map(r => {
    if (!r.cond) return {r, etat: null};
    const f = valeurs.find(([nom]) => designe(r.cond.champ, nom));
    if (!f) return {r, etat: null};
    const u = (r.cond.unite || '').trim(), U = u.toUpperCase(), d = valeurs.find(([nom]) => key(nom) === 'devise');
    const saisie = d ? String(d[1]).trim().toUpperCase().slice(0, 3) : '';
    if (/^[A-Z]{3}$/.test(saisie)) {
      if (/^[A-Za-z]{3}$/.test(u) && saisie !== U) {
        const cv = valeurs.find(([n, v]) => key(n).includes('contre valeur') && (!/[A-Za-z]{3}/.test(v) || String(v).toUpperCase().includes(U)));
        const co = valeurs.find(([n, v]) => key(n).startsWith('cours') && nombre(v));
        if (cv && nombre(cv[1]) !== null) return {r, etat: vraie(r.cond, cv[1]), champ: f[0], note: `contre-valeur ${String(cv[1]).trim()}`};
        if (co && U === 'MAD' && nombre(f[1]) !== null) {
          const x = nombre(f[1]) * nombre(co[1]);
          return {r, etat: vraie(r.cond, String(x)), champ: f[0], note: `contre-valeur ${x.toLocaleString('fr-FR', {maximumFractionDigits: 2})} MAD`};
        }
        return {r, etat: null, champ: f[0], note: `non évaluable : montant en ${saisie}, seuil en ${U}, contre-valeur inconnue`};
      }
      if (/^devises?$/i.test(u) && saisie === 'MAD') return {r, etat: false, champ: f[0], note: 'montant en MAD, seuil en devises'};
    }
    return {r, etat: vraie(r.cond, f[1]), champ: f[0]};
  });
}
function cond(r){
  const c = r.cond; if (!c) return '';
  const n = nombre(c.valeur), v = [n !== null && /^[\d\s.,]+$/.test(c.valeur) ? n.toLocaleString('fr-FR') : c.valeur, c.unite].filter(Boolean).join(' ');
  return `<div class="cond">Si ${esc(c.champ)} ${esc(c.operateur)} ${esc(v)} : ${esc(c.effet)}</div>`;
}
function aside(i){
  const s = M.ecrans[i];
  return `<aside><h3>Règles de gestion</h3>` + (s.regles.length ? '<ul id="regles">' + s.regles.map(r =>
      `<li data-r="${esc(r.id)}"><b>${esc(r.id)}</b> ${esc(r.texte)}${cond(r)}<span class="etat"></span></li>`).join('') + '</ul>'
      + (s.regles.some(r => r.cond) ? '<p class="muted small">Les règles à condition s\'appliquent pendant la saisie.</p>' : '')
    : '<p class="muted">Aucune règle de la spécification ne porte sur cet écran ou ses champs.</p>')
    + (s.acteur ? `<h3 style="margin-top:18px">Utilisé par</h3><p>${esc(s.acteur)}</p>` : '') + `</aside>`;
}
// affiche l'état des règles et, sous le champ concerné, l'effet de celles qui s'appliquent
function appliquer(i, valeurs, poser){
  const res = evaluer(i, valeurs);
  res.forEach(({r, etat, note}) => {
    const li = document.querySelector(`#regles li[data-r="${CSS.escape(r.id)}"]`); if (!li) return;
    li.classList.toggle('vraie', etat === true);
    li.querySelector('.etat').textContent = (etat === true ? 'S\'applique' : etat === false ? 'Ne s\'applique pas' : note ? 'Non évaluable' : '')
      + (note ? ` (${note.replace(/^non évaluable : /, '')})` : '');
  });
  poser(res.filter(x => x.etat === true && x.r.cond).map(({r, champ}) => ({cible: r.cond.champ_cible || champ, texte: `${r.id} : ${r.cond.effet}`})));
}

// ── Formulaire tiré de la spécification ──
function input(f, k){
  const id = 'f' + k, req = f.obligatoire ? ' required' : '';
  let ctl;
  if (f.type.startsWith('list')) ctl = `<select id="${id}"${req}><option value="">Choisir</option>${f.options.map(o=>`<option>${esc(o)}</option>`).join('')}</select>`;
  else if (f.type.startsWith('nomb') || f.type.startsWith('mont')) ctl = `<input id="${id}" type="text" inputmode="decimal"${req}>`;
  else if (f.type.startsWith('date')) ctl = `<input id="${id}" type="date"${req}>`;
  else if (f.type.startsWith('affich') || f.type.startsWith('lect')) ctl = `<input id="${id}" readonly value="Calculé par l'applicatif">`;
  else if (f.type.startsWith('case') || f.type.startsWith('bool')) ctl = `<select id="${id}"${req}><option value="">Choisir</option><option>Oui</option><option>Non</option></select>`;
  else ctl = `<input id="${id}" type="text"${req}>`;
  return `<div class="field" data-req="${f.obligatoire?1:0}" data-nom="${esc(f.nom)}"><label for="${id}">${esc(f.nom)}${f.obligatoire?'<span class="req" title="Obligatoire">*</span>':''}${f.propose?'<span class="tag" title="Absent de la fiche de l\'applicatif, à confirmer en atelier">proposé</span>':''}</label>${ctl}`
    + (f.description && f.description !== f.nom ? `<div class="hint">${esc(f.description)}</div>` : '')
    + `<div class="msg">Champ obligatoire</div><div class="effets"></div></div>`;
}
function formulaire(i){
  const s = M.ecrans[i];
  return `<form class="form" novalidate data-i="${i}" onsubmit="return check(this)">`
    + (s.champs.length ? s.champs.map(input).join('') : '<p class="muted">Aucun champ décrit pour cet écran.</p>')
    + `<div class="bar"><button class="btn main" type="submit">Valider</button><button class="btn" type="reset" onclick="setTimeout(()=>{clearErr(this.form);regleForm(this.form)})">Annuler</button></div>`
    + `<div class="ok">Saisie complète : l'écran passerait à l'étape suivante.</div></form>`;
}
function regleForm(f){
  const champs = [...f.querySelectorAll('.field')];
  appliquer(+f.dataset.i, champs.map(x => [x.dataset.nom, x.querySelector('input,select').value]), effets => {
    champs.forEach(x => { x.querySelector('.effets').innerHTML = effets.filter(e => designe(e.cible, x.dataset.nom)).map(e => `<div class="effet">${esc(e.texte)}</div>`).join(''); });
  });
}
function clearErr(f){ f.querySelectorAll('.field').forEach(x=>x.classList.remove('err')); f.querySelector('.ok').style.display='none'; }
function check(f){
  let bad = 0; f.querySelectorAll('.field').forEach(x => { const c = x.querySelector('input,select'); const miss = x.dataset.req==='1' && !c.value; x.classList.toggle('err', miss); bad += miss; });
  f.querySelector('.ok').style.display = bad ? 'none' : 'block'; return false;
}

// ── Maquette de la fiche : l'écran tel que l'applicatif l'affiche, saisissable ──
function maquette(i){ return `<div class="mq-cadre"><div class="mq" data-i="${i}"></div></div><p class="muted small">Maquette de la fiche de l'applicatif, valeurs d'exemple. Cliquez une valeur pour la modifier.</p>`; }
// maquette de la fiche lue sans rien exécuter (comme l'iframe sans script de l'application) : scripts, cadres et
// attributs d'événement retirés, liens javascript: neutralisés
function inerte(html){
  const doc = new DOMParser().parseFromString(`<body>${html}</body>`, 'text/html');
  doc.querySelectorAll('script,iframe,frame,object,embed,link,meta,base').forEach(n => n.remove());
  doc.body.querySelectorAll('*').forEach(el => [...el.attributes].forEach(a => {
    if (/^on/i.test(a.name) || /^\s*(javascript|data|vbscript):/i.test(a.value) && /^(href|src|action|formaction|xlink:href)$/i.test(a.name)) el.removeAttribute(a.name);
  }));
  return [...doc.body.childNodes].map(n => document.importNode(n, true));
}
function monter(){
  document.querySelectorAll('.mq').forEach(h => {
    if (h.shadowRoot) return;
    const i = +h.dataset.i, sh = h.attachShadow({mode: 'open'});
    sh.innerHTML = `<style>${M.css}\n.pm-effet{margin-top:4px;padding:3px 6px;border-left:3px solid #0B6E80;background:#fff;color:#0B6E80;font-size:12px}[contenteditable]:focus{outline:2px solid #0B6E80;outline-offset:-1px}</style>`;
    sh.append(...inerte(M.ecrans[i].maquette));
    sh.addEventListener('click', e => { if (e.target.closest && e.target.closest('a[href]')) e.preventDefault(); });
    sh.addEventListener('submit', e => e.preventDefault());
    const champs = () => [...sh.querySelectorAll('label')].map(l => [l, l.parentElement && l.parentElement.querySelector('.in,input,select,textarea')]).filter(x => x[1]);
    champs().forEach(([, c]) => { if (!c.classList.contains('ro') && !/^(INPUT|SELECT|TEXTAREA)$/.test(c.tagName)) c.contentEditable = 'true'; });
    const val = c => /^(INPUT|SELECT|TEXTAREA)$/.test(c.tagName) ? c.value : c.textContent;
    const maj = () => appliquer(i, champs().map(([l, c]) => [l.textContent, val(c)]), effets => {
      sh.querySelectorAll('.pm-effet').forEach(e => e.remove());
      champs().forEach(([l, c]) => effets.filter(e => designe(e.cible, l.textContent)).forEach(e => {
        const d = document.createElement('div'); d.className = 'pm-effet'; d.textContent = e.texte; c.after(d); }));
    });
    sh.addEventListener('input', maj); maj();
    const ajuster = () => { h.style.zoom = Math.max(0.55, Math.min(1, h.parentElement.clientWidth / M.largeur)); };   // téléphone : on fait défiler la maquette plutôt que de la rendre illisible
    ajuster(); new ResizeObserver(ajuster).observe(h.parentElement);
  });
}
function screen(i){
  const s = M.ecrans[i], mode = s.maquette ? (vue[i] || 'maquette') : 'formulaire';
  const bascule = s.maquette ? `<div class="vues" role="tablist">${[['maquette','Maquette de la fiche'],['formulaire','Champs de la spécification']].map(([k,l]) =>
      `<button type="button" role="tab" aria-selected="${mode===k}" class="${mode===k?'on':''}" onclick="vue[${i}]='${k}';rafraichir()">${l}</button>`).join('')}</div>` : '';
  return bascule + `<div class="cols${mode==='maquette'?' large':''}"><div class="zone">${mode === 'maquette' ? maquette(i) : formulaire(i)}</div>${aside(i)}</div>`;
}
function apres(){ monter(); document.querySelectorAll('form.form').forEach(f => { f.addEventListener('input', () => regleForm(f)); f.addEventListener('change', () => regleForm(f)); regleForm(f); }); }

// ── Navigation ──
function nav(){
  let h = '<h2>Cas d\'utilisation</h2>' + M.cas.map((c,i)=>`<button data-k="c${i}">${esc(c.nom)}</button>`).join('')
        + '<h2>Écrans</h2>' + M.ecrans.map((s,i)=>`<button data-k="e${i}">${esc(s.nom)}${s.propose?' <span class="tag">proposé</span>':''}</button>`).join('');
  if (!M.cas.length && !M.ecrans.length) h = '<p class="muted" style="padding:0 20px">La spécification ne décrit ni écran ni cas d\'utilisation.</p>';
  $('nav').innerHTML = h;
  $('nav').onclick = e => { const b = e.target.closest('button'); if (b && b.dataset.k) show(b.dataset.k); };
}
let affiche = null, etapeCourante = 0;
function rafraichir(){ if (affiche && affiche[0] === 'c') { show(affiche, etapeCourante); } else if (affiche) show(affiche); }
function show(k, j){
  affiche = k;
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.k === k));
  const i = +k.slice(1);
  if (k[0] === 'e') {
    const s = M.ecrans[i];
    $('#vue').innerHTML = `<h2>${esc(s.nom)}${s.propose?'<span class="tag">écran proposé, à confirmer</span>':''}</h2><p class="desc">${esc(s.description)}</p>` + screen(i);
    apres(); atelier(k, `Écran ${s.nom}`); return;
  }
  const c = M.cas[i];
  const lines = a => a.map(esc).join('<br>');
  const facts = [['Acteur', esc(c.acteur)], ['Préconditions', lines(c.preconditions)], ['Résultat attendu', lines(c.postconditions)]].filter(x=>x[1]);
  $('#vue').innerHTML = `<h2>${esc(c.nom)}</h2><dl class="facts">${facts.map(([a,b])=>`<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>`
    + `<ol class="steps">${c.etapes.map((s,j)=>`<li data-j="${j}"><span class="n">${s.n}</span><span class="t">${esc(s.texte)}${s.ecran!==null?`<span class="tag">${esc(M.ecrans[s.ecran].nom)}</span>`:''}${s.systeme?'<span class="tag">Automatique</span>':''}</span></li>`).join('')}</ol>`
    + (c.variantes.length ? `<h3 style="font-size:13px;margin:0 0 6px">Variantes et cas d'erreur</h3><ul class="muted" style="max-width:900px;margin:0 0 16px;padding-left:18px">${c.variantes.map(v=>`<li>${esc(v)}</li>`).join('')}</ul>` : '')
    + `<div class="panel" id="stepPanel"></div>`;
  $('.steps').onclick = e => { const li = e.target.closest('li'); if (li) step(c, +li.dataset.j); };
  if (c.etapes.length) step(c, j || 0); else atelier(k, `Cas ${c.nom}`);
}
function step(c, j){
  etapeCourante = j;
  document.querySelectorAll('.steps li').forEach(li => li.classList.toggle('on', +li.dataset.j === j));
  const s = c.etapes[j], last = j === c.etapes.length - 1;
  const nav2 = `<div class="bar">${j?'<button class="btn" id="prev">Étape précédente</button>':''}${last?'':'<button class="btn main" id="next">Étape suivante</button>'}</div>`;
  let body;
  if (s.ecran !== null) body = `<h3 style="margin:0 0 12px">Étape ${s.n} : écran ${esc(M.ecrans[s.ecran].nom)}</h3>` + screen(s.ecran);
  else if (s.systeme) body = `<h3 style="margin:0 0 6px">Étape ${s.n} : traitement automatique</h3><p class="muted">L'applicatif réalise cette étape sans saisie.</p>`;
  else body = `<h3 style="margin:0 0 6px">Étape ${s.n}</h3><p class="muted">La spécification ne nomme pas d'écran pour cette étape : écran à identifier en atelier.</p>`;
  $('#stepPanel').innerHTML = body + nav2;
  apres();
  const p = $('#prev'), n = $('#next'); if (p) p.onclick = () => step(c, j-1); if (n) n.onclick = () => step(c, j+1);
  atelier(affiche + ':' + j, `${c.nom}, étape ${s.n}`);
}

// ── Mode atelier : un avis et une remarque par écran ou par étape, gardés dans ce navigateur ──
const CLE = 'processmate-atelier:' + M.titre;
const lire = () => { try { return JSON.parse(localStorage.getItem(CLE) || '{}'); } catch { return {}; } };
const ecrire = r => { try { localStorage.setItem(CLE, JSON.stringify(r)); } catch {} compter(); };
const AVIS = ['Conforme', 'À corriger', 'Question'];
function compter(){ const n = Object.values(lire()).filter(x => x.avis || x.note).length; $('#nbRem').textContent = n ? `${n} remarque${n>1?'s':''}` : 'Aucune remarque'; $('#export').disabled = !n; }
function atelier(k, libelle){
  courant = {k, libelle};
  const z = $('#atelier'); if (!document.body.classList.contains('en-atelier')) { z.innerHTML = ''; return; }
  const r = lire()[k] || {};
  z.innerHTML = `<h3>Remarques d'atelier : ${esc(libelle)}</h3><div class="avis" role="radiogroup" aria-label="Avis">${AVIS.map(a =>
      `<button type="button" role="radio" aria-checked="${r.avis===a}" class="${r.avis===a?'on':''}" data-a="${esc(a)}">${a}</button>`).join('')}</div>`
    + `<textarea id="note" rows="3" aria-label="Remarque" placeholder="Ce qui manque, ce qui est faux, la question à poser">${esc(r.note || '')}</textarea>`;
  const sauver = maj => { const t = lire(); t[k] = {...(t[k] || {}), libelle, ...maj, date: new Date().toISOString().slice(0, 16).replace('T', ' ')}; ecrire(t); };
  z.querySelector('.avis').onclick = e => { const b = e.target.closest('button'); if (!b) return; const a = r.avis === b.dataset.a ? '' : b.dataset.a; r.avis = a; sauver({avis: a}); atelier(k, libelle); };
  $('#note').oninput = e => sauver({note: e.target.value});
}
function exporter(){
  const t = lire(), q = s => '"' + String(s ?? '').replace(/"/g, '""') + '"';
  const lignes = [['Écran ou étape', 'Avis', 'Remarque', 'Date'].map(q).join(';')]
    .concat(Object.values(t).filter(x => x.avis || x.note).map(x => [x.libelle, x.avis, x.note, x.date].map(q).join(';')));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff' + lignes.join('\r\n')], {type: 'text/csv;charset=utf-8'}));
  a.download = `Remarques d'atelier, ${M.titre}.csv`; a.click(); URL.revokeObjectURL(a.href);
}
$('#modeAtelier').onclick = () => {
  const on = document.body.classList.toggle('en-atelier');
  $('#modeAtelier').setAttribute('aria-pressed', on); if (courant) atelier(courant.k, courant.libelle);
};
$('#export').onclick = exporter;
nav(); compter();
if (M.cas.length) show('c0'); else if (M.ecrans.length) show('e0');
"""


def render_prototype(sfd: SFDDocument, label: str = "", faits: Optional[Faits] = None) -> str:
    model = build_model(sfd, faits)
    data = json.dumps(model, ensure_ascii=False).replace("</", "<\\/")
    t = html.escape(sfd.meta.nom_projet)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prototype : {t}</title><style>{_CSS}</style></head>
<body><header><h1>{t}</h1><span class="sub">{html.escape(label)}</span>
<span class="note">Prototype d'écrans pour l'atelier, valeurs d'exemple</span>
<span class="outils"><span id="nbRem" class="muted small"></span><button type="button" class="btn" id="export" disabled>Télécharger les remarques</button>
<button type="button" class="btn" id="modeAtelier" aria-pressed="false">Mode atelier</button></span></header>
<div class="wrap"><nav aria-label="Cas d'utilisation et écrans"></nav><main><div id="vue"></div><section id="atelier" aria-label="Remarques d'atelier"></section></main></div>
<script type="application/json" id="model">{data}</script>
<script>{_JS}</script></body></html>"""
