"""
redaction.py : rédaction d'une spécification d'applicatif en deux passes, chacune avec un schéma de réponse imposé.

Les faits (fiche de l'applicatif, procédures, étapes citées « P07-12 ») viennent de la base (sources.py) ; le modèle
rédige ce qu'un analyste rédige, en citant les faits qu'il utilise et en marquant « proposé » ce qui va au-delà ;
le code assemble le document (écrans de la fiche, traçabilité, règles ↔ fonctions) puis le contrôle (controle.py).

Passe 1 : acteurs, règles de gestion (avec leur forme exécutable), modules et fonctions.
Passe 2 : contexte, périmètre, cas d'utilisation, écrans proposés, échanges, données, exigences, schémas, glossaire.
Chaque passe est relancée une fois si elle échoue ; une passe qui échoue deux fois fait échouer la génération
avec un message clair, jamais un document à moitié rempli en silence.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date
from typing import Any, Callable, Dict, List, Optional

from google.genai import types
from pydantic import BaseModel, Field

from manager.model_manager import generate_content
from manager.tool_references import norm

from .data_transformer import build_tool_context
from .schema import (Acteur, CasUtilisation, ConditionRegle, Contexte, ElementUI, Exigence, ExigencesNF, FluxEtape,
                     InterfaceExterne, InterfaceUI, Interfaces, LienSchema, MatriceTracabilite, MessageSequence, Module,
                     NoeudSchema, Perimetre, RegleGestion, SchemaConceptuel, SFDDocument, SFDMeta, SourceProcedure,
                     SpecificationDonnee, Fonction)
from .sources import Faits

logger = logging.getLogger(__name__)

TACHE = "Génération SFD"


# ─── Schémas de réponse (imposés au modèle) ─────────────────────────────────

class _Acteur(BaseModel):
    id: str
    nom: str
    type: str = Field(description="interne ou externe")
    role: str
    description: str


class _Condition(BaseModel):
    champ: str = Field(description="Champ testé, nom exact d'un champ d'écran si possible ; vide si la règle n'est pas une condition sur une saisie")
    operateur: str = Field(description=">=, >, <=, <, =, ≠, renseigné ou vide ; vide si sans objet")
    valeur: str = Field(description="Seuil ou valeur, tel qu'il figure dans les sources")
    unite: str
    effet: str = Field(description="Ce qui s'applique quand la condition est vraie, en clair")
    champ_cible: str = Field(description="Champ concerné par l'effet, s'il y en a un")


class _Regle(BaseModel):
    id: str
    enonce: str
    nature: str = Field(description="controle, calcul, validation, enchainement, habilitation ou autre")
    sources: List[str] = Field(description="Références des faits : étapes « P07-12 », règle de la fiche « Fiche : <nom> », règle de procédure « P07 RG »")
    origine: str = Field(description="source si tirée des sources, propose si c'est une proposition de l'analyste")
    condition: _Condition


class _Fonction(BaseModel):
    id: str
    nom: str
    description: str
    priorite: str = Field(description="Critique, Haute, Moyenne ou Basse")
    etapes: List[str] = Field(description="Toutes les étapes « P07-12 » que la fonction reprend")
    entrees: List[str]
    sorties: List[str]
    regles: List[str] = Field(description="Identifiants des règles RGnnn appliquées")
    origine: str = Field(description="source ou propose")


class _Module(BaseModel):
    id: str
    nom: str
    description: str
    fonctions: List[_Fonction]


class Passe1(BaseModel):
    acteurs: List[_Acteur]
    regles: List[_Regle]
    modules: List[_Module]


class _EtapeCas(BaseModel):
    numero: int
    action: str
    ecran: str = Field(description="Nom exact d'un écran de la fiche ou d'un écran proposé, sinon vide")
    source: str = Field(description="Étape « P07-12 » d'origine, sinon vide")


class _Variante(BaseModel):
    condition: str
    actions: List[str]


class _Cas(BaseModel):
    id: str
    nom: str
    acteur: str = Field(description="Identifiant ACTnnn de l'acteur principal")
    autres_acteurs: List[str]
    preconditions: List[str]
    resultat: List[str]
    etapes: List[_EtapeCas]
    variantes: List[_Variante]
    erreurs: List[_Variante]


class _ChampPropose(BaseModel):
    nom: str
    type: str = Field(description="Texte, Nombre, Montant, Date, Liste, Case à cocher ou Affichage")
    obligatoire: bool
    description: str


class _EcranPropose(BaseModel):
    nom: str = Field(description="Nom de l'écran tel qu'il apparaîtra dans l'applicatif")
    description: str
    etapes: List[str] = Field(description="Étapes « P07-12 » réalisées sur cet écran")
    champs: List[_ChampPropose]


class _Echange(BaseModel):
    applicatif: str
    description: str
    sens: str = Field(description="entrant, sortant ou dans les deux sens")
    format: str = Field(description="Format s'il figure dans les sources, sinon vide")
    etapes: List[str]


class _Donnee(BaseModel):
    entite: str
    description: str
    attributs: List[str]
    fonctions: List[str]


class _Exigence(BaseModel):
    domaine: str = Field(description="Performance, Sécurité, Disponibilité, Ergonomie, Traçabilité ou Exploitation")
    enonce: str
    source: str = Field(description="Étape, indicateur ou règle d'où vient l'exigence ; vide si proposée")
    origine: str = Field(description="source ou propose")


class _Message(BaseModel):
    de: str
    vers: str
    texte: str
    retour: bool


class _Noeud(BaseModel):
    id: str = Field(description="Lettres et chiffres")
    libelle: str
    forme: str = Field(description="debut, action, decision ou fin")


class _Lien(BaseModel):
    de: str
    vers: str
    libelle: str


class _Schema(BaseModel):
    titre: str
    type: str = Field(description="sequence (participants et messages) ou decision (noeuds et liens)")
    description: str
    participants: List[str]
    messages: List[_Message]
    noeuds: List[_Noeud]
    liens: List[_Lien]


class _Terme(BaseModel):
    terme: str
    definition: str


class _Contexte(BaseModel):
    organisation: str
    contexte_projet: str
    objectifs: List[str]


class _Perimetre(BaseModel):
    inclus: List[str]
    exclus: List[str]
    hypotheses: List[str]
    contraintes: List[str]


class Passe2(BaseModel):
    contexte: _Contexte
    perimetre: _Perimetre
    cas: List[_Cas]
    ecrans_proposes: List[_EcranPropose]
    echanges: List[_Echange]
    donnees: List[_Donnee]
    exigences: List[_Exigence]
    schemas: List[_Schema]
    glossaire: List[_Terme]


# ─── Consignes ───────────────────────────────────────────────────────────────

METIER = """Tu es analyste fonctionnel senior. Tu rédiges la spécification fonctionnelle détaillée d'un applicatif
à partir de ses usages réels : la fiche de l'applicatif et les procédures de l'organisation qui l'utilisent. Le
document sert à relire ces usages avec les métiers et à préparer leur reprise dans un progiciel cible ; il doit
pouvoir être remis tel quel à une direction de projet.

Comment tu travailles :
- Tu t'appuies sur les faits fournis et tu les cites par leurs références : étapes « P07-12 » (procédure P07,
  étape 12), règles de la fiche « Fiche : <nom> », règles d'une procédure « P07 RG ».
- Tu rédiges complètement ce qu'un analyste rédige. Quand tu vas au-delà des sources (un écran qui manque, une
  variante probable, une exigence d'exploitation), tu le proposes et tu marques origine = propose : il sera
  présenté comme une proposition à confirmer en atelier. Tu ne présentes jamais une proposition comme un fait.
- Les chiffres, seuils, délais, noms de systèmes et formats sont ceux des sources ; une valeur que tu proposes
  est marquée propose.
- Tu écris en français professionnel, phrases actives (« Le gestionnaire saisit… », « L'applicatif calcule… »),
  sans majuscules d'emphase.
- Les identifiants suivent les formats ACT001, RG001, MOD001, F001, UC001."""


def _consignes_passe1(app: str) -> str:
    return f"""TÂCHE : acteurs, règles de gestion, modules et fonctions de {app}.
- Acteurs : les rôles réels des étapes (et les applicatifs voisins quand ils agissent), sans doublon.
- Règles de gestion : celles de la fiche, celles des procédures qui portent sur {app} et les conditions des étapes.
  Une règle par énoncé. Pour chaque règle qui teste une saisie ou un montant, remplis condition (champ, opérateur,
  valeur, unité, effet, champ cible) : elle servira à animer le prototype. Sinon laisse condition vide.
- Modules : les domaines fonctionnels de l'applicatif (par exemple saisie des opérations, contrôle et validation,
  règlement, échanges) ; un module ne mélange pas deux domaines.
- Fonctions : ce que l'applicatif permet de faire. Chaque fonction liste dans etapes TOUTES les étapes qu'elle
  reprend. Toutes les étapes fournies doivent être reprises par au moins une fonction : si une étape ne relève
  d'aucune fonction, crée la fonction qui manque plutôt que de l'ignorer."""


def _consignes_passe2(app: str, ecrans: List[str]) -> str:
    liste = ", ".join(f"« {e} »" for e in ecrans) or "aucun"
    return f"""TÂCHE : le reste de la spécification de {app}, en cohérence avec les fonctions et règles déjà rédigées
(rappelées plus bas ; ne les modifie pas, cite-les par leurs identifiants).
- Contexte : l'organisation et l'objet du document, en quelques phrases ; objectifs métier.
- Périmètre : ce qui est inclus et exclu, hypothèses, contraintes (réglementaires, organisationnelles) des sources.
- Cas d'utilisation : un cas par objectif qu'un acteur atteint avec l'applicatif, tel que les étapes le montrent.
  Font des cas distincts : un acteur différent, un déclenchement différent (saisie par un agent, traitement
  automatique), une famille d'opérations différente, un traitement de suite (contrôle, validation, rejet, retour,
  correction, consultation). Ne regroupe pas tout dans un seul cas : autant de cas que les étapes en justifient,
  chacun rattaché à ses étapes sources. Déroulé nominal complet, autant d'étapes que nécessaire, chaque étape avec l'écran
  utilisé (nom exact) et l'étape source. Variantes et cas d'erreur avec leur condition.
- Écrans de la fiche : {liste}. Ne les redécris pas. Si des étapes se font sur un écran absent de cette liste,
  propose cet écran dans ecrans_proposes, avec ses champs et les étapes concernées.
- Échanges : avec les applicatifs des étapes juste avant et juste après ; format seulement s'il est dans les sources.
- Données : les entités manipulées et leurs attributs, avec les fonctions qui les utilisent.
- Exigences non fonctionnelles : celles que les sources justifient (durées, fréquences, indicateurs, contrôles),
  avec leur source ; les autres sont des propositions.
- Schémas, deux : un diagramme de séquence du flux principal (participants : acteurs, {app}, applicatifs voisins ;
  messages dans l'ordre) et un arbre de la décision principale (noeuds debut, action, decision, fin et liens
  libellés Oui / Non ou par cas). Libellés en français, avec accents.
- Glossaire : les termes métier et sigles employés."""


# ─── Appels ──────────────────────────────────────────────────────────────────

def _appel(prompt: str, schema: type, images: Optional[List[Any]] = None) -> BaseModel:
    contents: Any = [types.Part(text=prompt)] + list(images) if images else [prompt]
    resp = generate_content(task_name=TACHE, contents=contents, config=types.GenerateContentConfig(
        temperature=0.25, max_output_tokens=65536, response_mime_type="application/json", response_schema=schema))
    parsed = getattr(resp, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    return schema.model_validate(json.loads(resp.text))


async def _passe(nom: str, prompt: str, schema: type, images=None) -> BaseModel:
    for essai in (1, 2):
        try:
            return await asyncio.to_thread(_appel, prompt, schema, images)
        except Exception as exc:
            logger.warning(f"[redaction] {nom}, essai {essai} : {str(exc)[:200]}")
            if essai == 2:
                raise RuntimeError(f"La rédaction ({nom}) a échoué deux fois : {str(exc)[:160]}") from exc


# ─── Assemblage ──────────────────────────────────────────────────────────────

def _orig(v: str) -> str:
    return "proposé" if (v or "").lower().startswith("propos") else "source"


_PREFIXE_ECRAN = re.compile(r"^\s*[ée]cran\s+propos[ée]s?\s*[:\-–]\s*", re.I)


def _phrase(t: str) -> str:
    t = (t or "").strip()
    return t if not t or t[-1] in ".!?" else t + "."


def _variante(condition: str, actions: List[str]) -> str:
    """« Si le montant dépasse 100 000 MAD (RG003) : l'opérateur négocie le cours. Le gestionnaire le saisit. »"""
    c = re.sub(r"^\s*(si|lorsque|quand)\s+", "", (condition or "").strip(), flags=re.I).rstrip(" .;:")
    if len(c) > 1 and c[0].isupper() and c[1].islower():
        c = c[0].lower() + c[1:]
    return f"Si {c} : " + " ".join(_phrase(a) for a in actions if a and a.strip())


def _nom_ecran(nom: str) -> str:
    """L'origine d'un écran est portée à part : son nom ne garde pas un « Écran proposé : » ajouté par la rédaction."""
    return _PREFIXE_ECRAN.sub("", nom or "").strip()


def _assembler(faits: Faits, p1: Passe1, p2: Passe2, titre: str) -> SFDDocument:
    fonctions = {f.id: f for m in p1.modules for f in m.fonctions}
    par_regle: Dict[str, List[str]] = {}
    for f in fonctions.values():
        for r in f.regles:
            par_regle.setdefault(r, []).append(f.id)
    regles = [RegleGestion(id=r.id, description=r.enonce, type=r.nature, fonctions_concernees=par_regle.get(r.id, []),
                           sources=r.sources, origine=_orig(r.origine),
                           condition=ConditionRegle(**r.condition.model_dump()) if (r.condition.champ or r.condition.effet) else None)
              for r in p1.regles]
    modules = [Module(id=m.id, nom=m.nom, description=m.description, fonctions=[
        Fonction(id=f.id, nom=f.nom, priorite=f.priorite, description=f.description, donnees_entree=f.entrees,
                 donnees_sortie=f.sorties, regles_gestion_ids=f.regles, etapes_sources=f.etapes, origine=_orig(f.origine))
        for f in m.fonctions]) for m in p1.modules]

    # écrans : ceux de la fiche (complétés au contrôle), puis ceux que la rédaction propose
    ui = [InterfaceUI(id=f"IHM{i:03d}", nom_ecran=e.nom, description=e.description, origine="fiche")
          for i, e in enumerate(faits.ecrans, start=1)]
    fiche = {norm(e.nom) for e in faits.ecrans}
    for e in p2.ecrans_proposes:
        nom = _nom_ecran(e.nom)
        if not nom or norm(nom) in fiche:
            continue
        fiche.add(norm(nom))
        ui.append(InterfaceUI(id=f"IHM{len(ui) + 1:03d}", nom_ecran=nom, origine="proposé",
                              description=e.description + (f" Étapes : {', '.join(e.etapes)}." if e.etapes else ""),
                              elements=[ElementUI(nom=c.nom, type=c.type, obligatoire=c.obligatoire, description=c.description,
                                                  origine="proposé") for c in e.champs]))
    ext = [InterfaceExterne(id=f"INT{i:03d}", nom=x.applicatif, systeme_tiers=x.applicatif, format_echange=x.format or "À préciser",
                            description=x.description, sens=x.sens or "")
           for i, x in enumerate(p2.echanges, start=1)]

    cas = [CasUtilisation(id=c.id, nom=c.nom, acteur_principal=c.acteur, acteurs_secondaires=c.autres_acteurs,
                          preconditions=c.preconditions, postconditions=c.resultat,
                          flux_nominal=[FluxEtape(numero=e.numero, description=e.action, ecran=_nom_ecran(e.ecran), source=e.source) for e in c.etapes],
                          flux_alternatifs=[_variante(v.condition, v.actions) for v in c.variantes],
                          flux_erreur=[_variante(v.condition, v.actions) for v in c.erreurs]) for c in p2.cas]

    enf = ExigencesNF()
    cles = {"performance": "performance", "sécurité": "securite", "securite": "securite", "disponibilité": "disponibilite",
            "disponibilite": "disponibilite", "ergonomie": "ergonomie"}
    for x in p2.exigences:
        getattr(enf, cles.get(x.domaine.lower(), "maintenabilite")).append(x.enonce)

    schemas = []
    for i, s in enumerate(p2.schemas, start=1):
        schemas.append(SchemaConceptuel(id=f"SCH{i:03d}", titre=s.titre, type=s.type, description=s.description,
                                        participants=s.participants,
                                        messages=[MessageSequence(**m.model_dump()) for m in s.messages],
                                        noeuds=[NoeudSchema(**n.model_dump()) for n in s.noeuds],
                                        liens=[LienSchema(**l.model_dump()) for l in s.liens]))

    codes = {p.code: p for p in faits.procedures}
    matrice = []
    for f in fonctions.values():
        for ref in f.etapes:
            p = codes.get(ref.split("-")[0])
            if p:
                num = ref.split("-", 1)[1] if "-" in ref else ""
                lib = next((e.libelle for e in p.etapes if e.id == num), "")
                matrice.append(MatriceTracabilite(id_besoin_source=f"{p.titre}, étape {num}", description_besoin=lib,
                                                  fonctions_couvrant=[f.id]))

    return SFDDocument(
        meta=SFDMeta(nom_projet=titre, date=date.today().strftime("%d/%m/%Y")),
        contexte=Contexte(presentation_client=p2.contexte.organisation, contexte_projet=p2.contexte.contexte_projet,
                          objectifs_metier=p2.contexte.objectifs),
        perimetre=Perimetre(inclus=p2.perimetre.inclus, exclus=p2.perimetre.exclus, hypotheses=p2.perimetre.hypotheses,
                            contraintes_generales=p2.perimetre.contraintes),
        acteurs=[Acteur(**a.model_dump()) for a in p1.acteurs],
        cas_utilisation=cas, modules=modules, regles_gestion=regles,
        specifications_donnees=[SpecificationDonnee(entite=d.entite, description=d.description, attributs=d.attributs,
                                                    flux_associes=d.fonctions) for d in p2.donnees],
        interfaces=Interfaces(interfaces_ui=ui, interfaces_externes=ext),
        exigences_non_fonctionnelles=enf,
        exigences=[Exigence(domaine=x.domaine, enonce=x.enonce, source=x.source, origine=_orig(x.origine)) for x in p2.exigences],
        matrice_tracabilite=matrice, schemas_conceptuels=schemas,
        glossaire={t.terme: t.definition for t in p2.glossaire},
        sources=[SourceProcedure(code=p.code, titre=p.titre, ref=p.ref, workflow_id=p.id) for p in faits.procedures],
    )


def _resume_passe1(p1: Passe1) -> str:
    lignes = ["Acteurs : " + "; ".join(f"{a.id} {a.nom}" for a in p1.acteurs), "Règles :"]
    lignes += [f"- {r.id} {r.enonce}" for r in p1.regles]
    for m in p1.modules:
        lignes.append(f"{m.id} {m.nom}")
        lignes += [f"  - {f.id} {f.nom} (étapes {', '.join(f.etapes)})" for f in m.fonctions]
    return "\n".join(lignes)


async def rediger_applicatif(detail: Dict[str, Any], procedures: List[Dict[str, Any]], faits: Faits, titre: str,
                             instructions: str = "", complement: str = "", images: Optional[List[Any]] = None,
                             avancer: Callable[[str], None] = lambda _: None) -> SFDDocument:
    app = faits.applicatif
    contexte = build_tool_context(detail, procedures, codes=[f"P{i:02d}" for i in range(1, len(procedures) + 1)])
    if complement.strip():
        contexte += "\n━━━ SOURCES COMPLÉMENTAIRES ━━━\n" + complement.strip() + "\n"
    demande = f"\n━━━ DEMANDE PARTICULIÈRE ━━━\n{instructions.strip()}\n" if instructions.strip() else ""
    base = f"{METIER}\n\nTitre du document : {titre}\n{demande}\n━━━ FAITS ━━━\n{contexte}\n"

    avancer("Rédaction des fonctions et des règles de gestion")
    p1: Passe1 = await _passe("fonctions et règles", base + "\n" + _consignes_passe1(app), Passe1, images)
    avancer("Rédaction des cas d'utilisation, des échanges et des schémas")
    p2: Passe2 = await _passe("cas d'utilisation et schémas", base + "\n━━━ DÉJÀ RÉDIGÉ ━━━\n" + _resume_passe1(p1) + "\n\n"
                              + _consignes_passe2(app, [e.nom for e in faits.ecrans]), Passe2, images)
    avancer("Assemblage et contrôle")
    return _assembler(faits, p1, p2, titre)
