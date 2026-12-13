"""
regles_ecrans.py : quelles règles de gestion valent pour quel écran, et ce qu'elles donnent sur ses valeurs.

Partagé par le prototype (règles affichées et évaluées à côté de l'écran) et par le contrôle de la spécification
(valeurs d'exemple des maquettes confrontées aux règles). Une règle vaut pour un écran quand elle porte sur l'un de
ses champs ET qu'elle vient des mêmes procédures que lui : un champ « Montant » ne suffit pas à rattacher une règle
de rapatriement à l'ouverture d'un crédit documentaire.
"""
import html
import re
import unicodedata
from typing import Dict, List, Optional, Set, Tuple

from manager.tool_references import norm

from .schema import SFDDocument

_STOP = {"des", "les", "une", "pour", "avec", "dans", "sur", "par", "aux", "du", "de", "la", "le", "et", "ou", "en", "un", "au"}
_PROC = re.compile(r"\b(P\d+)(?:-\d+|\s+RG)\b")


def key(text: str) -> str:
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s)


def words(text: str) -> List[str]:
    return [w for w in key(text).split() if len(w) > 2 and w not in _STOP]


def _base(w: str) -> str:
    return w[:-1] if len(w) > 3 and w[-1] in "sx" else w


def mentions(text: str, name: str) -> bool:
    """Le texte cite-t-il ce nom ? Tous ses mots significatifs y figurent, entiers, au singulier ou au pluriel
    (message/messages oui ; utilisateur/utilisation non, émission/émettre non)."""
    ws = words(name)
    if not ws:
        return False
    present = {_base(w) for w in words(text)}
    return all(_base(w) in present for w in ws)


# ─── Procédures d'un écran, d'une règle ──────────────────────────────────────

def procedures_regle(r) -> Set[str]:
    """Codes des procédures dont la règle est tirée (« P19-13 », « P59 RG ») ; vide si elle ne vient que de la fiche."""
    return {m.group(1) for s in r.sources for m in _PROC.finditer(s or "")}


def procedures_ecrans(sfd: SFDDocument, faits=None) -> Dict[str, Set[str]]:
    """Par écran (nom normalisé) : les procédures où il sert, d'après les étapes reliées aux écrans dans la fiche
    et d'après les cas d'utilisation (écran de l'étape, étape source)."""
    out: Dict[str, Set[str]] = {}
    if faits is not None:
        noms = {e.id: norm(e.nom) for e in faits.ecrans}
        for p in faits.procedures:
            for et in p.etapes:
                for i in et.ecrans:
                    if i in noms and p.code:
                        out.setdefault(noms[i], set()).add(p.code)
    for uc in sfd.cas_utilisation:
        for st in uc.flux_nominal:
            if st.ecran:
                codes = {m.group(1) for m in re.finditer(r"\b(P\d+)-\d+\b", st.source or "")}
                if codes:
                    out.setdefault(norm(st.ecran), set()).update(codes)
    # écran relié à aucune étape : son produit, lu dans son nom et le fil d'Ariane de sa maquette
    # (« Crédits documentaires > Import > Modification »), désigne les procédures du même produit
    if faits is not None:
        titres = [(p.code, {_base(w) for w in words(p.titre)}) for p in faits.procedures if p.code]
        for e in faits.ecrans:
            if out.get(norm(e.nom)):
                continue
            m = re.search(r"""class=["']crumb["'][^>]*>(.*?)</div>""", e.html or "", re.S)
            fil = html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))) if m else ""
            mots = {_base(w) for w in words(f"{e.nom} {fil}")}
            scores = [(len(mots & t), code) for code, t in titres]
            best = max((sc for sc, _ in scores), default=0)
            if best >= 2:
                out[norm(e.nom)] = {code for sc, code in scores if sc == best}
    return out


def regles_ecran(sfd: SFDDocument, nom_ecran: str, champs: List[str], procs: Set[str]) -> list:
    """Règles qui valent pour l'écran : citées avec lui ou portant sur l'un de ses champs, et, quand les deux sont
    connus, tirées d'une procédure où l'écran sert."""
    out = []
    for r in sfd.regles_gestion:
        porte = mentions(r.description, nom_ecran) or any(len(words(n)) > 1 and mentions(r.description, n) for n in champs)
        c = r.condition
        if not porte and c and c.champ.strip() and c.operateur.strip():
            porte = any(key(c.champ).strip() == key(n).strip() for n in champs)
        if not porte:
            continue
        pr = procedures_regle(r)
        if pr and procs and not (pr & procs):
            continue   # règle d'un autre produit : même nom de champ, autre procédure
        out.append(r)
    return out


# ─── Valeurs d'une maquette ──────────────────────────────────────────────────

def champs_maquette(page: str) -> List[Tuple[str, str, bool]]:
    """(libellé, valeur d'exemple, obligatoire) de chaque champ d'une maquette de fiche : un <label> suivi de sa
    valeur ; la classe « r » du libellé marque un champ obligatoire."""
    out = []
    for m in re.finditer(r"<label([^>]*)>(.*?)</label>\s*<(\w+)[^>]*>(.*?)</\3>", page or "", re.S):
        attrs, lib, val = m.group(1), m.group(2), m.group(4)
        lib = html.unescape(re.sub(r"<[^>]+>", "", lib)).strip()
        val = html.unescape(re.sub(r"<[^>]+>", " ", val))
        val = re.sub(r"\s+", " ", val).strip()
        req = bool(re.search(r"""class\s*=\s*["'](?:[^"']*\s)?r(?:\s[^"']*)?["']""", attrs))
        if lib:
            out.append((lib, val, req))
    return out


# ─── Évaluation d'une condition (même logique que le prototype) ──────────────

def nombre(v: str) -> Optional[float]:
    s = re.sub(r"[\s  ]", "", str(v or "")).replace(",", ".")
    m = re.match(r"^[-+]?\d+(\.\d+)?", s)
    if not m:
        return None
    n = float(m.group(0))
    low = str(v).lower()
    if re.search(r"\d\s*(m\b|millions?)", low):
        n *= 1e6
    elif re.search(r"\d\s*k\b", low):
        n *= 1e3
    return n


def designe(champ: str, nom: str) -> bool:
    a, b = key(champ).strip(), key(nom).strip()
    return bool(a and b and (a == b or f" {a} " in f" {b} "))


def _vraie(op: str, s: str, valeur: str) -> Optional[bool]:
    op = (op or "").strip().lower()
    if op.startswith("renseign"):
        return s != ""
    if op == "vide":
        return s == ""
    if s == "":
        return None
    a, b = nombre(s), nombre(valeur)
    if a is not None and b is not None:
        return {">=": a >= b, "≥": a >= b, ">": a > b, "<=": a <= b, "≤": a <= b, "<": a < b,
                "=": a == b, "==": a == b, "≠": a != b, "!=": a != b, "<>": a != b}.get(op)
    if op in ("=", "=="):
        return key(s) == key(valeur)
    if op in ("≠", "!=", "<>"):
        return key(s) != key(valeur)
    return None


def evaluer(cond, valeurs: List[Tuple[str, str]]) -> Tuple[Optional[bool], str]:
    """(état, note) d'une condition sur les valeurs d'un écran. Un seuil en MAD se compare à la contre-valeur
    (champ « Contre-valeur », ou montant × cours) ; sans elle la règle est « non évaluable », pas écartée.
    Un seuil en « devises » ne vaut que pour un montant en devise étrangère."""
    if cond is None or not cond.champ.strip() or not cond.operateur.strip():
        return None, ""
    f = next(((n, v) for n, v in valeurs if designe(cond.champ, n)), None)
    if f is None:
        return None, ""
    montant = f[1]
    u = (cond.unite or "").strip()
    d = next((v for n, v in valeurs if key(n).strip() == "devise"), "")
    saisie = (d or "").strip().upper()[:3]
    if re.fullmatch(r"[A-Z]{3}", saisie or ""):
        if re.fullmatch(r"[A-Za-z]{3}", u) and saisie != u.upper():
            cv = next((v for n, v in valeurs if "contre valeur" in key(n) and (not re.search(r"[A-Za-z]{3}", v) or u.upper() in v.upper())), None)
            cours = next((nombre(v) for n, v in valeurs if key(n).strip().startswith("cours") and nombre(v)), None)
            if cv is not None and nombre(cv) is not None:
                return _vraie(cond.operateur, cv, cond.valeur), f"contre-valeur {cv}"
            if cours and nombre(montant) is not None and u.upper() == "MAD":
                cvn = nombre(montant) * cours
                return _vraie(cond.operateur, str(cvn), cond.valeur), f"contre-valeur {cvn:,.2f} MAD".replace(",", " ")
            return None, f"non évaluable : montant en {saisie}, seuil en {u.upper()}, contre-valeur inconnue"
        if re.match(r"(?i)devises?$", u) and saisie == "MAD":
            return False, "montant en MAD, seuil en devises"
    return _vraie(cond.operateur, str(montant).strip(), cond.valeur), ""
