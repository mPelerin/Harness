"""Fige le comportement du moteur avant les niveaux : installeur, vault des projets, nouveau-projet.

paseo-execution est figé par test_paseo_execution.py ; ici on vérifie seulement qu'il reste installé.
Tout se passe dans un HOME jetable (dossier temporaire, déplaçable avec TMPDIR).
"""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


RACINE = Path(__file__).resolve().parents[1]
SKILLS = sorted(p.parent.name for p in RACINE.glob("skills/*/SKILL.md"))
COMMANDES = {
    "nouveau-projet": "nouveau-projet.sh",
    "orchestrateur": "orchestrateur.sh",
    "pre-vol": "pre-vol.sh",
    "verifier-revue-hermes": "verifier-revue-hermes.py",
}


def environnement(accueil, **ajouts):
    """Rien du poste : ni HOME, ni XDG_*, ni HARNESS_CONF."""
    return {"PATH": os.environ["PATH"], "HOME": str(accueil), "LANG": "C.UTF-8",
            "GIT_CONFIG_GLOBAL": os.devnull, **ajouts}


def arbre(dossier):
    """Chemin relatif -> cible du lien ou contenu : sert à prouver qu'un passage ne change rien."""
    etat = {}
    for chemin in sorted(Path(dossier).rglob("*")):
        cle = str(chemin.relative_to(dossier))
        if chemin.is_symlink():
            etat[cle] = "-> " + os.readlink(chemin)
        elif chemin.is_file():
            etat[cle] = chemin.read_bytes()
        else:
            etat[cle] = "dossier"
    return etat


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class InstalleurActuelTest(unittest.TestCase):
    def setUp(self):
        temporaire = TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.accueil = Path(temporaire.name).resolve() / "accueil"
        (self.accueil / ".claude").mkdir(parents=True)

    def installer(self, *options):
        r = subprocess.run(["bash", str(RACINE / "scripts/installer.sh"), *options],
                           env=environnement(self.accueil), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_essai_ne_change_rien(self):
        avant = arbre(self.accueil)
        self.assertIn("MODE ESSAI", self.installer("--essai"))
        self.assertEqual(arbre(self.accueil), avant)

    def test_liens_poses_dans_home_puis_rien_a_refaire(self):
        sortie = self.installer()
        genere = self.accueil / ".local/state/harness/AGENTS.md"
        self.assertEqual(os.readlink(self.accueil / ".claude/CLAUDE.md"), str(genere))
        self.assertIn("copeau-42", genere.read_text(encoding="utf-8"))
        self.assertIn("paseo-execution", SKILLS)
        for nom in SKILLS:
            self.assertEqual(os.readlink(self.accueil / ".claude/skills" / nom), str(RACINE / "skills" / nom))
        for commande, script in COMMANDES.items():
            self.assertEqual(os.readlink(self.accueil / ".local/bin" / commande), str(RACINE / "scripts" / script))
        self.assertIn(f"Bilan : {len(SKILLS) + len(COMMANDES) + 1} lien(s) à créer ou créés", sortie)
        identite = lambda: (genere.stat().st_ino, genere.stat().st_mtime_ns)
        premiere = identite()
        self.assertIn("Bilan : 0 lien(s) à créer ou créés", self.installer())
        self.assertEqual(identite(), premiere, "la relance a réécrit AGENTS.md")

    def test_un_fichier_en_place_est_mis_de_cote(self):
        (self.accueil / ".claude/CLAUDE.md").write_text("ancien\n", encoding="utf-8")
        self.installer()
        gardes = list((self.accueil / ".local/state/harness/sauvegardes").glob("*/.claude/CLAUDE.md"))
        self.assertEqual([g.read_text(encoding="utf-8") for g in gardes], ["ancien\n"])


class VaultActuelTest(unittest.TestCase):
    def setUp(self):
        temporaire = TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.vault = Path(temporaire.name).resolve()

    def lancer(self, *arguments):
        r = subprocess.run([sys.executable, str(RACINE / "scripts/vault/vault_projets.py"), *arguments],
                           env=environnement(self.vault, VAULT_PROJETS=str(self.vault)),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_classeur_neuf_complete_et_verifie(self):
        self.lancer("modele")
        self.lancer("nouveau", "ancien")
        entete = (self.vault / "ancien/ancien.md").read_text(encoding="utf-8").split("---\n")[1]
        self.assertEqual([ligne.split(":")[0] for ligne in entete.splitlines()],
                         ["type", "statut", "phase", "depot", "prod", "preprod", "resume", "suivant"])
        avant = arbre(self.vault / "ancien")
        self.assertIn("0 fichier(s)", self.lancer("completer", "ancien"))
        self.assertEqual(arbre(self.vault / "ancien"), avant)
        self.lancer("verifier", str(self.vault / "ancien"))


class NouveauProjetActuelTest(unittest.TestCase):
    def lancer(self, *arguments):
        with TemporaryDirectory() as dossier:
            r = subprocess.run(["bash", str(RACINE / "scripts/nouveau-projet.sh"), *arguments],
                               cwd=dossier, env=environnement(dossier), capture_output=True, text=True)
            self.assertEqual(list(Path(dossier).iterdir()), [])
        return r

    def test_sans_nom_ou_nom_refuse(self):
        self.assertEqual(self.lancer().returncode, 2)
        self.assertEqual(self.lancer("Nom Refusé").returncode, 2)


# Doublures : le parcours Next.js se joue sans réseau ni Node. Chacune note ses appels.
FAUX_OUTILS = {
    "npx": 'case "$*" in *create-next-app*) mkdir code && echo "{}" > code/package.json && : > code/.gitignore ;; esac\n',
    "npm": "",
    "node": "",
}


def poser_faux_outils(dossier):
    dossier.mkdir()
    for nom, suite in FAUX_OUTILS.items():
        (dossier / nom).write_text(f'#!/bin/sh\necho "{nom} $*" >> "$(dirname "$0")/appels"\n{suite}',
                                   encoding="utf-8")
        (dossier / nom).chmod(0o755)


class VaultAvecOutils(unittest.TestCase):
    """Un vault jetable, Git sans réglage du poste, et les doublures en tête du PATH."""

    def setUp(self):
        temporaire = TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        racine = Path(temporaire.name).resolve()
        self.vault = racine / "vault"
        (self.vault / "_Méthode").mkdir(parents=True)
        poser_faux_outils(racine / "outils")
        self.appels = racine / "outils/appels"
        self.conf = racine / "harness.conf"
        auteur = {f"GIT_{qui}_{quoi}": "essai@example.com" if quoi == "EMAIL" else "Essai"
                  for qui in ("AUTHOR", "COMMITTER") for quoi in ("NAME", "EMAIL")}
        self.env = environnement(racine, HARNESS_CONF=str(self.conf), **auteur)
        self.env["PATH"] = f"{racine / 'outils'}:{self.env['PATH']}"

    def nouveau_projet(self, *arguments, code=0):
        r = subprocess.run(["bash", str(RACINE / "scripts/nouveau-projet.sh"), *arguments],
                           cwd=self.vault, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class ParcoursNextTest(VaultAvecOutils):
    def test_projet_nextjs_complet(self):
        self.conf.write_text("PROFIL_TECHNO_DEFAUT=nextjs\n", encoding="utf-8")  # ignoré avant les profils
        self.assertIn("OK : projet créé", self.nouveau_projet("essai"))
        projet = self.vault / "essai"
        agents = (projet / "AGENTS.md").read_text(encoding="utf-8")
        for attendu in ("npm ci ", "npm run dev ", "npm run verifier ", "Next.js DevTools"):
            self.assertIn(attendu, agents)
        self.assertNotIn("\n<commande", agents)
        self.assertIn("next-devtools", (projet / ".mcp.json").read_text(encoding="utf-8"))
        for fichier in ("essai.md", "lefthook.yml", "opencode.json", ".github/workflows/ci.yml",
                        "code/vitest.config.ts", "code/README.md", ".git/HEAD"):
            self.assertTrue((projet / fichier).is_file(), fichier)
        self.assertFalse((projet / "README.md").exists())
        appels = self.appels.read_text(encoding="utf-8").splitlines()
        for attendu in ("npx lefthook install", "npm run verifier"):
            self.assertIn(attendu, appels)


if __name__ == "__main__":
    unittest.main()
