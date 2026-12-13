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
import unicodedata
from typing import Dict, List, Optional

from .schema import SFDDocument

_STOP = {"des", "les", "une", "pour", "avec", "dans", "sur", "par", "aux", "du", "de", "la", "le", "et", "ou", "en", "un", "au"}


def _key(text: str) -> str:
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s)


def _words(text: str) -> List[str]:
    return [w for w in _key(text).split() if len(w) > 2 and w not in _STOP]


def _base(w: str) -> str:
    return w[:-1] if len(w) > 3 and w[-1] in "sx" else w


def _mentions(text: str, name: str) -> bool:
    """Le texte cite-t-il ce nom ? Tous ses mots significatifs y figurent, entiers, au singulier ou au pluriel
    (message/messages oui ; utilisateur/utilisation non, émission/émettre non)."""
    ws = _words(name)
    if not ws:
        return False
    present = {_base(w) for w in _words(text)}
    return all(_base(w) in present for w in ws)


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
    """Valeurs proposées d'une liste : celles que la description donne en exemple (« ex. MT103 »), sinon aucune."""
    m = re.findall(r"(?:ex\.|exemple|par exemple)\s*:?\s*([^)\n;]+)", element.description or "", flags=re.I)
    vals: List[str] = []
    for chunk in m:
        vals += [v.strip(" .") for v in re.split(r",| ou ", chunk) if v.strip(" .")]
    return vals[:12]


def build_model(sfd: SFDDocument) -> Dict:
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    screens = []
    for s in sfd.interfaces.interfaces_ui:
        champs = [{"nom": e.nom, "type": (e.type or "texte").lower(), "description": e.description,
                   "obligatoire": bool(e.obligatoire), "options": list(e.options) or _options(e),
                   "propose": e.origine == "proposé"} for e in s.elements]
        screens.append({"id": s.id, "nom": s.nom_ecran, "description": s.description, "propose": s.origine == "proposé",
                        "acteur": acteurs.get(s.acteur, s.acteur), "champs": champs})
    for s in screens:
        s["regles"] = [{"id": r.id, "texte": r.description} for r in sfd.regles_gestion
                       if _mentions(r.description, s["nom"]) or any(len(_words(f["nom"])) > 1 and _mentions(r.description, f["nom"]) for f in s["champs"])]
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
                          "systeme": bool(re.match(r"\s*(le système|l'applicatif|l’applicatif)", st.description, re.I))})
        cas.append({"id": uc.id, "nom": uc.nom, "acteur": acteurs.get(uc.acteur_principal, uc.acteur_principal),
                    "preconditions": uc.preconditions, "postconditions": uc.postconditions,
                    "variantes": uc.flux_alternatifs + uc.flux_erreur, "etapes": steps})
    return {"titre": sfd.meta.nom_projet, "ecrans": screens, "cas": cas,
            "regles": [{"id": r.id, "texte": r.description} for r in sfd.regles_gestion]}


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
.muted{color:#4D4D4D}
@media (max-width:760px){
 header{flex-wrap:wrap;padding:12px 14px}.note{margin-left:0;width:100%}
 .wrap{flex-direction:column;height:auto}nav{width:100%;max-height:38vh;border-right:0;border-bottom:1px solid #CFCFCF}
 main{padding:16px 14px}.cols{flex-direction:column;gap:18px}aside{width:auto}.facts{grid-template-columns:1fr}
}
"""

_JS = r"""
const M = JSON.parse(document.getElementById('model').textContent);
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function nav(){
  let h = '<h2>Cas d\'utilisation</h2>' + M.cas.map((c,i)=>`<button data-k="c${i}">${esc(c.nom)}</button>`).join('')
        + '<h2>Écrans</h2>' + M.ecrans.map((s,i)=>`<button data-k="e${i}">${esc(s.nom)}</button>`).join('');
  if (!M.cas.length && !M.ecrans.length) h = '<p class="muted" style="padding:0 20px">La spécification ne décrit ni écran ni cas d\'utilisation.</p>';
  $('nav').innerHTML = h;
  $('nav').onclick = e => { const k = e.target.dataset.k; if (k) show(k); };
}
function input(f, i){
  const id = 'f'+i, req = f.obligatoire ? ' required' : '';
  let ctl;
  if (f.type.startsWith('list')) ctl = `<select id="${id}"${req}><option value="">Choisir</option>${f.options.map(o=>`<option>${esc(o)}</option>`).join('')}</select>`;
  else if (f.type.startsWith('nomb') || f.type.startsWith('mont')) ctl = `<input id="${id}" type="number" step="any"${req}>`;
  else if (f.type.startsWith('date')) ctl = `<input id="${id}" type="date"${req}>`;
  else if (f.type.startsWith('affich') || f.type.startsWith('lect')) ctl = `<input id="${id}" readonly value="Calculé par l'applicatif">`;
  else if (f.type.startsWith('case') || f.type.startsWith('bool')) ctl = `<select id="${id}"${req}><option value="">Choisir</option><option>Oui</option><option>Non</option></select>`;
  else ctl = `<input id="${id}" type="text"${req}>`;
  return `<div class="field" data-req="${f.obligatoire?1:0}"><label for="${id}">${esc(f.nom)}${f.obligatoire?'<span class="req" title="Obligatoire">*</span>':''}${f.propose?'<span class="tag" title="Absent de la fiche de l\'applicatif, à confirmer en atelier">proposé</span>':''}</label>${ctl}`
    + (f.description && f.description !== f.nom ? `<div class="hint">${esc(f.description)}</div>` : '')
    + `<div class="msg">Champ obligatoire</div></div>`;
}
function screen(i){
  const s = M.ecrans[i];
  return `<div class="cols"><form class="form" novalidate onsubmit="return check(this)">`
    + (s.champs.length ? s.champs.map(input).join('') : '<p class="muted">Aucun champ décrit pour cet écran.</p>')
    + `<div class="bar"><button class="btn main" type="submit">Valider</button><button class="btn" type="reset" onclick="clearErr(this.form)">Annuler</button></div>`
    + `<div class="ok">Saisie complète : l'écran passerait à l'étape suivante.</div></form>`
    + `<aside><h3>Règles de gestion à appliquer</h3>` + (s.regles.length ? '<ul>'+s.regles.map(r=>`<li><b>${esc(r.id)}</b> ${esc(r.texte)}</li>`).join('')+'</ul>' : '<p class="muted">Aucune règle de la spécification ne cite cet écran ou ses champs.</p>')
    + (s.acteur ? `<h3 style="margin-top:18px">Utilisé par</h3><p>${esc(s.acteur)}</p>` : '') + `</aside></div>`;
}
function clearErr(f){ f.querySelectorAll('.field').forEach(x=>x.classList.remove('err')); f.querySelector('.ok').style.display='none'; }
function check(f){
  let bad = 0; f.querySelectorAll('.field').forEach(x => { const c = x.querySelector('input,select'); const miss = x.dataset.req==='1' && !c.value; x.classList.toggle('err', miss); bad += miss; });
  f.querySelector('.ok').style.display = bad ? 'none' : 'block'; return false;
}
function show(k){
  document.querySelectorAll('nav button').forEach(b => b.classList.toggle('on', b.dataset.k === k));
  const i = +k.slice(1);
  if (k[0] === 'e') { const s = M.ecrans[i]; $('main').innerHTML = `<h2>${esc(s.nom)}${s.propose?'<span class="tag">écran proposé, à confirmer</span>':''}</h2><p class="desc">${esc(s.description)}</p>` + screen(i); return; }
  const c = M.cas[i];
  const lines = a => a.map(esc).join('<br>');
  const facts = [['Acteur', esc(c.acteur)], ['Préconditions', lines(c.preconditions)], ['Résultat attendu', lines(c.postconditions)]].filter(x=>x[1]);
  $('main').innerHTML = `<h2>${esc(c.nom)}</h2><dl class="facts">${facts.map(([a,b])=>`<dt>${a}</dt><dd>${b}</dd>`).join('')}</dl>`
    + `<ol class="steps">${c.etapes.map((s,j)=>`<li data-j="${j}"><span class="n">${s.n}</span><span class="t">${esc(s.texte)}${s.ecran!==null?`<span class="tag">${esc(M.ecrans[s.ecran].nom)}</span>`:''}${s.systeme?'<span class="tag">Automatique</span>':''}</span></li>`).join('')}</ol>`
    + (c.variantes.length ? `<h3 style="font-size:13px;margin:0 0 6px">Variantes et cas d'erreur</h3><ul class="muted" style="max-width:900px;margin:0 0 16px;padding-left:18px">${c.variantes.map(v=>`<li>${esc(v)}</li>`).join('')}</ul>` : '')
    + `<div class="panel" id="stepPanel"></div>`;
  const ol = $('.steps'); ol.onclick = e => { const li = e.target.closest('li'); if (li) step(c, +li.dataset.j); };
  if (c.etapes.length) step(c, 0);
}
function step(c, j){
  document.querySelectorAll('.steps li').forEach(li => li.classList.toggle('on', +li.dataset.j === j));
  const s = c.etapes[j], last = j === c.etapes.length - 1;
  const nav2 = `<div class="bar">${j?'<button class="btn" id="prev">Étape précédente</button>':''}${last?'':'<button class="btn main" id="next">Étape suivante</button>'}</div>`;
  let body;
  if (s.ecran !== null) body = `<h3 style="margin:0 0 12px">Étape ${s.n} : écran ${esc(M.ecrans[s.ecran].nom)}</h3>` + screen(s.ecran);
  else if (s.systeme) body = `<h3 style="margin:0 0 6px">Étape ${s.n} : traitement automatique</h3><p class="muted">L'applicatif réalise cette étape sans saisie.</p>`;
  else body = `<h3 style="margin:0 0 6px">Étape ${s.n}</h3><p class="muted">La spécification ne nomme pas d'écran pour cette étape : écran à identifier en atelier.</p>`;
  $('#stepPanel').innerHTML = body + nav2;
  const p = $('#prev'), n = $('#next'); if (p) p.onclick = () => step(c, j-1); if (n) n.onclick = () => step(c, j+1);
}
nav();
if (M.cas.length) show('c0'); else if (M.ecrans.length) show('e0');
"""


def render_prototype(sfd: SFDDocument, label: str = "") -> str:
    model = build_model(sfd)
    data = json.dumps(model, ensure_ascii=False).replace("</", "<\\/")
    t = html.escape(sfd.meta.nom_projet)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Prototype : {t}</title><style>{_CSS}</style></head>
<body><header><h1>{t}</h1><span class="sub">{html.escape(label)}</span>
<span class="note">Prototype d'écrans pour l'atelier, sans données réelles</span></header>
<div class="wrap"><nav aria-label="Cas d'utilisation et écrans"></nav><main></main></div>
<script type="application/json" id="model">{data}</script>
<script>{_JS}</script></body></html>"""
