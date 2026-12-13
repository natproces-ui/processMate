"""
word_pro_renderer.py : la spécification fonctionnelle (SFDDocument) écrite une seule fois, rendue en Word (ProDoc,
charte commune des livrables) et en aperçu HTML (HtmlDoc, même charte) : les deux documents sont identiques.

Le document est rapproché de ses faits sources (controle.py) avant d'être écrit : écrans et champs de la fiche,
origine de chaque élément (« Fiche » ou « Proposé »), points à trancher, couverture des étapes. Il commence par
une synthèse (chiffres clés, contexte de l'applicatif, ce qu'il reste à trancher), puis les parties numérotées.
Les figures sont dessinées sur le serveur (figures.py : navigateur sans interface, sans accès au réseau), en une
seule passe avant l'écriture. Une figure qui n'a pas pu être dessinée laisse place à son repli : Graphviz
(diagrams.py) ou le tableau qu'elle résume.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Sequence

from manager.tool_references import norm
from processor.word_pro import ProDoc

from . import figures as F
from .controle import A_TRANCHER, Rapport, controler, couverture, couvrant
from .diagrams import carte_echanges_png, schema_png
from .doc_html import HtmlDoc
from .schema import SFDDocument
from .sources import Faits

STATUTS = {"draft": "Brouillon", "validated": "Validé", "archived": "Archivé"}
PRIORITES = {"haute": "Haute", "moyenne": "Moyenne", "basse": "Basse", "faible": "Basse", "critique": "Critique"}
TYPES_RG = {"validation": "Validation", "controle": "Contrôle", "contrôle": "Contrôle", "calcul": "Calcul",
            "autre": "Autre", "workflow": "Enchaînement", "enchainement": "Enchaînement",
            "enchaînement": "Enchaînement", "habilitation": "Habilitation"}
ENF = (("performance", "Performance"), ("securite", "Sécurité"), ("disponibilite", "Disponibilité"),
       ("ergonomie", "Ergonomie"), ("maintenabilite", "Maintenabilité"))
ORIGINES = {"fiche": "Fiche", "proposé": "Proposé"}


def _join(items: Sequence[str]) -> str:
    return ", ".join(i for i in items if i)


def _mot(n: int, sing: str, plur: str = "") -> str:
    return sing if n <= 1 else (plur or sing + "s")


def _pl(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


class _Parties:
    """Numérotation des parties à la volée : une partie vide n'est pas écrite et ne prend pas de numéro."""

    def __init__(self, d):
        self.d, self.n, self.sub = d, 0, 0

    def h1(self, titre: str):
        self.n += 1; self.sub = 0
        self.d.h1(f"{self.n}. {titre}")

    def h2(self, titre: str):
        self.sub += 1
        self.d.h2(f"{self.n}.{self.sub} {titre}")


def _personnes(sfd: SFDDocument) -> List[str]:
    systemes = {norm(x.systeme_tiers or x.nom) for x in sfd.interfaces.interfaces_externes}
    return [a.nom for a in sfd.acteurs if norm(a.nom) not in systemes]


def _tracabilite(sfd: SFDDocument, faits: Faits):
    """Étapes réalisées avec l'applicatif, par procédure (une seule fois chacune), et les fonctions qui les reprennent."""
    cov = couverture(sfd, faits)
    groupes, vues = [], set()
    for p in sorted(faits.procedures, key=lambda p: norm(p.titre)):
        if (p.titre, p.ref) in vues:
            continue
        vues.add((p.titre, p.ref))
        groupes.append((p.libelle, [(e.id, e.libelle, couvrant(cov, p, e.id)) for e in p.etapes]))
    fonctions = [(f.id, f.nom) for m in sfd.modules for f in m.fonctions]
    return groupes, fonctions


def dessiner(sfd: SFDDocument, faits: Optional[Faits]) -> Dict[str, Any]:
    """Toutes les figures du document, dessinées en une passe (un navigateur). Clé absente ou None : repli."""
    app = faits.applicatif if faits else (sfd.meta.nom_projet or "Applicatif")

    def tout(s: F.Session) -> Dict[str, Any]:
        nb_f = sum(len(x.fonctions) for x in sfd.modules)
        out: Dict[str, Any] = {"contexte": s.png(F.contexte(sfd, app)),
                               # une carte n'apprend rien sous trois fonctions : les sous-parties suffisent
                               "carte": s.png(F.carte_fonctionnelle(sfd)) if nb_f > 2 else None,
                               "uc": s.png(F.cas_utilisation(sfd, app)), "donnees": s.png(F.modele_donnees(sfd)),
                               "maquettes": {}, "esquisses": {}, "parcours": {}, "schemas": {}}
        out["participation"] = [s.png(p) for p in F.participation(faits)] if faits is not None else []
        vues: Dict[str, Optional[bytes]] = {}

        ecrans = {norm(u.nom_ecran): u for u in sfd.interfaces.interfaces_ui}

        def vignette(nom: str) -> Optional[bytes]:
            """Maquette de la fiche ; à défaut, esquisse d'après les éléments de l'écran dans la spécification."""
            if norm(nom) not in vues:
                ec = faits.ecran(nom) if faits is not None else None
                img = s.png(F.maquette(ec.html, faits.design_css)) if ec is not None and ec.html else None
                vues[norm(nom)] = img or (s.png(F.ecran_esquisse(ecrans[norm(nom)])) if norm(nom) in ecrans else None)
            return vues[norm(nom)]

        for ui in sfd.interfaces.interfaces_ui:
            ec = faits.ecran(ui.nom_ecran) if faits is not None else None
            if ec is not None and ec.html:
                out["maquettes"][ui.id] = s.png(F.maquette(ec.html, faits.design_css))
            if not out["maquettes"].get(ui.id):
                out["esquisses"][ui.id] = s.png(F.ecran_esquisse(ui))
        for uc in sfd.cas_utilisation:
            out["parcours"][uc.id] = s.png(F.ecrans_parcourus(uc, faits, vignette))
        if faits is not None and faits.procedures:
            groupes, fonctions = _tracabilite(sfd, faits)
            out["matrice"] = [s.png(p) for p in F.matrice(groupes, fonctions)]
        for sch in sfd.schemas_conceptuels:
            # séquences dessinées ici ; logigrammes disposés par ELK (Graphviz en repli si le dessin échoue)
            out["schemas"][sch.id] = s.png(F.sequence(sch, app, _personnes(sfd)) if getattr(sch, "messages", None)
                                           else F.arbre(sch))
        return out

    return F.executer(tout) or {}


def _ecrire(d, sfd: SFDDocument, faits: Optional[Faits], r: Rapport, scope_label: str, figs: Optional[Dict[str, Any]] = None):
    figs = figs or {}
    m = sfd.meta
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    rg_by_id = {x.id: x for x in sfd.regles_gestion}
    nb_f = sum(len(x.fonctions) for x in sfd.modules)
    ui, ext = sfd.interfaces.interfaces_ui, sfd.interfaces.interfaces_externes
    points = r.a_trancher
    statut = STATUTS.get((m.statut or "").lower(), "Brouillon" if (m.statut or "").lower() == "draft" else m.statut)

    d.cover("Spécification fonctionnelle détaillée", [(k, v) for k, v in [
        ("Procédures sources", str(len(faits.procedures)) if faits is not None and faits.procedures else ""), ("Version", m.version), ("Date", m.date), ("Statut", statut), ("Client", m.client),
        ("Auteurs", _join(m.auteurs)), ("Points à trancher", str(len(points)) if points else ""),
    ] if v], validation=[("Rédigé par", _join(m.auteurs)), ("Vérifié par", ""), ("Approuvé par", "")], note="Établi à partir des procédures formalisées dans ProcessMate et de la fiche de l'applicatif. "
                  "Chaque élément proposé au-delà de ces sources est signalé et repris dans les points à trancher.")
    d.toc()
    P = _Parties(d)

    # Synthèse
    P.h1("Synthèse")
    if sfd.contexte.contexte_projet:
        d.callout(sfd.contexte.contexte_projet)
    figures = []
    if faits is not None:
        figures.append((str(len(faits.procedures)), _mot(len(faits.procedures), "procédure source", "procédures sources")))
        if r.couverture is not None:
            figures.append((f"{r.couverture} %", "des étapes couvertes"))
    figures += [(str(nb_f), _mot(nb_f, "fonction")), (str(len(sfd.cas_utilisation)), "cas d'utilisation"),
                (str(len(ui)), _mot(len(ui), "écran")), (str(len(sfd.regles_gestion)), _mot(len(sfd.regles_gestion), "règle")),
                (str(len(ext)), _mot(len(ext), "échange")), (str(len(points)), _mot(len(points), "point à trancher", "points à trancher"))]
    d.key_figures(figures[:4]); d.key_figures(figures[4:])
    if faits is not None and r.etapes_total:
        d.para(f"{faits.applicatif} intervient dans {_pl(r.etapes_total, 'étape')} de {_pl(len(faits.procedures), 'procédure')}. "
               + ("Chacune est reprise par au moins une fonction de ce document." if r.etapes_couvertes == r.etapes_total else
                  f"{r.etapes_couvertes} sont reprises par au moins une fonction de ce document ; les "
                  f"{r.etapes_total - r.etapes_couvertes} autres figurent dans les points à trancher."))
    app = faits.applicatif if faits else (m.nom_projet or "Applicatif")
    if figs.get("contexte"):
        d.figure(figs["contexte"], f"Contexte de {app} : ses utilisateurs et les applicatifs avec lesquels il échange, "
                                   "dans quel sens (détail en partie Interfaces)", max_width_cm=F.largeur_cm(figs["contexte"]), max_height_cm=15, zoom=True)
    elif ext:
        png = carte_echanges_png(app, [(x.id, x.systeme_tiers or x.nom) for x in ext])
        if png:
            d.figure(png, f"Applicatifs avec lesquels {app} échange (détail en partie Interfaces)", max_width_cm=12, max_height_cm=10, zoom=True)

    # Partie « Cadre » : tout ce qui situe l'applicatif, en sections d'une même partie
    per = sfd.perimetre
    a_perimetre = per.inclus or per.exclus or per.hypotheses or per.contraintes_generales
    if (sfd.contexte.presentation_client or sfd.contexte.objectifs_metier or sfd.documents_reference or m.historique_revisions
            or (faits is not None and faits.procedures) or a_perimetre or sfd.acteurs):
        P.h1("Cadre")
        if sfd.contexte.presentation_client:
            P.h2("Organisation concernée"); d.para(sfd.contexte.presentation_client)
        if sfd.contexte.objectifs_metier:
            P.h2("Objectifs métier"); d.bullets(sfd.contexte.objectifs_metier)
        if a_perimetre:
            P.h2("Périmètre")
            for titre, items in (("Dans le périmètre", per.inclus), ("Hors périmètre", per.exclus),
                                 ("Hypothèses", per.hypotheses), ("Contraintes", per.contraintes_generales)):
                if items:
                    d.h3(titre); d.bullets(items)
        if sfd.acteurs:
            P.h2("Acteurs")
            d.table(["Réf.", "Acteur", "Type", "Rôle", "Description"],
                    [[a.id, a.nom, a.type.capitalize() if a.type else "", a.role, a.description] for a in sfd.acteurs],
                    [1.9, 3.3, 1.8, 4, 6])
        if faits is not None and faits.procedures:
            P.h2("Procédures sources")
            parts = [x for x in figs.get("participation") or [] if x]
            if parts and len(parts) == len(figs["participation"]):
                d.para(f"Pour chaque procédure, toutes ses étapes dans l'ordre du déroulé ; celles réalisées dans {app} "
                       "sont marquées. Les procédures où l'applicatif pèse le plus viennent en premier.", after=6, keep=True)
                for i, png in enumerate(parts):
                    d.figure(png, f"Place de {app} dans les procédures sources" + (" (suite)" if i else ""),
                             max_width_cm=F.largeur_cm(png), max_height_cm=22, zoom=True)
            else:
                d.table(["Procédure", "Référence", "Version", "Étapes"],
                    [[p.titre, p.ref, p.version, str(len(p.etapes))] for p in sorted(faits.procedures, key=lambda p: norm(p.titre))],
                    [9.5, 4, 1.8, 1.7], num_cols=[3], size=8.5)
        if sfd.documents_reference:
            P.h2("Autres documents de référence")
            d.table(["Document", "Type", "Version", "Objet"],
                    [[x.nom, x.type, x.version, x.description] for x in sfd.documents_reference], [5, 3, 1.8, 7.2], bold_first=True)
        if m.historique_revisions:
            P.h2("Historique des révisions")
            d.table(["Version", "Date", "Auteur", "Modification"],
                    [[h.version, h.date, h.auteur, h.description] for h in m.historique_revisions], [1.8, 2.5, 3.5, 9.2])

    # Points à trancher
    P.h1("Points à trancher en atelier")
    if points:
        d.para("Ce que les sources ne disent pas, ou que ce document propose au-delà d'elles. Chaque point est à confirmer "
               "ou à corriger avec les métiers ; il disparaît de cette liste une fois la fiche ou la procédure complétée. "
               "Les colonnes Décision et Porteur se remplissent en séance.", after=8, keep=True)
        # deux colonnes laissées vides, à remplir en atelier
        d.table(["N°", "Sujet", "Point", "Procédure ou élément", "Décision", "Porteur"],
                [[str(i), p.partie, p.texte, p.source, "", ""] for i, p in enumerate(points, start=1)],
                [0.9, 2.2, 6.4, 3, 2.8, 1.7], num_cols=[0], size=8.5)
    else:
        d.muted("Aucun point en suspens : tout ce document est tiré des sources.")

    # Cas d'utilisation
    if sfd.cas_utilisation:
        P.h1("Cas d'utilisation")
        if figs.get("uc"):
            d.figure(figs["uc"], f"Cas d'utilisation de {app} et leurs acteurs", max_width_cm=F.largeur_cm(figs["uc"]), max_height_cm=18, zoom=True)
        for uc in sfd.cas_utilisation:
            P.h2(f"{uc.id} {uc.nom}")
            d.fields([("Acteur principal", acteurs.get(uc.acteur_principal, uc.acteur_principal)),
                      ("Autres acteurs", _join([acteurs.get(a, a) for a in uc.acteurs_secondaires])),
                      ("Préconditions", "\n".join(uc.preconditions)), ("Résultat attendu", "\n".join(uc.postconditions))])
            if uc.flux_nominal:
                d.h3("Déroulement nominal")
                if any(f.ecran or f.source for f in uc.flux_nominal):
                    d.table(["N°", "Action", "Écran", "Étape source"],
                            [[str(f.numero), f.description, f.ecran, f.source] for f in uc.flux_nominal], [1, 9.6, 4, 2.4], num_cols=[0], size=9)
                else:
                    d.table(["N°", "Action"], [[str(f.numero), f.description] for f in uc.flux_nominal], [1.2, 15.8], num_cols=[0], size=9.5)
            if (figs.get("parcours") or {}).get(uc.id):
                d.figure(figs["parcours"][uc.id], f"{uc.id} : écrans parcourus dans le déroulé nominal",
                         max_width_cm=F.largeur_cm(figs["parcours"][uc.id]), max_height_cm=14)
            if uc.flux_alternatifs:
                d.h3("Variantes"); d.bullets(uc.flux_alternatifs)
            if uc.flux_erreur:
                d.h3("Cas d'erreur"); d.bullets(uc.flux_erreur)

    # Modules et fonctions
    # Partie « Fonctions et règles de gestion » : les modules, puis les règles en section
    if sfd.modules or sfd.regles_gestion:
        P.h1("Fonctions et règles de gestion" if sfd.modules and sfd.regles_gestion else
             "Modules et fonctions" if sfd.modules else "Règles de gestion")
    if sfd.modules:
        if figs.get("carte"):
            d.figure(figs["carte"], f"Carte fonctionnelle de {app} par module", max_width_cm=F.largeur_cm(figs["carte"]), max_height_cm=22, zoom=True)
        elif nb_f > 2:
            d.table(["Module", "Fonctions"], [[f"{x.id} {x.nom}", "\n".join(f"{f.id} {f.nom}" for f in x.fonctions)] for x in sfd.modules],
                    [5.5, 11.5], bold_first=True)
        for mod in sfd.modules:
            P.h2(f"{mod.id} {mod.nom}")
            if mod.description:
                d.para(mod.description)
            for f in mod.fonctions:
                d.h3(f"{f.id} {f.nom}")
                if f.description:
                    d.para(f.description)
                regles = [f"{i} {rg_by_id[i].description}" if i in rg_by_id else i for i in f.regles_gestion_ids]
                d.fields([("Priorité", PRIORITES.get((f.priorite or "").lower(), f.priorite)),
                          ("Étapes reprises", _join(f.etapes_sources)),
                          ("Origine", "Proposée, à confirmer en atelier" if f.origine == "proposé" else ""),
                          ("Données en entrée", _join(f.donnees_entree)), ("Données en sortie", _join(f.donnees_sortie)),
                          ("Règles de gestion", "\n".join(regles)), ("Contraintes", "\n".join(f.contraintes))], label_cm=3.6)

    # Règles de gestion
    if sfd.regles_gestion:
        if sfd.modules:
            P.h2("Règles de gestion")
        if any(x.sources or x.origine for x in sfd.regles_gestion):
            d.table(["Réf.", "Règle", "Nature", "Fonctions", "Source"],
                    [[x.id, x.description, TYPES_RG.get((x.type or "").lower(), (x.type or "").capitalize()), _join(x.fonctions_concernees),
                      "Proposée" if x.origine == "proposé" else _join(x.sources)] for x in sfd.regles_gestion],
                    [1.9, 7.8, 2.2, 2.2, 2.9])
        else:
            d.table(["Réf.", "Règle", "Nature", "Fonctions"],
                    [[x.id, x.description, TYPES_RG.get((x.type or "").lower(), (x.type or "").capitalize()), _join(x.fonctions_concernees)] for x in sfd.regles_gestion],
                    [1.9, 10.1, 2.2, 2.8])

    # Données
    if sfd.specifications_donnees:
        P.h1("Données")
        if figs.get("donnees"):
            d.figure(figs["donnees"], f"Modèle de données de {app} : entités, attributs et liens",
                     max_width_cm=F.largeur_cm(figs["donnees"]), max_height_cm=20, zoom=True)
        if figs.get("donnees"):
            # les attributs sont dans la figure : un tableau des entités suffit
            d.table(["Entité", "Rôle", "Fonctions"], [[x.entite, x.description, _join(x.flux_associes)]
                                                     for x in sfd.specifications_donnees], [4, 10, 3], bold_first=True)
        for e in ([] if figs.get("donnees") else sfd.specifications_donnees):
            P.h2(e.entite)
            if e.description:
                d.para(e.description)
            d.fields([("Attributs", "\n".join(e.attributs)), ("Fonctions concernées", _join(e.flux_associes))], label_cm=3.6)

    # Interfaces
    if ui or ext:
        P.h1("Interfaces")
        if ui:
            P.h2("Écrans")
            if faits is not None and faits.ecrans:
                d.muted(f"Origine « Fiche » : écran ou champ décrit dans la fiche de {faits.applicatif}. "
                        "« Proposé » : ajouté par ce document, à confirmer en atelier.")
            for s in ui:
                d.h3(f"{s.id} {s.nom_ecran}" + (" (proposé)" if s.origine == "proposé" else ""))
                if s.description:
                    d.para(s.description, keep=True)
                if s.acteur:
                    d.muted(f"Utilisé par : {acteurs.get(s.acteur, s.acteur)}")
                if (figs.get("maquettes") or {}).get(s.id):
                    d.figure(figs["maquettes"][s.id], f"Maquette de l'écran « {s.nom_ecran} » (fiche de {app})",
                             max_width_cm=17, max_height_cm=13, border=True)
                elif (figs.get("esquisses") or {}).get(s.id):
                    png = figs["esquisses"][s.id]
                    d.figure(png, f"Esquisse de l'écran « {s.nom_ecran} » d'après ses éléments"
                             + (", à valider en atelier" if s.origine == "proposé" else ""),
                             max_width_cm=F.largeur_cm(png), max_height_cm=14, zoom=True)
                if s.elements:
                    with_origin = any(e.origine for e in s.elements)
                    head = ["Élément", "Type", "Description", "Obligatoire"] + (["Origine"] if with_origin else [])
                    rows = []
                    for e in s.elements:
                        desc = e.description + (("\n" if e.description else "") + "Valeurs : " + ", ".join(e.options) if e.options else "")
                        row = [e.nom, e.type, desc, "À confirmer" if getattr(e, "obligatoire_inconnu", False)
                               else "Oui" if e.obligatoire else "Non"]
                        rows.append(row + ([ORIGINES.get(e.origine, e.origine)] if with_origin else []))
                    d.table(head, rows, [3.8, 2.2, 6.3, 2.5, 2.2] if with_origin else [4, 2.2, 8.3, 2.5], bold_first=True)
        if ext:
            P.h2("Échanges avec les autres applicatifs")
            sens = {"entrant": "Entrant", "sortant": "Sortant", "deux sens": "Deux sens"}
            if any(F.sens_echange(x) for x in ext):
                d.table(["Réf.", "Applicatif", "Sens", "Échange", "Format"],
                        [[x.id, x.systeme_tiers or x.nom, sens.get(F.sens_echange(x), "À préciser"), F.sans_sens(x.description),
                          x.format_echange] for x in ext], [1.9, 3.2, 1.9, 7.2, 2.8])
            else:
                d.table(["Réf.", "Applicatif", "Échange", "Format"],
                        [[x.id, x.systeme_tiers or x.nom, x.description, x.format_echange] for x in ext], [1.9, 3.4, 8.7, 3])

    # Exigences non fonctionnelles
    enf = sfd.exigences_non_fonctionnelles
    rows: List[List[str]] = [[lab, x] for key, lab in ENF for x in getattr(enf, key)]
    if sfd.exigences:
        P.h1("Exigences non fonctionnelles")
        d.table(["Domaine", "Exigence", "Source"],
                [[x.domaine, x.enonce, "Proposée" if x.origine == "proposé" else x.source] for x in sfd.exigences],
                [3, 10.5, 3.5], bold_first=True)
    elif rows:
        P.h1("Exigences non fonctionnelles")
        d.table(["Domaine", "Exigence"], rows, [3.5, 13.5], bold_first=True)

    # Traçabilité : par procédure, chaque étape réalisée avec l'applicatif et les fonctions qui la reprennent
    if faits is not None and faits.procedures:
        P.h1("Traçabilité")
        d.para(f"Pour chaque procédure, les étapes réalisées avec {faits.applicatif} et les fonctions de ce document "
               "qui les reprennent. Une étape sans fonction figure dans les points à trancher.", after=8, keep=True)
        mx = figs.get("matrice") or []
        if mx and all(mx):
            for i, png in enumerate(mx):
                d.figure(png, f"Matrice de traçabilité : étapes des procédures et fonctions de {faits.applicatif}"
                         + (f" ({i + 1} sur {len(mx)})" if len(mx) > 1 else ""), max_width_cm=F.largeur_cm(png), max_height_cm=24.5, zoom=True)
        else:
            groupes, _ = _tracabilite(sfd, faits)
            lignes = [["" if i else titre, num, lib, _join(fs) or "À couvrir"]
                      for titre, etapes in groupes for i, (num, lib, fs) in enumerate(etapes)]
            d.table(["Procédure", "Étape", "Libellé", "Fonctions"], lignes, [5.2, 1.6, 7.6, 2.6], num_cols=[1], size=8.5)
    elif sfd.matrice_tracabilite:
        P.h1("Traçabilité")
        d.table(["Source", "Besoin", "Fonctions"],
                [[t.id_besoin_source, t.description_besoin, _join(t.fonctions_couvrant)] for t in sfd.matrice_tracabilite],
                [5.5, 8.5, 3], size=8.5)

    # Schémas
    if sfd.schemas_conceptuels:
        P.h1("Schémas")
        for sch in sfd.schemas_conceptuels:
            P.h2(sch.titre)
            if sch.description:
                d.para(sch.description, keep=True)
            png = (figs.get("schemas") or {}).get(sch.id)
            larg = F.largeur_cm(png) if png else 16
            png = png or schema_png(sch)
            if not png or not d.figure(png, sch.titre, max_width_cm=larg, max_height_cm=21, zoom=True):
                d.muted("Ce schéma n'a pas pu être dessiné ; sa description ci-dessus en donne le contenu.")

    # Glossaire
    if sfd.glossaire:
        P.h1("Glossaire")
        d.table(["Terme", "Définition"], [[k, v] for k, v in sorted(sfd.glossaire.items(), key=lambda kv: kv[0].lower())],
                [4, 13], bold_first=True)


def _rendre(factory: Callable, sfd: SFDDocument, scope_label: str, faits: Optional[Faits], rapport: Optional[Rapport]) -> bytes:
    if rapport is None:
        sfd, rapport = controler(sfd, faits)
    # page de garde : le genre du document est déjà au-dessus du titre, qui garde le nom de l'applicatif ou du projet
    titre = re.sub(r"(?i)^sp[ée]cification fonctionnelle (d[ée]taill[ée]e )?(de |du |des |d')?\s*", "", sfd.meta.nom_projet or "").strip()
    d = factory(titre or sfd.meta.nom_projet, scope_label, header_label=sfd.meta.nom_projet, grille=True)
    # chaque partie commence sa page ; ses sections s'enchaînent
    _ecrire(d, sfd, faits, rapport, scope_label, dessiner(sfd, faits))
    return d.bytes()


def render_docx_pro(sfd: SFDDocument, scope_label: str = "", faits: Optional[Faits] = None, rapport: Optional[Rapport] = None) -> bytes:
    return _rendre(ProDoc, sfd, scope_label, faits, rapport)


def render_html_pro(sfd: SFDDocument, scope_label: str = "", faits: Optional[Faits] = None, rapport: Optional[Rapport] = None) -> str:
    return _rendre(HtmlDoc, sfd, scope_label, faits, rapport).decode("utf-8")
