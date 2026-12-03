"""Tests des scripts du skill paseo-execution, sur des dépôts jetables.

Portables : lancés sous un utilisateur courant (CI), sans sudo, sans démon Paseo et sans GitHub.
`paseo`, `gh` et `id` sont des doublures posées en tête du PATH de test, HOME pointe vers le dossier
jetable. En root, les scripts refusant root, poser PASEO_EXEC_TEST_UTILISATEUR=<compte non root> :
chaque appel passe alors par `sudo -n -u <compte> -H`. Les chemins de test ont des espaces et des accents.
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
UTILISATEUR = os.environ.get("PASEO_EXEC_TEST_UTILISATEUR", "")
SUDO = ["sudo", "-n", "-u", UTILISATEUR, "-H"] if os.geteuid() == 0 else []
GIT = ["git", "-c", "user.name=Essai", "-c", "user.email=essai@example.com", "-c", "core.hooksPath=/dev/null"]
ENV_PROPRE = {k: v for k, v in os.environ.items() if not k.startswith(("PASEO_", "HERMES_SESSION"))}
# Arbre de processus d'une session Hermès (orchestrée) : les scripts qui orchestrent l'exigent.
HERMES_SHELL = (60, 50, ["/usr/bin/bash", "-c", "source /srv/x/.hermes/cache/scratch/hermes-snap-7fdf3c.sh >/dev/null; echo ok"])
HERMES_PY = (50, 1, ["/srv/x/.hermes/tools/python-3.14/bin/python3", "-I", "-c", "import os"])
CHAINE_ORCHESTRE = [(100, 60, ["bash", "x"]), HERMES_SHELL, HERMES_PY]

SPEC = importlib.util.spec_from_file_location("paseo_mesures", MESURES)
assert SPEC is not None and SPEC.loader is not None
MES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MES)


def exiger_compte_non_root():
    if os.geteuid() == 0 and not UTILISATEUR:
        raise unittest.SkipTest("en root sans PASEO_EXEC_TEST_UTILISATEUR : les scripts refusent root")


def en_utilisateur(*cmd, entree=None, cwd=None):
    return subprocess.run([*SUDO, *cmd], input=entree, capture_output=True, text=True, cwd=cwd or "/tmp")


def git(depot, *args):
    r = en_utilisateur(*GIT, "-C", str(depot), *args)
    assert r.returncode == 0, f"git {args} : {r.stderr}"
    return r.stdout.strip()


def ecrire(chemin, texte):
    r = en_utilisateur("tee", str(chemin), entree=texte)
    assert r.returncode == 0, r.stderr


def executable(chemin, texte):
    ecrire(chemin, texte)
    assert en_utilisateur("chmod", "755", str(chemin)).returncode == 0


# Faux paseo : n'accepte que `ls -g --json [--label k=v]`, filtre par label comme le démon.
FAUX_PASEO = """#!/bin/sh
[ "$1" = ls ] || { echo "faux paseo : $*" >&2; exit 9; }
shift; g=0; j=0; label=""
while [ $# -gt 0 ]; do
  case "$1" in -g) g=1 ;; --json) j=1 ;; --label) label="$2"; shift ;; *) echo "faux paseo : option $1" >&2; exit 9 ;; esac
  shift
done
[ "$g$j" = 11 ] || { echo "faux paseo : -g et --json attendus" >&2; exit 9; }
if [ -z "$label" ]; then cat "$FAUX_PASEO_LS"
else jq -c --arg k "${label%%=*}" --arg v "${label#*=}" '[.[] | select((.labels // {})[$k] == $v)]' "$FAUX_PASEO_LS" 2>/dev/null || cat "$FAUX_PASEO_LS"
fi
exit "${FAUX_PASEO_CODE:-0}"
"""
# Faux gh : ne répond que pour le SHA attendu (FAUX_GH_SHA) et les règles de la base preprod.
FAUX_GH = """#!/bin/sh
case "$*" in
  "api repos/compte/depot/commits/$FAUX_GH_SHA/check-runs?per_page=100") f="$FAUX_GH_RUNS" ;;
  "api repos/compte/depot/rules/branches/preprod") f="$FAUX_GH_RULES" ;;
  *) echo "faux gh : $*" >&2; exit 9 ;;
esac
[ -f "$f" ] || exit 1
cat "$f"
"""
# Faux git : journalise chaque appel, et tombe en panne sur demande (FAUX_GIT_PANNE).
FAUX_GIT = """#!/bin/sh
[ -z "$FAUX_GIT_JOURNAL" ] || printf '%s\\n' "$*" >> "$FAUX_GIT_JOURNAL"
for a in "$@"; do
  case "$a" in
    status) [ "$FAUX_GIT_PANNE" = status ] && exit 128 ;;
    ls-remote) if [ "$FAUX_GIT_PANNE" = ls-remote ]; then "$VRAI_GIT" "$@"; exit 128; fi ;;
  esac
done
exec "$VRAI_GIT" "$@"
"""


class DepotJetable(unittest.TestCase):
    """Un dépôt avec main, preprod et des branches de tickets, plus les doublures paseo et gh."""

    @classmethod
    def setUpClass(cls):
        exiger_compte_non_root()
        cls.base = Path(tempfile.mkdtemp(prefix="paseo-test-", dir="/tmp"))
        if SUDO:
            shutil.chown(cls.base, UTILISATEUR, UTILISATEUR)
        cls.faux = cls.base / "faux bin"
        en_utilisateur("mkdir", "-p", str(cls.faux))
        executable(cls.faux / "paseo", FAUX_PASEO)
        executable(cls.faux / "gh", FAUX_GH)
        cls.faux_git = cls.base / "faux git"
        en_utilisateur("mkdir", "-p", str(cls.faux_git))
        executable(cls.faux_git / "git", FAUX_GIT)
        cls.ls_vide = cls.base / "ls vide.json"
        ecrire(cls.ls_vide, "[]\n")
        cls.origin = cls.base / "origine essai.git"
        cls.depot = cls.base / "dépôt avec espaces"
        assert en_utilisateur("git", "init", "-q", "--bare", "-b", "main", str(cls.origin)).returncode == 0
        assert en_utilisateur("git", "clone", "-q", str(cls.origin), str(cls.depot)).returncode == 0
        git(cls.depot, "checkout", "-q", "-b", "main")
        en_utilisateur("mkdir", "-p", str(cls.depot / "code"))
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
        cls.branche("t10", {"code/test_salit.py":
                            "import unittest\n\nclass S(unittest.TestCase):\n    def test_salit(self):\n"
                            "        open('trace.txt', 'w').write('x')\n"},
                    "Test qui salit l'arbre")
        cls.branche("t12", {"code/été.py": "x = 1\n"}, "Ajouter un fichier accentué")
        git(cls.depot, "checkout", "-q", "-b", "t11", "preprod")
        git(cls.depot, "mv", "code/calc.py", "code/calc2.py")
        git(cls.depot, "commit", "-q", "-m", "Renommer calc")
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

    def proc(self, chaine):
        """Faux /proc lisible par le compte de test ; renvoie les variables qui le désignent."""
        d = tempfile.mkdtemp(dir=self.base)
        arbre(d, chaine)
        for racine, dossiers, fichiers in os.walk(d):
            os.chmod(racine, 0o755)
            for n in fichiers:
                os.chmod(os.path.join(racine, n), 0o644)
        return {"PASEO_EXEC_TEST": "1", "PASEO_EXEC_PROC": d, "PASEO_EXEC_PID": str(chaine[0][0])}

    def bash(self, script, *args, chaine=CHAINE_ORCHESTRE, env=None, chemin_avant=None):
        """Lance un script avec les doublures en tête du PATH, HOME jetable et un contexte fabriqué."""
        variables = {"PATH": f"{chemin_avant + ':' if chemin_avant else ''}{self.faux}:{os.environ['PATH']}",
                     "HOME": str(self.base), "FAUX_PASEO_LS": str(self.ls_vide), "VRAI_GIT": shutil.which("git"),
                     # HOME jetable : pas d'identité Git, que `git merge --no-commit` exige (aucun commit n'est fait)
                     "GIT_AUTHOR_NAME": "Essai", "GIT_AUTHOR_EMAIL": "essai@example.com",
                     "GIT_COMMITTER_NAME": "Essai", "GIT_COMMITTER_EMAIL": "essai@example.com",
                     **(self.proc(chaine) if chaine else {}), **(env or {})}
        return en_utilisateur("env", "-u", "PASEO_AGENT_ID", "-u", "PASEO_WORKSPACE_ID",
                              *[f"{k}={v}" for k, v in variables.items()], "bash", str(script), *args)

    def json_jetable(self, nom, donnees):
        chemin = self.base / nom
        ecrire(chemin, json.dumps(donnees))
        return str(chemin)


class TestPreflight(DepotJetable):
    def lancer(self, *args):
        return self.bash(PREFLIGHT, "--depot", str(self.depot), *args)

    def test_refuse_root(self):
        """Sans être root : un faux `id` répond 0, le script doit refuser sans citer de compte personnel."""
        faux_root = self.base / "faux root"
        en_utilisateur("mkdir", "-p", str(faux_root))
        executable(faux_root / "id", "#!/bin/sh\necho 0\n")
        for script in (PREFLIGHT, VERIFIER, COMBINE):
            with self.subTest(script=script.name):
                r = self.bash(script, "--depot", str(self.depot), chemin_avant=str(faux_root))
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("root", r.stderr)
                self.assertNotIn("bapt" + "iste", r.stderr)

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
        r = self.bash(PREFLIGHT, "--depot", "relatif/chemin")
        self.assertEqual(r.returncode, 2)
        r = self.bash(PREFLIGHT, "--depot", "/nexiste/pas/du/tout")
        self.assertEqual(r.returncode, 2)

    def test_pas_un_depot(self):
        r = self.bash(PREFLIGHT, "--depot", "/tmp", "--sans-reseau")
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

    def references(self):
        return git(self.depot, "for-each-ref", "--format=%(refname) %(objectname)")

    def avancer_origin(self, nom):
        ailleurs = self.base / "autre clone"
        if not ailleurs.exists():
            self.assertEqual(en_utilisateur("git", "clone", "-q", "-b", "preprod", str(self.origin), str(ailleurs)).returncode, 0)
        git(ailleurs, "pull", "-q", "--ff-only")
        ecrire(ailleurs / f"{nom}.txt", "x\n")
        git(ailleurs, "add", "-A")
        git(ailleurs, "commit", "-q", "-m", f"Commit distant {nom}")
        git(ailleurs, "push", "-q", "origin", "preprod")

    def remettre_en_etat(self):
        git(self.depot, "checkout", "-q", "preprod")
        git(self.depot, "fetch", "-q", "origin", "preprod")
        git(self.depot, "reset", "-q", "--hard", "origin/preprod")
        for b in git(self.depot, "for-each-ref", "--format=%(refname:short)", "refs/heads/t*").split():
            git(self.depot, "rebase", "-q", "preprod", b)
        git(self.depot, "checkout", "-q", "t5")

    def test_base_obsolete_lue_sans_fetch_et_avancer_refuse(self):
        self.addCleanup(self.remettre_en_etat)
        self.avancer_origin("retard")
        git(self.depot, "checkout", "-q", "preprod")
        avant = self.references()
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("différent de origin/preprod", r.stdout)
        self.assertEqual(self.references(), avant)
        journal = self.base / "journal refus avancer.txt"
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod", "--avancer",
                      chemin_avant=str(self.faux_git), env={"FAUX_GIT_JOURNAL": str(journal)})
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("--avancer", r.stdout + r.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual(self.references(), avant)
        self.assertFalse((self.depot / "retard.txt").exists())
        ecrire(self.depot / "local.txt", "l\n")
        git(self.depot, "add", "-A")
        git(self.depot, "commit", "-q", "-m", "Commit local")
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("en retard ou divergé", r.stdout)

    def test_identifiants_ambigus_refuses(self):
        for ids in ((None,), ("",), ("a", "a")):
            with self.subTest(ids=ids):
                agents = [dict(status="idle", labels={"harness-orchestre": "hermes"},
                               **({"id": i} if i is not None else {})) for i in ids]
                ls = self.json_jetable("ls identifiants.json", agents)
                r = self.bash(PREFLIGHT, "--depot", str(self.depot), env={"FAUX_PASEO_LS": ls})
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("identifiant", r.stdout)

    def test_etat_distant_inconnu_refuse(self):
        """Base locale présente, absente d'origin : refus à cause du distant, pas de la base locale."""
        git(self.depot, "branch", "locale-seule", "preprod")
        self.addCleanup(git, self.depot, "branch", "-q", "-D", "locale-seule")
        r = self.lancer("--base", "locale-seule")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("base locale locale-seule", r.stdout)
        self.assertIn("illisible par ls-remote", r.stdout)

    def test_git_en_panne_vaut_echec_sans_changement(self):
        self.addCleanup(self.remettre_en_etat)
        self.avancer_origin("panne")
        git(self.depot, "checkout", "-q", "preprod")
        avant = self.references()
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod",
                      chemin_avant=str(self.faux_git), env={"FAUX_GIT_PANNE": "ls-remote"})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.references(), avant)
        self.assertFalse((self.depot / "panne.txt").exists())
        # ls-remote qui imprime le bon SHA puis échoue, base à jour : pas de succès non plus.
        git(self.depot, "fetch", "-q", "origin", "preprod")
        git(self.depot, "merge", "-q", "--ff-only", "origin/preprod")
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod",
                      chemin_avant=str(self.faux_git), env={"FAUX_GIT_PANNE": "ls-remote"})
        self.assertEqual(r.returncode, 1, r.stdout)

    def test_sans_reseau_n_est_jamais_pret(self):
        r = self.lancer("--sans-reseau")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("INCOMPLET", r.stdout)

    def test_concurrence_avant_toute_lecture_git(self):
        journal = self.base / "journal git.txt"
        ls = self.json_jetable("ls actif2.json", [{"id": "b", "status": "running", "labels": {}}])
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod", chemin_avant=str(self.faux_git),
                      env={"FAUX_PASEO_LS": ls, "FAUX_GIT_JOURNAL": str(journal)})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertFalse(journal.exists() and journal.read_text().strip(), "aucun appel git avant le refus")

    def test_concurrence_echouee_aucun_changement_git(self):
        self.addCleanup(self.remettre_en_etat)
        self.avancer_origin("concurrence")
        git(self.depot, "checkout", "-q", "preprod")
        avant = self.references()
        ls = self.json_jetable("ls actif.json", [{"id": "a", "status": "running", "labels": {"harness-orchestre": "autonome"}}])
        r = self.bash(PREFLIGHT, "--depot", str(self.depot), "--base", "preprod", env={"FAUX_PASEO_LS": ls})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("hors de l'orchestration harness-orchestre=hermes", r.stdout)
        self.assertEqual(self.references(), avant)
        self.assertFalse((self.depot / "concurrence.txt").exists())


class TestVerifier(DepotJetable):
    def lancer(self, *args, branche="t5", env=None):
        git(self.depot, "checkout", "-q", branche)
        return self.bash(VERIFIER, "--worktree", str(self.depot), "--base", "preprod", *args, env=env)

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

    def test_nom_de_fichier_multiligne_autorise_dans_son_dossier(self):
        nom = "code/ligne\nsuivante.txt"
        git(self.depot, "checkout", "-q", "t5")
        ecrire(self.depot / nom, "contenu\n")
        git(self.depot, "add", "--", nom)
        git(self.depot, "commit", "-q", "-m", "Chemin multiligne")
        self.addCleanup(git, self.depot, "reset", "-q", "--hard", "HEAD^")
        r = self.lancer("--commits", "2", "--autorises", "code", "--verif", "true")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_fichier_hors_perimetre(self):
        r = self.lancer("--autorises", "code/b.py")
        self.assertEqual(r.returncode, 1)
        self.assertIn("hors périmètre : code/a.py", r.stdout)

    def test_arbre_sale(self):
        git(self.depot, "checkout", "-q", "t5")
        ecrire(self.depot / "code/intrus.txt", "x\n")
        try:
            r = self.bash(VERIFIER, "--worktree", str(self.depot), "--base", "preprod")
            self.assertEqual(r.returncode, 1)
            self.assertIn("arbre non propre", r.stdout)
        finally:
            en_utilisateur("rm", "-f", str(self.depot / "code/intrus.txt"))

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
                    r = self.bash(VERIFIER, "--worktree", str(self.depot), *(["--base", "preprod"] if args[0] != "--base" else []), *args)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_tests_qui_salissent_l_arbre(self):
        self.addCleanup(en_utilisateur, "rm", "-f", str(self.depot / "code/trace.txt"))
        r = self.lancer("--verif", "python3 -m unittest", "--dossier-verif", "code", branche="t10")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("tests : code 0", r.stdout)
        self.assertIn("après les tests : arbre non propre", r.stdout)

    def test_renommage_depuis_un_fichier_hors_perimetre(self):
        r = self.lancer("--autorises", "code/calc2.py", branche="t11")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("hors périmètre : code/calc.py", r.stdout)

    def test_tests_non_lances_ne_sont_pas_presentes_comme_reussis(self):
        r = self.lancer()
        self.assertIn("tests non lancés", r.stdout)
        self.assertNotIn("tests : code 0", r.stdout)

    def ci(self, runs, regles=None, code_attendu=1):
        env = {"FAUX_GH_SHA": git(self.depot, "rev-parse", "t5")}
        if runs is not None:
            env["FAUX_GH_RUNS"] = self.json_jetable("runs.json", runs)
        if regles is not None:
            env["FAUX_GH_RULES"] = self.json_jetable("regles.json", regles)
        r = self.lancer("--depot-gh", "compte/depot", env=env)
        self.assertEqual(r.returncode, code_attendu, r.stdout)
        return r.stdout

    @staticmethod
    def cr(nom, status="completed", conclusion="success", app=1):
        return {"name": nom, "status": status, "conclusion": conclusion, "app": {"id": app}}

    def test_ci_verte_seulement_si_tout_reussit_sur_le_sha(self):
        regle = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "tests"}]}}]
        sortie = self.ci({"total_count": 2, "check_runs": [self.cr("tests"), self.cr("gitleaks")]}, regle, 0)
        self.assertIn("CI de", sortie)
        self.assertIn("contrôles requis présents et verts : tests", sortie)

    def test_ci_non_verte(self):
        regle = [{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": "tests"}]}}]
        cas = {
            "aucun run": ({"total_count": 0, "check_runs": []}, "INCOMPLET"),
            "en attente": ({"check_runs": [self.cr("tests", "queued", None)]}, "INCOMPLET"),
            "en cours": ({"check_runs": [self.cr("tests", "in_progress", None)]}, "INCOMPLET"),
            "waiting": ({"check_runs": [self.cr("tests", "waiting", None)]}, "INCOMPLET"),
            "neutral": ({"check_runs": [self.cr("tests", conclusion="neutral")]}, "INCOMPLET"),
            "skipped": ({"check_runs": [self.cr("tests", conclusion="skipped")]}, "INCOMPLET"),
            "action_required": ({"check_runs": [self.cr("tests", conclusion="action_required")]}, "INCOMPLET"),
            "stale": ({"check_runs": [self.cr("tests", conclusion="stale")]}, "INCOMPLET"),
            "cancelled": ({"check_runs": [self.cr("tests", conclusion="cancelled")]}, "INCOMPLET"),
            "failure": ({"check_runs": [self.cr("tests", conclusion="failure")]}, "ECHEC"),
            "timed_out": ({"check_runs": [self.cr("tests", conclusion="timed_out")]}, "ECHEC"),
            "requis absent": ({"check_runs": [self.cr("gitleaks")]}, "INCOMPLET"),
            "json illisible": ("pas du json", "INCOMPLET"),
            "erreur API": (None, "INCOMPLET"),
        }
        for nom, (runs, mot) in cas.items():
            with self.subTest(nom):
                sortie = self.ci(runs, regle)
                lignes = [l for l in sortie.splitlines() if "CI" in l or "contrôle" in l]
                self.assertTrue(any(l.startswith(mot) for l in lignes), sortie)
        with self.subTest("règles illisibles"):
            sortie = self.ci({"check_runs": [self.cr("tests")]}, None)
            self.assertIn("INCOMPLET", sortie)

    def test_ci_sur_preuves_partielles_n_est_pas_verte(self):
        regle_app = [{"type": "required_status_checks", "parameters": {"required_status_checks": [
            {"context": "tests", "integration_id": 42}]}}]
        cas = {
            "autre application": ({"total_count": 1, "check_runs": [self.cr("tests", app=7)]}, regle_app),
            "page incomplète": ({"total_count": 101, "check_runs": [self.cr("tests", app=42)]}, regle_app),
            "aucune règle": ({"total_count": 1, "check_runs": [self.cr("tests")]}, []),
        }
        for nom, (runs, regles) in cas.items():
            with self.subTest(nom):
                self.assertIn("INCOMPLET", self.ci(runs, regles))
        self.ci({"total_count": 1, "check_runs": [self.cr("tests", app=42)]}, regle_app, 0)

    def test_tests_qui_deplacent_la_base(self):
        sha = git(self.depot, "rev-parse", "preprod")
        self.addCleanup(git, self.depot, "branch", "-f", "preprod", sha)
        r = self.lancer("--verif", "git branch -f preprod HEAD")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("après les tests : références modifiées", r.stdout)

    def test_nom_de_fichier_accentue_dans_le_perimetre(self):
        r = self.lancer("--autorises", "code", branche="t12")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("code/été.py", r.stdout)

    def test_worktree_pas_un_depot(self):
        r = self.bash(VERIFIER, "--worktree", "/tmp", "--base", "preprod")
        self.assertEqual(r.returncode, 1)


class TestCombine(DepotJetable):
    def lancer(self, *branches, **options):
        args = [a for b in branches for a in ("--branche", b)]
        return self.bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--dans", str(self.base), *args,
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
        r = self.bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5")
        self.assertEqual(r.returncode, 2)
        r = self.bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "absente")
        self.assertEqual(r.returncode, 2)
        self.assertIn("introuvable", r.stderr)
        r = self.bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "-x")
        self.assertEqual(r.returncode, 2)
        r = self.bash(COMBINE, "--depot", str(self.depot), "--base", "preprod", "--branche", "t5", "--branche", "t6", "--dans", "/nexiste/pas")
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


# ----------------------------------------------------------------------------------------------------------
# Phase 05.4 : contexte d'exécution, délégations récursives, concurrence, disponibilité du skill.

CONTEXTE = SCRIPTS / "paseo-contexte.sh"
SKILL = RACINE / "skills/paseo-execution"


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
BASH = (90, 80, ["/bin/bash", "-c", "source /srv/u/.claude/shell-snapshots/s.sh; echo hermes-snap-abc.sh /.paseo/ Paseo Daemon"])
CLAUDE = (80, 70, ["/srv/u/.local/bin/claude", "--output-format", "stream-json"])
PASEO = (70, 1, "Paseo Daemon")
TMUX = (70, 1, ["tmux: server"])
CHAINE_AUTONOME = [SCRIPT, BASH, CLAUDE, TMUX]
SCRIPT_BAS = (100, 99, ["bash", "x"])   # parent 99 absent : chaîne coupée
ACTIVATION = {"PASEO_EXEC_AUTONOME": "1"}


class TestContexte(unittest.TestCase):
    def test_delegue_sous_paseo(self):
        self.assertEqual(contexte([SCRIPT, BASH, CLAUDE, PASEO]), ("delegue", 3))
        self.assertEqual(contexte([SCRIPT, BASH, CLAUDE, PASEO], **ACTIVATION), ("delegue", 3))

    def test_delegue_par_variables_paseo_meme_avec_chaine_hermes(self):
        self.assertEqual(contexte(CHAINE_ORCHESTRE)[0], "orchestre")
        self.assertEqual(contexte(CHAINE_ORCHESTRE, PASEO_AGENT_ID="abc"), ("delegue", 3))
        self.assertEqual(contexte(CHAINE_ORCHESTRE, PASEO_WORKSPACE_ID="wks_x"), ("delegue", 3))

    def test_un_texte_de_commande_qui_cite_paseo_ou_hermes_ne_prouve_rien(self):
        # BASH cite "hermes-snap", "/.paseo/" et "Paseo Daemon" dans son argument : autonome quand même.
        self.assertEqual(contexte(CHAINE_AUTONOME, **ACTIVATION), ("autonome", 0))
        trompeur = (80, 1, ["python3", "-c", "x /.hermes/hermes-agent hermes_cli Paseo Daemon"])
        self.assertEqual(contexte([SCRIPT, (90, 80, ["bash", "x"]), trompeur])[0], "autonome")

    def test_orchestre_par_hermes(self):
        self.assertEqual(contexte(CHAINE_ORCHESTRE), ("orchestre", 0))

    def test_agent_lance_par_hermes_est_delegue(self):
        chaine = [(100, 90, ["bash", "x"]), BASH, (80, 60, ["/srv/u/.local/bin/claude", "-p", "x"]), HERMES_SHELL, HERMES_PY]
        self.assertEqual(contexte(chaine), ("delegue", 3))

    def test_autonome_sans_activation_refuse(self):
        """Le mode autonome n'est permis que si l'utilisateur a posé PASEO_EXEC_AUTONOME=1."""
        self.assertEqual(contexte(CHAINE_AUTONOME), ("autonome", 3))
        for valeur in ("", "0", "oui", "1 "):
            with self.subTest(valeur=valeur):
                self.assertEqual(contexte(CHAINE_AUTONOME, PASEO_EXEC_AUTONOME=valeur), ("autonome", 3))
        self.assertEqual(contexte(CHAINE_AUTONOME, **ACTIVATION), ("autonome", 0))

    def test_indetermine_chaine_coupee_ou_absente(self):
        self.assertEqual(contexte([SCRIPT, BASH], **ACTIVATION)[0], "indetermine")   # le parent 80 n'existe pas
        self.assertEqual(contexte(None)[0], "indetermine")                           # aucun /proc lisible
        profonde = [(1000 + i, 1001 + i, ["bash", "x"]) for i in range(60)]
        self.assertEqual(contexte(profonde)[0], "indetermine")                       # chaîne trop longue

    def test_chaine_incomplete_avant_tout_signal(self):
        with tempfile.TemporaryDirectory() as d:
            arbre(d, CHAINE_AUTONOME)
            (Path(d) / "80" / "cmdline").unlink()          # parent dont la ligne de commande est illisible
            e = {**ENV_PROPRE, **ACTIVATION, "PASEO_EXEC_TEST": "1", "PASEO_EXEC_PROC": d, "PASEO_EXEC_PID": "100"}
            r = subprocess.run(["bash", str(CONTEXTE)], capture_output=True, text=True, env=e)
        self.assertEqual((r.stdout.split()[1], r.returncode), ("indetermine", 3), r.stdout)
        coupee = [(100, 60, ["bash", "x"]), (60, 55, HERMES_SHELL[2])]   # shell Hermès, parent 55 absent
        self.assertEqual(contexte(coupee), ("indetermine", 3))

    def test_vrai_contexte_de_cette_session(self):
        """La session qui lance les tests est Hermès : le vrai arbre de processus doit le dire."""
        if os.environ.get("HERMES_AGENT") != "true":
            self.skipTest("lit le vrai arbre de processus : réservé à une session Hermès (HERMES_AGENT=true)")
        r = subprocess.run([*SUDO, "bash", str(CONTEXTE)], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.split()[1]), (0, "orchestre"), r.stdout + r.stderr)

    def test_refus_dans_un_vrai_agent_delegue_par_les_variables(self):
        r = subprocess.run(["bash", str(CONTEXTE)], capture_output=True, text=True,
                           env={**ENV_PROPRE, "PASEO_AGENT_ID": "x"})
        self.assertEqual((r.returncode, r.stdout.split()[1]), (3, "delegue"))


P = "pa" + "seo"   # le crochet du poste refuserait une commande qui cite ces mots en clair


class TestCrochetClaude(unittest.TestCase):
    """paseo-contexte.sh --hook-claude, avec un faux `paseo` : aucun appel au vrai démon."""

    @classmethod
    def setUpClass(cls):
        cls.dossier = Path(tempfile.mkdtemp(prefix="crochet-", dir="/tmp"))
        cls.faux = cls.dossier / "bin"
        cls.faux.mkdir()
        (cls.faux / "paseo").write_text(FAUX_PASEO, encoding="utf-8")
        os.chmod(cls.faux / "paseo", 0o755)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dossier)

    def ls(self, agents, nom="ls.json"):
        f = self.dossier / nom
        f.write_text(agents if isinstance(agents, str) else json.dumps(agents), encoding="utf-8")
        return str(f)

    def lancer(self, entree, chaine=None, env=None):
        """entree : texte d'une commande Bash, ou dict JSON du crochet, ou texte brut (str de bytes)."""
        if isinstance(entree, str):
            entree = {"tool_name": "Bash", "tool_input": {"command": entree}}
        donnees = entree if isinstance(entree, bytes) else json.dumps(entree).encode()
        with tempfile.TemporaryDirectory() as d:
            e = {**ENV_PROPRE, "PATH": f"{self.faux}:{os.environ['PATH']}", "HOME": str(self.dossier),
                 "FAUX_PASEO_LS": self.ls([], "ls vide.json")}
            if chaine is None:
                e["PASEO_AGENT_ID"] = "x"
            else:
                arbre(d, chaine)
                e.update({"PASEO_EXEC_TEST": "1", "PASEO_EXEC_PROC": d, "PASEO_EXEC_PID": str(chaine[0][0])})
            e.update(env or {})
            return subprocess.run(["bash", str(CONTEXTE), "--hook-claude"], input=donnees, capture_output=True, env=e)

    @staticmethod
    def mcp(outil):
        return {"tool_name": f"mcp__{P}__{outil}", "tool_input": {}}

    def test_bloque_les_lancements_dans_un_agent_delegue(self):
        for c in (f'{P} run --provider claude "x"', f"{P} --home /srv/u/.{P} send abc hi",
                  f"sudo -n -u u -H {P} workspace create --isolation local", f"/srv/u/.local/bin/{P} --json run -q x",
                  f"cd d && {P} schedule create --cron '* * * * *' x", f"{P} heartbeat create --cron x y",
                  f"{P} agent run x", f"{P} clone o/r", f"{P} import abc"):
            with self.subTest(commande=c):
                r = self.lancer(c)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn(b"paseo-execution", r.stderr)

    def test_bloque_les_commandes_enveloppees_et_indirectes(self):
        for c in (f'bash -c "{P} run x"', f"sh -c '{P} send a b'", f"bash -lc '{P} run x'",
                  f"echo a | xargs {P} send", f"echo a | xargs -I{{}} {P} send {{}} hi", f"env A=1 {P} run x",
                  f"sudo -u u env {P} run x", f'echo "$({P} run x)"', f"echo `{P} run x`", f"timeout 5 {P} run x",
                  f"{P} terminal send-keys t1 ls Enter", f"{P} schedule run-once s1", f"{P} agent mode a1 auto",
                  f"{P} agent update a1", f"{P} permit allow p1", f"{P} stop a1", f"{P} delete a1"):
            with self.subTest(commande=c):
                self.assertEqual(self.lancer(c).returncode, 2)
        codex = {"tool_name": "Bash", "tool_input": {"command": ["bash", "-lc", f"{P} run x"]}}
        self.assertEqual(self.lancer(codex).returncode, 2)

    def test_bloque_les_outils_mcp_de_lancement_et_indirects(self):
        for outil in ("create_agent", "send_agent_prompt", "create_schedule", "create_heartbeat", "create_workspace",
                      "run_schedule_once", "send_terminal_keys", "update_agent", "set_agent_mode",
                      "respond_to_permission", "kill_agent", "archive_agent", "outil_inconnu"):
            with self.subTest(outil=outil):
                self.assertEqual(self.lancer(self.mcp(outil)).returncode, 2)
        for outil in ("list_agents", "get_agent_status", "get_agent_activity", "list_schedules", "capture_terminal"):
            with self.subTest(outil=outil):
                self.assertEqual(self.lancer(self.mcp(outil)).returncode, 0)

    def test_laisse_passer_la_lecture_et_le_developpement(self):
        for c in (f"{P} logs abc --tail 5", f"{P} ls --json", f"{P} inspect abc", f"{P} terminal create --workspace w",
                  f"{P} workspace ls", f"{P} wait abc", f"{P} status", f"{P} provider ls", f"{P} provider models claude",
                  f"git commit -m '{P} run'", f"echo {P} runner", f'grep -rn "{P} run" docs', "ls -la",
                  "python3 -m unittest discover -s tests", f"bash -c 'git status'", f"{P} --version"):
            with self.subTest(commande=c):
                self.assertEqual(self.lancer(c).returncode, 0, self.lancer(c).stderr)

    def test_orchestre_peut_lancer(self):
        self.assertEqual(self.lancer(f'{P} run --provider claude "x"', chaine=CHAINE_ORCHESTRE).returncode, 0)

    def test_erreur_d_entree_ou_de_classement_refuse(self):
        for entree in (b"pas du json", b"[]", b'{"tool_input": {}}', {"tool_name": "Bash", "tool_input": "x"},
                       {"tool_name": "Bash", "tool_input": {"command": 3}}, f'{P} run "x'):
            with self.subTest(entree=entree):
                self.assertEqual(self.lancer(entree).returncode, 2)
        # Erreur du classeur lui-même (python3 introuvable) : refus, jamais autorisation.
        vide = self.dossier / "sans python"
        vide.mkdir(exist_ok=True)
        for outil in ("bash", "awk", "cat"):
            if not (vide / outil).exists():
                (vide / outil).symlink_to(shutil.which(outil))
        r = self.lancer("ls -la", env={"PATH": str(vide)})
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_erreur_refusee_dans_tous_les_contextes(self):
        entrees = (b"{", b"pas du json", b"[]", b"null", {"tool_name": "Bash"}, {"tool_name": "Bash", "tool_input": []},
                   {"tool_name": "Bash", "tool_input": {}}, {"tool_name": "Bash", "tool_input": {"command": ""}},
                   {"tool_name": "Bash", "tool_input": {"command": 3}}, {"tool_name": "Read", "tool_input": []},
                   f'{P} run "x')
        contextes = {"orchestre": (CHAINE_ORCHESTRE, None), "autonome": (CHAINE_AUTONOME, ACTIVATION),
                     "delegue": (None, None), "indetermine": ([SCRIPT_BAS], ACTIVATION)}
        for nom, (chaine, env) in contextes.items():
            for entree in entrees:
                with self.subTest(contexte=nom, entree=entree):
                    self.assertEqual(self.lancer(entree, chaine=chaine, env=env).returncode, 2)

    def test_concurrence_au_lancement_en_contexte_orchestre(self):
        def agents(statut, label=None):
            return self.ls([{"id": "b", "status": statut, "labels": {"harness-orchestre": label} if label else {}}], "autres.json")
        lancements = (f"{P} run x", self.mcp("create_agent"), self.mcp("run_schedule_once"), self.mcp("create_schedule"))
        envois = (f"{P} send a1 suite", self.mcp("send_agent_prompt"))
        attendu = {("running", None): 2, ("initializing", "autonome"): 2, ("error", None): 2, ("autre", None): 2,
                   ("idle", None): 0, ("closed", None): 0, ("running", "hermes"): 0}
        for (statut, label), code in attendu.items():
            for entree in lancements:
                with self.subTest(statut=statut, label=label, entree=entree):
                    r = self.lancer(entree, chaine=CHAINE_ORCHESTRE, env={"FAUX_PASEO_LS": agents(statut, label)})
                    self.assertEqual(r.returncode, code, r.stderr)
            for entree in envois:   # le pilote relance ses agents idle même si un autre agent travaille
                with self.subTest(statut=statut, label=label, envoi=entree):
                    r = self.lancer(entree, chaine=CHAINE_ORCHESTRE, env={"FAUX_PASEO_LS": agents(statut, label)})
                    self.assertEqual(r.returncode, 0, r.stderr)
        r = self.lancer(f"{P} run x", chaine=CHAINE_ORCHESTRE, env={"FAUX_PASEO_LS": self.ls("pas du json", "autres.json")})
        self.assertEqual(r.returncode, 2)

    def test_mots_cles_redirections_et_lignes_du_shell(self):
        for c in (f"if true; then {P} run x; fi", f"if false; then :; else {P} run x; fi", f"while true; do {P} send a b; done",
                  f"for i in 1; do {P} run x; done", f"{{ {P} run x; }}", f"! {P} run x", f"time {P} run x",
                  f"case a in a) {P} run x;; esac", f"echo a\n{P} run x", f"2>/dev/null {P} run x", f"> f {P} run x",
                  f"{P} \\\nrun x", f"eval '{P} run x'", f"cat <({P} run x)", f"(({P} run x))", f"echo $(echo $({P} run x))"):
            with self.subTest(commande=c):
                self.assertEqual(self.lancer(c.replace("\\n", "\n")).returncode, 2)

    def test_noms_mcp_paseo_insensibles_a_la_casse(self):
        for outil in ("mcp__Paseo__kill_agent", "mcp__team_paseo__kill_agent", "mcp__team-paseo__kill_agent",
                      "mcp__PASEO__create_agent", "MCP__paseo__run_schedule_once"):
            with self.subTest(outil=outil):
                self.assertEqual(self.lancer({"tool_name": outil, "tool_input": {}}).returncode, 2)
        self.assertEqual(self.lancer({"tool_name": "mcp__Paseo__list_agents", "tool_input": {}}).returncode, 0)

    def test_apostrophes_simples_sans_substitution(self):
        for c in (f"printf '%s' '$({P} run x)'", f"echo '`{P} run x`'", f"git commit -m 'voir $({P} run)'"):
            with self.subTest(commande=c):
                self.assertEqual(self.lancer(c).returncode, 0, self.lancer(c).stderr)
        for c in (f'printf "%s" "$({P} run x)"', f"echo 'a' \"$({P} run x)\"", f"echo '$(x)'$({P} run x)"):
            with self.subTest(commande=c):
                self.assertEqual(self.lancer(c).returncode, 2)

    def test_indetermine_refuse_les_voies_indirectes(self):
        for entree in (self.mcp("run_schedule_once"), f"bash -c '{P} send a b'"):
            with self.subTest(entree=entree):
                self.assertEqual(self.lancer(entree, chaine=[SCRIPT_BAS], env=ACTIVATION).returncode, 2)
        self.assertEqual(self.lancer(f"{P} ls", chaine=[SCRIPT_BAS]).returncode, 0)

    def test_autonome_sans_activation_refuse(self):
        r = self.lancer(f"{P} run x", chaine=CHAINE_AUTONOME)
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"PASEO_EXEC_AUTONOME", r.stderr)
        self.assertEqual(self.lancer(self.mcp("create_agent"), chaine=CHAINE_AUTONOME).returncode, 2)
        self.assertEqual(self.lancer(f"{P} ls", chaine=CHAINE_AUTONOME).returncode, 0)

    def test_autonome_active_et_concurrence(self):
        """Seuls initializing et running bloquent ; idle et closed passent ; tout le reste est ambigu."""
        def agents(statut):
            return [{"id": "a", "status": statut, "labels": {"harness-orchestre": "hermes"}}]
        attendu = {"idle": 0, "closed": 0, "initializing": 2, "running": 2, "error": 2, "inconnu": 2, None: 2}
        for statut, code in attendu.items():
            for entree in (f"{P} run x", self.mcp("create_agent")):
                with self.subTest(statut=statut, entree=entree):
                    r = self.lancer(entree, chaine=CHAINE_AUTONOME, env={**ACTIVATION, "FAUX_PASEO_LS": self.ls(agents(statut))})
                    self.assertEqual(r.returncode, code, r.stderr)
        for illisible in ("pas du json", '{"a": 1}', ""):
            with self.subTest(liste=illisible):
                r = self.lancer(f"{P} run x", chaine=CHAINE_AUTONOME, env={**ACTIVATION, "FAUX_PASEO_LS": self.ls(illisible)})
                self.assertEqual(r.returncode, 2)
        r = self.lancer(f"{P} run x", chaine=CHAINE_AUTONOME, env={**ACTIVATION, "FAUX_PASEO_CODE": "1"})
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.lancer(f"{P} run x", chaine=CHAINE_AUTONOME, env=ACTIVATION).returncode, 0)


class TestGardeOrchestration(DepotJetable):
    """Les scripts qui préparent un lancement refusent hors orchestration, avant de toucher au dépôt."""

    def lancer(self, script, *args, chaine=CHAINE_ORCHESTRE, env=None):
        return self.bash(script, "--depot", str(self.depot), *args, chaine=chaine, env=env)

    def test_delegue_refuse_preflight_et_combine(self):
        for script, extra in ((PREFLIGHT, []), (COMBINE, ["--base", "preprod", "--branche", "t5", "--branche", "t6"])):
            with self.subTest(script=script.name):
                r = self.lancer(script, *extra, env={"PASEO_AGENT_ID": "x"})
                self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
                self.assertIn("orchestration interdite", r.stdout)

    def test_indetermine_refuse(self):
        r = self.lancer(PREFLIGHT, "--demande-explicite", chaine=[SCRIPT_BAS], env=ACTIVATION)
        self.assertEqual(r.returncode, 3, r.stdout)
        self.assertIn("indetermine", r.stdout)

    def test_autonome_exige_l_activation_et_la_demande(self):
        cas = (([], {}, 3), (["--demande-explicite"], {}, 3), ([], ACTIVATION, 3), (["--demande-explicite"], ACTIVATION, 0))
        for args, env, code in cas:
            with self.subTest(args=args, env=env):
                r = self.lancer(PREFLIGHT, *args, chaine=CHAINE_AUTONOME, env=env)
                self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn("autonome, activé et demandé explicitement", r.stdout)
        self.assertIn("aucun agent actif hors de l'orchestration harness-orchestre=autonome", r.stdout)

    def test_concurrence_selon_le_statut(self):
        attendu = {"idle": 0, "closed": 0, "initializing": 1, "running": 1, "error": 1, "autre": 1}
        for statut, code in attendu.items():
            with self.subTest(statut=statut):
                ls = self.json_jetable("ls.json", [{"id": "a", "status": statut, "labels": {"harness-orchestre": "hermes"}}])
                r = self.lancer(PREFLIGHT, "--demande-explicite", chaine=CHAINE_AUTONOME, env={**ACTIVATION, "FAUX_PASEO_LS": ls})
                self.assertEqual(r.returncode, code, r.stdout)
        ls = self.json_jetable("ls.json", "pas une liste")
        r = self.lancer(PREFLIGHT, "--demande-explicite", chaine=CHAINE_AUTONOME, env={**ACTIVATION, "FAUX_PASEO_LS": ls})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("illisible", r.stdout)

    def test_orchestre_passe_et_controle_les_sessions_autonomes(self):
        r = self.lancer(PREFLIGHT)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("orchestré par Hermès", r.stdout)
        self.assertIn("aucun agent actif hors de l'orchestration harness-orchestre=hermes", r.stdout)

    def test_verifier_reste_utilisable_par_un_agent_delegue(self):
        r = self.bash(VERIFIER, "--worktree", str(self.depot), "--base", "preprod", chaine=None, env={"PASEO_AGENT_ID": "x"})
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestDisponibilite(unittest.TestCase):
    """Contrôle d'une installation réelle (liens et profils Hermès), pas du code : il lit le poste.

    Lancé seulement si PASEO_EXEC_INSTALLATION désigne le moteur installé ; HERMES_HOME désigne
    le dossier d'Hermès (par défaut ~/.hermes)."""

    def setUp(self):
        installe = os.environ.get("PASEO_EXEC_INSTALLATION", "")
        if not installe or RACINE.resolve() != Path(installe).resolve():
            self.skipTest("contrôle d'installation : poser PASEO_EXEC_INSTALLATION=<moteur installé> pour le lancer")

    def test_une_seule_source_de_verite(self):
        self.assertTrue((SKILL / "SKILL.md").is_file())
        hermes = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
        copies = []
        for dossier in [*hermes.glob("profiles/*/skills"), hermes / "skills",
                        Path.home() / ".claude/skills", Path.home() / ".agents/skills"]:
            for chemin in dossier.rglob("paseo-execution"):
                if chemin.is_dir() and chemin.resolve() != SKILL.resolve():
                    copies.append(str(chemin))
        self.assertEqual(copies, [], "seules des liaisons vers le moteur sont permises")

    def test_claude_code_lit_le_skill_par_un_lien(self):
        lien = Path.home() / ".claude/skills/paseo-execution"
        self.assertTrue(lien.is_symlink(), "lien Claude Code absent : relier avec le mécanisme d'installation")
        self.assertEqual(lien.resolve(), SKILL.resolve())
        self.assertTrue(os.access(lien / "SKILL.md", os.R_OK))

    def test_hermes_liste_le_skill_depuis_le_moteur(self):
        if shutil.which("hermes") is None:
            self.skipTest("hermes absent du PATH")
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
        self.assertEqual(notres[0]["matcher"], "Bash|mcp__.*[Pp][Aa][Ss][Ee][Oo].*")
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

    def test_mise_a_jour_dans_un_groupe_mixte(self):
        mixte = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "bash /ancien/paseo-contexte.sh --hook-claude"},
            {"type": "command", "command": "echo autre"}]}]}}
        self.ecrire(mixte)
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        apres = self.lire()["hooks"]["PreToolUse"]
        commandes = [h["command"] for g in apres for h in g["hooks"]]
        self.assertIn("echo autre", commandes)
        self.assertEqual(sum("--hook-claude" in c for c in commandes), 1)
        self.assertFalse(any("/ancien/" in c for c in commandes))
        self.assertEqual(self.lancer("--retirer").returncode, 0)
        self.assertEqual([h["command"] for g in self.lire()["hooks"]["PreToolUse"] for h in g["hooks"]], ["echo autre"])

    def test_filtre_installe_couvre_les_variantes(self):
        self.ecrire(self.EXISTANT)
        self.assertEqual(self.lancer().returncode, 0)
        filtre = self.crochets_notres(self.lire())[0]["matcher"]
        for nom in ("Bash", "mcp__paseo__kill_agent", "mcp__Paseo__kill_agent", "mcp__team_paseo__x", "mcp__team-PASEO__x"):
            with self.subTest(nom=nom):
                self.assertTrue(re.fullmatch(filtre, nom), filtre)
        self.assertIsNone(re.fullmatch(filtre, "Read"))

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
        """Sans être root : un faux `id` répond 0."""
        (self.dossier / "id").write_text("#!/bin/sh\necho 0\n", encoding="utf-8")
        (self.dossier / "id").chmod(0o755)
        r = subprocess.run(["bash", str(self.SCRIPT)], capture_output=True, text=True,
                           env={**ENV_PROPRE, "PATH": f"{self.dossier}:{os.environ['PATH']}", "HOME": str(self.dossier)})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("root", r.stderr)
        self.assertFalse((self.dossier / ".claude").exists())

    def test_une_erreur_du_crochet_pose_vaut_refus(self):
        """Script absent ou en erreur : la commande posée rend 2 (refus), jamais 0 ni 1."""
        self.ecrire(self.EXISTANT)
        casse = self.dossier / "casse" / "paseo-contexte.sh"
        casse.parent.mkdir()
        casse.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        self.assertEqual(self.lancer("--contexte", str(casse)).returncode, 0)
        commande = self.crochets_notres(self.lire())[0]["hooks"][0]["command"]
        entree = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertEqual(subprocess.run(["sh", "-c", commande], input=entree, capture_output=True, text=True).returncode, 2)
        casse.unlink()
        self.assertEqual(subprocess.run(["sh", "-c", commande], input=entree, capture_output=True, text=True).returncode, 2)

    def test_codex_configuration_sur_la_sortie_standard_seulement(self):
        r = subprocess.run(["bash", str(self.SCRIPT), "--codex"], capture_output=True, text=True,
                           env={**ENV_PROPRE, "HOME": str(self.dossier)})
        self.assertEqual(r.returncode, 0, r.stderr)
        donnees = json.loads(r.stdout)
        groupe = donnees["hooks"]["PreToolUse"][0]
        self.assertIn(str(SCRIPTS / "paseo-contexte.sh") + " --hook-claude", groupe["hooks"][0]["command"])
        self.assertEqual(list(self.dossier.iterdir()), [], "rien n'est écrit, ni ~/.codex ni ~/.claude")

    def test_le_crochet_pose_bloque_et_laisse_passer(self):
        """La commande posée lance le vrai crochet : un agent délégué est bloqué, une consultation passe."""
        self.ecrire(self.EXISTANT)
        self.assertEqual(self.lancer().returncode, 0)
        commande = self.crochets_notres(self.lire())[0]["hooks"][0]["command"]
        env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "PASEO_AGENT_ID": "x"}
        for outil, entree, attendu in (
            ("Bash", {"command": f"{P} run x"}, 2), ("Bash", {"command": f"{P} ls"}, 0),
            (f"mcp__{P}__create_agent", {}, 2), (f"mcp__{P}__list_agents", {}, 0),
            (f"mcp__{P}__run_schedule_once", {}, 2), ("Bash", {"command": f"bash -c '{P} run x'"}, 2),
        ):
            with self.subTest(outil=outil, entree=entree):
                r = subprocess.run(["sh", "-c", commande], input=json.dumps({"tool_name": outil, "tool_input": entree}),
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
        for mot in ("Orchestré", "Autonome", "Délégué", "Indéterminé", "--demande-explicite", "PASEO_EXEC_AUTONOME",
                    "--hook-claude"):
            self.assertIn(mot, texte)

    def test_aucun_parametre_personnel_dans_le_skill_ni_ses_tests(self):
        """Moteur public : ni compte, ni home, ni serveur, ni compte GitHub de l'instance."""
        interdits = ["bapt" + "iste", "/ho" + "me/", "pro" + "desk", "mpel" + "erin"]
        fichiers = [*SKILL.rglob("*.md"), *SKILL.rglob("*.sh"), *SKILL.rglob("*.py"),
                    Path(__file__), RACINE / "docs/skills.md"]
        trouves = [f"{f.relative_to(RACINE)} : {mot}" for f in fichiers
                   for mot in interdits if mot in f.read_text(encoding="utf-8").lower()]
        self.assertEqual(trouves, [])

    def test_limites_documentees_et_skill_inscrit(self):
        limites = (SKILL / "references/limites-antirecursion.md").read_text(encoding="utf-8")
        for exigence in ("arbitrage demandé avant fusion", "PASEO_EXEC_AUTONOME", "Codex", "send_terminal_keys",
                         "run_schedule_once", "initializing", "idle"):
            self.assertIn(exigence, limites)
        self.assertIn("references/limites-antirecursion.md", (SKILL / "SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("paseo-execution", (RACINE / "docs/skills.md").read_text(encoding="utf-8"))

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


if __name__ == "__main__":
    unittest.main()
