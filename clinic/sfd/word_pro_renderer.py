"""
word_pro_renderer.py : la spécification fonctionnelle (SFDDocument) en Word, à la charte commune des livrables
(processor/word_pro.py : Arial, titres en gras, filets pétrole, tableaux sans aplats), comme le dossier applicatif
et les rapports. L'ancien rendu à thèmes (word_renderer.py) reste disponible.

Structure : page de garde, sommaire (parties et sous-parties), puis 12 parties numérotées. Les fonctions sont
des titres de niveau 3 : elles restent hors du sommaire, qui tient ainsi sur une page.
"""
from typing import List, Sequence

from processor.word_pro import ProDoc
from .html_renderer import fix_mermaid
from .schema import SFDDocument
from .word_renderer import _mermaid_to_png

STATUTS = {"draft": "Brouillon", "validated": "Validé", "archived": "Archivé"}
PRIORITES = {"haute": "Haute", "moyenne": "Moyenne", "basse": "Basse", "faible": "Basse"}
TYPES_RG = {"validation": "Validation", "controle": "Contrôle", "contrôle": "Contrôle", "calcul": "Calcul",
            "autre": "Autre", "workflow": "Enchaînement", "habilitation": "Habilitation"}
ENF = (("performance", "Performance"), ("securite", "Sécurité"), ("disponibilite", "Disponibilité"),
       ("ergonomie", "Ergonomie"), ("maintenabilite", "Maintenabilité"))


def _join(items: Sequence[str]) -> str:
    return ", ".join(i for i in items if i)


def _schema_png(code: str):
    """Image du schéma (mermaid.ink, thème neutre noir et gris) ; None si le service ne répond pas."""
    code = fix_mermaid(code)
    if not code.lstrip().startswith("%%{init"):
        code = "%%{init: {'theme': 'neutral'}}%%\n" + code
    return _mermaid_to_png(code)


def render_docx_pro(sfd: SFDDocument, scope_label: str = "") -> bytes:
    m = sfd.meta
    acteurs = {a.id: a.nom for a in sfd.acteurs}
    rg_by_id = {r.id: r for r in sfd.regles_gestion}
    d = ProDoc(m.nom_projet, scope_label, header_label=m.nom_projet)
    statut = STATUTS.get((m.statut or "").lower(), m.statut)
    nb_f = sum(len(x.fonctions) for x in sfd.modules)
    d.cover("Spécification fonctionnelle détaillée", [(k, v) for k, v in [
        ("Version", m.version), ("Date", m.date), ("Statut", statut), ("Client", m.client),
        ("Auteurs", _join(m.auteurs)),
        ("Contenu", f"{len(sfd.modules)} modules, {nb_f} fonctions, {len(sfd.cas_utilisation)} cas d'utilisation, "
                    f"{len(sfd.regles_gestion)} règles de gestion"),
    ] if v], note="Document établi à partir des procédures formalisées dans ProcessMate. À relire et valider en atelier.")
    d.toc()

    # 1. Contexte
    d.h1("1. Contexte et objectifs")
    if sfd.contexte.contexte_projet:
        d.callout(sfd.contexte.contexte_projet)
    if sfd.contexte.presentation_client:
        d.h2("1.1 Organisation concernée"); d.para(sfd.contexte.presentation_client)
    if sfd.contexte.objectifs_metier:
        d.h2("1.2 Objectifs métier"); d.bullets(sfd.contexte.objectifs_metier)
    if sfd.documents_reference:
        d.h2("1.3 Documents de référence")
        d.table(["Document", "Type", "Version", "Objet"],
                [[x.nom, x.type, x.version, x.description] for x in sfd.documents_reference], [5, 3, 1.8, 7.2], bold_first=True)
    if m.historique_revisions:
        d.h2("1.4 Historique des révisions")
        d.table(["Version", "Date", "Auteur", "Modification"],
                [[h.version, h.date, h.auteur, h.description] for h in m.historique_revisions], [1.8, 2.5, 3.5, 9.2])

    # 2. Périmètre
    d.h1("2. Périmètre")
    for i, (titre, items) in enumerate((("Dans le périmètre", sfd.perimetre.inclus), ("Hors périmètre", sfd.perimetre.exclus),
                                        ("Hypothèses et points à confirmer", sfd.perimetre.hypotheses),
                                        ("Contraintes", sfd.perimetre.contraintes_generales)), start=1):
        if items:
            d.h2(f"2.{i} {titre}"); d.bullets(items)

    # 3. Acteurs
    d.h1("3. Acteurs")
    if sfd.acteurs:
        d.table(["Réf.", "Acteur", "Type", "Rôle", "Description"],
                [[a.id, a.nom, a.type.capitalize() if a.type else "", a.role, a.description] for a in sfd.acteurs],
                [1.5, 3.5, 1.8, 4.2, 6], bold_first=False)
    else:
        d.muted("Aucun acteur relevé.")

    # 4. Cas d'utilisation
    d.h1("4. Cas d'utilisation")
    for n, uc in enumerate(sfd.cas_utilisation, start=1):
        d.h2(f"4.{n} {uc.id} {uc.nom}")
        d.fields([("Acteur principal", acteurs.get(uc.acteur_principal, uc.acteur_principal)),
                  ("Autres acteurs", _join([acteurs.get(a, a) for a in uc.acteurs_secondaires])),
                  ("Préconditions", "\n".join(uc.preconditions)),
                  ("Postconditions", "\n".join(uc.postconditions))])
        if uc.flux_nominal:
            d.h3("Déroulement nominal")
            d.table(["N°", "Action"], [[str(f.numero), f.description] for f in uc.flux_nominal], [1.2, 15.8], num_cols=[0], size=9.5)
        if uc.flux_alternatifs:
            d.h3("Variantes"); d.bullets(uc.flux_alternatifs)
        if uc.flux_erreur:
            d.h3("Cas d'erreur"); d.bullets(uc.flux_erreur)

    # 5. Modules et fonctions
    d.h1("5. Modules et fonctions")
    if sfd.modules:
        d.table(["Module", "Fonctions"], [[f"{x.id} {x.nom}", _join([f"{f.id} {f.nom}" for f in x.fonctions])] for x in sfd.modules],
                [5.5, 11.5], bold_first=True)
    for n, mod in enumerate(sfd.modules, start=1):
        d.h2(f"5.{n} {mod.id} {mod.nom}")
        if mod.description:
            d.para(mod.description)
        for f in mod.fonctions:
            d.h3(f"{f.id} {f.nom}")
            if f.description:
                d.para(f.description)
            regles = [f"{i} {rg_by_id[i].description}" if i in rg_by_id else i for i in f.regles_gestion_ids]
            d.fields([("Priorité", PRIORITES.get((f.priorite or "").lower(), f.priorite)),
                      ("Données en entrée", _join(f.donnees_entree)), ("Données en sortie", _join(f.donnees_sortie)),
                      ("Règles de gestion", "\n".join(regles)), ("Contraintes", "\n".join(f.contraintes))], label_cm=3.6)

    # 6. Règles de gestion
    d.h1("6. Règles de gestion")
    if sfd.regles_gestion:
        d.table(["Réf.", "Règle", "Nature", "Fonctions"],
                [[r.id, r.description, TYPES_RG.get((r.type or "").lower(), r.type), _join(r.fonctions_concernees)] for r in sfd.regles_gestion],
                [1.5, 10.5, 2.2, 2.8])
    else:
        d.muted("Aucune règle de gestion relevée.")

    # 7. Données
    d.h1("7. Données")
    for n, e in enumerate(sfd.specifications_donnees, start=1):
        d.h2(f"7.{n} {e.entite}")
        if e.description:
            d.para(e.description)
        d.fields([("Attributs", "\n".join(e.attributs)), ("Fonctions concernées", _join(e.flux_associes))], label_cm=3.6)
    if not sfd.specifications_donnees:
        d.muted("Aucune donnée relevée.")

    # 8. Interfaces
    d.h1("8. Interfaces")
    ui, ext = sfd.interfaces.interfaces_ui, sfd.interfaces.interfaces_externes
    if ui:
        d.h2("8.1 Écrans")
        for s in ui:
            d.h3(f"{s.id} {s.nom_ecran}")
            if s.description:
                d.para(s.description)
            if s.acteur:
                d.muted(f"Utilisé par : {acteurs.get(s.acteur, s.acteur)}")
            if s.elements:
                d.table(["Élément", "Type", "Description", "Obligatoire"],
                        [[e.nom, e.type, e.description, "Oui" if e.obligatoire else "Non"] for e in s.elements],
                        [4, 2.2, 8.6, 2.2], bold_first=True)
    if ext:
        d.h2("8.2 Échanges avec les autres applicatifs")
        d.table(["Réf.", "Applicatif", "Échange", "Format"],
                [[x.id, x.systeme_tiers or x.nom, x.description, x.format_echange] for x in ext], [1.5, 3.5, 9, 3])
    if not ui and not ext:
        d.muted("Aucune interface relevée.")

    # 9. Exigences non fonctionnelles
    d.h1("9. Exigences non fonctionnelles")
    enf = sfd.exigences_non_fonctionnelles
    rows: List[List[str]] = [[lab, x] for key, lab in ENF for x in getattr(enf, key)]
    if rows:
        d.table(["Domaine", "Exigence"], rows, [3.5, 13.5], bold_first=True)
    else:
        d.muted("À préciser en atelier.")

    # 10. Traçabilité
    d.h1("10. Traçabilité")
    if sfd.matrice_tracabilite:
        d.para("Chaque besoin source (étape de procédure ou objectif) et les fonctions qui le couvrent.", after=8)
        d.table(["Source", "Besoin", "Fonctions"],
                [[t.id_besoin_source, t.description_besoin, _join(t.fonctions_couvrant)] for t in sfd.matrice_tracabilite],
                [5.5, 8.5, 3], size=8.5)
    else:
        d.muted("Aucune traçabilité établie.")

    # 11. Schémas
    d.h1("11. Schémas")
    for n, sch in enumerate(sfd.schemas_conceptuels, start=1):
        d.h2(f"11.{n} {sch.titre}")
        if sch.description:
            d.para(sch.description)
        png = _schema_png(sch.mermaid_code)
        if not png or not d.figure(png, sch.titre, max_width_cm=16, max_height_cm=13):
            d.muted("Schéma non dessiné : le service de rendu n'a pas répondu.")
    if not sfd.schemas_conceptuels:
        d.muted("Aucun schéma.")

    # 12. Glossaire
    d.h1("12. Glossaire")
    if sfd.glossaire:
        d.table(["Terme", "Définition"], [[k, v] for k, v in sorted(sfd.glossaire.items(), key=lambda kv: kv[0].lower())],
                [4, 13], bold_first=True)
    else:
        d.muted("Aucun terme.")
    return d.bytes()
