"""Préférences d'interface d'un compte, gardées côté serveur pour être les mêmes d'un poste à l'autre.

Table user_preferences (database/preferences_interface.sql). Tant qu'elle n'est pas installée, lecture et écriture
le disent (available=False) : l'interface garde alors ses préférences dans le navigateur, comme avant.
"""
import logging
from datetime import datetime, timezone
from typing import List, Optional

logger = logging.getLogger(__name__)

#: pages que la barre latérale sait épingler (clés d'AppShell.ORG_PAGES)
PAGES = {"tab:procedures", "tab:campagnes", "tab:analyser", "tab:workspace", "equipe",
         "tab:specifications", "tab:tableau-de-bord", "stt", "tab:settings"}


def _db():
    from database.supabase_client import get_supabase
    return get_supabase()


def get_pins(user_id: str) -> dict:
    """{"available": bool, "sidebar_pins": liste ou None (jamais choisies : celles du rôle)}"""
    try:
        rows = _db().table("user_preferences").select("sidebar_pins").eq("user_id", user_id).limit(1).execute().data
    except Exception as e:  # table pas encore installée
        logger.info("préférences indisponibles : %s", e)
        return {"available": False, "sidebar_pins": None}
    pins = rows[0].get("sidebar_pins") if rows else None
    return {"available": True, "sidebar_pins": [p for p in pins if p in PAGES] if isinstance(pins, list) else None}


def set_pins(user_id: str, pins: Optional[List[str]]) -> dict:
    """Enregistre les épingles (None : revenir à celles du rôle). Les clés inconnues sont ignorées."""
    clean = None if pins is None else list(dict.fromkeys(p for p in pins if p in PAGES))
    try:
        _db().table("user_preferences").upsert(
            {"user_id": user_id, "sidebar_pins": clean, "updated_at": datetime.now(timezone.utc).isoformat()},
            on_conflict="user_id").execute()
    except Exception as e:
        logger.info("préférences indisponibles : %s", e)
        return {"available": False, "sidebar_pins": clean}
    return {"available": True, "sidebar_pins": clean}
