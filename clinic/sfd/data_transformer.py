"""
data_transformer.py — Transforme les procédures ProcessMate en contexte textuel pour Gemini.

Extrait uniquement la substance métier :
  - workflow_json      : étapes BPMN (flux, acteurs, conditions, outils)
  - enrichments_json   : descriptif, applicatif, déclencheur, durée, KPI
  - procedure_metadata_json : nom, objet, périmètre, règles de gestion, définitions, abréviations

N'inclut PAS : RACI, lifecycle_stages, campagnes, remarques internes.
"""

from typing import List, Dict, Any, Optional


def build_sfd_context(
    procedures: List[Dict[str, Any]],
    scope_type: str,
    scope_name: str,
    scope_description: str = "",
    additional_sources: str = "",
) -> str:
    """
    Construit le bloc de contexte textuel structuré à injecter dans le prompt Gemini.

    Args:
        procedures:        Liste de workflow rows depuis Supabase (workflow_json, enrichments_json, procedure_metadata_json)
        scope_type:        'theme' | 'category' | 'subcategory' | 'procedures'
        scope_name:        Nom affiché du scope (ex: "Credoc Import")
        scope_description: Description du nœud taxonomique (optionnel)

    Returns:
        Bloc de texte structuré prêt pour le prompt.
    """
    scope_label = {
        "theme":       "Thème",
        "category":    "Catégorie",
        "subcategory": "Sous-catégorie",
        "procedures":  "Sélection de procédures",
    }.get(scope_type, scope_type.capitalize())

    lines: List[str] = [
        f"━━━ PÉRIMÈTRE DE GÉNÉRATION ━━━",
        f"Type de périmètre : {scope_label}",
        f"Nom : {scope_name}",
    ]
    if scope_description:
        lines.append(f"Description : {scope_description}")
    lines.append(f"Nombre de procédures : {len(procedures)}")
    lines.append("")

    for idx, proc in enumerate(procedures, start=1):
        meta       = proc.get("procedure_metadata_json") or {}
        workflow   = proc.get("workflow_json") or []
        enrichments = proc.get("enrichments_json") or {}

        nom       = meta.get("nom") or proc.get("title") or f"Procédure {idx}"
        ref       = meta.get("ref", "")
        objet     = meta.get("objet", "")
        perimetre = meta.get("perimetre") or meta.get("perimeter") or ""
        direction = meta.get("direction") or meta.get("pole") or meta.get("category") or ""
        rg_raw = meta.get("regles_gestion") or []
        if isinstance(rg_raw, str):
            regles_gestion = [r.strip() for r in rg_raw.split("\n") if r.strip()]
        else:
            regles_gestion = rg_raw
        abbreviations       = meta.get("abbreviations") or []
        definitions         = meta.get("definitions") or []
        resp_internes       = meta.get("responsabilites_internes") or []
        resp_externes       = meta.get("responsabilites_externes") or []

        lines.append(f"━━━ PROCÉDURE {idx}/{len(procedures)} : {nom} ━━━")
        if ref:
            lines.append(f"Référence : {ref}")
        if direction:
            lines.append(f"Direction / Pôle : {direction}")
        if objet:
            lines.append(f"Objet : {objet}")
        if perimetre:
            lines.append(f"Périmètre : {perimetre}")

        # ── Règles de gestion ────────────────────────────────────────────────
        if regles_gestion:
            lines.append("")
            lines.append("── Règles de gestion ──")
            for i, rg in enumerate(regles_gestion, start=1):
                rg_text = rg if isinstance(rg, str) else rg.get("description", str(rg))
                lines.append(f"{i}. {rg_text}")

        # ── Responsabilités / Acteurs ────────────────────────────────────────
        actors_seen: set = set()
        actor_lines: List[str] = []

        # Extraire acteurs depuis le workflow
        for step in workflow:
            acteur = step.get("acteur", "").strip()
            dept   = step.get("département", "").strip()
            type_a = step.get("typeActeur", "interne").strip().lower()
            if acteur and acteur not in actors_seen:
                actors_seen.add(acteur)
                label = f"{acteur}"
                if dept:
                    label += f" ({dept})"
                label += f" — {type_a}"
                actor_lines.append(label)

        # Ajouter responsabilités explicites
        for r in resp_internes:
            r_text = r if isinstance(r, str) else r.get("nom", str(r))
            if r_text and r_text not in actors_seen:
                actors_seen.add(r_text)
                actor_lines.append(f"{r_text} — interne")
        for r in resp_externes:
            r_text = r if isinstance(r, str) else r.get("nom", str(r))
            if r_text and r_text not in actors_seen:
                actors_seen.add(r_text)
                actor_lines.append(f"{r_text} — externe")

        if actor_lines:
            lines.append("")
            lines.append("── Acteurs identifiés ──")
            for a in actor_lines:
                lines.append(f"- {a}")

        # ── Workflow (étapes BPMN) ───────────────────────────────────────────
        if workflow:
            lines.append("")
            lines.append(f"── Workflow ({len(workflow)} étapes) ──")
            for step_idx, step in enumerate(workflow, start=1):
                step_id    = step.get("id", f"S{step_idx:02d}")
                etape      = step.get("étape") or step.get("etape", f"Étape {step_idx}")
                type_bpmn  = step.get("typeBpmn", "Task")
                dept       = step.get("département", "")
                acteur     = step.get("acteur", "")
                condition  = step.get("condition", "")
                outil      = step.get("outil", "")
                outputs    = step.get("outputs") or []

                step_line = f"{step_idx:02d}. [{type_bpmn}] {etape}"
                if dept or acteur:
                    parts = []
                    if dept:
                        parts.append(f"Département: {dept}")
                    if acteur:
                        parts.append(f"Acteur: {acteur}")
                    step_line += f" — {', '.join(parts)}"
                lines.append(step_line)

                if condition:
                    lines.append(f"    Condition: {condition}")
                if outil:
                    lines.append(f"    Outil/Système: {outil}")

                # Enrichissement de l'étape
                enrich = enrichments.get(step_id) or {}
                if enrich:
                    if enrich.get("descriptif"):
                        lines.append(f"    → Descriptif: {enrich['descriptif']}")
                    if enrich.get("applicatif"):
                        lines.append(f"    → Applicatif: {enrich['applicatif']}")
                    if enrich.get("declencheur"):
                        lines.append(f"    → Déclencheur: {enrich['declencheur']}")
                    if enrich.get("duree_estimee"):
                        lines.append(f"    → Durée estimée: {enrich['duree_estimee']}")
                    if enrich.get("frequence"):
                        lines.append(f"    → Fréquence: {enrich['frequence']}")
                    if enrich.get("kpi"):
                        lines.append(f"    → KPI: {enrich['kpi']}")

                # Sorties (transitions)
                if outputs:
                    for out in outputs:
                        if isinstance(out, dict):
                            target = out.get("targetId", "")
                            label  = out.get("label", "")
                            if label:
                                lines.append(f"    → [{label}] → {target}")
                            else:
                                lines.append(f"    → {target}")

        # ── Abréviations et définitions ──────────────────────────────────────
        if abbreviations:
            lines.append("")
            lines.append("── Abréviations ──")
            for abbr in abbreviations:
                if isinstance(abbr, dict):
                    lines.append(f"{abbr.get('abr', abbr.get('terme', ''))} : {abbr.get('def', abbr.get('definition', ''))}")
                elif isinstance(abbr, str):
                    lines.append(abbr)

        if definitions:
            lines.append("")
            lines.append("── Définitions ──")
            for defn in definitions:
                if isinstance(defn, dict):
                    lines.append(f"{defn.get('terme', '')} : {defn.get('definition', defn.get('def', ''))}")
                elif isinstance(defn, str):
                    lines.append(defn)

        lines.append("")

    if additional_sources and additional_sources.strip():
        lines.append("━━━ SOURCES COMPLÉMENTAIRES ━━━")
        lines.append(additional_sources.strip())
        lines.append("")

    return "\n".join(lines)


# ─── PÉRIMÈTRE « APPLICATIF » ────────────────────────────────────────────────

def _step_label(step: Dict[str, Any]) -> str:
    return str(step.get("étape") or step.get("etape") or step.get("id") or "")


def build_tool_context(tool_detail: Dict[str, Any], procedures: List[Dict[str, Any]], codes: Optional[List[str]] = None) -> str:
    """Contexte d'une spécification par applicatif : sa fiche (identité, écrans, codes, règles, données) puis,
    procédure par procédure, les étapes réalisées avec lui et les applicatifs juste avant et juste après.

    tool_detail : réponse de GET /api/tools/{id} (tool, screens avec fields, codes, business_rules, data_entities)
    procedures  : lignes workflows (title, workflow_json, enrichments_json, procedure_metadata_json) qui l'utilisent
    """
    from manager.tool_references import mentions, norm

    tool = tool_detail.get("tool") or {}
    name = tool.get("name") or "Applicatif"
    olds = {norm(name)}
    screens = tool_detail.get("screens") or []
    screen_names = {str(s.get("id")): s.get("name") or "" for s in screens}

    lines: List[str] = ["━━━ APPLICATIF SPÉCIFIÉ ━━━", f"Nom : {name}"]
    for label, key in (("Rôle", "description"), ("Éditeur", "vendor"), ("Responsable métier", "business_owner"),
                       ("Responsable IT", "it_owner"), ("Cycle de vie", "lifecycle"), ("Criticité", "criticality")):
        if tool.get(key):
            lines.append(f"{label} : {tool[key]}")
    lines.append(f"Procédures qui l'utilisent : {len(procedures)}")
    lines.append("")

    if screens:
        lines.append(f"── Écrans connus ({len(screens)}) ──")
        for s in screens:
            lines.append(f"- {s.get('name')}" + (f" : {s['description']}" if s.get("description") else ""))
            for f in s.get("fields") or []:
                bits = [f.get("field_type") or "", "obligatoire" if f.get("required") else "",
                        f"ex. {f['example_value']}" if f.get("example_value") else ""]
                extra = ", ".join(b for b in bits if b)
                lines.append(f"    · champ {f.get('field_name') or f.get('name')}" + (f" ({extra})" if extra else ""))
        lines.append("")
    for title, key, kind, label in (("Codes et paramètres", "codes", "code_type", "code"),
                                    ("Règles propres à l'applicatif", "business_rules", "rule_type", "rule"),
                                    ("Données manipulées", "data_entities", "nature", "name")):
        items = tool_detail.get(key) or []
        if items:
            lines.append(f"── {title} ({len(items)}) ──")
            for it in items:
                lines.append(f"- [{it.get(kind) or ''}] {it.get(label)}" + (f" : {it['description']}" if it.get("description") else ""))
            lines.append("")

    for idx, proc in enumerate(procedures, start=1):
        meta = proc.get("procedure_metadata_json") or {}
        workflow = [s for s in (proc.get("workflow_json") or []) if isinstance(s, dict)]
        enrichments = proc.get("enrichments_json") or {}
        by_id = {str(s.get("id")): s for s in workflow}
        preds: Dict[str, List[Dict[str, Any]]] = {}
        for s in workflow:
            for o in s.get("outputs") or []:
                if isinstance(o, dict) and o.get("targetId"):
                    preds.setdefault(str(o["targetId"]), []).append(s)

        titre = meta.get("nom") or proc.get("title") or f"Procédure {idx}"
        code = codes[idx - 1] if codes else ""
        lines.append(f"━━━ {code + ' ' if code else ''}PROCÉDURE « {titre} »" + (f" (réf. {meta['ref']})" if meta.get("ref") else "") + " ━━━")
        if meta.get("objet"):
            lines.append(f"Objet : {meta['objet']}")
        rg = meta.get("regles_gestion") or []
        if isinstance(rg, str):
            rg = [r.strip() for r in rg.split("\n") if r.strip()]
        citing = [r if isinstance(r, str) else r.get("description", str(r)) for r in rg]
        citing = [r for r in citing if norm(name) in norm(r)]
        if citing:
            lines.append("Règles de gestion de la procédure qui citent l'applicatif :")
            lines += [f"  - {r}" for r in citing]

        lines.append(f"Étapes réalisées avec {name} :")
        for s in workflow:
            if not mentions(s.get("outil"), olds):
                continue
            sid = str(s.get("id"))
            e = enrichments.get(sid) or {}
            who = s.get("acteur") or ""
            if s.get("département") and norm(s["département"]) not in norm(who):
                who = f"{who} ({s['département']})" if who else s["département"]
            lines.append(f"  {code + '-' if code else ''}{sid}. {_step_label(s)} [acteur : {who or 'non précisé'}]")
            if s.get("outil") and norm(s["outil"]) != norm(name):
                lines.append(f"      Applicatifs de l'étape : {s['outil']}")
            if s.get("condition"):
                lines.append(f"      Condition : {s['condition']}")
            for k, lab in (("descriptif", "Description"), ("declencheur", "Déclencheur"), ("duree_estimee", "Durée"),
                           ("frequence", "Fréquence"), ("kpi", "Indicateur")):
                if e.get(k):
                    lines.append(f"      {lab} : {e[k]}")
            ecr = [screen_names.get(str(i)) for i in (e.get("ecrans") or []) if screen_names.get(str(i))]
            if ecr:
                lines.append(f"      Écrans utilisés : {', '.join(ecr)}")
            before = [p for p in preds.get(sid, []) if not mentions(p.get("outil"), olds)]
            after = [by_id[str(o['targetId'])] for o in s.get("outputs") or []
                     if isinstance(o, dict) and str(o.get("targetId")) in by_id and not mentions(by_id[str(o['targetId'])].get("outil"), olds)]
            for lab, group in (("Juste avant", before), ("Juste après", after)):
                for p in group:
                    lines.append(f"      {lab} : {p.get('id')}. {_step_label(p)}" + (f" (dans {p['outil']})" if p.get("outil") else " (sans applicatif)"))
        lines.append("")

    return "\n".join(lines)
