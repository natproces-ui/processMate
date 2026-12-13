"""
suivi.py : une spécification d'applicatif dans la durée.

- Fraîcheur : ce qui a changé dans la fiche de l'applicatif et dans les procédures depuis la génération
  (fiche ou écran modifiés, éléments ajoutés, procédures modifiées, nouvelles ou qui ne l'utilisent plus).
- Rattachements : les cas d'utilisation nomment, pour chaque étape reprise (« P17-22 »), l'écran de la fiche
  où elle se fait ; ces liens sont proposés pour être enregistrés dans les procédures (enrichissement « ecrans »
  de l'étape), après validation par l'utilisateur. Seuls des écrans de la fiche sont proposés, jamais un écran
  proposé par la spécification.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from manager.tool_references import norm

from .schema import SFDDocument
from .sources import Faits


def _date(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _jour(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%d/%m/%Y")


def _pl(n: int, mot: str) -> str:
    return f"{n} {mot}{'s' if n > 1 else ''}"


def fraicheur(depuis: Any, detail: Dict[str, Any], procedures: List[Dict[str, Any]], ids_specification: List[str]) -> Dict:
    """depuis : date de génération ; detail : fiche (GET /api/tools/{id}) ; procedures : celles qui utilisent
    l'applicatif aujourd'hui ; ids_specification : celles dont la spécification est partie."""
    t0 = _date(depuis)
    if t0 is None:
        return {"a_jour": True, "changements": []}
    ch: List[str] = []
    nom = (detail.get("tool") or {}).get("name") or "l'applicatif"
    d = _date((detail.get("tool") or {}).get("updated_at"))
    if d and d > t0:
        ch.append(f"La fiche de {nom} a été modifiée le {_jour(d)}.")
    ecrans = [s for s in detail.get("screens") or [] if (_date(s.get("updated_at")) or _date(s.get("created_at")) or t0) > t0]
    nouveaux = [s for s in ecrans if (_date(s.get("created_at")) or t0) > t0]
    if nouveaux:
        ch.append(f"{_pl(len(nouveaux), 'écran')} ajouté{'s' if len(nouveaux) > 1 else ''} à la fiche : " + ", ".join(s.get("name", "") for s in nouveaux) + ".")
    modifies = [s for s in ecrans if s not in nouveaux]
    if modifies:
        ch.append(f"{_pl(len(modifies), 'écran')} modifié{'s' if len(modifies) > 1 else ''} : " + ", ".join(s.get("name", "") for s in modifies) + ".")
    ajouts = sum(1 for s in detail.get("screens") or [] for f in s.get("fields") or [] if (_date(f.get("created_at")) or t0) > t0)
    ajouts += sum(1 for k in ("codes", "business_rules", "data_entities") for x in detail.get(k) or [] if (_date(x.get("created_at")) or t0) > t0)
    if ajouts:
        ch.append(f"{_pl(ajouts, 'élément')} ajouté{'s' if ajouts > 1 else ''} à la fiche (champs, codes, règles ou données).")

    avant = set(str(i) for i in ids_specification or [])
    maintenant = {str(p.get("id")): p for p in procedures}
    titre = lambda p: (p.get("procedure_metadata_json") or {}).get("nom") or p.get("title") or "Procédure sans titre"
    modifiees = [titre(p) for i, p in maintenant.items() if i in avant
                 and (_date((p.get("procedure_metadata_json") or {}).get("last_modified_at")) or t0) > t0]
    entrees = [titre(p) for i, p in maintenant.items() if i not in avant]
    sorties = len([i for i in avant if i not in maintenant])
    if modifiees:
        ch.append(f"{_pl(len(modifiees), 'procédure')} modifiée{'s' if len(modifiees) > 1 else ''} depuis : " + ", ".join(modifiees[:6])
                  + (" et d'autres." if len(modifiees) > 6 else "."))
    if entrees:
        ch.append(f"{_pl(len(entrees), 'procédure')} utilise{'nt' if len(entrees) > 1 else ''} désormais {nom} : " + ", ".join(entrees[:6])
                  + (" et d'autres." if len(entrees) > 6 else "."))
    if sorties:
        ch.append(f"{_pl(sorties, 'procédure')} de la spécification n'utilise{'nt' if sorties > 1 else ''} plus {nom} ou n'existe{'nt' if sorties > 1 else ''} plus.")
    return {"a_jour": not ch, "changements": ch, "depuis": _jour(t0)}


def rattachements(sfd: SFDDocument, faits: Faits) -> List[Dict]:
    """Liens étape ↔ écran de la fiche que la spécification établit et que les procédures n'ont pas encore."""
    # codes figés à la génération : retrouvés par l'identifiant de procédure (l'ordre a pu changer depuis)
    par_id = {p.id: p for p in faits.procedures}
    par_code = {s.code: par_id.get(s.workflow_id) for s in sfd.sources if s.workflow_id}
    ecrans = {norm(e.nom): e for e in faits.ecrans if e.id}
    vus, out = set(), []
    for uc in sfd.cas_utilisation:
        for st in uc.flux_nominal:
            if not st.ecran or not st.source:
                continue
            e = ecrans.get(norm(st.ecran))
            for ref in [r.strip() for r in st.source.replace(";", ",").split(",") if r.strip()]:
                code, _, num = ref.partition("-")
                p = par_code.get(code)
                if not e or not p:
                    continue
                etape = next((x for x in p.etapes if x.id == num), None)
                if not etape or e.id in etape.ecrans or (p.id, num, e.id) in vus:
                    continue
                vus.add((p.id, num, e.id))
                out.append({"workflow_id": p.id, "procedure": p.titre, "ref": p.ref, "code": code, "etape_id": num,
                            "etape": etape.libelle, "ecran_id": e.id, "ecran": e.nom, "cas": f"{uc.id} {uc.nom}"})
    return out


def appliquer_rattachements(enrichments: Dict[str, Any], liens: List[Dict]) -> Dict[str, Any]:
    """Ajoute les écrans aux étapes (jamais de retrait) ; renvoie de nouveaux enrichissements."""
    enr = dict(enrichments or {})
    for l in liens:
        cle = str(l["etape_id"])
        e = dict(enr.get(cle) or {})
        ids = [str(i) for i in e.get("ecrans") or []]
        if str(l["ecran_id"]) not in ids:
            ids.append(str(l["ecran_id"]))
        e["ecrans"] = ids
        enr[cle] = e
    return enr
