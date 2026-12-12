"""Rapports Word (projet, portefeuille, corrections) : construits sur la charte commune, sans appel à l'IA."""
import io
import unittest

from docx import Document

from routers import corrections_router as cr
from routers import reports_router as rr


def _text(data: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)


class RapportsWordTest(unittest.TestCase):
    def test_rapport_projet(self):
        campaign = {"title": "Projet test", "status": "active", "start_date": "2026-09-01", "end_date": "2027-01-31",
                    "procedures": [{"procedure_ref": "P-01", "procedure_nom": "Ouvrir un compte", "status": "in_progress",
                                    "responsible_name": "—", "lifecycle": {"stages_done": 2, "stages_total": 6}}],
                    "stats": {"total": 1, "done": 0, "in_progress": 1, "pending": 0, "progress_pct": 0}}
        narrative = {"diagnostic": "attention", "resume_executif": "Résumé.", "points_blocage": [],
                     "recommandations": [{"priorite": "haute", "action": "Agir", "description": "Détail", "responsable": "Chef"}],
                     "decisions_attendues": [{"decision": "Nommer un responsable pour P-01 ?", "pourquoi": "Sans lui, rien n'avance.", "echeance": ""}],
                     "risques": [{"risque": "Retard", "impact": "Échéance manquée", "parade": "Renfort", "responsable": "Chef de projet"}],
                     "conclusion": "Fin."}
        text = _text(rr._build_docx(campaign, narrative))
        for part in ("Rapport de projet", "État du projet : Attention requise", "Décisions attendues", "Principaux risques",
                     "1. Avancement", "2. Procédures du projet", "3. Points de blocage", "4. Recommandations", "5. Conclusion"):
            self.assertIn(part, text)
        self.assertNotIn("Sommaire", text)
        # la synthèse tient en première page : les parties numérotées commencent après un saut de page
        self.assertLess(text.index("Principaux risques"), text.index("1. Avancement"))
        self.assertIn("du 01/09/2026 au 31/01/2027", "\n".join(c.text for t in Document(io.BytesIO(rr._build_docx(campaign, narrative))).tables
                                                               for row in t.rows for c in row.cells))

    def test_rapport_portefeuille(self):
        projects = [{"title": "A", "status": "blocked", "end_date": "2027-03-31",
                     "stats": {"total": 4, "done": 1, "in_progress": 1, "pending": 2, "progress_pct": 25}}]
        text = _text(rr._build_portfolio_docx(projects, {"diagnostic_global": "critique", "synthese": "S.", "points_critiques": ["X"]}))
        self.assertIn("État du portefeuille : Critique", text)
        self.assertIn("Décisions attendues", text)
        self.assertIn("1. Projets", text)

    def test_rapport_corrections(self):
        session = {"document_title": "Doc", "remarks": [
            {"id": "r1", "page": 2, "type": "manuscrit", "zone": "Étape 4", "texte_concerne": "Le conseiller valide",
             "interpretation": "Mauvais acteur.", "suggestion": "Back office.", "criticite": "haute", "status": "pending"}]}
        text = _text(cr._build_corrections_docx(session))
        self.assertIn("2. Remarques page par page", text)
        self.assertIn("Page 2", text)
        self.assertIn("1. Note manuscrite, Étape 4", text)


if __name__ == "__main__":
    unittest.main()
