"""Installation parallèle dans un préfixe, essai à blanc et repli. HOME et préfixe jetables."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from test_gel_comportement import RACINE, SKILLS, arbre, environnement


@unittest.skipIf(os.geteuid() == 0, "les scripts du moteur refusent root")
class Base(unittest.TestCase):
    """Un HOME avec un moteur déjà actif : des liens vers un ancien dossier et un fichier perso."""

    def setUp(self):
        temporaire = TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        racine = Path(temporaire.name).resolve()
        self.accueil, self.prefixe, self.piege = racine / "accueil", racine / "parallele", racine / "piege"
        ancien, self.instance = racine / "ancien-moteur", racine / "instance/config"
        (ancien / "skills/projet").mkdir(parents=True)
        self.instance.mkdir(parents=True)
        (self.instance / "harness.conf").write_text("PRENOM=Camille\n", encoding="utf-8")
        (self.instance / "profil.md").write_text("## Profil\n\n- Essai.\n", encoding="utf-8")
        for dossier in (".claude/skills", ".config", ".local/bin", ".local/state/harness"):
            (self.accueil / dossier).mkdir(parents=True)
        (self.accueil / ".claude/CLAUDE.md").write_text("règles actives\n", encoding="utf-8")
        (self.accueil / ".local/state/harness/AGENTS.md").write_text("ancien généré\n", encoding="utf-8")
        (self.accueil / ".claude/skills/projet").symlink_to(ancien / "skills/projet")
        (self.accueil / ".local/bin/pre-vol").symlink_to(ancien / "pre-vol.sh")
        (self.accueil / ".config/harness").symlink_to(self.instance)
        self.env = environnement(self.accueil)

    def script(self, nom, *options, code=0, **env):
        r = subprocess.run(["bash", str(RACINE / "scripts" / nom), *map(str, options)],
                           env={**self.env, **env}, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def utile(self, dossier):
        """Liens et fichiers, sans les journaux, les sauvegardes ni les dossiers vides."""
        return {k: v for k, v in arbre(dossier).items()
                if v != "dossier" and "state/harness/installations" not in k and "state/harness/sauvegardes" not in k}


class ParalleleTest(Base):
    def test_essai_a_blanc_ne_cree_rien(self):
        avant = arbre(self.accueil)
        self.assertIn("MODE ESSAI", self.script("installer.sh", "--essai", "--prefixe", self.prefixe))
        self.assertFalse(self.prefixe.exists())
        self.assertEqual(arbre(self.accueil), avant)

    def test_installe_a_cote_sans_toucher_home_puis_repli(self):
        avant = arbre(self.accueil)
        sortie = self.script("installer.sh", "--prefixe", self.prefixe, XDG_STATE_HOME=str(self.piege))
        self.assertIn("CLAUDE_CONFIG_DIR", sortie)
        self.assertEqual(arbre(self.accueil), avant)
        self.assertFalse(self.piege.exists())
        for nom in SKILLS:
            self.assertEqual(os.readlink(self.prefixe / ".claude/skills" / nom), str(RACINE / "skills" / nom))
        self.assertEqual(os.readlink(self.prefixe / ".config/harness"), str(self.instance))
        self.assertIn("Camille", (self.prefixe / ".claude/CLAUDE.md").read_text(encoding="utf-8"))
        self.assertTrue(self.script("verifier-install.sh", "--prefixe", self.prefixe).rstrip().endswith("OK"))

        installe = arbre(self.prefixe)
        self.assertIn("Déjà à jour", self.script("installer.sh", "--prefixe", self.prefixe))
        self.assertEqual(arbre(self.prefixe), installe)

        self.assertIn("essai", self.script("repli.sh", "--essai", "--prefixe", self.prefixe))
        self.assertEqual(arbre(self.prefixe), installe)
        self.script("repli.sh", "--prefixe", self.prefixe)
        self.assertEqual(self.utile(self.prefixe), {})
        self.assertIn("Rien à annuler", self.script("repli.sh", "--prefixe", self.prefixe))
        self.assertEqual(arbre(self.accueil), avant)

    def test_prefixe_lu_dans_harness_conf(self):
        with (self.instance / "harness.conf").open("a", encoding="utf-8") as f:
            f.write(f"PREFIXE_INSTALL={self.prefixe}\n")
        avant = arbre(self.accueil)
        self.script("installer.sh")
        self.assertTrue((self.prefixe / ".claude/skills/verifier").is_symlink())
        self.assertEqual(arbre(self.accueil), avant)
        self.script("repli.sh")
        self.assertEqual(self.utile(self.prefixe), {})

    def test_prefixes_qui_toucheraient_l_installation_active_refuses(self):
        avant = arbre(self.accueil)
        for mauvais in (self.accueil, self.accueil.parent, self.accueil / ".claude/x",
                        self.accueil / ".local", "/", RACINE / "essai"):
            self.script("installer.sh", "--prefixe", mauvais, code=1)
        self.prefixe.mkdir()
        (self.prefixe / ".claude").symlink_to(self.accueil / ".claude")
        self.script("installer.sh", "--prefixe", self.prefixe, code=1)
        self.assertEqual(arbre(self.accueil), avant)
        self.assertFalse((RACINE / "essai").exists())


class EcrituresSuresTest(Base):
    def test_un_lien_piege_a_la_place_du_temporaire_n_est_jamais_suivi(self):
        temoin = self.accueil.parent / "temoin"
        temoin.write_text("intact\n", encoding="utf-8")
        etat = self.prefixe / ".local/state/harness"
        etat.mkdir(parents=True)
        (etat / "AGENTS.md.tmp").symlink_to(temoin)
        self.script("installer.sh", "--prefixe", self.prefixe)
        self.assertEqual(temoin.read_text(encoding="utf-8"), "intact\n")
        self.assertFalse((etat / "AGENTS.md").is_symlink())
        self.assertIn("copeau-42", (etat / "AGENTS.md").read_text(encoding="utf-8"))

    def refuse(self, **env):
        """Code non nul, rien d'écrit nulle part, et aucune promesse."""
        avant = arbre(self.accueil.parent)
        sortie = self.script("installer.sh", "--prefixe", self.prefixe, code=1, **env)
        self.assertNotIn("n'a pas été modifiée", sortie)
        self.assertEqual(arbre(self.accueil.parent), avant)

    def activer_dans_le_prefixe(self):
        """Une installation active dont les règles générées vivent sous le préfixe visé."""
        etat = self.prefixe / ".local/state/harness"
        etat.mkdir(parents=True)
        (etat / "AGENTS.md").write_text("règles actives\n", encoding="utf-8")
        (self.accueil / ".claude/CLAUDE.md").unlink()
        (self.accueil / ".claude/CLAUDE.md").symlink_to(etat / "AGENTS.md")

    def test_etat_actif_confondu_avec_celui_du_prefixe_refuse(self):
        self.activer_dans_le_prefixe()
        self.refuse(XDG_STATE_HOME=str(self.prefixe / ".local/state"))

    def test_lien_actif_qui_aboutit_dans_le_prefixe_refuse(self):
        self.activer_dans_le_prefixe()
        self.refuse()

    def test_variables_qui_recoupent_le_prefixe_refusees(self):
        self.prefixe.mkdir()
        for env in ({"XDG_STATE_HOME": str(self.prefixe / "etat")},
                    {"XDG_CONFIG_HOME": str(self.prefixe / ".config")}):
            self.refuse(**env)
        # Et dans l'autre sens : un préfixe rangé dans l'état actif.
        dedans = self.piege / "harness/essai"
        self.script("installer.sh", "--prefixe", dedans, code=1, XDG_STATE_HOME=str(self.piege))
        self.assertFalse(self.piege.exists())

    def test_regles_du_prefixe_liees_ailleurs_refusees(self):
        etat = self.prefixe / ".local/state/harness"
        etat.mkdir(parents=True)
        (etat / "AGENTS.md").symlink_to(self.accueil / ".local/state/harness/AGENTS.md")
        self.refuse()

    def test_relance_depuis_le_terminal_parallele_permise(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        sortie = self.script("installer.sh", "--prefixe", self.prefixe,
                             CLAUDE_CONFIG_DIR=str(self.prefixe / ".claude"))
        self.assertIn("n'a pas été modifiée", sortie)

    def test_la_promesse_est_verifiee_avant_d_etre_affichee(self):
        outils = self.accueil.parent / "outils"
        outils.mkdir()
        (outils / "ln").write_text('#!/bin/sh\necho "changé pendant" >> "$HOME/.claude/CLAUDE.md"\n'
                                   f'exec {shutil.which("ln")} "$@"\n', encoding="utf-8")
        (outils / "ln").chmod(0o755)
        sortie = self.script("installer.sh", "--prefixe", self.prefixe, code=1,
                             PATH=f"{outils}:{self.env['PATH']}")
        self.assertNotIn("n'a pas été modifiée", sortie)
        self.assertIn("a changé pendant", sortie)


class RepliTest(Base):
    def test_repli_apres_bascule_dans_home_rend_l_etat_precedent(self):
        avant = self.utile(self.accueil)
        self.script("installer.sh")
        self.assertNotEqual(self.utile(self.accueil), avant)
        self.script("repli.sh")
        self.assertEqual(self.utile(self.accueil), avant)

    def test_deux_installations_se_defont_une_par_une(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        premiere = self.utile(self.prefixe)
        (self.instance / "profil.md").write_text("## Profil\n\n- Changé.\n", encoding="utf-8")
        self.script("installer.sh", "--prefixe", self.prefixe)
        self.assertNotEqual(self.utile(self.prefixe), premiere)
        self.script("repli.sh", "--prefixe", self.prefixe)
        self.assertEqual(self.utile(self.prefixe), premiere)

    def test_regles_generees_modifiees_depuis_le_repli_s_arrete(self):
        genere = self.prefixe / ".local/state/harness/AGENTS.md"
        for passage in ("première installation", "seconde installation"):
            (self.instance / "profil.md").write_text(f"## Profil\n\n- {passage}.\n", encoding="utf-8")
            self.script("installer.sh", "--prefixe", self.prefixe)
            original = genere.read_bytes()
            genere.write_bytes(original + "ajout à la main\n".encode())
            avant = arbre(self.prefixe)
            for options in (["--essai"], []):
                self.assertIn("a changé depuis", self.script("repli.sh", *options, "--prefixe", self.prefixe, code=1))
                self.assertEqual(arbre(self.prefixe), avant, passage)
            genere.write_bytes(original)

    def test_regles_generees_remplacees_par_un_lien_le_temoin_reste_intact(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        genere = self.prefixe / ".local/state/harness/AGENTS.md"
        temoin = self.accueil.parent / "temoin"
        temoin.write_bytes(genere.read_bytes())
        genere.unlink()
        genere.symlink_to(temoin)
        avant = arbre(self.accueil.parent)
        self.script("repli.sh", "--prefixe", self.prefixe, code=1)
        self.assertEqual(arbre(self.accueil.parent), avant)

    def test_dossier_du_prefixe_deplace_ou_remplace_par_un_lien_rien_n_est_retire(self):
        dossiers = (".claude", ".claude/skills", ".config/opencode", ".local", ".local/bin", ".local/state/harness",
                    ".local/state/harness/installations", ".local/state/harness/sauvegardes")
        for numero, sous in enumerate(dossiers):
            for remplace in (True, False):
                with self.subTest(dossier=sous, remplace_par_un_lien=remplace):
                    cas = self.accueil.parent / f"cas-{numero}-{int(remplace)}"
                    prefixe, temoin = cas / "prefixe", cas / "dehors/temoin"
                    (prefixe / ".claude").mkdir(parents=True)
                    (prefixe / ".claude/CLAUDE.md").write_text("déjà là\n", encoding="utf-8")  # mis de côté
                    temoin.parent.mkdir()
                    self.script("installer.sh", "--prefixe", prefixe)
                    (prefixe / sous).rename(temoin)
                    if remplace:
                        (prefixe / sous).symlink_to(temoin)
                    avant = arbre(cas)
                    for options in (["--essai"], []):
                        self.script("repli.sh", *options, "--prefixe", prefixe, code=1)
                        self.assertEqual(arbre(cas), avant)

    def au_format_07a26d3(self):
        """07a26d3 notait "genere, fichier, version d'avant", sans empreinte. La date du journal est gardée."""
        for journal in (self.prefixe / ".local/state/harness/installations").glob("*.journal"):
            date = journal.stat().st_mtime_ns
            lignes = journal.read_text(encoding="utf-8").splitlines()
            journal.write_text("".join("\t".join(l.split("\t")[:3]) + "\n" for l in lignes), encoding="utf-8")
            os.utime(journal, ns=(date, date))
            self.assertEqual({len(l.split("\t")) for l in journal.read_text(encoding="utf-8").splitlines()}, {3})

    def test_journaux_au_format_07a26d3_acceptes(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        premiere = self.utile(self.prefixe)
        (self.instance / "profil.md").write_text("## Profil\n\n- Changé.\n", encoding="utf-8")
        self.script("installer.sh", "--prefixe", self.prefixe)
        self.au_format_07a26d3()
        self.script("repli.sh", "--prefixe", self.prefixe)
        self.assertEqual(self.utile(self.prefixe), premiere)
        self.script("repli.sh", "--prefixe", self.prefixe)
        self.assertEqual(self.utile(self.prefixe), {})

    def test_sans_empreinte_un_fichier_remplace_reste_refuse(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        self.au_format_07a26d3()
        etat = self.prefixe / ".local/state/harness"
        genere, (journal,) = etat / "AGENTS.md", (etat / "installations").glob("*.journal")
        original, date = genere.read_bytes(), genere.stat().st_mtime_ns
        temoin = self.accueil.parent / "temoin"
        temoin.write_bytes(original)

        def retouche():  # un millième de seconde après le journal suffit
            genere.write_bytes(original + "ajout à la main\n".encode())
            os.utime(genere, ns=(journal.stat().st_mtime_ns + 1_000_000,) * 2)

        def autre_contenu():  # même avec une date ancienne
            genere.write_text("un autre fichier\n", encoding="utf-8")
            os.utime(genere, ns=(date, date))

        def lien():
            genere.unlink()
            genere.symlink_to(temoin)

        for remplacer in (retouche, autre_contenu, lien):
            with self.subTest(remplacer.__name__):
                remplacer()
                avant = arbre(self.accueil.parent)
                self.assertIn("a changé depuis", self.script("repli.sh", "--prefixe", self.prefixe, code=1))
                self.assertEqual(arbre(self.accueil.parent), avant)
                genere.write_bytes(original)
                os.utime(genere, ns=(date, date))

    def test_avec_empreinte_la_date_ne_suffit_pas(self):
        self.script("installer.sh", "--prefixe", self.prefixe)
        genere = self.prefixe / ".local/state/harness/AGENTS.md"
        date = genere.stat().st_mtime_ns
        genere.write_bytes(genere.read_bytes() + "ajout discret\n".encode())
        os.utime(genere, ns=(date, date))
        avant = arbre(self.prefixe)
        self.assertIn("a changé depuis", self.script("repli.sh", "--prefixe", self.prefixe, code=1))
        self.assertEqual(arbre(self.prefixe), avant)

    def test_repli_n_ecrase_pas_ce_qui_a_change_depuis(self):
        self.script("installer.sh")
        lien = self.accueil / ".claude/CLAUDE.md"
        lien.unlink()
        lien.write_text("écrit à la main depuis\n", encoding="utf-8")
        avant = arbre(self.accueil)
        self.assertIn("a changé depuis", self.script("repli.sh", code=1))
        self.assertEqual(arbre(self.accueil), avant)


if __name__ == "__main__":
    unittest.main()
