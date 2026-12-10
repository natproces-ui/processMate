"""Refus d'accès : un code stable par cas (manager/access_denials.py), à côté du texte."""
import asyncio
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from manager import access_control as ac, access_denials as ad, auth, save_targets as st  # noqa: E402
from manager.auth import AuthUser  # noqa: E402

ALICE = AuthUser(id="u-alice", email="alice@example.com", email_confirmed=True)


def profile(role="contributor", status="active", org_statut=None):
    p = {"id": "u-alice", "email": "alice@example.com", "global_role": role, "status": status}
    if org_statut:
        p.update(organisation_id="org-1", organisation_statut=org_statut)
    return p


class DecideCodesTest(unittest.TestCase):
    """decide() rend (statut, code) ; le texte vient du code."""

    def code(self, method, path, user=ALICE, prof=None, platform=False):
        denial = ac.decide(method, path, user, lambda u: prof, platform_loader=lambda u: platform)
        if denial:
            self.assertEqual(denial[0], ad.status(denial[1]))
        return denial and denial[1]

    def test_connexion_requise(self):
        self.assertEqual(self.code("GET", "/api/conversations", user=None), "connexion_requise")

    def test_pas_membre_sans_profil_ou_invite(self):
        self.assertEqual(self.code("GET", "/api/campaigns", prof=None), "pas_membre")
        self.assertEqual(self.code("GET", "/api/campaigns", prof=profile(status="invited")), "pas_membre")

    def test_compte_suspendu(self):
        self.assertEqual(self.code("GET", "/api/campaigns", prof=profile(status="suspended")), "compte_suspendu")

    def test_organisation_suspendue(self):
        self.assertEqual(self.code("GET", "/api/campaigns", prof=profile(org_statut="suspendue")), "organisation_suspendue")

    def test_reserve_pilotage(self):
        self.assertEqual(self.code("POST", "/api/campaigns", prof=profile("contributor")), "reserve_pilotage")

    def test_reserve_admin(self):
        self.assertEqual(self.code("PATCH", "/api/orchestration/users/x", prof=profile("process_owner")), "reserve_admin")

    def test_lecture_seule(self):
        self.assertEqual(self.code("PATCH", "/api/orchestration/procedures/p1", prof=profile("viewer")), "lecture_seule")

    def test_reserve_plateforme(self):
        self.assertEqual(self.code("GET", "/api/plateforme/organisations"), "reserve_plateforme")
        self.assertIsNone(self.code("GET", "/api/plateforme/organisations", platform=True))


class ResponseBodyTest(unittest.TestCase):
    """Le corps garde « detail » (texte lu par les écrans) et ajoute « code »."""

    def setUp(self):
        auth._cache.clear()
        ac.forget_profile()
        self.client = TestClient(main.app)

    def test_middleware_pas_membre(self):
        with mock.patch.dict(os.environ, {"AUTH_MODE": "enforce"}), \
                mock.patch.object(ac, "_verify", return_value=ALICE), \
                mock.patch.object(ac, "_load_profile", return_value=None):
            r = self.client.get("/api/campaigns", headers={"Authorization": "Bearer t"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json(), ad.body("pas_membre"))

    def test_middleware_session_expiree(self):
        with mock.patch.dict(os.environ, {"AUTH_MODE": "enforce"}), mock.patch.object(ac, "_verify", return_value=None):
            r = self.client.get("/api/conversations", headers={"Authorization": "Bearer faux"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["code"], "session_expiree")

    def test_middleware_connexion_requise(self):
        with mock.patch.dict(os.environ, {"AUTH_MODE": "enforce"}):
            r = self.client.get("/api/orchestration/procedures")
        self.assertEqual((r.status_code, r.json()["code"]), (401, "connexion_requise"))

    def test_handler_of_router_refusals(self):
        """Un AccessDenied levé dans un routeur sort avec son code (exception_handler de main.py)."""
        for code in ("reserve_admin", "reserve_pilotage", "proposition_reservee", "ecriture_reservee"):
            r = asyncio.run(main.access_denied(None, ad.AccessDenied(code)))
            self.assertEqual(r.status_code, 403)
            self.assertIn(f'"code":"{code}"', r.body.decode())

    def test_ecriture_reservee(self):
        req = SimpleNamespace(headers={"authorization": "Bearer t"}, state=SimpleNamespace(user=ALICE))
        with mock.patch.dict(os.environ, {"AUTH_MODE": "enforce"}), \
                mock.patch.object(ac, "profile_for", return_value=profile("contributor")), \
                mock.patch.object(st, "my_write_procedures", return_value=set()):
            with self.assertRaises(ad.AccessDenied) as ctx:
                st.enforce_write(req, "p1")
        self.assertEqual((ctx.exception.status_code, ctx.exception.code), (403, "ecriture_reservee"))

    def test_every_code_has_a_text(self):
        for code, (status, text) in ad.DENIALS.items():
            self.assertIn(status, (401, 403), code)
            self.assertTrue(text.endswith("."), code)


if __name__ == "__main__":
    unittest.main()
