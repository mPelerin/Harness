import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/vault"))
import metadonnees as m  # noqa: E402

TOUS = ["initialisation", "qualification", "association"]


class CoffreJetable(unittest.TestCase):
    """Un coffre, un dossier d'autorité et un « dehors », tous synthétiques."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.coffre, self.autorite, self.dehors = base / "coffre", base / "autorite", base / "dehors"
        for dossier in (self.coffre / "Alpha", self.coffre / "Beta", self.autorite, self.dehors):
            dossier.mkdir(parents=True)
        self.secret = self.dehors / "secret.md"
        self.secret.write_text("intact\n", encoding="utf-8")
        self.autoriser({"Alpha": {"roles": TOUS}, "Beta": {"roles": TOUS}})
        self.note = self.coffre / "Alpha" / "Alpha.md"

    def autoriser(self, projets, coffre=None):
        (self.autorite / "autorisations.json").write_text(
            json.dumps({"coffre": str(coffre or self.coffre), "projets": projets}), encoding="utf-8")


class GardeTest(CoffreJetable):
    def refuse(self, relatif, projet="Alpha"):
        with self.assertRaises(m.Refus, msg=repr(relatif)):
            with m.garde(m.charger(self.autorite), projet, relatif):
                pass

    def test_chemin_ordinaire_accepte(self):
        (self.coffre / "Alpha" / "sous").mkdir()
        with m.garde(m.charger(self.autorite), "Alpha", "sous/Été.md") as (_, nom):
            self.assertEqual(nom, "Été.md")

    def test_traversee_et_absolu(self):
        for relatif in ("../Beta/Beta.md", "sous/../../x.md", str(self.secret), "", ".", "a//b.md", "a\\..\\b.md"):
            self.refuse(relatif)

    def test_projet_hors_autorite(self):
        self.refuse("x.md", projet="Gamma")
        self.refuse("x.md", projet="../dehors")

    def test_lien_symbolique(self):
        alpha = self.coffre / "Alpha"
        (alpha / "fichier.md").symlink_to(self.secret)
        (alpha / "dossier").symlink_to(self.dehors, target_is_directory=True)
        (alpha / "relatif").symlink_to("../Beta", target_is_directory=True)
        (alpha / "pendant.md").symlink_to(self.dehors / "absent.md")
        (alpha / "vrai.md").write_text("x", encoding="utf-8")
        (alpha / "interne.md").symlink_to("vrai.md")
        for relatif in ("fichier.md", "dossier/secret.md", "relatif/Beta.md", "pendant.md", "interne.md"):
            self.refuse(relatif)

    def test_lien_dur(self):
        os.link(self.secret, self.coffre / "Alpha" / "dur.md")
        self.refuse("dur.md")

    def test_noms_unicode_trompeurs(self):
        (self.coffre / "Alpha" / "Alpha.md").write_text("x", encoding="utf-8")
        for relatif in ("．．/x.md", "a／b.md", "a∕b.md", "‥/x.md", "no​te.md", "‮gpj.md",
                        "Alphа.md", "Été.md", "note.md ", "alpha.md", "a\x00.md", "a\nb.md"):
            self.refuse(relatif)

    def test_racine_remplacee_par_un_lien(self):
        (self.coffre / "Alpha").rmdir()
        (self.coffre / "Alpha").symlink_to(self.dehors, target_is_directory=True)
        self.refuse("secret.md")

    def test_autorite_dans_le_coffre_refusee(self):
        interne = self.coffre / "droits"
        interne.mkdir()
        (interne / "autorisations.json").write_text(
            json.dumps({"coffre": str(self.coffre), "projets": {}}), encoding="utf-8")
        with self.assertRaises(m.Refus):
            m.charger(interne)

    def test_autorite_liee_vers_le_coffre_refusee(self):
        fichier = self.autorite / "autorisations.json"
        fichier.replace(self.coffre / "Alpha" / "droits.json")
        fichier.symlink_to(self.coffre / "Alpha" / "droits.json")
        with self.assertRaises(m.Refus):
            m.charger(self.autorite)

    def test_autorite_mal_formee_refusee(self):
        for projets in ({"../dehors": {"roles": TOUS}}, {"/srv": {"roles": TOUS}}, {".": {"roles": TOUS}},
                        {".cache": {"roles": TOUS}}, {"Alpha": {"roles": ["tout"]}}, {"Alpha": {"roles": "qualification"}},
                        {"Alpha": {"roles": TOUS, "harness_id": "pas-un-uuid"}},
                        {n: {"roles": TOUS, "harness_id": "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c"} for n in ("Alpha", "Beta")}):
            self.autoriser(projets)
            with self.assertRaises(m.Refus, msg=str(projets)):
                m.charger(self.autorite)


if __name__ == "__main__":
    unittest.main()
