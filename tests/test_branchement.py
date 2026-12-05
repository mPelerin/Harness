"""Les skills et la méthode lisent le niveau du projet, sans porte nouvelle."""
import os
from pathlib import Path
import re
import subprocess
import textwrap
import unittest

from test_niveaux import ProjetJetable


RACINE = Path(__file__).resolve().parents[1]


def texte(chemin):
    return (RACINE / chemin).read_text(encoding="utf-8")


class SkillsTest(unittest.TestCase):
    def test_les_controles_existants_citent_la_regle_du_niveau(self):
        self.assertIn("**R7. Le niveau du projet.**", texte("skills/projet/SKILL.md"))
        for skill in ("verifier", "revue", "feature", "qa-prep"):
            self.assertIn("R7 du skill projet", texte(f"skills/{skill}/SKILL.md"), skill)

    def test_les_skills_qui_ouvrent_les_portes_1_et_3_montrent_les_rappels_du_projet(self):
        for skill, porte in (("cadrage", "porte-1"), ("tickets", "porte-1"), ("livrer", "porte-3")):
            contenu = texte(f"skills/{skill}/SKILL.md")
            self.assertIn("R7 du skill projet", contenu, skill)
            self.assertIn(f"`[{porte}]`", contenu, skill)

    def test_les_skills_restent_courts(self):
        for chemin in RACINE.glob("skills/*/SKILL.md"):
            self.assertLessEqual(len(chemin.read_text(encoding="utf-8").splitlines()), 200, chemin)

    def test_la_methode_dit_ce_que_le_niveau_change(self):
        self.assertIn("## Niveaux et modules de risque", texte("methode/portes.md"))
        self.assertIn("tous les niveaux", texte("methode/controles-depot.yml"))


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class CommandeDuSkillTest(ProjetJetable):
    def test_la_commande_ecrite_dans_le_skill_projet_repond_apres_installation(self):
        accueil = self.vault / "accueil"
        (accueil / ".claude").mkdir(parents=True)
        env = {**self.env, "HOME": str(accueil), "PROJET": str(self.projet)}
        del env["HARNESS_CONF"]
        r = subprocess.run(["bash", str(RACINE / "scripts/installer.sh")], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        regle = texte("skills/projet/SKILL.md").split("**R7. Le niveau du projet.**")[1]
        commande = re.search(r"```bash\n(.*?)```", regle, re.S)[1]
        r = subprocess.run(["bash", "-euo", "pipefail", "-c", commande], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Niveau appliqué : standard (non renseigné)", r.stdout)


def commandes_du_harness():
    """Les blocs du skill projet qui cherchent le moteur : étape 3 et règle R7."""
    blocs = re.findall(r"```bash\n(.*?)```", texte("skills/projet/SKILL.md"), re.S)
    return [textwrap.dedent(b) for b in blocs if "HARNESS" in b]


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class OpenCodeSeulTest(ProjetJetable):
    def setUp(self):
        super().setUp()
        self.accueil = self.vault / "accueil"
        (self.accueil / ".config/opencode").mkdir(parents=True)
        self.env = {**self.env, "HOME": str(self.accueil), "PROJET": str(self.projet),
                    "VAULT": str(self.vault), "NOM": "neuf"}
        del self.env["HARNESS_CONF"]

    def lancer(self, commande):
        return subprocess.run(["bash", "-euo", "pipefail", "-c", commande], cwd=self.projet,
                              env=self.env, capture_output=True, text=True)

    def test_les_commandes_trouvent_le_moteur_sans_claude(self):
        r = subprocess.run(["bash", str(RACINE / "scripts/installer.sh")], env=self.env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertFalse((self.accueil / ".claude").exists())
        commandes = commandes_du_harness()
        self.assertEqual(len(commandes), 2)
        for commande in commandes:
            r = self.lancer(commande)
            self.assertEqual(r.returncode, 0, commande + r.stdout + r.stderr)
        self.assertTrue((self.vault / "neuf/neuf.md").is_file())

    def test_sans_installation_le_dossier_courant_n_est_jamais_pris_pour_le_moteur(self):
        (self.projet / "scripts/vault").mkdir(parents=True)
        for script in ("scripts/niveaux.py", "scripts/vault/vault_projets.py"):
            (self.projet / script).write_text("print('leurre')\n", encoding="utf-8")
        for commande in commandes_du_harness():
            r = self.lancer(commande)
            self.assertNotEqual(r.returncode, 0, commande)
            self.assertNotIn("leurre", r.stdout)
            self.assertIn("introuvable", r.stderr)


if __name__ == "__main__":
    unittest.main()
