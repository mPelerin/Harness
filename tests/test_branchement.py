"""Les skills et la méthode lisent le niveau du projet, sans porte nouvelle."""
import os
from pathlib import Path
import re
import subprocess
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


if __name__ == "__main__":
    unittest.main()
