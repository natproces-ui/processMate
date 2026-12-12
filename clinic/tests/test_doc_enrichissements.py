"""Export de la fiche Word : des procédures enregistrées rangent l'identifiant de l'étape sous « id » au lieu de
« id_tache » ; l'export doit les accepter au lieu d'échouer."""
import unittest

from routers.doc_router import GenerateDocumentRequest


class EnrichissementsAnciensTest(unittest.TestCase):
    def test_id_au_lieu_de_id_tache(self):
        req = GenerateDocumentRequest(
            metadata={"nom": "Procédure"},
            workflow=[{"id": "1", "étape": "Début", "typeBpmn": "StartEvent"}],
            enrichments={"1": {"id": "1", "descriptif": "Texte", "kpi": None},
                         "2": {"descriptif": "Sans identifiant"}},
        )
        self.assertEqual(req.enrichments["1"].id_tache, "1")
        self.assertEqual(req.enrichments["1"].kpi, "")
        self.assertEqual(req.enrichments["2"].id_tache, "2")


if __name__ == "__main__":
    unittest.main()
