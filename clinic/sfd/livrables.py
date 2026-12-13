"""
livrables.py : livrables tirés d'une spécification, sans intelligence artificielle.

- Cahier de recette (Excel) : un cas de test par déroulé nominal, par variante et cas d'erreur, et des tests aux
  bornes pour chaque règle qui porte une condition (« Montant >= 100 000 MAD ») ; les autres règles ont un test
  dont les données sont à préparer.
- Matrice d'adéquation (Excel) : fonctions, règles, écrans et échanges, avec les colonnes que l'équipe remplit
  face au progiciel cible (réponse standard, paramétrage, développement…) et une synthèse calculée par formules.
- Export Jira (CSV à importer) : un epic par module, une story par fonction avec ses étapes, ses règles et ses
  critères d'acceptation (les cas de test qui la concernent).

Tout vient de la spécification : rien n'est inventé, ce qui manque est écrit « à préparer » ou laissé à remplir.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from processor.analysis_excel_exporter import MUTED, _align, _border, _font, _write_headers, _write_title

from .schema import SFDDocument


# ─── Cas de test ─────────────────────────────────────────────────────────────

@dataclass
class CasTest:
    id: str
    objet: str
    type: str                     # Nominal, Variante, Erreur, Règle (borne), Règle
    preconditions: str
    etapes: str
    donnees: str
    attendu: str
    ecrans: str = ""
    source: str = ""
    regles: List[str] = field(default_factory=list)
    etapes_sources: List[str] = field(default_factory=list)


_OPS = [(r"^(>=|≥|supérieur ou égal|superieur ou egal|au moins)", ">="), (r"^(<=|≤|inférieur ou égal|inferieur ou egal|au plus)", "<="),
        (r"^(>|supérieur|superieur|plus de)", ">"), (r"^(<|inférieur|inferieur|moins de)", "<"),
        (r"^(≠|!=|<>|différent|different)", "≠"), (r"^(=|==|égal|egal)", "="),
        (r"^renseign", "renseigné"), (r"^(vide|non renseign)", "vide")]


def _op(op: str) -> str:
    o = (op or "").strip().lower()
    for motif, norme in _OPS:
        if re.match(motif, o):
            return norme
    return ""


def _nombre(v: str) -> Optional[float]:
    s = (v or "").strip()
    m = re.match(r"^([\d\s  .,]+?)\s*(milliards?|millions?|Mds?|M|k|K)?\s*$", s)
    if not m or not re.search(r"\d", m.group(1)):
        return None
    brut = m.group(1).strip()
    n = re.sub(r"[\s  .]", "", brut) if re.search(r"\d[\s  .]\d{3}(?!\d)", brut) else brut.replace(" ", "").replace(",", ".")
    try:
        val = float(n)
    except ValueError:
        return None
    mult = (m.group(2) or "").lower()
    return val * (1e9 if mult.startswith(("milliard", "md")) else 1e6 if mult.startswith(("million", "m")) else 1e3 if mult == "k" else 1)


def _fr(n: float) -> str:
    if abs(n - round(n)) < 1e-9:
        return f"{int(round(n)):,}".replace(",", " ")
    return f"{n:,.2f}".replace(",", " ").replace(".", ",")


def _bornes(op: str, v: float):
    """(valeur, la règle s'applique ?) : la borne elle-même et la valeur juste de l'autre côté."""
    pas = 1 if abs(v - round(v)) < 1e-9 and abs(v) >= 1 else 0.01
    return {">=": [(v, True), (v - pas, False)], ">": [(v + pas, True), (v, False)],
            "<=": [(v, True), (v + pas, False)], "<": [(v - pas, True), (v, False)],
            "=": [(v, True), (v + pas, False)], "≠": [(v + pas, True), (v, False)]}.get(op, [])


def _phrase(t: str) -> str:
    t = (t or "").strip()
    return t if not t or t[-1] in ".!?" else t + "."


def _variante(texte: str):
    m = re.match(r"^\s*Si\s+(.*?)\s*:\s+(.*)$", texte or "", re.S)
    return (m.group(1), m.group(2)) if m else ("", texte or "")


def cas_de_test(sfd: SFDDocument) -> List[CasTest]:
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    tests: List[CasTest] = []

    def ajouter(**k):
        tests.append(CasTest(id=f"CT{len(tests) + 1:03d}", **k))

    for uc in sfd.cas_utilisation:
        qui = acteurs.get(uc.acteur_principal, uc.acteur_principal)
        pre = "\n".join(uc.preconditions)
        ecrans = ", ".join(dict.fromkeys(e.ecran for e in uc.flux_nominal if e.ecran))
        sources = [e.source for e in uc.flux_nominal if e.source]
        regles = sorted(set(re.findall(r"\bRG\d+\b", " ".join([e.description for e in uc.flux_nominal] + uc.flux_alternatifs + uc.flux_erreur))))
        deroule = "\n".join(f"{e.numero}. {e.description}" + (f" (écran {e.ecran})" if e.ecran else "") for e in uc.flux_nominal)
        ajouter(objet=f"{uc.id} {uc.nom} : déroulé nominal", type="Nominal", preconditions=pre,
                etapes=(f"Acteur : {qui}\n" if qui else "") + deroule, donnees="À préparer : un dossier qui remplit les préconditions",
                attendu="\n".join(uc.postconditions) or "Le déroulé va à son terme sans blocage.", ecrans=ecrans,
                source=", ".join(sources), regles=regles, etapes_sources=sources)
        for nature, liste in (("Variante", uc.flux_alternatifs), ("Erreur", uc.flux_erreur)):
            for t in liste:
                condition, suite = _variante(t)
                ajouter(objet=f"{uc.id} {nature.lower()} : {condition}" if condition else f"{uc.id} {uc.nom} : {nature.lower()}", type=nature, preconditions=pre,
                        etapes=f"Dérouler {uc.id} avec un dossier où {condition}." if condition else f"Dérouler {uc.id}.",
                        donnees=f"Un dossier où {condition}" if condition else "À préparer",
                        attendu=suite, ecrans=ecrans, source=", ".join(sources),
                        regles=sorted(set(re.findall(r"\bRG\d+\b", t))), etapes_sources=sources)

    for r in sfd.regles_gestion:
        c = r.condition
        op = _op(c.operateur) if c else ""
        effet = (c.effet if c and c.effet else "") or r.description
        src = ", ".join(r.sources)
        if c and c.champ and op in ("renseigné", "vide"):
            for rempli in (True, False):
                applique = rempli == (op == "renseigné")
                ajouter(objet=f"{r.id} : {c.champ} {'renseigné' if rempli else 'vide'}", type="Règle (borne)", preconditions="",
                        etapes=f"Saisir l'écran {'en renseignant' if rempli else 'sans renseigner'} {c.champ}, puis valider.",
                        donnees=f"{c.champ} = {'une valeur' if rempli else '(vide)'}",
                        attendu=f"{r.id} s'applique : {effet}" if applique else f"{r.id} ne s'applique pas.",
                        source=src, regles=[r.id])
            continue
        v = _nombre(c.valeur) if c and c.champ else None
        if v is not None and op in (">=", ">", "<=", "<", "=", "≠"):
            unite = f" {c.unite}" if c.unite else ""
            for val, applique in _bornes(op, v):
                ajouter(objet=f"{r.id} : {c.champ} {c.operateur} {_fr(v)}{unite}", type="Règle (borne)", preconditions="",
                        etapes=f"Saisir {c.champ} = {_fr(val)}{unite}, puis valider.", donnees=f"{c.champ} = {_fr(val)}{unite}",
                        attendu=(f"{r.id} s'applique : {_phrase(effet)}" if applique else f"{r.id} ne s'applique pas.")
                        + (f" Champ concerné : {c.champ_cible}." if applique and c.champ_cible else ""),
                        source=src, regles=[r.id])
            continue
        ajouter(objet=f"{r.id} : {r.description}", type="Règle", preconditions="",
                etapes="Mettre en situation la règle dans le cas d'utilisation qui la porte.",
                donnees="À préparer : un dossier qui déclenche la règle", attendu=effet, source=src, regles=[r.id])
    return tests


# ─── Excel ───────────────────────────────────────────────────────────────────

def _hauteur(valeurs, largeurs) -> float:
    """Hauteur de ligne qui montre tout le texte : lignes repliées par colonne (Arial 10, environ un caractère
    par unité de largeur, les retours à la ligne comptés), 13 points par ligne."""
    import math
    lignes = 1
    for v, w in zip(valeurs, largeurs):
        t = "" if v is None else str(v)
        n = sum(max(1, math.ceil(len(par) / max(w - 1, 4))) for par in t.split("\n"))
        lignes = max(lignes, n)
    return min(lignes * 13 + 5, 409)


def _feuille(ws, titre: str, note: str, colonnes, lignes: List[List], statut: Optional[tuple] = None):
    ws.sheet_view.showGridLines = False
    _write_title(ws, titre, len(colonnes))
    n = ws.cell(row=2, column=1, value=note)
    n.font = _font(size=10, color=MUTED)
    n.alignment = _align(wrap=False)
    _write_headers(ws, colonnes, row=3)
    largeurs = [w for _, w in colonnes]
    for i, ligne in enumerate(lignes, start=4):
        ws.row_dimensions[i].height = _hauteur(ligne, largeurs)
        for j, val in enumerate(ligne, start=1):
            c = ws.cell(row=i, column=j, value=val)
            c.font = _font(size=10)
            c.alignment = _align()
            c.border = _border()
    ws.freeze_panes = "A4"
    if lignes:
        ws.auto_filter.ref = f"A3:{get_column_letter(len(colonnes))}{len(lignes) + 3}"
    if statut and lignes:
        col, valeurs = statut
        dv = DataValidation(type="list", formula1='"' + ",".join(valeurs) + '"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{col}4:{col}{len(lignes) + 3}")


_COLS_RECETTE = [("N°", 7), ("Objet", 34), ("Type", 13), ("Préconditions", 34), ("Étapes", 60), ("Données de test", 30),
                 ("Résultat attendu", 46), ("Écrans", 24), ("Source", 22), ("Statut", 12), ("Résultat obtenu, anomalie", 36)]
STATUTS = ("À exécuter", "Réussi", "Échoué", "Bloqué")


def recette_xlsx(sfd: SFDDocument, label: str = "") -> bytes:
    tests = cas_de_test(sfd)
    wb = Workbook()
    ws = wb.active
    ws.title = "Cas de test"
    _feuille(ws, f"Cahier de recette : {sfd.meta.nom_projet}",
             f"{label + ', ' if label else ''}{len(tests)} cas tirés des cas d'utilisation et des règles de gestion de la spécification. "
             "Statut à renseigner à l'exécution.", _COLS_RECETTE,
             [[t.id, t.objet, t.type, t.preconditions, t.etapes, t.donnees, t.attendu, t.ecrans, t.source, "À exécuter", ""] for t in tests],
             statut=("J", STATUTS))
    s = wb.create_sheet("Synthèse")
    s.sheet_view.showGridLines = False
    _write_title(s, "Avancement de la recette", 3)
    _write_headers(s, [("Statut", 18), ("Nombre de cas", 16), ("Part", 10)], row=3)
    der = len(tests) + 3
    for i, st in enumerate(STATUTS, start=4):
        s.cell(row=i, column=1, value=st).font = _font()
        s.cell(row=i, column=2, value=f"=COUNTIF('Cas de test'!J4:J{der},A{i})").font = _font()
        p = s.cell(row=i, column=3, value=f"=IF({len(tests)}=0,0,B{i}/{len(tests)})")
        p.font, p.number_format = _font(), "0 %"
    _write_headers(s, [("Type de cas", 18), ("Nombre", 16)], row=10)
    for i, ty in enumerate(("Nominal", "Variante", "Erreur", "Règle (borne)", "Règle"), start=11):
        s.cell(row=i, column=1, value=ty).font = _font()
        s.cell(row=i, column=2, value=f"=COUNTIF('Cas de test'!C4:C{der},A{i})").font = _font()
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


REPONSES = ("Standard", "Paramétrage", "Développement spécifique", "Contournement", "Hors périmètre")
_A_REMPLIR = [("Réponse du progiciel", 20), ("Référence dans le progiciel", 26), ("Commentaire", 34), ("Charge (jours)", 11)]


def adequation_xlsx(sfd: SFDDocument, label: str = "") -> bytes:
    regles = {r.id: r for r in sfd.regles_gestion}
    wb = Workbook()
    note = "Colonnes de droite à remplir face au progiciel cible ; la réponse se choisit dans la liste."
    feuilles = [
        ("Fonctions", [("Module", 24), ("N°", 8), ("Fonction", 34), ("Description", 50), ("Priorité", 10), ("Étapes sources", 22),
                       ("Règles", 14), ("Origine", 10)],
         [[m.nom, f.id, f.nom, f.description, f.priorite, ", ".join(f.etapes_sources), ", ".join(f.regles_gestion_ids),
           "Proposé" if f.origine == "proposé" else "Sources"] for m in sfd.modules for f in m.fonctions]),
        ("Règles", [("N°", 8), ("Règle de gestion", 60), ("Nature", 14), ("Fonctions", 16), ("Sources", 22)],
         [[r.id, r.description, r.type, ", ".join(r.fonctions_concernees), ", ".join(r.sources)] for r in regles.values()]),
        ("Écrans", [("N°", 9), ("Écran", 30), ("Description", 50), ("Champs", 40), ("Origine", 10)],
         [[e.id, e.nom_ecran, e.description, ", ".join(x.nom for x in e.elements), "Proposé" if e.origine == "proposé" else "Fiche"]
          for e in sfd.interfaces.interfaces_ui]),
        ("Échanges", [("N°", 9), ("Applicatif", 24), ("Description", 54), ("Format", 16)],
         [[x.id, x.systeme_tiers or x.nom, x.description, x.format_echange] for x in sfd.interfaces.interfaces_externes]),
    ]
    synth = wb.active
    synth.title = "Synthèse"
    for nom, cols, lignes in feuilles:
        ws = wb.create_sheet(nom)
        _feuille(ws, f"Adéquation : {nom.lower()} de {sfd.meta.nom_projet}", note, cols + _A_REMPLIR,
                 [l + ["", "", "", None] for l in lignes], statut=(get_column_letter(len(cols) + 1), REPONSES))
    synth.sheet_view.showGridLines = False
    _write_title(synth, f"Matrice d'adéquation : {sfd.meta.nom_projet}", 6)
    n = synth.cell(row=2, column=1, value=f"{label + ', ' if label else ''}synthèse calculée à partir des feuilles détaillées.")
    n.font = _font(size=10, color=MUTED)
    _write_headers(synth, [("Réponse", 26)] + [(nom, 12) for nom, _, _ in feuilles] + [("Charge (jours)", 14)], row=3)
    for i, rep in enumerate(REPONSES + ("Non renseigné",), start=4):
        synth.cell(row=i, column=1, value=rep).font = _font()
        charge = []
        for j, (nom, cols, lignes) in enumerate(feuilles, start=2):
            col = get_column_letter(len(cols) + 1)
            der = len(lignes) + 3
            rng = f"'{nom}'!{col}4:{col}{max(der, 4)}"
            f = (f'=COUNTBLANK({rng})-{0 if lignes else 1}' if rep == "Non renseigné" else f'=COUNTIF({rng},"{rep}")')
            synth.cell(row=i, column=j, value=f).font = _font()
            ccol = get_column_letter(len(cols) + 4)
            if rep != "Non renseigné":
                charge.append(f"SUMIF({rng},\"{rep}\",'{nom}'!{ccol}4:{ccol}{max(der, 4)})")
        if charge:
            synth.cell(row=i, column=len(feuilles) + 2, value="=" + "+".join(charge)).font = _font()
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ─── Jira ────────────────────────────────────────────────────────────────────

_PRIORITE = {"critique": "Highest", "haute": "High", "moyenne": "Medium", "basse": "Low"}


def _etiquette(t: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9+_-]+", "-", s).strip("-")[:40]


def jira_csv(sfd: SFDDocument, applicatif: str = "") -> bytes:
    """CSV au format d'import Jira (Paramètres système > Importation externe > CSV) : « Issue ID » et « Parent »
    relient les stories à leur epic ; aucune donnée n'est envoyée à Jira depuis processMate."""
    tests = cas_de_test(sfd)
    regles = {r.id: r for r in sfd.regles_gestion}
    tag = _etiquette(applicatif or sfd.meta.nom_projet)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["Issue ID", "Parent", "Issue Type", "Summary", "Description", "Priority", "Labels", "Labels"])
    n = 0
    for m in sfd.modules:
        n += 1
        epic = n
        w.writerow([epic, "", "Epic", f"{m.id} {m.nom}", m.description or "", "", "specification", tag])
        for f in m.fonctions:
            n += 1
            criteres = [t for t in tests if set(t.regles) & set(f.regles_gestion_ids) or set(t.etapes_sources) & set(f.etapes_sources)]
            d = [f.description or ""]
            if f.etapes_sources:
                d.append("Étapes des procédures reprises : " + ", ".join(f.etapes_sources))
            if f.regles_gestion_ids:
                d.append("Règles de gestion :\n" + "\n".join(f"- {r} {regles[r].description if r in regles else ''}".rstrip()
                                                             for r in f.regles_gestion_ids))
            if f.donnees_entree or f.donnees_sortie:
                d.append(f"Entrées : {', '.join(f.donnees_entree) or 'non précisées'}. Sorties : {', '.join(f.donnees_sortie) or 'non précisées'}.")
            if criteres:
                d.append("Critères d'acceptation (cahier de recette) :\n" + "\n".join(f"- {t.id} {t.objet} : {t.attendu}" for t in criteres[:12]))
            if f.origine == "proposé":
                d.append("Fonction proposée par la spécification, à confirmer en atelier.")
            w.writerow([n, epic, "Story", f"{f.id} {f.nom}", "\n\n".join(d), _PRIORITE.get((f.priorite or "").lower(), "Medium"),
                        "a-confirmer" if f.origine == "proposé" else "specification", tag])
    return out.getvalue().encode("utf-8")
