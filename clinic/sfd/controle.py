"""
controle.py : rapprochement d'une spécification avec ses faits sources, et rapport de contrôle.

Principe : le contrôle signale, il ne coupe pas. Les faits établis de la fiche (écrans, champs, type, caractère
obligatoire) sont repris tels quels ; ce que la spécification propose au-delà reste, marqué « proposé » et listé
dans les points à trancher. Les incohérences internes (référence vers une règle absente…) vont au rapport.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from manager.tool_references import norm

from . import regles_ecrans as RE
from .schema import ElementUI, InterfaceUI, SFDDocument
from .sources import Faits, Procedure

ECART, A_TRANCHER, INFO = "Écart", "À trancher", "Information"


@dataclass
class Point:
    nature: str          # ECART | A_TRANCHER | INFO
    partie: str          # partie du document concernée
    texte: str
    source: str = ""     # procédure, écran ou élément d'origine


@dataclass
class Rapport:
    points: List[Point] = field(default_factory=list)
    etapes_total: int = 0
    etapes_couvertes: int = 0
    champs_fiche: int = 0
    champs_proposes: int = 0

    def add(self, nature: str, partie: str, texte: str, source: str = ""):
        p = Point(nature, partie, texte, source)
        if p not in self.points:   # une procédure présente deux fois dans la base ne donne qu'un point
            self.points.append(p)

    @property
    def a_trancher(self) -> List[Point]:
        return [p for p in self.points if p.nature == A_TRANCHER]

    @property
    def couverture(self) -> Optional[int]:
        return round(100 * self.etapes_couvertes / self.etapes_total) if self.etapes_total else None

    def to_dict(self) -> Dict:
        return {"points": [p.__dict__ for p in self.points], "etapes_total": self.etapes_total,
                "etapes_couvertes": self.etapes_couvertes, "couverture": self.couverture,
                "champs_fiche": self.champs_fiche, "champs_proposes": self.champs_proposes}


# ─── Écrans : la fiche fait foi ──────────────────────────────────────────────

def _ecrans(sfd: SFDDocument, faits: Faits, r: Rapport):
    ui = sfd.interfaces.interfaces_ui
    used = {s.id for s in ui}
    n = len(ui)
    for e in faits.ecrans:
        s = next((x for x in ui if norm(x.nom_ecran) == norm(e.nom)), None)
        if s is None:
            n += 1
            sid = f"IHM{n:03d}"
            while sid in used:
                n += 1; sid = f"IHM{n:03d}"
            used.add(sid)
            s = InterfaceUI(id=sid, nom_ecran=e.nom, description=e.description)
            ui.append(s)
        s.origine = "fiche"
        if not s.description and e.description:
            s.description = e.description
        proposes = {norm(x.nom): x for x in s.elements}
        elements: List[ElementUI] = []
        for c in e.champs:
            old = proposes.pop(norm(c.nom), None)
            if c.obligatoire is None:
                obligatoire = old.obligatoire if old else False   # la fiche ne dit rien : la rédaction propose
            elif old is not None and old.obligatoire != c.obligatoire:
                r.add(ECART, "Interfaces", f"Champ « {c.nom} » de l'écran {e.nom} : "
                      f"{'obligatoire' if old.obligatoire else 'facultatif'} dans la rédaction, "
                      f"{'obligatoire' if c.obligatoire else 'facultatif'} dans la fiche. La fiche fait foi.", e.nom)
            if c.obligatoire is not None:
                obligatoire = c.obligatoire
            elements.append(ElementUI(nom=c.nom, type=c.type or (old.type if old else ""), obligatoire=obligatoire,
                                      obligatoire_inconnu=c.obligatoire is None,
                                      description=(old.description if old else "") or (f"Exemple : {c.exemple}" if c.exemple and c.type != "Liste" else ""),
                                      options=c.options, origine="fiche"))
            r.champs_fiche += 1
        for x in proposes.values():
            x.origine = "proposé"
            elements.append(x)
            r.champs_proposes += 1
            r.add(A_TRANCHER, "Interfaces", f"Champ « {x.nom} » proposé pour l'écran {e.nom}, absent de la fiche : à confirmer.", e.nom)
        s.elements = elements
    inconnus = [(e.nom, c.nom) for e in faits.ecrans for c in e.champs if c.obligatoire is None]
    if inconnus:
        detail = "; ".join(f"{n} ({ec})" for ec, n in inconnus[:8]) + (" …" if len(inconnus) > 8 else "")
        r.add(A_TRANCHER, "Interfaces", f"Caractère obligatoire inconnu, ni dans la fiche de {faits.applicatif} ni dans "
              f"ses maquettes, pour {len(inconnus)} champ{'s' if len(inconnus) > 1 else ''} : {detail}. "
              "Noté « À confirmer » dans les tableaux.")
    fiche = {norm(e.nom) for e in faits.ecrans}
    for s in ui:
        if norm(s.nom_ecran) not in fiche:
            s.origine = "proposé"
            for x in s.elements:
                x.origine = x.origine or "proposé"
            r.add(A_TRANCHER, "Interfaces", f"Écran « {s.nom_ecran} » proposé, absent de la fiche de l'applicatif : à confirmer.", s.nom_ecran)
    if faits.ecrans and faits.nb_etapes and not any(et.ecrans for p in faits.procedures for et in p.etapes):
        r.add(INFO, "Interfaces", "Aucune étape des procédures n'est reliée à un écran de la fiche : "
              "le rattachement des étapes aux écrans se fait dans la fiche de l'applicatif.")


# ─── Références internes ─────────────────────────────────────────────────────

def _references(sfd: SFDDocument, r: Rapport):
    rg = {x.id for x in sfd.regles_gestion}
    fn = {f.id for m in sfd.modules for f in m.fonctions}
    act = {a.id for a in sfd.acteurs} | {norm(a.nom) for a in sfd.acteurs}
    for m in sfd.modules:
        for f in m.fonctions:
            for i in f.regles_gestion_ids:
                if i not in rg:
                    r.add(ECART, "Modules et fonctions", f"{f.id} cite la règle {i}, qui n'existe pas.", f.id)
    for x in sfd.regles_gestion:
        for i in x.fonctions_concernees:
            if i not in fn:
                r.add(ECART, "Règles de gestion", f"{x.id} cite la fonction {i}, qui n'existe pas.", x.id)
    for uc in sfd.cas_utilisation:
        if uc.acteur_principal and uc.acteur_principal not in act and norm(uc.acteur_principal) not in act:
            r.add(ECART, "Cas d'utilisation", f"{uc.id} : acteur « {uc.acteur_principal} » absent de la liste des acteurs.", uc.id)
    if sfd.sources:
        connues = {s.code for s in sfd.sources}
        for m in sfd.modules:
            for f in m.fonctions:
                for ref in f.etapes_sources:
                    if ref.split("-")[0] not in connues:
                        r.add(ECART, "Modules et fonctions", f"{f.id} cite l'étape « {ref} », qui ne correspond à aucune procédure source.", f.id)
    for t in sfd.matrice_tracabilite:
        for i in t.fonctions_couvrant:
            if i not in fn:
                r.add(ECART, "Traçabilité", f"« {t.id_besoin_source} » renvoie à la fonction {i}, qui n'existe pas.", i)


# ─── Couverture des étapes ───────────────────────────────────────────────────

# « … 'Titre' étapes 6, 8 et 9 » ou « Titre, étape 17 » : chaque mention d'étapes se rattache au titre de
# procédure (ou à la référence) cité juste avant elle
_ETAPES = re.compile(r"[ée]tapes?\s*(?:n[°o]\s*)?(\d+(?:\s*(?:,|et|/)\s*\d+)*)", re.I)


def _n(s: str) -> str:
    return norm((s or "").replace("\u2019", "'").replace("\u2018", "'"))


def _derniere_procedure(segment: str, procs: List[Procedure]) -> List[Procedure]:
    """Procédures dont le titre (ou la référence) apparaît le plus tard dans le segment ; à égalité de fin, le plus long.
    Plusieurs procédures peuvent porter le même titre : elles sont toutes renvoyées."""
    seg = _n(segment)
    best, best_key = [], (-1, -1)
    for p in procs:
        for cle in filter(None, (_n(p.titre), _n(p.ref))):
            i = seg.rfind(cle)
            if i < 0:
                continue
            k = (i + len(cle), len(cle))
            if k > best_key:
                best, best_key = [p], k
            elif k == best_key and p not in best:
                best.append(p)
    return best


def etapes_citees(texte: str) -> List[str]:
    return [n for m in _ETAPES.finditer(texte or "") for n in re.findall(r"\d+", m.group(1))]


def couverture(sfd: SFDDocument, faits: Faits) -> Dict[Tuple[str, str], List[str]]:
    """(titre de procédure, n° d'étape) -> fonctions qui la couvrent. Spécifications récentes : les étapes que
    chaque fonction cite (« P07-12 », codes figés dans sfd.sources). Anciennes : lecture du texte des fonctions."""
    cov: Dict[Tuple[str, str], List[str]] = {}
    if sfd.sources and any(f.etapes_sources for m in sfd.modules for f in m.fonctions):
        # codes figés à la génération : la procédure est retrouvée par son identifiant (deux procédures
        # homonymes restent distinctes, un ajout de procédure depuis ne décale rien), à défaut par son titre
        cles = {s.code: (s.workflow_id or s.titre) for s in sfd.sources}
        for m in sfd.modules:
            for f in m.fonctions:
                for ref in f.etapes_sources:
                    code, _, num = ref.strip().partition("-")
                    if code in cles and num:
                        k = (cles[code], num.strip())
                        cov.setdefault(k, [])
                        if f.id not in cov[k]:
                            cov[k].append(f.id)
        return cov
    sources = [(t.id_besoin_source + " " + t.description_besoin, t.fonctions_couvrant) for t in sfd.matrice_tracabilite]
    sources += [(f.description, [f.id]) for m in sfd.modules for f in m.fonctions]
    for texte, fonctions in sources:
        debut = 0
        for m in _ETAPES.finditer(texte or ""):
            procs = _derniere_procedure(texte[debut:m.start()], faits.procedures)
            debut = m.end()
            if not procs:
                continue
            for num in re.findall(r"\d+", m.group(1)):
                for p in procs:
                    if any(e.id == num for e in p.etapes):
                        k = (p.titre, num)
                        cov.setdefault(k, [])
                        cov[k] += [f for f in fonctions if f not in cov[k]]
    return cov


def couvrant(cov: Dict[Tuple[str, str], List[str]], p: Procedure, num: str) -> List[str]:
    """Fonctions qui reprennent l'étape num de la procédure p (clé identifiant, sinon titre)."""
    return cov.get((p.id, num)) or cov.get((p.titre, num)) or []


def _couverture(sfd: SFDDocument, faits: Faits, r: Rapport):
    cov = couverture(sfd, faits)
    r.etapes_total = faits.nb_etapes
    r.etapes_couvertes = sum(1 for p in faits.procedures for e in p.etapes if couvrant(cov, p, e.id))
    for p in faits.procedures:
        manquantes = [e for e in p.etapes if not couvrant(cov, p, e.id)]
        if manquantes and len(manquantes) == len(p.etapes):
            r.add(A_TRANCHER, "Traçabilité", f"Aucune fonction ne couvre les étapes de cette procédure réalisées avec "
                  f"{faits.applicatif} ({', '.join(e.id for e in manquantes)}).", p.libelle)
        elif manquantes:
            r.add(A_TRANCHER, "Traçabilité", "Étapes sans fonction associée : " +
                  "; ".join(f"{e.id} « {e.libelle} »" for e in manquantes) + ".", p.libelle)


# ─── Chiffres sans source ────────────────────────────────────────────────────

_UNITES = r"(?:%|ms|s|sec(?:ondes?)?|min(?:utes?)?|h|heures?|j|jours?|mois|ans?|MAD|DH|EUR|€|\$|M|k|K)"
_CHIFFRE = re.compile(r"(?<![\w.])(\d{1,3}(?:[  .]\d{3})+|\d+(?:[.,]\d+)?)\s*(" + _UNITES + r")?(?![\w])")


def _compact(s: str) -> str:
    return re.sub(r"[\s  ]+", "", (s or "").lower())


_MULTIPLE = re.compile(r"(?<![\w.])(\d{1,3}(?:[  .]\d{3})+|\d+(?:[.,]\d+)?)\s*(milliards?|millions?|Mds?|M|k|K)?(?![\w])")
_FACTEURS = {"k": 1e3, "m": 1e6, "million": 1e6, "millions": 1e6, "md": 1e9, "mds": 1e9, "milliard": 1e9, "milliards": 1e9}


def _valeur(nombre: str, multiple: str = "") -> float:
    """« 10 000 000 », « 10 M », « 10M », « 10 millions » valent tous 1e7 ; « 99,9 » et « 99.9 » valent 99.9."""
    n = re.sub(r"[  .]", "", nombre) if re.search(r"\d[  .]\d{3}", nombre) else nombre.replace(",", ".")
    return float(n) * _FACTEURS.get((multiple or "").lower(), 1)


def _valeurs(texte: str) -> set:
    return {round(_valeur(m.group(1), m.group(2) or ""), 6) for m in _MULTIPLE.finditer(texte or "")}


def _chiffres(sfd: SFDDocument, faits: Faits, r: Rapport):
    source = _compact(faits.texte)
    valeurs_source = _valeurs(faits.texte)   # même valeur écrite autrement dans les sources (10M MAD, 99.9%)
    textes: List[Tuple[str, str, str]] = []
    for x in sfd.regles_gestion:
        textes.append(("Règles de gestion", x.id, x.description))
    enf = sfd.exigences_non_fonctionnelles
    for key in ("performance", "securite", "disponibilite", "ergonomie", "maintenabilite"):
        textes += [("Exigences non fonctionnelles", key.capitalize(), t) for t in getattr(enf, key)]
    for uc in sfd.cas_utilisation:
        textes += [("Cas d'utilisation", uc.id, t) for t in uc.flux_alternatifs + uc.flux_erreur + uc.preconditions]
    exig = {}
    for x in sfd.exigences:
        textes.append(("Exigences", x.domaine, x.enonce)); exig[x.enonce] = x
    vus = set()
    for partie, ref, texte in textes:
        for m in _CHIFFRE.finditer(texte or ""):
            nombre, unite = m.group(1), m.group(2) or ""
            valeur = re.sub(r"[  .]", "", nombre) if re.search(r"\d[  .]\d{3}", nombre) else nombre
            if not unite and float(valeur.replace(",", ".")) < 1000:
                continue   # numéros d'étape, quantités courantes : seuls les seuils et les chiffres avec unité comptent
            if valeur in source or _compact(nombre + unite) in source:
                continue
            multiple = unite if unite in ("M", "k", "K") else ""
            v = round(_valeur(nombre, multiple), 6)
            if (v >= 1000 or unite == "%") and v in valeurs_source:   # petits nombres : trop courants pour valoir preuve
                continue
            cle = (ref, nombre + unite)
            if cle in vus:
                continue
            vus.add(cle)
            if partie == "Exigences" and texte in exig:
                exig[texte].origine = "proposé"   # chiffre absent des sources : l'exigence est une proposition
            r.add(A_TRANCHER, partie, f"Chiffre « {(nombre + ' ' + unite).strip()} » sans source dans les procédures "
                  f"ni dans la fiche : à confirmer.", ref)


# ─── Hypothèses rédigées ─────────────────────────────────────────────────────

def _hypotheses(sfd: SFDDocument, r: Rapport):
    """« Écrans à identifier pour : A (réf., étape 3 '…') ; B (…) » devient un point par procédure."""
    reste = []
    for h in sfd.perimetre.hypotheses:
        m = re.match(r"\s*[ÉE]crans? à identifier(?: pour)?\s*:\s*(.+)", h, re.S | re.I)
        if not m:
            reste.append(h)
            continue
        for part in _split_top(m.group(1)):
            mm = re.match(r"(.+?)\s*\((.+)\)\s*\.?$", part.strip(), re.S)
            proc, detail = (mm.group(1).strip(), mm.group(2).strip()) if mm else (part.strip(), "")
            # « Proc-GOI-VIR-002-25, étape 13 'Traiter…' » : la référence rejoint le nom de la procédure
            ref = re.match(r"^(.*?)[,\s]*(?=[ée]tapes?\b)", detail)
            if ref and ref.group(1).strip():
                proc, detail = f"{proc} ({ref.group(1).strip()})", detail[ref.end():]
            r.add(A_TRANCHER, "Interfaces", f"Écran à identifier : {detail}" if detail else "Écran à identifier.", proc)
    sfd.perimetre.hypotheses = reste


def _split_top(s: str) -> List[str]:
    """Découpe sur « ; » hors parenthèses."""
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += (ch == "(") - (ch == ")")
        if ch == ";" and depth == 0:
            out.append(cur); cur = ""
        else:
            cur += ch
    return [x for x in out + [cur] if x.strip()]


# ─── Étapes sources des cas d'utilisation ────────────────────────────────────

_REF_ETAPE = re.compile(r"\bP\d+-\d+\b")


def _etapes_sources(sfd: SFDDocument, r: Rapport):
    """La colonne « Étape source » ne porte que des étapes de procédure (« P07-12 ») : une fonction ou une règle
    citée là n'est pas une source et sort de la colonne."""
    for uc in sfd.cas_utilisation:
        for st in uc.flux_nominal:
            refs = list(dict.fromkeys(_REF_ETAPE.findall(st.source or "")))
            autre = (st.source or "").strip() and not refs
            st.source = ", ".join(refs)
            if autre:
                r.add(INFO, "Cas d'utilisation", f"{uc.id}, étape {st.numero} : la source citée n'est pas une étape "
                      "de procédure ; elle est retirée de la colonne « Étape source ».", uc.id)


# ─── Ce qui reste proposé ou incomplet ───────────────────────────────────────

def _a_preciser(sfd: SFDDocument, faits: Faits, r: Rapport):
    """Exigences proposées, formats d'échange à préciser, applicatif échangeant avec celui-ci sans apparaître dans
    aucun cas d'utilisation : autant de points à trancher en atelier."""
    for x in sfd.exigences:
        if x.origine == "proposé":
            r.add(A_TRANCHER, "Exigences", f"Exigence proposée, absente des sources : « {x.enonce} ». À confirmer.", x.domaine)
    for x in sfd.interfaces.interfaces_externes:
        fmt = (x.format_echange or "").strip()
        if not fmt or re.search(r"(?i)pr[ée]ciser|inconnu|à définir", fmt):
            r.add(A_TRANCHER, "Interfaces", f"{x.id} avec {x.systeme_tiers or x.nom} : format d'échange à préciser.", x.id)
    textes = [a.nom for a in sfd.acteurs]
    for uc in sfd.cas_utilisation:
        textes += [uc.nom] + list(uc.acteurs_secondaires) + [st.description for st in uc.flux_nominal] \
                  + list(uc.flux_alternatifs) + list(uc.flux_erreur)
    noms = {a.id: a.nom for a in sfd.acteurs}
    textes += [noms.get(i, "") for uc in sfd.cas_utilisation for i in uc.acteurs_secondaires]
    tout = " ".join(textes)
    vus = set()
    for x in sfd.interfaces.interfaces_externes:
        nom = x.systeme_tiers or x.nom
        cle = norm(nom)
        if cle in vus or RE.mentions(tout, nom) or any(cle and cle in norm(t) for t in textes):
            continue
        vus.add(cle)
        r.add(A_TRANCHER, "Cas d'utilisation", f"{nom} échange avec {faits.applicatif} ({x.id}) "
              "mais n'apparaît dans aucun cas d'utilisation : préciser à quel moment et par qui.", x.id)


# ─── Valeurs d'exemple des maquettes face aux règles ─────────────────────────

def _maquettes(sfd: SFDDocument, faits: Faits, r: Rapport):
    """Une maquette ne doit pas montrer ce qu'une règle de l'écran interdit : 64 300 EUR (701 191,50 MAD) au
    « Fixing du jour » quand la règle impose un cours négocié au-delà de 100 000 MAD. Deux règles sur le même
    champ cible et d'effets opposés : la valeur d'exemple doit relever de celle qui s'applique."""
    procs = RE.procedures_ecrans(sfd, faits)
    for e in faits.ecrans:
        valeurs = [(lib, val) for lib, val, _ in RE.champs_maquette(e.html)]
        if not valeurs:
            continue
        regles = RE.regles_ecran(sfd, e.nom, [lib for lib, _ in valeurs] + [c.nom for c in e.champs],
                                 procs.get(norm(e.nom), set()))
        # valeur d'exemple qui montre l'effet d'une règle qui ne s'applique pas à ces valeurs : « Fixing du jour »
        # pour un montant dont la contre-valeur dépasse le seuil du fixing
        for x in regles:
            c = x.condition
            if not (c and c.champ_cible and c.effet):
                continue
            ok, note = RE.evaluer(c, valeurs)
            if ok is not False:
                continue
            cible = set(RE.words(c.champ_cible))
            propres = set(RE.words(c.effet)) - cible - _GENERIQUES
            for lib, val in valeurs:
                if not (set(RE.words(lib)) & cible) or RE.designe(c.champ, lib):
                    continue
                if set(RE.words(val)) & propres:
                    montant = next((v for n, v in valeurs if RE.designe(c.champ, n)), "")
                    r.add(A_TRANCHER, "Interfaces", f"Maquette « {e.nom} » : {lib} « {val} » relève de {x.id} "
                          f"({c.effet}), qui ne s'applique pas au montant d'exemple {montant}"
                          f"{' (' + note + ')' if note else ''}. Corriger la valeur d'exemple ou le montant.", e.nom)


_GENERIQUES = {"application", "applique", "automatique", "saisie", "obligatoire", "generation", "integration", "manuelle"}


# ─── Entrée ──────────────────────────────────────────────────────────────────

def controler(sfd: SFDDocument, faits: Optional[Faits] = None) -> Tuple[SFDDocument, Rapport]:
    """Spécification rapprochée des faits (copie) et rapport. Sans faits : contrôles internes seulement."""
    sfd = copy.deepcopy(sfd)
    r = Rapport()
    _hypotheses(sfd, r)
    _etapes_sources(sfd, r)
    _references(sfd, r)
    if faits is not None:
        _ecrans(sfd, faits, r)
        _couverture(sfd, faits, r)
        _chiffres(sfd, faits, r)
        _a_preciser(sfd, faits, r)
        _maquettes(sfd, faits, r)
    return sfd, r
