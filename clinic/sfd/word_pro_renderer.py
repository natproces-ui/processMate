"""
word_pro_renderer.py : la spécification fonctionnelle (SFDDocument) écrite une seule fois, rendue en Word (ProDoc,
charte commune des livrables) et en aperçu HTML (HtmlDoc, même charte) : les deux documents sont identiques.

Le document est rapproché de ses faits sources (controle.py) avant d'être écrit : écrans et champs de la fiche,
origine de chaque élément (« Fiche » ou « Proposé »), points à trancher, couverture des étapes. Il commence par
une synthèse (chiffres clés, carte des échanges, ce qu'il reste à trancher), puis les parties numérotées.
Les schémas sont dessinés sur le serveur (diagrams.py, Graphviz), sans service externe.
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from manager.tool_references import norm
from processor.word_pro import ProDoc

from .controle import A_TRANCHER, Rapport, controler, couverture, couvrant
from .diagrams import carte_echanges_png, schema_png
from .doc_html import HtmlDoc
from .schema import SFDDocument
from .sources import Faits

STATUTS = {"draft": "Brouillon", "validated": "Validé", "archived": "Archivé"}
PRIORITES = {"haute": "Haute", "moyenne": "Moyenne", "basse": "Basse", "faible": "Basse", "critique": "Critique"}
TYPES_RG = {"validation": "Validation", "controle": "Contrôle", "contrôle": "Contrôle", "calcul": "Calcul",
            "autre": "Autre", "workflow": "Enchaînement", "habilitation": "Habilitation"}
ENF = (("performance", "Performance"), ("securite", "Sécurité"), ("disponibilite", "Disponibilité"),
       ("ergonomie", "Ergonomie"), ("maintenabilite", "Maintenabilité"))
ORIGINES = {"fiche": "Fiche", "proposé": "Proposé"}


def _join(items: Sequence[str]) -> str:
    return ", ".join(i for i in items if i)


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


def _ecrire(d, sfd: SFDDocument, faits: Optional[Faits], r: Rapport, scope_label: str):
    m = sfd.meta
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    rg_by_id = {x.id: x for x in sfd.regles_gestion}
    nb_f = sum(len(x.fonctions) for x in sfd.modules)
    ui, ext = sfd.interfaces.interfaces_ui, sfd.interfaces.interfaces_externes
    points = r.a_trancher
    statut = STATUTS.get((m.statut or "").lower(), "Brouillon" if (m.statut or "").lower() == "draft" else m.statut)

    d.cover("Spécification fonctionnelle détaillée", [(k, v) for k, v in [
        ("Version", m.version), ("Date", m.date), ("Statut", statut), ("Client", m.client), ("Auteurs", _join(m.auteurs)),
    ] if v], note="Établi à partir des procédures formalisées dans ProcessMate et de la fiche de l'applicatif. "
                  "Chaque élément proposé au-delà de ces sources est signalé et repris dans les points à trancher.")
    d.toc()
    P = _Parties(d)

    # Synthèse
    P.h1("Synthèse")
    if sfd.contexte.contexte_projet:
        d.callout(sfd.contexte.contexte_projet)
    figures = []
    if faits is not None:
        figures.append((str(len(faits.procedures)), "procédures sources"))
        if r.couverture is not None:
            figures.append((f"{r.couverture} %", "des étapes couvertes"))
    figures += [(str(nb_f), "fonctions"), (str(len(sfd.cas_utilisation)), "cas d'utilisation"),
                (str(len(ui)), "écrans"), (str(len(sfd.regles_gestion)), "règles"), (str(len(ext)), "échanges"),
                (str(len(points)), "points à trancher")]
    d.key_figures(figures[:4]); d.key_figures(figures[4:])
    if faits is not None and r.etapes_total:
        d.para(f"{faits.applicatif} intervient dans {_pl(r.etapes_total, 'étape')} de {_pl(len(faits.procedures), 'procédure')}. "
               + ("Chacune est reprise par au moins une fonction de ce document." if r.etapes_couvertes == r.etapes_total else
                  f"{r.etapes_couvertes} sont reprises par au moins une fonction de ce document ; les "
                  f"{r.etapes_total - r.etapes_couvertes} autres figurent dans les points à trancher."))
    if ext:
        app = faits.applicatif if faits else (m.nom_projet or "Applicatif")
        png = carte_echanges_png(app, [(x.id, x.systeme_tiers or x.nom) for x in ext])
        if png:
            d.figure(png, f"Applicatifs avec lesquels {app} échange (détail en partie Interfaces)", max_width_cm=12, max_height_cm=10)

    # Contexte
    if sfd.contexte.presentation_client or sfd.contexte.objectifs_metier or sfd.documents_reference or m.historique_revisions:
        P.h1("Contexte et objectifs")
        if sfd.contexte.presentation_client:
            P.h2("Organisation concernée"); d.para(sfd.contexte.presentation_client)
        if sfd.contexte.objectifs_metier:
            P.h2("Objectifs métier"); d.bullets(sfd.contexte.objectifs_metier)
        if faits is not None and faits.procedures:
            P.h2("Procédures sources")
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

    # Périmètre
    per = sfd.perimetre
    if per.inclus or per.exclus or per.hypotheses or per.contraintes_generales:
        P.h1("Périmètre")
        for titre, items in (("Dans le périmètre", per.inclus), ("Hors périmètre", per.exclus),
                             ("Hypothèses", per.hypotheses), ("Contraintes", per.contraintes_generales)):
            if items:
                P.h2(titre); d.bullets(items)

    # Points à trancher
    P.h1("Points à trancher en atelier")
    if points:
        d.para("Ce que les sources ne disent pas, ou que ce document propose au-delà d'elles. Chaque point est à confirmer "
               "ou à corriger avec les métiers ; il disparaît de cette liste une fois la fiche ou la procédure complétée.", after=8)
        d.table(["N°", "Sujet", "Point", "Procédure ou élément"],
                [[str(i), p.partie, p.texte, p.source] for i, p in enumerate(points, start=1)], [1, 2.8, 9, 4.2], num_cols=[0], size=8.5)
    else:
        d.muted("Aucun point en suspens : tout ce document est tiré des sources.")

    # Acteurs
    if sfd.acteurs:
        P.h1("Acteurs")
        d.table(["Réf.", "Acteur", "Type", "Rôle", "Description"],
                [[a.id, a.nom, a.type.capitalize() if a.type else "", a.role, a.description] for a in sfd.acteurs],
                [1.5, 3.5, 1.8, 4.2, 6])

    # Cas d'utilisation
    if sfd.cas_utilisation:
        P.h1("Cas d'utilisation")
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
            if uc.flux_alternatifs:
                d.h3("Variantes"); d.bullets(uc.flux_alternatifs)
            if uc.flux_erreur:
                d.h3("Cas d'erreur"); d.bullets(uc.flux_erreur)

    # Modules et fonctions
    if sfd.modules:
        P.h1("Modules et fonctions")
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
        P.h1("Règles de gestion")
        if any(x.sources or x.origine for x in sfd.regles_gestion):
            d.table(["Réf.", "Règle", "Nature", "Fonctions", "Source"],
                    [[x.id, x.description, TYPES_RG.get((x.type or "").lower(), x.type), _join(x.fonctions_concernees),
                      "Proposée" if x.origine == "proposé" else _join(x.sources)] for x in sfd.regles_gestion],
                    [1.4, 8.6, 2, 2, 3])
        else:
            d.table(["Réf.", "Règle", "Nature", "Fonctions"],
                    [[x.id, x.description, TYPES_RG.get((x.type or "").lower(), x.type), _join(x.fonctions_concernees)] for x in sfd.regles_gestion],
                    [1.5, 10.5, 2.2, 2.8])

    # Données
    if sfd.specifications_donnees:
        P.h1("Données")
        for e in sfd.specifications_donnees:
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
                    d.para(s.description)
                if s.acteur:
                    d.muted(f"Utilisé par : {acteurs.get(s.acteur, s.acteur)}")
                if s.elements:
                    with_origin = any(e.origine for e in s.elements)
                    head = ["Élément", "Type", "Description", "Obligatoire"] + (["Origine"] if with_origin else [])
                    rows = []
                    for e in s.elements:
                        desc = e.description + (("\n" if e.description else "") + "Valeurs : " + ", ".join(e.options) if e.options else "")
                        row = [e.nom, e.type, desc, "Oui" if e.obligatoire else "Non"]
                        rows.append(row + ([ORIGINES.get(e.origine, e.origine)] if with_origin else []))
                    d.table(head, rows, [4, 2.2, 7, 2, 1.8] if with_origin else [4, 2.2, 8.6, 2.2], bold_first=True)
        if ext:
            P.h2("Échanges avec les autres applicatifs")
            d.table(["Réf.", "Applicatif", "Échange", "Format"],
                    [[x.id, x.systeme_tiers or x.nom, x.description, x.format_echange] for x in ext], [1.5, 3.5, 9, 3])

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
               "qui les reprennent. Une étape sans fonction figure dans les points à trancher.", after=8)
        cov = couverture(sfd, faits)
        lignes, vues = [], set()
        for p in sorted(faits.procedures, key=lambda p: norm(p.titre)):
            if (p.titre, p.ref) in vues:
                continue
            vues.add((p.titre, p.ref))
            for i, e in enumerate(p.etapes):
                lignes.append(["" if i else p.libelle, e.id, e.libelle, _join(couvrant(cov, p, e.id)) or "À couvrir"])
        d.table(["Procédure", "Étape", "Libellé", "Fonctions"], lignes, [5.6, 1.2, 7.6, 2.6], num_cols=[1], size=8.5)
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
                d.para(sch.description)
            png = schema_png(sch)
            if not png or not d.figure(png, sch.titre, max_width_cm=16, max_height_cm=13):
                d.muted("Ce schéma n'a pas pu être dessiné ; sa description ci-dessus en donne le contenu.")

    # Glossaire
    if sfd.glossaire:
        P.h1("Glossaire")
        d.table(["Terme", "Définition"], [[k, v] for k, v in sorted(sfd.glossaire.items(), key=lambda kv: kv[0].lower())],
                [4, 13], bold_first=True)


def _rendre(factory: Callable, sfd: SFDDocument, scope_label: str, faits: Optional[Faits], rapport: Optional[Rapport]) -> bytes:
    if rapport is None:
        sfd, rapport = controler(sfd, faits)
    d = factory(sfd.meta.nom_projet, scope_label, header_label=sfd.meta.nom_projet)
    _ecrire(d, sfd, faits, rapport, scope_label)
    return d.bytes()


def render_docx_pro(sfd: SFDDocument, scope_label: str = "", faits: Optional[Faits] = None, rapport: Optional[Rapport] = None) -> bytes:
    return _rendre(ProDoc, sfd, scope_label, faits, rapport)


def render_html_pro(sfd: SFDDocument, scope_label: str = "", faits: Optional[Faits] = None, rapport: Optional[Rapport] = None) -> str:
    return _rendre(HtmlDoc, sfd, scope_label, faits, rapport).decode("utf-8")
