"""Tests des scripts du skill paseo-execution, sur des dépôts jetables.

Lancés en root : les scripts refusent root, donc chaque appel passe par `sudo -n -u baptiste -H`.
Les dépôts de test sont créés dans /tmp, avec des espaces et des accents dans les chemins, et
appartiennent à baptiste. Aucun test ne touche au dépôt d'un projet ni à GitHub.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
SCRIPTS = RACINE / "skills/paseo-execution/scripts"
PREFLIGHT = SCRIPTS / "paseo-preflight.sh"
VERIFIER = SCRIPTS / "paseo-verifier.sh"
COMBINE = SCRIPTS / "paseo-combine.sh"
MESURES = SCRIPTS / "paseo-mesures.py"
SUDO = ["sudo", "-n", "-u", "baptiste", "-H"]
GIT = ["git", "-c", "user.name=Essai", "-c", "user.email=essai@example.com", "-c", "core.hooksPath=/dev/null"]

SPEC = importlib.util.spec_from_file_location("paseo_mesures", MESURES)
assert SPEC is not None and SPEC.loader is not None
MES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MES)


def en_baptiste(*cmd, entree=None, cwd=None):
    return subprocess.run([*SUDO, *cmd], input=entree, capture_output=True, text=True, cwd=cwd or "/tmp")


def git(depot, *args):
    r = en_baptiste(*GIT, "-C", str(depot), *args)
    assert r.returncode == 0, f"git {args} : {r.stderr}"
    return r.stdout.strip()


def ecrire(chemin, texte):
    r = en_baptiste("tee", str(chemin), entree=texte)
    assert r.returncode == 0, r.stderr


def bash(script, *args):
    return en_baptiste("bash", str(script), *args)


class DepotJetable(unittest.TestCase):
    """Un dépôt avec main, preprod et quatre branches de tickets."""

    @classmethod
    def setUpClass(cls):
        if os.geteuid() != 0:
            raise unittest.SkipTest("les tests tournent en root et appellent les scripts sous baptiste")
        cls.base = Path(tempfile.mkdtemp(prefix="paseo-test-", dir="/tmp"))
        shutil.chown(cls.base, "baptiste", "baptiste")
        cls.origin = cls.base / "origine essai.git"
        cls.depot = cls.base / "dépôt avec espaces"
        assert en_baptiste("git", "init", "-q", "--bare", "-b", "main", str(cls.origin)).returncode == 0
        assert en_baptiste("git", "clone", "-q", str(cls.origin), str(cls.depot)).returncode == 0
        git(cls.depot, "checkout", "-q", "-b", "main")
        en_baptiste("mkdir", "-p", str(cls.depot / "code"))
        ecrire(cls.depot / "code/calc.py", "def add(a, b):\n    return a + b\n")
        ecrire(cls.depot / "code/test_calc.py",
               "import unittest\nfrom calc import add\n\nclass T(unittest.TestCase):\n"
               "    def test_add(self):\n        self.assertEqual(add(1, 2), 3)\n")
        ecrire(cls.depot / "AGENTS.md",
               "# Jetable\n\n## Commandes de vérification\n\n```bash\ncd code && python3 -m unittest\n```\n\n## Suite\n\nTexte.\n")
        git(cls.depot, "add", "-A")
        git(cls.depot, "commit", "-q", "-m", "Socle")
        git(cls.depot, "push", "-q", "origin", "main")
        git(cls.depot, "checkout", "-q", "-b", "preprod")
        git(cls.depot, "push", "-q", "origin", "preprod")
        cls.sha_main = git(cls.depot, "rev-parse", "main")
        cls.sha_preprod = git(cls.depot, "rev-parse", "preprod")
        cls.branche("t5", {"code/a.py": "def a():\n    return 1\n"}, "Ajouter a")
        cls.branche("t6", {"code/b.py": "def b():\n    return 2\n"}, "Ajouter b")
        cls.branche("t7", {"code/a.py": "def a():\n    return 99\n"}, "Autre a")
        cls.branche("t8", {"code/c.py": "x = 1\n"}, "Ajouter c\n\nCloses #3")
        cls.branche("t9", {"code/test_casse.py":
                           "import unittest\n\nclass C(unittest.TestCase):\n    def test_casse(self):\n        self.assertEqual(1, 2)\n"},
                    "Test qui échoue")
        git(cls.depot, "checkout", "-q", "t5")

    @classmethod
    def branche(cls, nom, fichiers, message):
        git(cls.depot, "checkout", "-q", "-b", nom, "preprod")
        for chemin, texte in fichiers.items():
            ecrire(cls.depot / chemin, texte)
        git(cls.depot, "add", "-A")
        git(cls.depot, "commit", "-q", "-m", message)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "base"):
            shutil.rmtree(cls.base)

    def setUp(self):
        git(self.depot, "checkout", "-q", "t5")

    def depot_pour_verif(self, branche):
        git(self.depot, "checkout", "-q", branche)
        return str(self.depot)


class TestPreflight(DepotJetable):
    def lancer(self, *args):
        return bash(PREFLIGHT, "--depot", str(self.depot), "--sans-reseau", *args)

    def test_refuse_root(self):
        r = subprocess.run(["bash", str(PREFLIGHT), "--depot", str(self.depot)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("sous baptiste", r.stderr)

    def test_chemin_avec_espaces_et_perimetres_disjoints(self):
        r = self.lancer("--base", "preprod", "--verif", "python3 -m unittest", "--dossier-verif", "code",
                        "--perimetre", "T5=code/a.py", "--perimetre", "T6=code/b.py,code/sous")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("périmètres disjoints", r.stdout)
        self.assertIn("python3 (AGENTS.md)", r.stdout)

    def test_recouvrement_fichier_et_dossier(self):
        r = self.lancer("--perimetre", "T5=code", "--perimetre", "T6=code/b.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("se recouvrent", r.stdout)

    def test_fichier_commun_signale(self):
        r = self.lancer("--perimetre", "T5=README.md", "--perimetre", "T6=code/b.py")
        self.assertEqual(r.returncode, 0)
        self.assertIn("fichier commun", r.stdout)

    def test_base_inconnue(self):
        r = self.lancer("--base", "nexiste-pas")
        self.assertEqual(r.returncode, 1)
        self.assertIn("n'existe pas en local", r.stdout)

    def test_parametres_invalides(self):
        for args in (["--base", "-x"], ["--base", "a..b"], ["--base", ""], ["--perimetre", "T5=../etc"],
                     ["--perimetre", "T5=/etc/passwd"], ["--perimetre", "mauvais"], ["--modele", "sans-barre"],
                     ["--option-inconnue"], ["--dossier-verif", "../x"]):
            with self.subTest(args=args):
                r = self.lancer(*args)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        r = bash(PREFLIGHT, "--depot", "relatif/chemin")
        self.assertEqual(r.returncode, 2)
        r = bash(PREFLIGHT, "--depot", "/nexiste/pas/du/tout")
        self.assertEqual(r.returncode, 2)

    def test_pas_un_depot(self):
        r = bash(PREFLIGHT, "--depot", "/tmp", "--sans-reseau")
        self.assertEqual(r.returncode, 1)
        self.assertIn("n'est pas un dépôt git", r.stdout)

    def test_commande_de_verification_introuvable(self):
        r = self.lancer("--verif", "commande-introuvable-xyz")
        self.assertEqual(r.returncode, 1)
        self.assertIn("introuvable", r.stdout)

    def test_pas_d_interpolation_shell(self):
        marque = self.base / "marque injection"
        for texte in (f"python3; touch '{marque}'", f"python3 && touch '{marque}'", f"python3 $(touch '{marque}')",
                      f"python3 `touch '{marque}'`", f"python3 > '{marque}'", f"python3 | tee '{marque}'"):
            with self.subTest(texte=texte):
                r = self.lancer("--verif", texte)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertFalse(marque.exists())

    def test_retard_puis_avancer_et_divergence(self):
        ailleurs = self.base / "autre clone"
        self.assertEqual(en_baptiste("git", "clone", "-q", "-b", "preprod", str(self.origin), str(ailleurs)).returncode, 0)
        ecrire(ailleurs / "retard.txt", "x\n")
        git(ailleurs, "add", "-A")
        git(ailleurs, "commit", "-q", "-m", "Commit distant")
        git(ailleurs, "push", "-q", "origin", "preprod")
        git(self.depot, "checkout", "-q", "preprod")
        r = bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("en retard de 1 commit", r.stdout)
        r = bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod", "--avancer")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("avancé de 1 commit", r.stdout)
        self.assertTrue((self.depot / "retard.txt").exists())
        # Divergence : un commit local et un commit distant différents.
        ecrire(self.depot / "local.txt", "l\n")
        git(self.depot, "add", "-A")
        git(self.depot, "commit", "-q", "-m", "Commit local")
        ecrire(ailleurs / "distant2.txt", "d\n")
        git(ailleurs, "add", "-A")
        git(ailleurs, "commit", "-q", "-m", "Commit distant 2")
        git(ailleurs, "push", "-q", "origin", "preprod")
        r = bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ont divergé", r.stdout)
        # Remise en état pour les autres tests : preprod local = origin, sans toucher aux branches de tickets.
        git(self.depot, "reset", "-q", "--hard", "origin/preprod")
        git(self.depot, "checkout", "-q", "t5")
        for t in ("t5", "t6", "t7", "t8", "t9"):
            git(self.depot, "rebase", "-q", "preprod", t)
        git(self.depot, "checkout", "-q", "t5")


class TestVerifier(DepotJetable):
    def lancer(self, *args, branche="t5"):
        git(self.depot, "checkout", "-q", branche)
        return bash(VERIFIER, "--worktree", str(self.depot), "--base", "preprod", *args)

    def test_un_commit_tests_et_perimetre(self):
        r = self.lancer("--verif", "python3 -m unittest", "--dossier-verif", "code", "--autorises", "code/a.py")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("rev-list preprod..HEAD = 1 commit(s)", r.stdout)
        self.assertIn("tests : code 0", r.stdout)
        self.assertIn("git status vide", r.stdout)

    def test_mauvais_nombre_de_commits(self):
        r = self.lancer("--commits", "2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("attendu 2", r.stdout)

    def test_fichier_hors_perimetre(self):
        r = self.lancer("--autorises", "code/b.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("hors périmètre : code/a.py", r.stdout)

    def test_arbre_sale(self):
        git(self.depot, "checkout", "-q", "t5")
        ecrire(self.depot / "code/intrus.txt", "x\n")
        try:
            r = bash(VERIFIER, "--worktree", str(self.depot), "--base", "preprod")
            self.assertEqual(r.returncode, 1)
            self.assertIn("arbre non propre", r.stdout)
        finally:
            en_baptiste("rm", "-f", str(self.depot / "code/intrus.txt"))

    def test_sha_de_revue(self):
        sha = git(self.depot, "rev-parse", "t5")
        r = self.lancer("--sha", sha[:12])
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("rev-list", r.stdout)
        r = self.lancer("--sha", "0" * 12)
        self.assertEqual(r.returncode, 1)

    def test_closes_refuse(self):
        r = self.lancer(branche="t8")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Closes/Fixes/Resolves", r.stdout)

    def test_tests_en_echec(self):
        r = self.lancer("--verif", "python3 -m unittest", "--dossier-verif", "code", branche="t9")
        self.assertEqual(r.returncode, 1)
        self.assertIn("tests : code 1", r.stdout)

    def test_ls_remote_et_main(self):
        r = self.lancer("--pousse", "t5")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ne porte pas la branche t5", r.stdout)
        git(self.depot, "push", "-q", "origin", "t5")
        r = self.lancer("--pousse", "t5", "--main-sha", self.sha_main)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("main inchangé", r.stdout)
        r = self.lancer("--main-sha", "1" * 40)
        self.assertEqual(r.returncode, 1)

    def test_parametres_invalides(self):
        for args in (["--base", "-x"], ["--sha", "pas-un-sha"], ["--commits", "abc"], ["--depot-gh", "a b/c"],
                     ["--autorises", "../x"], ["--verif", "python3; touch /tmp/x", "--dossier-verif", "code"]):
            with self.subTest(args=args):
                if args[0] == "--verif":
                    marque = self.base / "marque injection"
                    r = self.lancer("--verif", f"python3; touch '{marque}'", "--dossier-verif", "code")
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertFalse(marque.exists())
                else:
                    r = bash(VERIFIER, "--worktree", str(self.depot), *(["--base", "preprod"] if args[0] != "--base" else []), *args)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_worktree_pas_un_depot(self):
        r = bash(VERIFIER, "--worktree", "/tmp", "--base", "preprod")
        self.assertEqual(r.returncode, 1)


class TestCombine(DepotJetable):
    def lancer(self, *branches, **options):
        args = [a for b in branches for a in ("--branche", b)]
        return bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--dans", str(self.base), *args,
                    "--verif", "python3 -m unittest", "--dossier-verif", "code")

    def test_deux_branches_disjointes(self):
        avant = git(self.depot, "for-each-ref")
        r = self.lancer("t5", "t6")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("sans conflit", r.stdout)
        self.assertIn("fusion de 2 branches sans commit : réussie", r.stdout)
        self.assertIn("squash successif de 2 branches : réussi", r.stdout)
        self.assertIn("dépôt réel inchangé", r.stdout)
        self.assertEqual(git(self.depot, "for-each-ref"), avant)
        self.assertEqual(git(self.depot, "status", "--porcelain"), "")
        clone = [l.split(" : ", 1)[1] for l in r.stdout.splitlines() if "clone jetable" in l][0]
        self.assertTrue(Path(clone).is_dir(), "le clone jetable doit être conservé")
        self.assertIn("paseo-combine.", clone)

    def test_conflit(self):
        r = self.lancer("t5", "t7")
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflit", r.stdout)

    def test_parametres_invalides(self):
        r = bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5")
        self.assertEqual(r.returncode, 2)
        r = bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "absente")
        self.assertEqual(r.returncode, 2)
        self.assertIn("introuvable", r.stderr)
        r = bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "-x")
        self.assertEqual(r.returncode, 2)
        r = bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "t6", "--dans", "/nexiste/pas")
        self.assertEqual(r.returncode, 2)


class TestMesures(unittest.TestCase):
    TICKET5 = [("22:33:02", "22:33:31"), ("22:34:12", "22:35:11"), ("22:35:27", "22:36:03"),
               ("22:36:24", "22:36:50"), ("22:37:05", "22:37:25"), ("22:37:49", "22:38:13")]
    TICKET6 = [("22:33:04", "22:33:42"), ("22:34:12", "22:35:13"), ("22:35:29", "22:36:04"),
               ("22:36:25", "22:36:54"), ("22:37:06", "22:37:39"), ("22:37:50", "22:38:27"),
               ("22:58:26", "22:58:58"), ("22:59:14", "22:59:39"), ("22:59:47", "23:00:29")]
    ROLES = ["dev", "pr", "revue", "dev", "pr", "revue", "dev", "pr", "revue"]

    def fichier(self, lignes):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        chemin = Path(d.name) / "marques essai.csv"
        chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
        return chemin

    def lignes_05_3(self):
        sorties = []
        for ticket, intervalles in (("5", self.TICKET5), ("6", self.TICKET6)):
            for (debut, fin), role in zip(intervalles, self.ROLES):
                sorties.append(f"2026-12-02T{debut}Z,{ticket},{role},debut")
                sorties.append(f"2026-12-02T{fin}Z,{ticket},{role},fin")
        return sorties

    def test_reproduit_les_chiffres_de_05_3(self):
        """Les 15 tours du bilan 05.3 : 194 s, 332 s, union 339 s, chevauchement 187 s, 2 sessions au plus."""
        r = MES.calculer(MES.lire_sessions(self.fichier(self.lignes_05_3())))
        self.assertEqual(r["max_sessions_simultanees"], 2)
        self.assertEqual(r["tickets"]["5"], 194)
        self.assertEqual(r["tickets"]["6"], 332)
        self.assertEqual(r["somme_s"], 526)
        self.assertEqual(r["union_s"], 339)
        self.assertEqual(r["chevauchement_s"], 187)

    def test_pas_de_chevauchement(self):
        r = MES.calculer(MES.lire_sessions(self.fichier([
            "2026-12-02T10:00:00Z,1,dev,debut", "2026-12-02T10:01:00Z,1,dev,fin",
            "2026-12-02T10:02:00Z,2,dev,debut", "2026-12-02T10:03:00Z,2,dev,fin"])))
        self.assertEqual(r["chevauchement_s"], 0)
        self.assertEqual(r["max_sessions_simultanees"], 1)
        self.assertEqual(r["somme_sur_union"], 1.0)

    def test_chevauchement_exact(self):
        r = MES.calculer(MES.lire_sessions(self.fichier([
            "2026-12-02T10:00:00Z,1,dev,debut", "2026-12-02T10:01:00Z,1,dev,fin",
            "2026-12-02T10:00:30Z,2,dev,debut", "2026-12-02T10:02:00Z,2,dev,fin"])))
        self.assertEqual(r["chevauchement_s"], 30)
        self.assertEqual(r["union_s"], 120)
        self.assertEqual(r["somme_s"], 150)

    def test_erreurs_de_fichier(self):
        cas = {
            "debut sans fin": ["2026-12-02T10:00:00Z,1,dev,debut"],
            "fin sans debut": ["2026-12-02T10:00:00Z,1,dev,fin"],
            "debut deja ouvert": ["2026-12-02T10:00:00Z,1,dev,debut", "2026-12-02T10:00:10Z,1,dev,debut"],
            "fin avant debut": ["2026-12-02T10:00:10Z,1,dev,debut", "2026-12-02T10:00:00Z,1,dev,fin"],
            "champs": ["2026-12-02T10:00:00Z,1,dev"],
            "ticket invalide": ["2026-12-02T10:00:00Z,1;rm,dev,debut"],
            "sans fuseau": ["2026-12-02T10:00:00,1,dev,debut"],
            "evenement": ["2026-12-02T10:00:00Z,1,dev,pause"],
        }
        for nom, lignes in cas.items():
            with self.subTest(nom):
                with self.assertRaises(ValueError):
                    MES.lire_sessions(self.fichier(lignes))

    def test_marquer_puis_calculer_par_la_ligne_de_commande(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = Path(d.name) / "t essai.csv"
        for evenement, utc in (("debut", "2026-12-02T10:00:00Z"), ("fin", "2026-12-02T10:00:20Z")):
            r = subprocess.run(["python3", str(MESURES), "marquer", "--fichier", str(f), "--ticket", "5",
                                "--role", "dev", "--evenement", evenement, "--utc", utc], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run(["python3", str(MESURES), "calculer", "--fichier", str(f), "--json"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["tickets"], {"5": 20.0})
        r = subprocess.run(["python3", str(MESURES), "marquer", "--fichier", str(f), "--ticket", "5; rm",
                            "--role", "dev", "--evenement", "debut"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(len(f.read_text().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
