"""paseo-espace.sh : un workspace worktree par ticket, retrouvé, archivé à la fusion. Faux paseo et faux gh."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "skills/paseo-execution/scripts/paseo-espace.sh"

# Faux paseo : état dans $ETAT (JSON), worktrees créés par git sous $HOME/.paseo/worktrees.
FAUX_PASEO = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
etat_f = os.environ["ETAT"]
etat = json.load(open(etat_f)) if os.path.exists(etat_f) else {"ws": []}
a = sys.argv[1:]
def opt(n):
    return a[a.index(n) + 1] if n in a else None
if a[:2] == ["project", "create"]:
    print("{}")
elif a[:2] == ["workspace", "ls"]:
    print(json.dumps([w for w in etat["ws"] if not w.get("archive")]))
elif a[:2] == ["workspace", "create"]:
    cwd = os.path.join(os.environ["HOME"], ".paseo/worktrees/x", opt("--worktree-slug"))
    if opt("--mode") == "branch-off":
        subprocess.run(["git", "-C", opt("--path"), "worktree", "add", "-q", "-b", opt("--new-branch"), cwd, opt("--base")], check=True)
    else:
        subprocess.run(["git", "-C", opt("--path"), "worktree", "add", "-q", cwd, opt("--branch")], check=True)
    w = {"workspaceId": "wks_%d" % len(etat["ws"]), "isolation": "worktree", "cwd": cwd}
    etat["ws"].append(w)
    print(json.dumps(w))
elif a[:2] == ["workspace", "archive"]:
    for w in etat["ws"]:
        if w["workspaceId"] == a[2]:
            w["archive"] = True
            subprocess.run(["git", "-C", w["cwd"], "worktree", "remove", "--force", w["cwd"]], check=True)
else:
    sys.exit("commande inattendue : %s" % a)
json.dump(etat, open(etat_f, "w"))
'''


@unittest.skipIf(os.geteuid() == 0, "le script refuse root : lancer sous un compte ordinaire")
class TestPaseoEspace(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        faux = self.tmp / "bin"
        faux.mkdir()
        (faux / "paseo").write_text(FAUX_PASEO)
        (faux / "gh").write_text('#!/bin/sh\necho "${FAUX_GH_FUSION:-0}"\n')
        for f in faux.iterdir():
            f.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.tmp / "home"), ETAT=str(self.tmp / "etat.json"),
                        PATH=f"{faux}:{os.environ['PATH']}", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        (self.tmp / "home").mkdir()
        self.depot = self.tmp / "depot"
        g = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, env=self.env)
        g("init", "-q", "--bare", str(self.tmp / "o.git"))
        g("clone", "-q", str(self.tmp / "o.git"), str(self.depot))
        g("-C", str(self.depot), "commit", "-q", "--allow-empty", "-m", "init")
        g("-C", str(self.depot), "push", "-q", "origin", "HEAD:refs/heads/preprod")

    def lancer(self, *args, fusion="0"):
        env = dict(self.env, FAUX_GH_FUSION=fusion)
        return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=env)

    def ouvrir(self, n, mots="essai"):
        r = self.lancer("ouvrir", "--depot", str(self.depot), "--ticket", str(n), "--mots", mots)
        self.assertEqual(r.returncode, 0, r.stderr)
        return dict(l.split(" ", 1) for l in r.stdout.splitlines())

    def test_un_workspace_par_ticket_retrouve(self):
        a = self.ouvrir(7, "panier-vide")
        self.assertEqual((a["BRANCHE"], a["ETAT"]), ("7-panier-vide", "cree"))
        b = self.ouvrir(7, "autre-nom")
        self.assertEqual((b["WORKSPACE"], b["ETAT"]), (a["WORKSPACE"], "retrouve"))
        self.assertNotEqual(self.ouvrir(8)["WORKSPACE"], a["WORKSPACE"])

    def test_archiver_seulement_si_fusionnee(self):
        a = self.ouvrir(7)
        r = self.lancer("archiver", "--depot", str(self.depot), "--ticket", "7")
        self.assertNotEqual(r.returncode, 0)
        self.assertTrue(Path(a["ARBRE"]).is_dir())
        r = self.lancer("archiver", "--depot", str(self.depot), "--ticket", "7", fusion="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(Path(a["ARBRE"]).exists())
        self.assertEqual(self.ouvrir(7)["BRANCHE"], "7-essai")  # reprise sur la branche gardée

    def test_balayer_archive_les_fusionnees(self):
        a = self.ouvrir(3)
        self.assertEqual(self.lancer("balayer").returncode, 0)
        self.assertTrue(Path(a["ARBRE"]).is_dir())
        self.assertEqual(self.lancer("balayer", fusion="1").returncode, 0)
        self.assertFalse(Path(a["ARBRE"]).exists())

    def test_refus(self):
        for args in (["--ticket", "0", "--mots", "x"], ["--ticket", "3", "--mots", "Pas Bon"]):
            r = self.lancer("ouvrir", "--depot", str(self.depot), *args)
            self.assertEqual(r.returncode, 2, args)
        r = self.lancer("ouvrir", "--depot", str(self.tmp / "home"), "--ticket", "3", "--mots", "x")
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
