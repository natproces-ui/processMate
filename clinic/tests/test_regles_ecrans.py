"""Règles et écrans : rattachement par produit (procédures), seuils en MAD comparés à la contre-valeur, valeurs
d'exemple des maquettes confrontées aux règles, points à trancher complétés, colonne « Étape source » propre."""
from sfd import regles_ecrans as RE
from sfd.controle import controler
from sfd.prototype_renderer import _automatique, _options
from sfd.schema import ConditionRegle, ElementUI, SFDDocument
from sfd.sources import Champ, Ecran, Etape, Faits, Procedure

MAQ = ('<div class="crumb">Remises documentaires &gt; Import &gt; Paiement</div>'
       '<div class="f"><label class="r">Montant</label><div class="in n">64 300,00</div></div>'
       '<div class="f"><label class="r">Devise</label><div class="in s">EUR</div></div>'
       '<div class="f"><label>Mode de cours</label><div class="in s">Fixing du jour</div></div>'
       '<div class="f"><label>Contre-valeur</label><div class="in n">701 191,50 MAD</div></div>')


def _cond(op, val, unite, effet="", cible=""):
    return ConditionRegle(champ="Montant", operateur=op, valeur=val, unite=unite, effet=effet, champ_cible=cible)


def test_seuil_mad_compare_a_la_contre_valeur():
    v = [(lib, val) for lib, val, _ in RE.champs_maquette(MAQ)]
    assert RE.evaluer(_cond("<", "100000", "MAD"), v)[0] is False
    assert RE.evaluer(_cond(">=", "100000", "MAD"), v)[0] is True
    # sans contre-valeur ni cours : non évaluable, pas « ne s'applique pas »
    etat, note = RE.evaluer(_cond("<", "100000", "MAD"), [("Montant", "248 500,00"), ("Devise", "USD")])
    assert etat is None and "non évaluable" in note
    # montant × cours
    assert RE.evaluer(_cond(">=", "100000", "MAD"), [("Montant", "20 000"), ("Devise", "USD"), ("Cours de change", "10,1")])[0] is True
    # seuil en devises : ne vaut pas pour un montant en MAD
    assert RE.evaluer(_cond("<", "10000", "Devise"), [("Montant", "5 000"), ("Devise", "MAD")])[0] is False


def test_champs_obligatoires_lus_dans_la_maquette():
    assert [(l, r) for l, _, r in RE.champs_maquette(MAQ)] == [("Montant", True), ("Devise", True), ("Mode de cours", False), ("Contre-valeur", False)]


def _sfd():
    return SFDDocument(**{
        "meta": {"nom_projet": "Spécification de TI+"},
        "acteurs": [{"id": "ACT001", "nom": "Gestionnaire BOI"}],
        "cas_utilisation": [{"id": "UC001", "nom": "Paiement", "acteur_principal": "ACT001", "flux_nominal": [
            {"numero": 1, "description": "Le gestionnaire BOI saisit le paiement", "ecran": "Événement Paiement", "source": "P53-12, F001"},
            {"numero": 2, "description": "TI+ génère le MT103", "source": "RG012"}]}],
        "regles_gestion": [
            {"id": "RG002", "description": "Montant inférieur à 100 000 MAD : fixing", "sources": ["P53-19"],
             "condition": {"champ": "Montant", "operateur": "<", "valeur": "100000", "unite": "MAD",
                           "effet": "Application automatique du cours du jour (fixing)", "champ_cible": "Cours de change"}},
            {"id": "RG004", "description": "Rapatriement de moins de 10 000 devises : fixing", "sources": ["P19-13"],
             "condition": {"champ": "Montant", "operateur": "<", "valeur": "10000", "unite": "Devise", "effet": "Fixing"}}],
        "interfaces": {"interfaces_externes": [{"id": "INT001", "nom": "CARTHAGO", "systeme_tiers": "CARTHAGO", "format_echange": "À préciser"}]},
        "exigences": [{"domaine": "Performance", "enonce": "Un virement est traité en 20 min.", "source": "P01-17"}],
    })


def _faits():
    return Faits(applicatif="TI+", ecrans=[Ecran(id="e1", nom="Événement Paiement", champs=[Champ(nom="Montant", obligatoire=None)], html=MAQ)],
                 procedures=[Procedure(titre="Remise Documentaire à l'Import – Paiement A Vue", code="P53", etapes=[Etape(id="12", numero="12", libelle="Payer")]),
                             Procedure(titre="Rapatriements en devises", code="P19")], texte="Payer")


def test_regle_d_un_autre_produit_n_est_pas_rattachee():
    procs = RE.procedures_ecrans(_sfd(), _faits())
    assert procs[RE.norm("Événement Paiement")] == {"P53"}
    ids = [r.id for r in RE.regles_ecran(_sfd(), "Événement Paiement", ["Montant"], procs[RE.norm("Événement Paiement")])]
    assert ids == ["RG002"]


def test_controle_maquette_points_et_sources():
    sfd, r = controler(_sfd(), _faits())
    textes = [p.texte for p in r.points]
    assert any("Mode de cours « Fixing du jour » relève de RG002" in t for t in textes)
    assert any("INT001 avec CARTHAGO : format d'échange à préciser" in t for t in textes)
    assert any("CARTHAGO échange avec TI+" in t for t in textes)
    assert any("20 min" in t for t in textes) and sfd.exigences[0].origine == "proposé"
    assert any("Exigence proposée" in t for t in textes)
    etapes = sfd.cas_utilisation[0].flux_nominal
    assert etapes[0].source == "P53-12" and etapes[1].source == ""


def test_listes_et_etapes_automatiques():
    assert _options(ElementUI(nom="Type", type="Liste", description="Classification : Refinancement, REFI MAD ou MCNE.")) == ["Refinancement", "REFI MAD", "MCNE"]
    assert _options(ElementUI(nom="Statut", type="Liste", description="Statut du dossier (En cours, Réglée, Contestée)")) == ["En cours", "Réglée", "Contestée"]
    assert _automatique("TI+ génère automatiquement le MT103", "TI\\+", ["Gestionnaire BOI"])
    assert _automatique("L'applicatif comptabilise le débit", "TI\\+", ["Gestionnaire BOI"])
    assert not _automatique("Pour un montant inférieur, le gestionnaire BOI applique le fixing intégré automatiquement", "TI\\+", ["Gestionnaire BOI"])
