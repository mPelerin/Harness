"""Tests des scripts du skill paseo-execution, sur des dépôts jetables.

Lancés en root : les scripts refusent root, donc chaque appel passe par `sudo -n -u baptiste -H`.
Les dépôts de test sont créés dans /tmp, avec des espaces et des accents dans les chemins, et
appartiennent à baptiste. Aucun test ne touche au dépôt d'un projet ni à GitHub.
"""
import importlib.util
import json
import os
import re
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


# ----------------------------------------------------------------------------------------------------------
# Phase 05.4, finalisation : contexte d'exécution, délégations récursives, disponibilité du skill.

CONTEXTE = SCRIPTS / "paseo-contexte.sh"
SKILL = RACINE / "skills/paseo-execution"
ENV_PROPRE = {k: v for k, v in os.environ.items() if not k.startswith(("PASEO_", "HERMES_SESSION"))}


def arbre(dossier, chaine):
    """Fabrique un faux /proc. `chaine` va du script vers le haut : [(pid, ppid, cmdline), ...]."""
    for pid, ppid, cmd in chaine:
        d = Path(dossier) / str(pid)
        d.mkdir(parents=True)
        (d / "status").write_text(f"Name:\tx\nPPid:\t{ppid}\n", encoding="utf-8")
        args = cmd if isinstance(cmd, list) else [cmd]
        (d / "cmdline").write_bytes(b"".join(a.encode() + b"\0" for a in args))


def contexte(chaine, **env):
    """Lance paseo-contexte.sh sur un faux arbre de processus ; renvoie (mode, code de sortie)."""
    with tempfile.TemporaryDirectory() as d:
        if chaine is not None:
            arbre(d, chaine)
        e = {**ENV_PROPRE, "PASEO_EXEC_TEST": "1", "PASEO_EXEC_PROC": d, "PASEO_EXEC_PID": str(chaine[0][0]) if chaine else "1", **env}
        r = subprocess.run(["bash", str(CONTEXTE)], capture_output=True, text=True, env=e)
    return r.stdout.split()[1] if r.stdout.startswith("MODE") else r.stdout + r.stderr, r.returncode


SCRIPT = (100, 90, ["bash", "/x/scripts/paseo-preflight.sh"])
BASH = (90, 80, ["/bin/bash", "-c", "source /home/baptiste/.claude/shell-snapshots/s.sh; echo hermes-snap-abc.sh /.paseo/ Paseo Daemon"])
CLAUDE = (80, 70, ["/home/baptiste/.local/bin/claude", "--output-format", "stream-json"])
PASEO = (70, 1, "Paseo Daemon")
HERMES_SHELL = (60, 50, ["/usr/bin/bash", "-c", "source /root/.hermes/cache/scratch/hermes-snap-7fdf3c.sh >/dev/null; echo ok"])
HERMES_PY = (50, 1, ["/root/.hermes/tools/python-3.14/bin/python3", "-I", "-c", "import os"])
TMUX = (70, 1, ["tmux: server"])


class TestContexte(unittest.TestCase):
    def test_delegue_sous_paseo(self):
        self.assertEqual(contexte([SCRIPT, BASH, CLAUDE, PASEO]), ("delegue", 3))

    def test_delegue_par_variables_paseo_meme_avec_chaine_hermes(self):
        chaine = [(100, 60, ["bash", "x"]), HERMES_SHELL, HERMES_PY]
        self.assertEqual(contexte(chaine)[0], "orchestre")
        self.assertEqual(contexte(chaine, PASEO_AGENT_ID="abc"), ("delegue", 3))
        self.assertEqual(contexte(chaine, PASEO_WORKSPACE_ID="wks_x"), ("delegue", 3))

    def test_un_texte_de_commande_qui_cite_paseo_ou_hermes_ne_prouve_rien(self):
        # BASH cite "hermes-snap", "/.paseo/" et "Paseo Daemon" dans son argument : autonome quand même.
        self.assertEqual(contexte([SCRIPT, BASH, CLAUDE, TMUX]), ("autonome", 0))
        trompeur = (80, 1, ["python3", "-c", "x /.hermes/hermes-agent hermes_cli Paseo Daemon"])
        self.assertEqual(contexte([SCRIPT, (90, 80, ["bash", "x"]), trompeur])[0], "autonome")

    def test_orchestre_par_hermes(self):
        self.assertEqual(contexte([(100, 60, ["bash", "x"]), HERMES_SHELL, HERMES_PY]), ("orchestre", 0))

    def test_agent_lance_par_hermes_est_delegue(self):
        chaine = [(100, 90, ["bash", "x"]), BASH, (80, 60, ["/home/baptiste/.local/bin/claude", "-p", "x"]), HERMES_SHELL, HERMES_PY]
        self.assertEqual(contexte(chaine), ("delegue", 3))

    def test_autonome_utilisateur_direct(self):
        self.assertEqual(contexte([SCRIPT, BASH, CLAUDE, TMUX]), ("autonome", 0))

    def test_indetermine_chaine_coupee_ou_absente(self):
        self.assertEqual(contexte([SCRIPT, BASH])[0], "indetermine")   # le parent 80 n'existe pas
        self.assertEqual(contexte(None)[0], "indetermine")             # aucun /proc lisible
        profonde = [(1000 + i, 1001 + i, ["bash", "x"]) for i in range(60)]
        self.assertEqual(contexte(profonde)[0], "indetermine")         # chaîne trop longue

    def test_vrai_contexte_de_cette_session(self):
        """La session qui lance les tests est Hermès : le vrai arbre de processus doit le dire."""
        if os.environ.get("HERMES_AGENT") != "true":
            self.skipTest("test réservé à une session Hermès")
        r = subprocess.run([*SUDO, "bash", str(CONTEXTE)], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.split()[1]), (0, "orchestre"), r.stdout + r.stderr)

    def test_refus_dans_un_vrai_agent_delegue_par_les_variables(self):
        r = subprocess.run(["bash", str(CONTEXTE)], capture_output=True, text=True,
                           env={**ENV_PROPRE, "PASEO_AGENT_ID": "x"})
        self.assertEqual((r.returncode, r.stdout.split()[1]), (3, "delegue"))


class TestCrochetClaude(unittest.TestCase):
    def hook(self, commande, delegue=True, entree=None):
        if delegue:
            env = {**ENV_PROPRE, "PASEO_AGENT_ID": "x"}
        else:
            with tempfile.TemporaryDirectory() as d:
                arbre(d, [(100, 60, ["bash", "x"]), HERMES_SHELL, HERMES_PY])
                env = {**ENV_PROPRE, "PASEO_EXEC_TEST": "1", "PASEO_EXEC_PROC": d, "PASEO_EXEC_PID": "100"}
                return self.lancer(commande, env, entree)
        return self.lancer(commande, env, entree)

    def lancer(self, commande, env, entree):
        donnees = entree if entree is not None else json.dumps({"tool_name": "Bash", "tool_input": {"command": commande}})
        return subprocess.run(["bash", str(CONTEXTE), "--hook-claude"], input=donnees, capture_output=True, text=True, env=env)

    def test_bloque_les_lancements_dans_un_agent_delegue(self):
        for c in ('paseo run --provider claude "x"', "paseo --home /home/baptiste/.paseo send abc hi",
                  "sudo -n -u baptiste -H paseo workspace create --isolation local", "/home/baptiste/.local/bin/paseo --json run -q x",
                  "cd d && paseo schedule create --cron '* * * * *' x", "paseo heartbeat create --cron x y",
                  "paseo agent run x", "paseo clone o/r", "paseo import abc"):
            with self.subTest(commande=c):
                r = self.hook(c)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("paseo-execution", r.stderr)

    def test_bloque_les_outils_mcp_de_lancement(self):
        for outil in ("create_agent", "send_agent_prompt", "create_schedule", "create_heartbeat", "create_workspace"):
            with self.subTest(outil=outil):
                entree = json.dumps({"tool_name": f"mcp__paseo__{outil}", "tool_input": {}})
                self.assertEqual(self.hook("", entree=entree).returncode, 2)
        for outil in ("list_agents", "get_agent_status", "get_agent_activity"):
            with self.subTest(outil=outil):
                entree = json.dumps({"tool_name": f"mcp__paseo__{outil}", "tool_input": {}})
                self.assertEqual(self.hook("", entree=entree).returncode, 0)

    def test_laisse_passer_la_lecture(self):
        for c in ("paseo logs abc --tail 5", "paseo ls --json", "paseo inspect abc", "paseo terminal create --workspace w",
                  "paseo workspace ls", "paseo wait abc", "git commit -m 'paseo run'", "echo paseo runner", "ls -la"):
            with self.subTest(commande=c):
                self.assertEqual(self.hook(c).returncode, 0)

    def test_orchestre_peut_lancer(self):
        self.assertEqual(self.hook('paseo run --provider claude "x"', delegue=False).returncode, 0)

    def test_entree_illisible_ne_plante_pas(self):
        self.assertEqual(self.hook("", entree="pas du json").returncode, 0)


class TestGardeOrchestration(DepotJetable):
    """Les scripts qui préparent un lancement refusent hors orchestration, avant de toucher au dépôt."""

    def lancer(self, script, *args, chaine=None, env_extra=None, home=None):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:   # lisible par baptiste (TMPDIR de root ne l'est pas)
            if chaine is not None:
                arbre(d, chaine)
                os.chmod(d, 0o755)
                for racine, dossiers, fichiers in os.walk(d):
                    for n in dossiers:
                        os.chmod(os.path.join(racine, n), 0o755)
                    for n in fichiers:
                        os.chmod(os.path.join(racine, n), 0o644)
            env = ["PASEO_EXEC_TEST=1", f"PASEO_EXEC_PROC={d}", f"PASEO_EXEC_PID={chaine[0][0] if chaine else 1}"] if chaine is not None else []
            env += [f"{k}={v}" for k, v in (env_extra or {}).items()]
            if home:
                env.append(f"HOME={home}")
            reseau = ["--sans-reseau"] if script == PREFLIGHT else []
            return en_baptiste("env", *env, "bash", str(script), "--depot", str(self.depot), *reseau, *args)

    def test_delegue_refuse_preflight_et_combine(self):
        for script, extra in ((PREFLIGHT, []), (COMBINE, ["--base", "preprod", "--branche", "t5", "--branche", "t6"])):
            with self.subTest(script=script.name):
                r = self.lancer(script, *extra, env_extra={"PASEO_AGENT_ID": "x"})
                self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
                self.assertIn("orchestration interdite", r.stdout)

    def test_indetermine_refuse(self):
        r = self.lancer(PREFLIGHT, chaine=[SCRIPT_BAS])
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("indetermine", r.stdout)

    def test_autonome_sans_demande_refuse_avec_demande_accepte(self):
        chaine = [SCRIPT, BASH, CLAUDE, TMUX]
        r = self.lancer(PREFLIGHT, chaine=chaine)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("--demande-explicite", r.stdout)
        r = self.lancer(PREFLIGHT, "--demande-explicite", chaine=chaine)
        self.assertIn("autonome, demandé explicitement", r.stdout)
        self.assertIn("aucune orchestration Hermès active", r.stdout)

    def test_autonome_bloque_par_une_orchestration_hermes_active(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as home:
            bin_ = Path(home) / ".local/bin"
            bin_.mkdir(parents=True)
            (bin_ / "paseo").write_text('#!/bin/sh\necho \'[{"id":"a","status":"running","labels":{"harness-orchestre":"hermes"}}]\'\n')
            os.chmod(bin_ / "paseo", 0o755)
            for d in (Path(home), Path(home) / ".local", bin_):
                os.chmod(d, 0o755)
            r = self.lancer(PREFLIGHT, "--demande-explicite", chaine=[SCRIPT, BASH, CLAUDE, TMUX], home=home)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("encore ouverts", r.stdout)

    def test_orchestre_passe(self):
        r = self.lancer(PREFLIGHT, chaine=[(100, 60, ["bash", "x"]), HERMES_SHELL, HERMES_PY])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("orchestré par Hermès", r.stdout)

    def test_verifier_reste_utilisable_par_un_agent_delegue(self):
        r = en_baptiste("env", "PASEO_AGENT_ID=x", "bash", str(VERIFIER), "--worktree", str(self.depot), "--base", "preprod")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


SCRIPT_BAS = (100, 99, ["bash", "x"])   # parent 99 absent : chaîne coupée


class TestDisponibilite(unittest.TestCase):
    """Contrôle l'installation du ProDesk : sans objet pour une copie du dépôt ailleurs que dans /opt/harness."""

    @classmethod
    def setUpClass(cls):
        if RACINE.resolve() != Path("/opt/harness"):
            raise unittest.SkipTest("moteur installé ailleurs que dans /opt/harness")

    def test_une_seule_source_de_verite(self):
        self.assertTrue((SKILL / "SKILL.md").is_file())
        copies = []
        for dossier in [*Path("/root/.hermes/profiles").glob("*/skills"), Path("/root/.hermes/skills"),
                        Path("/home/baptiste/.claude/skills"), Path("/home/baptiste/.agents/skills")]:
            for chemin in dossier.rglob("paseo-execution"):
                if chemin.is_dir() and chemin.resolve() != SKILL.resolve():
                    copies.append(str(chemin))
        self.assertEqual(copies, [], "seules des liaisons vers le moteur sont permises")

    def test_claude_code_lit_le_skill_par_un_lien(self):
        lien = Path("/home/baptiste/.claude/skills/paseo-execution")
        self.assertTrue(lien.is_symlink(), "lien Claude Code absent : relier avec le mécanisme d'installation")
        self.assertEqual(lien.resolve(), SKILL.resolve())
        r = en_baptiste("test", "-r", str(lien / "SKILL.md"))
        self.assertEqual(r.returncode, 0)

    def test_hermes_liste_le_skill_depuis_le_moteur(self):
        if shutil.which("hermes") is None:
            self.skipTest("hermes absent")
        r = subprocess.run(["hermes", "-p", "orchestrator", "skills", "list"], capture_output=True, text=True, timeout=120)
        ligne = [l for l in r.stdout.splitlines() if "paseo-execution" in l]
        self.assertEqual(len(ligne), 1, r.stdout[-400:])
        self.assertIn("external", ligne[0])
        self.assertIn("enabled", ligne[0])


class TestInstallationCrochet(unittest.TestCase):
    """paseo-installer-crochet.sh : pose le crochet dans des réglages jetables, sans rien perdre."""

    SCRIPT = SCRIPTS / "paseo-installer-crochet.sh"
    EXISTANT = {
        "model": "sonnet",
        "enabledPlugins": {"a@b": True},
        "hooks": {
            "Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "echo stop", "timeout": 10}]}],
            "PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "echo avant-edit"}]}],
        },
    }

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="crochet-test-", dir="/tmp"))
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.fichier = self.dossier / "settings.json"

    def ecrire(self, donnees):
        self.fichier.write_text(json.dumps(donnees, indent=2), encoding="utf-8")
        self.fichier.chmod(0o600)

    def lancer(self, *args):
        return subprocess.run(["bash", str(self.SCRIPT), "--settings", str(self.fichier), *args],
                              capture_output=True, text=True)

    def lire(self):
        return json.loads(self.fichier.read_text(encoding="utf-8"))

    def sauvegardes(self):
        return sorted(self.dossier.glob("settings.json.bak.*"))

    def crochets_notres(self, donnees):
        return [g for g in donnees["hooks"]["PreToolUse"]
                if any("paseo-contexte.sh --hook-claude" in h["command"] for h in g["hooks"])]

    def test_ajoute_le_crochet_et_garde_le_reste(self):
        self.ecrire(self.EXISTANT)
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        apres = self.lire()
        self.assertEqual({k: v for k, v in apres.items() if k != "hooks"},
                         {k: v for k, v in self.EXISTANT.items() if k != "hooks"})
        self.assertEqual(apres["hooks"]["Stop"], self.EXISTANT["hooks"]["Stop"])
        self.assertEqual(apres["hooks"]["PreToolUse"][0], self.EXISTANT["hooks"]["PreToolUse"][0])
        notres = self.crochets_notres(apres)
        self.assertEqual(len(notres), 1)
        self.assertEqual(notres[0]["matcher"], "Bash|mcp__paseo__.*")
        self.assertIn(str(SCRIPTS / "paseo-contexte.sh"), notres[0]["hooks"][0]["command"])
        self.assertEqual(len(self.sauvegardes()), 1)
        self.assertEqual(json.loads(self.sauvegardes()[0].read_text(encoding="utf-8")), self.EXISTANT)
        self.assertEqual(self.fichier.stat().st_mode & 0o777, 0o600)

    def test_relance_sans_doublon_ni_nouvelle_sauvegarde(self):
        self.ecrire(self.EXISTANT)
        self.assertEqual(self.lancer().returncode, 0)
        premier = self.fichier.read_text(encoding="utf-8")
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("déjà installé", r.stdout)
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), premier)
        self.assertEqual(len(self.sauvegardes()), 1)

    def test_un_ancien_chemin_est_remplace_sans_doublon(self):
        ancien = dict(self.EXISTANT)
        ancien["hooks"] = {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "bash /ancien/chemin/paseo-contexte.sh --hook-claude"}]}]}
        self.ecrire(ancien)
        self.assertEqual(self.lancer().returncode, 0)
        notres = self.crochets_notres(self.lire())
        self.assertEqual(len(notres), 1)
        self.assertNotIn("/ancien/chemin", notres[0]["hooks"][0]["command"])

    def test_essai_n_ecrit_rien(self):
        self.ecrire(self.EXISTANT)
        avant = self.fichier.read_text(encoding="utf-8")
        r = self.lancer("--essai")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), avant)
        self.assertEqual(self.sauvegardes(), [])

    def test_retirer_ne_retire_que_le_notre(self):
        self.ecrire(self.EXISTANT)
        self.assertEqual(self.lancer().returncode, 0)
        self.assertEqual(self.lancer("--retirer").returncode, 0)
        self.assertEqual(self.lire(), self.EXISTANT)

    def test_fichier_illisible_refuse_sans_rien_changer(self):
        self.fichier.write_text("{ pas du json", encoding="utf-8")
        r = self.lancer()
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), "{ pas du json")
        self.assertEqual(self.sauvegardes(), [])

    def test_fichier_absent_est_cree_en_600(self):
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.crochets_notres(self.lire())), 1)
        self.assertEqual(self.fichier.stat().st_mode & 0o777, 0o600)

    def test_contexte_explicite_et_chemins_refuses(self):
        self.ecrire(self.EXISTANT)
        autre = self.dossier / "moteur" / "paseo-contexte.sh"
        autre.parent.mkdir()
        autre.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        self.assertEqual(self.lancer("--contexte", str(autre)).returncode, 0)
        self.assertIn(str(autre), self.crochets_notres(self.lire())[0]["hooks"][0]["command"])
        avant = self.fichier.read_text(encoding="utf-8")
        espace = self.dossier / "avec espace" / "paseo-contexte.sh"
        espace.parent.mkdir()
        espace.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
        for refuse in (str(espace), "relatif/paseo-contexte.sh", str(self.dossier / "absent.sh")):
            with self.subTest(contexte=refuse):
                self.assertEqual(self.lancer("--contexte", refuse).returncode, 2)
        self.assertEqual(self.fichier.read_text(encoding="utf-8"), avant)

    def test_root_sans_settings_refuse(self):
        if os.geteuid() != 0:
            self.skipTest("le refus ne concerne que root")
        r = subprocess.run(["bash", str(self.SCRIPT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def test_le_crochet_pose_bloque_et_laisse_passer(self):
        """La commande posée lance le vrai crochet : un agent délégué est bloqué, une consultation passe."""
        self.ecrire(self.EXISTANT)
        self.assertEqual(self.lancer().returncode, 0)
        commande = self.crochets_notres(self.lire())[0]["hooks"][0]["command"]
        env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "PASEO_AGENT_ID": "x"}
        for outil, entree, attendu in (
            ("Bash", {"command": "paseo run x"}, 2), ("Bash", {"command": "paseo ls"}, 0),
            ("mcp__paseo__create_agent", {}, 2), ("mcp__paseo__list_agents", {}, 0),
        ):
            with self.subTest(outil=outil, entree=entree):
                r = subprocess.run(commande.split(), input=json.dumps({"tool_name": outil, "tool_input": entree}),
                                   capture_output=True, text=True, env=env)
                self.assertEqual(r.returncode, attendu, r.stderr)


class TestMissionLectureSeule(unittest.TestCase):
    """La recette de mission courte en lecture seule est reliée au skill et ne cite que ce qui existe."""

    def test_reference_reliee_et_presente(self):
        skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("## Mission courte en lecture seule", skill)
        self.assertIn("references/mission-lecture-seule.md", skill)
        reference = SKILL / "references/mission-lecture-seule.md"
        self.assertTrue(reference.is_file())
        texte = reference.read_text(encoding="utf-8")
        for script in set(re.findall(r"paseo-[a-z]+\.(?:sh|py)", texte)):
            self.assertTrue((SCRIPTS / script).is_file(), script)

    def test_recette_interdit_ce_qui_modifierait_le_depot(self):
        texte = (SKILL / "references/mission-lecture-seule.md").read_text(encoding="utf-8")
        for exigence in ("git -C D archive", "aucune commande Git", "ls-remote",
                         "Ne pas lancer `paseo-preflight.sh --avancer`", "Ne pas fermer la session sans accord"):
            self.assertIn(exigence, texte)
        for interdit in ("gh pr merge", "git push", "git fetch", "--amend"):
            self.assertNotIn(interdit, texte)


class TestDocumentationEtPortes(unittest.TestCase):
    def test_format_du_skill(self):
        texte = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(texte.splitlines()), 200)
        self.assertIn("name: paseo-execution", texte)
        for section in ("## Deux modes", "## Point d'arrêt", "## Interdits", "## Preuve attendue"):
            self.assertIn(section, texte)
        for mot in ("Orchestré", "Autonome", "Délégué", "Indéterminé", "--demande-explicite", "--hook-claude"):
            self.assertIn(mot, texte)

    def test_aucune_porte_passee_par_les_modeles_de_brief(self):
        for brief in (SKILL / "templates").glob("*.md"):
            texte = brief.read_text(encoding="utf-8")
            self.assertNotIn("gh pr merge", texte, brief.name)
            self.assertNotIn("--auto", texte, brief.name)
            self.assertNotIn("gh pr ready", texte, brief.name)
        pr = (SKILL / "templates/brief-pr.md").read_text(encoding="utf-8")
        self.assertIn("--draft", pr)
        self.assertIn("Ne fusionne rien", pr)
        self.assertIn("jamais Closes", pr)
        self.assertIn("Lecture seule", (SKILL / "templates/brief-revue.md").read_text(encoding="utf-8"))

    def test_les_scripts_ne_contiennent_ni_eval_ni_bash_c(self):
        for script in SCRIPTS.glob("*.sh"):
            for numero, ligne in enumerate(script.read_text(encoding="utf-8").splitlines(), 1):
                sans_commentaire = ligne.split("#", 1)[0] if not ligne.lstrip().startswith(("'", '"')) else ligne
                self.assertNotRegex(sans_commentaire, r"(^|[\s;&|(])eval\s", f"{script.name}:{numero}")
                self.assertNotRegex(sans_commentaire, r"\bbash\s+-c\b", f"{script.name}:{numero}")
