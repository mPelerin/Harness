"""Choix de technologie : aucun profil imposé, reprise sans rien écraser."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest

from test_gel_comportement import VaultAvecOutils, arbre


RACINE = Path(__file__).resolve().parents[1]


class GabaritNeutreTest(unittest.TestCase):
    def test_le_gabarit_ne_suppose_aucune_techno(self):
        gabarit = (RACINE / "template-projet/AGENTS.md").read_text(encoding="utf-8")
        for mot in ("Next", "npm"):
            self.assertNotIn(mot, gabarit)
        self.assertEqual(gabarit.count("<!-- profil -->"), 1)

    def test_les_trois_profils_se_decrivent(self):
        profils = {p.parent.name: tomllib.loads(p.read_text(encoding="utf-8"))
                   for p in RACINE.glob("profils/*/profil.toml")}
        self.assertLessEqual({"nextjs", "python-api", "autre"}, set(profils))
        self.assertTrue(profils["autre"]["questions"])
        self.assertNotIn("verification", profils["autre"])
        for nom in ("nextjs", "python-api"):
            self.assertLessEqual({"titre", "installation", "lancement", "verification", "mcp_exclus"},
                                 set(profils[nom]), nom)

    def test_le_cadrage_enregistre_le_choix_sans_pile_par_defaut(self):
        textes = "".join((RACINE / f"skills/cadrage/{f}").read_text(encoding="utf-8")
                         for f in ("SKILL.md", "references/qualification.md", "references/livrables.md",
                                   "references/depot.md"))
        for attendu in ("niveaux.py", "profils.py", "--techno", "autre:"):
            self.assertIn(attendu, textes)
        self.assertNotIn("code/.next/", textes)


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class NouveauProjetTest(VaultAvecOutils):
    def meta(self, nom):
        r = subprocess.run([sys.executable, str(RACINE / "scripts/niveaux.py"), "resoudre",
                            str(self.vault / nom), "--json"], env=self.env, capture_output=True, text=True)
        return json.loads(r.stdout)

    def test_sans_techno_choisie_aucun_code_n_est_cree(self):
        sortie = self.nouveau_projet("essai")
        self.assertIn("Technologie à choisir au cadrage", sortie)
        self.assertFalse((self.vault / "essai/code").exists())
        self.assertEqual((self.meta("essai")["techno"], self.meta("essai")["niveau"]), ("", "standard"))
        (self.vault / "essai/essai - 02 Cadrage.md").write_text("à moi\n", encoding="utf-8")
        avant = arbre(self.vault)
        self.assertIn("déjà à jour", self.nouveau_projet("essai"))
        self.assertEqual(arbre(self.vault), avant)

    def test_profil_neutre_pose_les_questions(self):
        sortie = self.nouveau_projet("essai", "--profil", "autre:rust", "--niveau", "light")
        self.assertIn("1. ", sortie)
        self.assertEqual((self.meta("essai")["techno"], self.meta("essai")["niveau"]), ("autre:rust", "light"))
        self.assertFalse((self.vault / "essai/code").exists())
        avant = arbre(self.vault)
        self.assertIn("déjà à jour", self.nouveau_projet("essai", "--profil", "autre:rust", "--niveau", "light"))
        self.assertEqual(arbre(self.vault), avant)

    def test_le_profil_neutre_demande_prime_sur_le_defaut_de_l_instance(self):
        self.conf.write_text("PROFIL_TECHNO_DEFAUT=nextjs\n", encoding="utf-8")
        self.nouveau_projet("essai", "--profil", "autre")
        self.assertEqual(self.meta("essai")["techno"], "autre")
        self.assertFalse((self.vault / "essai/code").exists())
        avant = arbre(self.vault)
        for arguments in (["essai", "--profil", "autre"], ["essai"]):
            self.assertIn("déjà à jour", self.nouveau_projet(*arguments))
        self.assertEqual(arbre(self.vault), avant)
        # La technologie se précise ensuite, et "autre" reste alors un rappel compatible.
        r = subprocess.run([sys.executable, str(RACINE / "scripts/niveaux.py"), "qualifier",
                            str(self.vault / "essai"), "--techno", "autre:rust"],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.meta("essai")["techno"], "autre:rust")
        self.assertIn("déjà à jour", self.nouveau_projet("essai", "--profil", "autre"))
        self.assertEqual(self.meta("essai")["techno"], "autre:rust")

    def qualifier(self, nom, techno, code=0):
        r = subprocess.run([sys.executable, str(RACINE / "scripts/niveaux.py"), "qualifier",
                            str(self.vault / nom), "--techno", techno],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, f"{techno} : {r.stdout}{r.stderr}")
        return r.stdout

    def test_le_choix_neutre_cede_a_un_profil_connu(self):
        for nom, profil in (("api", "python-api"), ("web", "nextjs")):
            self.nouveau_projet(nom, "--profil", "autre")
            self.qualifier(nom, profil)
            self.assertEqual(self.meta(nom)["techno"], profil)
            self.assertEqual((self.vault / nom / f"{nom}.md").read_text(encoding="utf-8").count("harness_techno"), 1)
            self.assertIn("déjà à jour", self.qualifier(nom, profil))

    def test_les_autres_incoherences_restent_refusees(self):
        self.nouveau_projet("neutre", "--profil", "autre")
        self.nouveau_projet("nomme", "--profil", "autre:rust")
        self.nouveau_projet("choisi")
        self.qualifier("choisi", "python-api")
        avant = arbre(self.vault)
        for nom, techno in (("neutre", "cobol"), ("nomme", "python-api"), ("nomme", "autre:go"),
                            ("choisi", "nextjs"), ("choisi", "autre"), ("choisi", "autre:rust")):
            self.assertIn("conservé", self.qualifier(nom, techno, code=1))
        self.assertEqual(arbre(self.vault), avant)

    def test_un_projet_neutre_peut_ensuite_recevoir_un_profil(self):
        self.nouveau_projet("essai", "--profil", "autre")
        self.assertIn("OK : projet créé", self.nouveau_projet("essai", "--profil", "python-api"))
        self.assertEqual(self.meta("essai")["techno"], "python-api")
        self.assertTrue((self.vault / "essai/code/app.py").is_file())

    def test_le_profil_neutre_remplit_une_techno_restee_vide(self):
        self.nouveau_projet("essai")
        self.conf.write_text("PROFIL_TECHNO_DEFAUT=nextjs\n", encoding="utf-8")
        self.nouveau_projet("essai", "--profil", "autre")
        self.assertEqual(self.meta("essai")["techno"], "autre")
        self.assertFalse((self.vault / "essai/code").exists())

    def test_profil_de_demonstration_complet_puis_deja_a_jour(self):
        sortie = self.nouveau_projet("essai", "--profil", "python-api", "--risque", "authentification")
        self.assertIn("OK : projet créé", sortie)
        projet = self.vault / "essai"
        agents = (projet / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("python3 -m unittest", agents)
        self.assertNotIn("\n<commande", agents)
        self.assertNotIn("next-devtools", (projet / ".mcp.json").read_text(encoding="utf-8")
                         + (projet / "opencode.json").read_text(encoding="utf-8"))
        for absent in ("lefthook.yml", "code/package.json", "README.md"):
            self.assertFalse((projet / absent).exists(), absent)
        self.assertEqual(self.meta("essai")["risques"], ["authentification"])
        propre = subprocess.run(["git", "-C", str(projet), "status", "--porcelain"],
                                env=self.env, capture_output=True, text=True)
        self.assertEqual(propre.stdout, "")
        (projet / "AGENTS.md").write_text("mes règles\n", encoding="utf-8")
        avant = arbre(projet)
        for arguments in (["essai"], ["essai", "--profil", "python-api", "--risque", "authentification"]):
            self.assertIn("Déjà à jour", self.nouveau_projet(*arguments))
        self.nouveau_projet("essai", "--profil", "nextjs", code=1)
        self.nouveau_projet("essai", "--niveau", "advanced", code=1)
        self.assertEqual(arbre(projet), avant)

    def test_un_choix_deja_ecrit_dans_la_note_n_est_pas_remplace(self):
        self.nouveau_projet("essai", "--profil", "autre:rust")
        avant = arbre(self.vault)
        self.assertIn("conservé", self.nouveau_projet("essai", "--profil", "python-api", code=1))
        self.assertEqual(arbre(self.vault), avant)

    def test_profil_inconnu_ne_cree_rien(self):
        avant = arbre(self.vault)
        self.nouveau_projet("essai", "--profil", "../../etc", code=2)
        self.nouveau_projet("essai", "--profil", "cobol", code=2)
        self.assertEqual(arbre(self.vault), avant)

    def test_appliquer_un_profil_ne_remplace_aucun_fichier(self):
        projet = self.vault / "existant"
        projet.mkdir()
        (projet / "AGENTS.md").write_text("mes règles\n", encoding="utf-8")
        dehors = self.vault.parent / "dehors"
        dehors.mkdir()
        (projet / "code").symlink_to(dehors)

        def appliquer(*options):
            r = subprocess.run([sys.executable, str(RACINE / "scripts/profils.py"), "appliquer", "python-api",
                                str(projet), *options], env=self.env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout

        avant = arbre(projet)
        self.assertIn("essai", appliquer("--essai"))
        self.assertEqual(arbre(projet), avant)
        appliquer()
        self.assertEqual((projet / "AGENTS.md").read_text(encoding="utf-8"), "mes règles\n")
        self.assertEqual(list(dehors.iterdir()), [])
        premier = arbre(projet)
        self.assertIn("déjà à jour", appliquer())
        self.assertEqual(arbre(projet), premier)


if __name__ == "__main__":
    unittest.main()
