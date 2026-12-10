"""
Refus d'accès du backend : un code stable par cas, son statut HTTP et son texte.

Le corps d'un refus garde « detail » (le texte, lu tel quel par les écrans existants) et
ajoute « code », pour que l'interface choisisse son message sans dépendre du texte :
    {"detail": "Votre accès est en lecture seule.", "code": "lecture_seule"}

Ajouter un cas = ajouter une ligne ici (et un test dans tests/test_access_denials.py).
"""

from typing import Dict, Tuple

from fastapi import HTTPException
from fastapi.responses import JSONResponse

DENIALS: Dict[str, Tuple[int, str]] = {
    # 401 : il faut (re)se connecter
    "connexion_requise": (401, "Connexion requise."),
    "session_expiree": (401, "Session invalide ou expirée. Reconnectez-vous."),
    # 403 : le compte est connu, l'accès est refusé
    "pas_membre": (403, "Votre compte n'a pas encore accès à l'espace de l'organisation. "
                        "Un administrateur doit l'activer."),
    "compte_suspendu": (403, "Votre accès à l'espace de l'organisation est suspendu. "
                             "Contactez un administrateur."),
    "organisation_suspendue": (403, "L'espace de votre organisation est suspendu. Contactez processMate."),
    "lecture_seule": (403, "Votre accès est en lecture seule. Un administrateur de l'organisation "
                           "peut changer votre rôle."),
    "reserve_pilotage": (403, "Action réservée à un administrateur ou à un pilote."),
    "reserve_admin": (403, "Action réservée à l'administrateur de l'organisation."),
    "reserve_plateforme": (403, "Réservé à l'administration de processMate."),
    "ecriture_reservee": (403, "Vous ne pouvez enregistrer que les procédures dont vous êtes "
                               "responsable (R) ou approbateur (A). Le pilote de la campagne ou un "
                               "administrateur peut vous y désigner."),
    "proposition_reservee": (403, "Votre rôle ne permet pas de proposer une procédure."),
}


def body(code: str) -> Dict[str, str]:
    return {"detail": DENIALS[code][1], "code": code}


def status(code: str) -> int:
    return DENIALS[code][0]


def response(code: str) -> JSONResponse:
    return JSONResponse(status_code=status(code), content=body(code))


class AccessDenied(HTTPException):
    """HTTPException qui porte un code de refus ; main.py ajoute le code au corps."""

    def __init__(self, code: str):
        super().__init__(status(code), DENIALS[code][1])
        self.code = code
