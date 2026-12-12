"""Références aux applicatifs dans les procédures.

Une étape désigne son applicatif par son nom (`outil` dans workflow_json, `applicatif` dans
enrichments_json, forme `Tool_…` du logigramme dans `__bpmn_xml__`). Renommer ou fusionner un
applicatif du référentiel doit donc réécrire ce nom partout, sans quoi l'étape perd son lien
avec l'applicatif (et avec ses écrans).
"""
import html
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


def norm(name: Optional[str]) -> str:
    """Nom comparable : sans majuscules ni espaces en trop (« Share  point » = « share point »)."""
    return " ".join((name or "").split()).casefold()


# Une étape peut citer plusieurs applicatifs dans « outil » (« DOCFLOW, E-trade », « TI+/Swift Alliance ») :
# procédures antérieures au référentiel, ou import. Certains noms du référentiel contiennent eux-mêmes un « / »
# (« Outil gel des avoirs / PPE ») : la valeur entière est essayée d'abord, les morceaux ensuite.
_SPLIT = re.compile(r"(\s*[,;/]\s*|\s+\+\s+)")


def _parts(value: str) -> List[str]:
    """Morceaux et séparateurs, en alternance (morceau, séparateur, morceau…)."""
    return _SPLIT.split(value)


def mentions(value: Optional[str], olds: Set[str]) -> bool:
    """La valeur « outil » cite-t-elle l'un des applicatifs (noms normalisés) ?"""
    if not value:
        return False
    if norm(value) in olds:
        return True
    return any(norm(p) in olds for p in _parts(value)[::2])


def rename_value(value: str, olds: Set[str], new: str) -> str:
    """Remplace l'applicatif dans la valeur, en gardant les autres et leurs séparateurs ; sans doublon."""
    if norm(value) in olds:
        return new
    bits = _parts(value)
    names = [new if norm(b) in olds else b for b in bits[::2]]
    out, seen = [], set()
    for i, n in enumerate(names):
        if norm(n) in seen:
            continue
        seen.add(norm(n))
        if out:
            out.append(bits[2 * i - 1])
        out.append(n)
    return "".join(out)


_TOOL_TAG = re.compile(r"<(?:bpmn:)?serviceTask\b[^>]*>")
_NAME_ATTR = re.compile(r'\bname="([^"]*)"')


def rename_in_xml(xml: str, olds: Set[str], new: str) -> str:
    """Renomme les formes d'applicatif (id Tool_…) du logigramme dont le nom est dans `olds`."""
    def tag(m: "re.Match[str]") -> str:
        t = m.group(0)
        if 'id="Tool_' not in t:
            return t
        def attr(a: "re.Match[str]") -> str:
            old = html.unescape(a.group(1))
            return f'name="{html.escape(rename_value(old, olds, new), quote=True)}"' if mentions(old, olds) else a.group(0)
        return _NAME_ATTR.sub(attr, t, count=1)
    return _TOOL_TAG.sub(tag, xml)


def rename_in_procedure(workflow: Any, enrichments: Any, olds: Iterable[str], new: str) -> Tuple[Any, Any, bool]:
    """Réécrit le nom de l'applicatif dans une procédure. Renvoie (workflow, enrichments, modifiée)."""
    olds = {norm(o) for o in olds}
    changed = False
    rows = []
    for row in workflow or []:
        if isinstance(row, dict) and mentions(row.get("outil"), olds):
            value = rename_value(row["outil"], olds, new)
            if value != row["outil"]:
                row = {**row, "outil": value}
                changed = True
        rows.append(row)
    enr: Dict[str, Any] = dict(enrichments or {})
    for key, value in list(enr.items()):
        if key == "__bpmn_xml__" and isinstance(value, str):
            xml = rename_in_xml(value, olds, new)
            if xml != value:
                enr[key] = xml
                changed = True
        elif isinstance(value, dict) and mentions(value.get("applicatif"), olds):
            renamed = rename_value(value["applicatif"], olds, new)
            if renamed != value["applicatif"]:
                enr[key] = {**value, "applicatif": renamed}
                changed = True
    return rows, enr, changed


def steps_using(workflow: Any, name: str) -> List[Dict[str, str]]:
    """Étapes d'une procédure qui utilisent l'applicatif."""
    olds = {norm(name)}
    return [{"id": str(r.get("id")), "name": r.get("étape") or ""}
            for r in workflow or [] if isinstance(r, dict) and mentions(r.get("outil"), olds)]


def rename_everywhere(db, olds: Iterable[str], new: str) -> int:
    """Réécrit le nom dans toutes les procédures (toutes leurs lignes : AS IS, TO BE, versions).
    Renvoie le nombre de procédures modifiées."""
    olds = list(olds)
    sessions: Set[str] = set()
    rows = db.table("workflows").select("id, session_id, workflow_json, enrichments_json").execute().data or []
    for wf in rows:
        workflow, enrichments, changed = rename_in_procedure(wf.get("workflow_json"), wf.get("enrichments_json"), olds, new)
        if changed:
            db.table("workflows").update({"workflow_json": workflow, "enrichments_json": enrichments}).eq("id", wf["id"]).execute()
            sessions.add(wf.get("session_id") or wf["id"])
    return len(sessions)


def spelling_key(name: Optional[str]) -> str:
    """Même outil, autre écriture : sans accents, majuscules, espaces ni ponctuation, « @ » lu « a »
    (« NOV@BANK » = « Nova bank », « Swift Aliance » ≠ « Swift Alliance »). Sert à proposer, jamais à unifier d'office."""
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower().replace("@", "a")
    return re.sub(r"[^a-z0-9+]", "", s)


def names_in(value: Optional[str], referential: Set[str]) -> List[str]:
    """Les applicatifs cités par une valeur « outil » (noms du référentiel normalisés : valeur entière d'abord)."""
    v = (value or "").strip()
    if not v:
        return []
    if norm(v) in referential:
        return [v]
    return [p.strip() for p in _parts(v)[::2] if p.strip()]
