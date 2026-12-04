import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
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
        for relatif in ("\uff0e\uff0e/x.md", "a\uff0fb.md", "a\u2215b.md", "\u2025/x.md", "no\u200bte.md", "\u202egpj.md",
                        "Alph\u0430.md", "E\u0301te\u0301.md", "note.md ", "alpha.md", "a\x00.md", "a\nb.md"):
            self.refuse(relatif)

    def test_caracteres_invisibles_et_selecteurs_de_variation(self):
        (self.coffre / "Alpha" / "ab.md").write_text("x", encoding="utf-8")
        # sélecteurs de variation (bornes des deux plages), puis catégories Cf, Cc, Cs, Co et Cn
        for code in (0xFE00, 0xFE0F, 0xE0100, 0xE01EF, 0x200D, 0x85, 0xD800, 0xE000, 0x378):
            self.refuse(f"a{chr(code)}b.md")
            self.refuse(f"sous{chr(code)}/ab.md")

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


class FrontmatterTest(unittest.TestCase):
    NOTE = ("---\n"
            "zeta: 'dernier'   # commentaire\n"
            "harness_niveau: light\n"
            "tags:\n"
            "- a\n"
            "description: |\n"
            "  harness_id: leurre\n"
            "\n"
            "harness_risques:\n"
            "  - paiement\n"
            "\n"
            "# garde ce commentaire\n"
            "  - \"données\"\n"
            "alpha: 1\n"
            "---\n"
            "# Titre\n\n---\nharness_id: dans le corps\n")

    def test_lecture(self):
        self.assertEqual(m.lire_entete(self.NOTE), {"harness_niveau": "light", "harness_risques": ["paiement", "données"]})
        self.assertEqual(m.lire_entete("sans en-tête\n"), {})
        self.assertEqual(
            m.lire_entete("---\nharness_techno: 'l''outil' # x\nharness_fils: [a, \"b:c\"]\nharness_mobile:\n"
                          "harness_incubation: false\nharness_risques: []\n---\n"),
            {"harness_techno": "l'outil", "harness_fils": ["a", "b:c"], "harness_mobile": None,
             "harness_incubation": False, "harness_risques": []})

    def test_lecture_booleen_avec_commentaire(self):
        for texte, attendu in (("true", True), ("false", False), ('"true"', "true"),
                               ("'false'", "false"), ('"true # littéral"', "true # littéral"),
                               ("true#littéral", "true#littéral"), ("True", "True")):
            with self.subTest(texte=texte):
                note = f"---\nharness_incubation: {texte} # commentaire\n---\nharness_incubation: dans le corps\n"
                self.assertEqual(m.lire_entete(note), {"harness_incubation": attendu})

    def test_ecriture_ne_touche_que_les_cles_visees(self):
        neuf = m.ecrire_entete(self.NOTE, {"harness_niveau": "advanced", "harness_incubation": True})
        self.assertEqual(neuf, self.NOTE.replace("harness_niveau: light", "harness_niveau: advanced")
                         .replace("alpha: 1\n", "alpha: 1\nharness_incubation: true\n"))
        neuf = m.ecrire_entete(self.NOTE, {"harness_risques": ["x"]})
        self.assertEqual(neuf, self.NOTE.replace('harness_risques:\n  - paiement\n\n# garde ce commentaire\n  - "données"\n',
                                                 'harness_risques: ["x"]\n'))

    def test_fins_de_ligne_bom_et_note_sans_entete(self):
        crlf = "\ufeff---\r\nautre: 1\r\n---\r\ncorps\r\n"
        self.assertEqual(m.ecrire_entete(crlf, {"harness_niveau": "light"}),
                         "\ufeff---\r\nautre: 1\r\nharness_niveau: light\r\n---\r\ncorps\r\n")
        self.assertEqual(m.ecrire_entete("# Titre\n", {"harness_niveau": "light"}),
                         "---\nharness_niveau: light\n---\n# Titre\n")

    def test_formes_ambigues_refusees(self):
        for entete in ("harness_id: a\nharness_id: b", '"harness_id": a', "harness_id : a", "harness_id:a",
                       "harness_id: |\n  a", "harness_id: *ancre", "harness_id: a\n  suite", "harness_fils: [a",
                       "harness_fils:\n  - a: b", "  harness_id: a", "{harness_id: a}", 'harness_id: "a" b'):
            with self.assertRaises(m.Refus, msg=entete):
                m.lire_entete(f"---\n{entete}\n---\n")
        with self.assertRaises(m.Refus):
            m.ecrire_entete("---\njamais fermé\n", {"harness_niveau": "light"})


class NoteJetable(CoffreJetable):
    CORPS = "---\ntype: projet\ninconnue: 'x'\n---\n# Alpha\n\nTexte à garder.\n"

    def setUp(self):
        super().setUp()
        self.note.write_text(self.CORPS, encoding="utf-8")

    def pin(self, projet="Alpha"):
        """Empreinte d'identité confirmée dans l'autorité."""
        return json.loads((self.autorite / "autorisations.json").read_text())["projets"][projet].get("identite")

    def init(self, **options):
        return m.initialiser(self.autorite, "Alpha", "initialisation", **options)

    def qualifier(self, **valeurs):
        return m.qualifier(self.autorite, "Alpha", valeurs, "qualification")

    def refuse_sans_rien_changer(self, action):
        avant = self.note.read_bytes()
        with self.assertRaises(m.Refus):
            action()
        self.assertEqual(self.note.read_bytes(), avant)

    def en_conflit(self, action):
        resultat = action()
        self.assertEqual((resultat["ecrit"], resultat["motif"]), (False, "conflit"), resultat)

    def en_conflit_sans_rien_changer(self, action):
        avant = self.note.read_bytes()
        self.en_conflit(action)
        self.assertEqual(self.note.read_bytes(), avant)

    def fichiers(self):
        """Contenu de la racine, hors fichier de verrou permanent."""
        return sorted(set(os.listdir(self.note.parent)) - {".harness.verrou"})


class IdentiteEtRolesTest(NoteJetable):
    def test_initialisation_puis_relance_sans_effet(self):
        premier = self.init()
        octets = self.note.read_bytes()
        self.assertEqual(self.init(), {"harness_id": premier["harness_id"], "ecrit": False})
        self.assertEqual(self.note.read_bytes(), octets)
        self.assertRegex(self.pin(), "^[0-9a-f]{64}$")
        self.assertEqual(self.note.read_text(encoding="utf-8"), self.CORPS.replace(
            "inconnue: 'x'\n", f"inconnue: 'x'\nharness_id: {premier['harness_id']}\nharness_racine: \"Alpha\"\n"))

    def test_initialisation_cree_la_note(self):
        self.note.unlink()
        ident = self.init()["harness_id"]
        self.assertEqual(self.note.read_text(encoding="utf-8"),
                         f'---\nharness_id: {ident}\nharness_racine: "Alpha"\n---\n# Alpha\n')
        self.assertEqual(os.stat(self.note).st_nlink, 1)

    def test_qualification(self):
        self.init()
        valeurs = {"harness_niveau": "standard", "harness_risques": ["paiement"], "harness_techno": "autre:Zig",
                   "harness_mobile": "a-qualifier", "harness_incubation": False}
        self.assertTrue(self.qualifier(**valeurs)["ecrit"])
        self.assertFalse(self.qualifier(**valeurs)["ecrit"])
        lu = m.lire(self.autorite, "Alpha")
        self.assertEqual({c: lu["metadonnees"][c] for c in valeurs}, valeurs)
        self.assertIn("Texte à garder.", self.note.read_text(encoding="utf-8"))

    def test_valeurs_hors_contrat(self):
        self.init()
        for cle, valeur in (("harness_niveau", "expert"), ("harness_mobile", ""), ("harness_incubation", "true"),
                            ("harness_risques", "paiement"), ("harness_risques", ["a", "a"]),
                            ("harness_risques", [["a"]]), ("harness_techno", "a\nharness_id: b"),
                            ("harness_techno", None)):
            self.refuse_sans_rien_changer(lambda: self.qualifier(**{cle: valeur}))

    def test_chaque_role_reste_dans_ses_operations(self):
        self.refuse_sans_rien_changer(lambda: m.initialiser(self.autorite, "Alpha", "qualification"))
        self.assertIsNone(self.pin())
        self.init()
        for cle in ("harness_id", "harness_racine", "harness_fils", "type"):
            self.refuse_sans_rien_changer(lambda: self.qualifier(**{cle: "x"}))
        self.refuse_sans_rien_changer(
            lambda: m.qualifier(self.autorite, "Alpha", {"harness_niveau": "light"}, "initialisation"))

    def test_role_non_accorde_par_l_autorite(self):
        self.autoriser({"Alpha": {"roles": ["qualification"]}})
        self.refuse_sans_rien_changer(self.init)

    def test_harness_id_modifie_a_la_main(self):
        ident = self.init()["harness_id"]
        epingle = self.pin()
        texte = self.note.read_text(encoding="utf-8")
        for faux in ("3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c", '""'):
            self.note.write_text(texte.replace(ident, faux), encoding="utf-8")
            for action in (self.init, lambda: self.qualifier(harness_niveau="light"),
                           lambda: m.lire(self.autorite, "Alpha")):
                self.refuse_sans_rien_changer(action)
        self.assertEqual(self.pin(), epingle)

    def test_identifiant_inconnu_de_l_autorite_jamais_adopte(self):
        self.note.write_text("---\nharness_id: 3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c\n---\n", encoding="utf-8")
        self.refuse_sans_rien_changer(self.init)
        self.assertIsNone(self.pin())

    def test_harness_racine_editee_n_etend_aucun_droit(self):
        self.init()
        beta = self.coffre / "Beta" / "Beta.md"
        beta.write_text("# Beta\n", encoding="utf-8")
        for racine in ('"Beta"', '".."', f'"{self.dehors}"'):
            texte = self.note.read_text(encoding="utf-8")
            self.note.write_text(texte.replace('harness_racine: "Alpha"', f"harness_racine: {racine}"), encoding="utf-8")
            self.qualifier(harness_niveau="light")
            self.assertEqual(beta.read_text(encoding="utf-8"), "# Beta\n")
            self.assertEqual(sorted(p.name for p in self.dehors.iterdir()), ["secret.md"])
            with self.assertRaises(m.Refus):
                with m.garde(m.charger(self.autorite), "Alpha", "../Beta/Beta.md"):
                    pass
            self.note.write_text(texte, encoding="utf-8")

    def test_note_liee_vers_l_exterieur(self):
        for lier in (lambda: self.note.symlink_to(self.secret), lambda: os.link(self.secret, self.note)):
            self.note.unlink()
            lier()
            for action in (self.init, lambda: self.qualifier(harness_niveau="light"),
                           lambda: m.lire(self.autorite, "Alpha")):
                with self.assertRaises(m.Refus):
                    action()
            self.assertEqual(self.secret.read_text(encoding="utf-8"), "intact\n")


class ConflitsEtRepriseTest(NoteJetable):
    def test_fichier_de_conflit(self):
        self.init()
        for nom in ("Alpha.conflict.md", "Alpha.md.conflict-2", "Alpha.sync-conflict-20260101-120000-AB.md",
                    "Alpha (Conflicted copy PC 202611281430).md"):
            double = self.note.parent / nom
            double.write_text("autre version\n", encoding="utf-8")
            self.en_conflit_sans_rien_changer(lambda: self.qualifier(harness_niveau="light"))
            self.en_conflit_sans_rien_changer(self.init)
            self.assertEqual(m.lire(self.autorite, "Alpha")["conflits"], [nom])
            self.assertEqual(double.read_text(encoding="utf-8"), "autre version\n")
            double.unlink()
        (self.note.parent / "Alpha - Conflits à trancher.md").write_text("note normale\n", encoding="utf-8")
        self.assertTrue(self.qualifier(harness_niveau="light")["ecrit"])

    def test_empreinte_perimee(self):
        self.init()
        empreinte = m.lire(self.autorite, "Alpha")["empreinte"]
        with self.note.open("a", encoding="utf-8") as flux:
            flux.write("ajout venu d'un autre appareil\n")
        self.en_conflit_sans_rien_changer(lambda: m.qualifier(
            self.autorite, "Alpha", {"harness_niveau": "light"}, "qualification", empreinte=empreinte))

    def test_modification_pendant_l_ecriture(self):
        self.init()
        synchro = self.note.read_bytes() + b"venu de la synchro\n"
        vrai_fsync = os.fsync

        def fsync(fd):
            vrai_fsync(fd)
            self.note.write_bytes(synchro)

        with patch.object(m.os, "fsync", fsync):
            self.en_conflit(lambda: self.qualifier(harness_niveau="light"))
        self.assertEqual(self.note.read_bytes(), synchro)
        self.assertEqual(self.fichiers(), ["Alpha.md"])

    def test_note_apparue_pendant_la_creation(self):
        self.note.unlink()
        vrai_link = os.link

        def link(source, cible, **options):
            self.note.write_bytes(b"venu de la synchro\n")
            vrai_link(source, cible, **options)

        with patch.object(m.os, "link", link):
            self.en_conflit(self.init)
        self.assertEqual(self.note.read_bytes(), b"venu de la synchro\n")

    def interrompre(self, action, fonction, apres=False):
        """Coupe le processus sur la mise en place de la note (avant, ou juste après) : plus aucun ménage."""
        vraie, coupe = getattr(os, fonction), []

        def couper(source, cible, **options):
            if cible != "Alpha.md":
                return vraie(source, cible, **options)
            if apres:
                vraie(source, cible, **options)
            coupe.append(True)
            raise KeyboardInterrupt

        def jusqu_a_la_coupure(menage):
            return lambda *arguments, **options: None if coupe else menage(*arguments, **options)

        with patch.object(m.os, fonction, couper), \
                patch.object(m.os, "unlink", jusqu_a_la_coupure(os.unlink)), \
                patch.object(m.os, "rmdir", jusqu_a_la_coupure(os.rmdir)):
            with self.assertRaises(KeyboardInterrupt):
                action()

    def test_reprise_apres_interruption(self):
        self.interrompre(self.init, "replace")
        self.assertIsNone(self.pin())
        self.assertEqual(self.note.read_text(encoding="utf-8"), self.CORPS)
        self.assertEqual(len([n for n in self.fichiers() if n.startswith(".Alpha.md.harness-tmp-")]), 1)
        self.assertTrue(self.init()["ecrit"])
        self.assertIsNotNone(self.pin())
        self.assertEqual(self.fichiers(), ["Alpha.md"])
        self.assertEqual(self.note.read_text(encoding="utf-8").count("harness_id"), 1)

    def test_reprise_apres_creation_interrompue_entre_lien_et_menage(self):
        self.note.unlink()
        self.interrompre(self.init, "link", apres=True)
        self.assertEqual(os.stat(self.note).st_nlink, 2)
        self.assertFalse(self.init()["ecrit"])
        self.assertEqual(self.fichiers(), ["Alpha.md"])

    def test_menage_limite_aux_temporaires_du_module(self):
        autre = self.note.parent / ".Alpha.md.harness-tmp-notes"
        autre.write_text("à moi\n", encoding="utf-8")
        self.init()
        self.assertTrue(autre.exists())


class DroitsDuFichierTest(NoteJetable):
    @unittest.skipUnless(hasattr(os, "setxattr"), "attributs étendus propres à Linux")
    def test_le_remplacement_garde_le_mode_et_les_attributs_etendus(self):
        self.note.chmod(0o640)
        os.setxattr(self.note, "user.essai", b"1")
        self.init()
        self.assertEqual(os.stat(self.note).st_mode & 0o777, 0o640)
        self.assertEqual(os.getxattr(self.note, "user.essai"), b"1")

    def test_une_note_creee_suit_le_masque_habituel(self):
        self.addCleanup(os.umask, os.umask(0o002))
        self.note.unlink()
        self.init()
        self.assertEqual(os.stat(self.note).st_mode & 0o777, 0o664)


@unittest.skipUnless(shutil.which("setfacl") and shutil.which("getfacl"), "setfacl ou getfacl absent de la machine")
class ListesDeDroitsTest(NoteJetable):
    """Les listes de droits POSIX, lues par les outils de la machine, avant et après remplacement."""

    def setfacl(self, *arguments):
        resultat = subprocess.run(["setfacl", *arguments], capture_output=True, text=True)
        if resultat.returncode:
            self.skipTest(f"setfacl refusé sur ce système de fichiers : {resultat.stderr.strip()}")

    def droits(self):
        acl = subprocess.run(["getfacl", "-cnp", str(self.note)], check=True, capture_output=True, text=True).stdout
        return os.stat(self.note).st_mode & 0o7777, acl

    def remplacer(self):
        avant, inode = self.droits(), self.note.stat().st_ino
        self.assertTrue(self.init()["ecrit"])
        self.assertNotEqual(self.note.stat().st_ino, inode)  # c'est bien un remplaçant
        self.assertEqual(self.droits(), avant)

    def test_acl_et_mode_de_l_original_conserves(self):
        self.note.chmod(0o640)
        self.setfacl("-m", "u:65534:rw", str(self.note))
        self.setfacl("-d", "-m", "u:65533:rwx", str(self.note.parent))
        self.assertIn("user:65534:rw-", self.droits()[1])
        self.remplacer()

    def test_note_sans_acl_ne_recoit_pas_les_droits_par_defaut_du_dossier(self):
        self.note.chmod(0o640)
        self.setfacl("-d", "-m", "u:65533:rwx", str(self.note.parent))  # posés après la création de la note
        self.assertNotIn("user:65533", self.droits()[1])
        self.remplacer()


class DeuxProjetsTest(NoteJetable):
    """Un rôle accordé sur Alpha ne donne rien sur Beta, voisin dans le même coffre."""

    def setUp(self):
        super().setUp()
        self.ident = self.init()["harness_id"]
        self.beta = self.coffre / "Beta"
        (self.beta / "Beta.md").write_text("# Beta\n", encoding="utf-8")
        self.ident_beta = m.initialiser(self.autorite, "Beta", "initialisation")["harness_id"]
        self.preuve_beta = m.prouver(self.autorite, "Beta", "fil-1", "association")  # valide chez Beta

    def autorite_limitee(self, role, beta_declare):
        """Copie de l'autorité complète (mêmes empreintes, même secret) qui n'accorde que `role` sur Alpha."""
        limitee = Path(tempfile.mkdtemp(dir=self.autorite.parent)) / "autorite"
        shutil.copytree(self.autorite, limitee)
        fichier = limitee / "autorisations.json"
        donnees = json.loads(fichier.read_text(encoding="utf-8"))
        donnees["projets"]["Alpha"]["roles"] = [role]
        if beta_declare:
            donnees["projets"]["Beta"]["roles"] = []
        else:
            del donnees["projets"]["Beta"]
        fichier.write_text(json.dumps(donnees), encoding="utf-8")
        return limitee

    def etat_de_beta(self):
        return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in self.beta.iterdir()}

    def lier_alpha(self, autorite, dossier):
        preuve = m.prouver(autorite, "Alpha", "fil-2", "association")
        return m.lier(autorite, "Alpha", "fil-2", self.ident, str(dossier), "association", preuve=preuve)

    def tout_est_refuse_sur_beta(self, autorite):
        avant = self.etat_de_beta()
        preuve_alpha = m.prouver(self.autorite, "Alpha", "fil-2", "association")
        actions = {"lire": lambda: m.lire(autorite, "Beta"),
                   "prouver": lambda: m.prouver(autorite, "Beta", "fil-1", "association"),
                   "lier Alpha vers la racine de Beta": lambda: m.lier(
                       autorite, "Alpha", "fil-2", self.ident, str(self.beta), "association", preuve=preuve_alpha),
                   "lier Alpha avec l'identité et la preuve de Beta": lambda: m.lier(
                       autorite, "Alpha", "fil-1", self.ident_beta, str(self.coffre / "Alpha"), "association",
                       preuve=self.preuve_beta)}
        for role in TOUS:
            actions[f"initialiser {role}"] = lambda role=role: m.initialiser(autorite, "Beta", role)
            actions[f"qualifier {role}"] = lambda role=role: m.qualifier(
                autorite, "Beta", {"harness_niveau": "advanced"}, role)
            actions[f"lier {role}"] = lambda role=role: m.lier(
                autorite, "Beta", "fil-1", self.ident_beta, str(self.beta), role, preuve=self.preuve_beta)
        for relatif in ("../Beta/Beta.md", str(self.beta / "Beta.md")):
            def passer(relatif=relatif):
                with m.garde(m.charger(autorite), "Alpha", relatif, ecriture=True):
                    pass
            actions[f"garde {relatif}"] = passer
        for nom, action in actions.items():
            with self.subTest(nom), self.assertRaises(m.Refus):
                action()
        self.assertEqual(self.etat_de_beta(), avant)

    def role_utilisable_sur_alpha(self, autorite, role):
        if role == "qualification":
            self.assertTrue(m.qualifier(autorite, "Alpha", {"harness_niveau": "light"}, role)["ecrit"])
        elif role == "initialisation":
            self.assertFalse(m.initialiser(autorite, "Alpha", role)["ecrit"])
        else:
            self.assertTrue(self.lier_alpha(autorite, self.coffre / "Alpha")["ecrit"])

    def test_chaque_role_reste_dans_son_projet(self):
        origine = self.note.read_text(encoding="utf-8")
        for role in TOUS:
            for beta_declare in (False, True):
                with self.subTest(role=role, beta_declare_sans_role=beta_declare):
                    self.note.write_text(origine, encoding="utf-8")
                    autorite = self.autorite_limitee(role, beta_declare)
                    self.tout_est_refuse_sur_beta(autorite)
                    avant = self.etat_de_beta()
                    self.role_utilisable_sur_alpha(autorite, role)  # l'autorité limitée fonctionne bien
                    self.assertEqual(self.etat_de_beta(), avant)

    def test_harness_racine_pointee_vers_le_voisin_reste_informative(self):
        origine = self.note.read_text(encoding="utf-8")
        for racine in ("Beta", "../Beta", str(self.beta)):
            for role in TOUS:
                with self.subTest(role=role, racine=racine):
                    modifiee = origine.replace('harness_racine: "Alpha"', f"harness_racine: {json.dumps(racine)}")
                    self.note.write_text(modifiee, encoding="utf-8")
                    autorite = self.autorite_limitee(role, beta_declare=True)
                    self.tout_est_refuse_sur_beta(autorite)
                    avant = self.etat_de_beta()
                    if role == "association":
                        # note incohérente : aucun rattachement, même sur Alpha, quelle que soit la racine annoncée
                        for dossier, motif in ((self.coffre / "Alpha", "harness_racine"), (self.beta, "racine liée")):
                            with self.assertRaisesRegex(m.Refus, motif):
                                self.lier_alpha(autorite, dossier)
                        self.assertEqual(self.note.read_text(encoding="utf-8"), modifiee)
                    else:
                        self.role_utilisable_sur_alpha(autorite, role)
                    self.assertEqual(self.etat_de_beta(), avant)
                    self.assertEqual(m.lire(autorite, "Alpha")["metadonnees"]["harness_racine"], racine)


class AssociationTest(NoteJetable):
    def setUp(self):
        super().setUp()
        self.ident = self.init()["harness_id"]
        (self.coffre / "Beta" / "Beta.md").write_text("# Beta\n", encoding="utf-8")
        self.ident_beta = m.initialiser(self.autorite, "Beta", "initialisation")["harness_id"]

    def lier(self, fil="fil-1", projet="Alpha", ident=None, racine=None, role="association"):
        preuve = m.prouver(self.autorite, projet, fil, "association")
        return m.lier(self.autorite, projet, fil, ident or (self.ident if projet == "Alpha" else self.ident_beta),
                      racine or str(self.coffre / projet), role, preuve=preuve)

    def test_lien_consigne_dans_la_note_une_seule_fois(self):
        self.assertTrue(self.lier()["ecrit"])
        octets = self.note.read_bytes()
        self.assertFalse(self.lier()["ecrit"])
        self.assertEqual(self.note.read_bytes(), octets)
        self.assertTrue(self.lier("paseo:agent 2")["ecrit"])
        self.assertEqual(m.lire(self.autorite, "Alpha")["metadonnees"]["harness_fils"], ["fil-1", "paseo:agent 2"])
        self.assertEqual(sorted(os.listdir(self.autorite)), ["autorisations.json", "secret-fils"])

    def test_collision_de_rattachement(self):
        self.lier()
        avant = self.note.read_bytes()
        with self.assertRaises(m.Refus) as refus:
            self.lier(projet="Beta")
        self.assertEqual(self.note.read_bytes(), avant)
        self.assertNotIn("harness_fils", (self.coffre / "Beta" / "Beta.md").read_text(encoding="utf-8"))
        self.assertEqual(str(refus.exception), "collision de rattachement : ce fil est déjà lié")

    def test_collision_avec_une_note_hors_autorite_reecrite_par_obsidian(self):
        autre = self.coffre / "Archives" / "Vieux.md"
        autre.parent.mkdir()
        autre.write_text("---\nharness_fils:\n  - fil-1\n---\n", encoding="utf-8")
        self.refuse_sans_rien_changer(self.lier)
        autre.write_text("---\nharness_fils: fil-1\n---\n", encoding="utf-8")
        self.refuse_sans_rien_changer(self.lier)
        autre.write_text("---\nharness_fils: [fil-1\n---\n", encoding="utf-8")
        self.refuse_sans_rien_changer(lambda: self.lier("fil-9"))
        autre.write_text("Une note qui parle de harness_fils.\n", encoding="utf-8")
        self.assertTrue(self.lier()["ecrit"])

    def test_verifications(self):
        self.refuse_sans_rien_changer(lambda: self.lier(ident=self.ident_beta))
        self.refuse_sans_rien_changer(lambda: self.lier(racine=str(self.coffre / "Beta")))
        self.refuse_sans_rien_changer(lambda: self.lier(racine="Alpha"))
        self.refuse_sans_rien_changer(lambda: self.lier(role="qualification"))
        self.refuse_sans_rien_changer(lambda: self.lier(role="initialisation"))
        for fil in ("", " x", "a\nb", None):
            self.refuse_sans_rien_changer(lambda: m.lier(
                self.autorite, "Alpha", fil, self.ident, str(self.coffre / "Alpha"), "association"))
        with self.assertRaises(m.Refus):
            self.lier(projet="Gamma", ident=self.ident)
        texte = self.note.read_text(encoding="utf-8")
        self.note.write_text(texte.replace('harness_racine: "Alpha"', 'harness_racine: "Beta"'), encoding="utf-8")
        self.refuse_sans_rien_changer(self.lier)
        self.note.unlink()
        with self.assertRaises(m.Refus):
            self.lier()
        self.assertFalse(self.note.exists())

    def test_reprise_sans_doublon(self):
        ConflitsEtRepriseTest.interrompre(self, self.lier, "replace")
        self.assertTrue(self.lier()["ecrit"])
        self.assertFalse(self.lier()["ecrit"])
        self.assertEqual(self.note.read_text(encoding="utf-8").count("fil-1"), 1)
        self.assertEqual(self.fichiers(), ["Alpha.md"])


class RacineDeplaceeTest(NoteJetable):
    """La racine change de place après le contrôle du garde, avant le remplacement."""

    def setUp(self):
        super().setUp()
        self.init()
        self.avant = self.note.read_bytes()
        self.ailleurs = self.dehors / "Alpha-deplace"

    def qualifier_pendant(self, evenement):
        vrai_fsync, fait = os.fsync, []

        def fsync(fd):
            vrai_fsync(fd)
            if not fait:
                fait.append(True)
                evenement()

        with patch.object(m.os, "fsync", fsync), self.assertRaises(m.Refus):
            self.qualifier(harness_niveau="light")
        self.assertTrue(fait)
        self.assertEqual((self.ailleurs / "Alpha.md").read_bytes(), self.avant)
        self.assertEqual([n for n in os.listdir(self.ailleurs) if "harness-tmp-" in n], [])

    def test_racine_deplacee_puis_remplacee_par_un_lien_vers_un_autre_projet(self):
        beta = self.coffre / "Beta"
        (beta / "Alpha.md").write_bytes(self.avant)

        def echanger():
            self.note.parent.rename(self.ailleurs)
            self.note.parent.symlink_to(beta, target_is_directory=True)

        self.qualifier_pendant(echanger)
        self.assertEqual((beta / "Alpha.md").read_bytes(), self.avant)

    def test_racine_remplacee_par_un_vrai_dossier_avec_le_meme_uuid(self):
        def echanger():
            self.note.parent.rename(self.ailleurs)
            self.note.parent.mkdir()
            self.note.write_bytes(self.avant)

        self.qualifier_pendant(echanger)
        self.assertEqual(self.note.read_bytes(), self.avant)


class ConcurrenceTest(NoteJetable):
    """La note bouge entre la lecture et le remplacement."""

    def setUp(self):
        super().setUp()
        self.init()
        self.avant = self.note.read_bytes()

    def qualifier_pendant(self, evenement):
        vrai_fsync, fait = os.fsync, []

        def fsync(fd):
            vrai_fsync(fd)
            if not fait:
                fait.append(True)
                evenement()

        with patch.object(m.os, "fsync", fsync):
            resultat = self.qualifier(harness_niveau="light")
        self.assertEqual((resultat["ecrit"], resultat["motif"]), (False, "conflit"), resultat)

    def test_note_devenue_un_lien_symbolique(self):
        def lier():
            self.note.unlink()
            self.note.symlink_to(self.secret)

        self.qualifier_pendant(lier)
        self.assertTrue(self.note.is_symlink())
        self.assertEqual(self.secret.read_text(encoding="utf-8"), "intact\n")

    def test_note_remplacee_par_un_autre_fichier_au_contenu_identique(self):
        def remplacer():
            copie = self.note.parent / "copie"
            copie.write_bytes(self.avant)
            copie.replace(self.note)
            self.inode = self.note.stat().st_ino

        self.qualifier_pendant(remplacer)
        self.assertEqual(self.note.stat().st_ino, self.inode)
        self.assertEqual(self.note.read_bytes(), self.avant)

    def test_deux_autorites_sur_la_meme_racine_ne_s_ecrasent_pas(self):
        autre = self.autorite.parent / "autorite-2"
        shutil.copytree(self.autorite, autre)
        vrai_replace, fils = os.replace, []

        def replace(source, cible, **options):
            if cible == "Alpha.md" and not fils:
                fils.append(threading.Thread(
                    target=m.qualifier, args=(autre, "Alpha", {"harness_mobile": "pwa"}, "qualification")))
                fils[0].start()
                fils[0].join(0.5)  # sans verrou commun, l'autre écrit ici et sera écrasé
            vrai_replace(source, cible, **options)

        with patch.object(m.os, "replace", replace):
            self.qualifier(harness_niveau="light")
            fils[0].join(10)
        meta = m.lire(self.autorite, "Alpha")["metadonnees"]
        self.assertEqual((meta.get("harness_niveau"), meta.get("harness_mobile")), ("light", "pwa"))


class IdentiteSansCopieTest(NoteJetable):
    """La note est la source de vérité ; l'autorité ne garde qu'une empreinte de contrôle."""

    def fiche(self):
        return json.loads((self.autorite / "autorisations.json").read_text(encoding="utf-8"))["projets"]["Alpha"]

    def test_l_autorite_ne_garde_qu_une_empreinte(self):
        ident = self.init()["harness_id"]
        self.assertNotIn(ident, (self.autorite / "autorisations.json").read_text(encoding="utf-8"))
        self.assertEqual(self.fiche(), {"roles": TOUS, "identite": hashlib.sha256(
            json.dumps([ident, "Alpha"]).encode()).hexdigest()})

    def test_identifiant_supprime_ou_modifie_jamais_restaure(self):
        ident = self.init()["harness_id"]
        texte = self.note.read_text(encoding="utf-8")
        for altere in (self.CORPS, texte.replace(ident, "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c")):
            self.note.write_text(altere, encoding="utf-8")
            for action in (self.init, lambda: self.qualifier(harness_niveau="light"),
                           lambda: m.lire(self.autorite, "Alpha")):
                with self.assertRaisesRegex(m.Refus, "historique LiveSync"):
                    action()
                self.assertEqual(self.note.read_text(encoding="utf-8"), altere)
        self.note.unlink()
        with self.assertRaisesRegex(m.Refus, "historique LiveSync"):
            self.init()
        self.assertFalse(self.note.exists())

    def test_coupure_apres_la_note_confirmee_a_la_relance(self):
        vrai_replace, passages = os.replace, []

        def replace(source, cible, **options):
            if cible == "autorisations.json":
                passages.append(cible)
                if len(passages) == 2:
                    raise KeyboardInterrupt
            vrai_replace(source, cible, **options)

        with patch.object(m.os, "replace", replace), self.assertRaises(KeyboardInterrupt):
            self.init()
        ident = m.lire_entete(self.note.read_text(encoding="utf-8"))["harness_id"]
        self.assertNotIn("identite", self.fiche())
        self.assertEqual(self.init(), {"harness_id": ident, "ecrit": False})
        self.assertEqual(sorted(self.fiche()), ["identite", "roles"])

    def test_ancienne_autorite_avec_identifiant_en_clair_migree(self):
        ident = "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c"
        self.autoriser({"Alpha": {"roles": TOUS, "harness_id": ident}})
        self.note.write_text(f'---\nharness_id: {ident}\nharness_racine: "Alpha"\n---\n', encoding="utf-8")
        self.assertTrue(self.qualifier(harness_niveau="light")["ecrit"])
        self.assertNotIn(ident, (self.autorite / "autorisations.json").read_text(encoding="utf-8"))
        self.assertEqual(m.lire(self.autorite, "Alpha")["metadonnees"]["harness_id"], ident)


class PreuveDeFilTest(NoteJetable):
    def setUp(self):
        super().setUp()
        self.ident = self.init()["harness_id"]
        (self.coffre / "Beta" / "Beta.md").write_text("# Beta\n", encoding="utf-8")
        m.initialiser(self.autorite, "Beta", "initialisation")

    def lier(self, **preuve):
        return m.lier(self.autorite, "Alpha", "fil-1", self.ident, str(self.coffre / "Alpha"), "association", **preuve)

    def prouver(self, projet="Alpha", fil="fil-1"):
        return m.prouver(self.autorite, projet, fil, "association")

    def test_fil_invente_refuse(self):
        self.refuse_sans_rien_changer(self.lier)

    def test_preuve_inventee_ou_d_un_autre_fil_refusee(self):
        for preuve in ("", "0" * 64, "é", self.prouver(fil="fil-2")):
            self.refuse_sans_rien_changer(lambda: self.lier(preuve=preuve))

    def test_preuve_d_un_autre_projet_refusee(self):
        preuve = self.prouver(projet="Beta")
        self.refuse_sans_rien_changer(lambda: self.lier(preuve=preuve))

    def test_preuve_valide_acceptee(self):
        self.assertTrue(self.lier(preuve=self.prouver())["ecrit"])

    def test_secret_prive_et_jamais_ecrit_dans_le_coffre(self):
        secret = self.autorite / "secret-fils"
        self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
        contenu = secret.read_bytes()
        self.assertEqual(len(contenu), 32)
        self.init()
        self.assertEqual(secret.read_bytes(), contenu)
        self.lier(preuve=self.prouver())
        for fichier in self.coffre.rglob("*"):
            if fichier.is_file():
                self.assertNotIn(contenu, fichier.read_bytes())
                self.assertNotIn(contenu.hex().encode(), fichier.read_bytes())

    def test_secret_lisible_par_d_autres_refuse(self):
        preuve = self.prouver()
        (self.autorite / "secret-fils").chmod(0o640)
        self.refuse_sans_rien_changer(lambda: self.lier(preuve=preuve))


class EnteteIndirectTest(NoteJetable):
    """Une clé harness_ peut se cacher derrière du YAML que le lecteur ne suit pas : il refuse."""

    COLLISION = "---\ntype: journal\n? harness_fils\n: [fil-1]\n---\n"

    def test_note_de_collision_a_cle_complexe(self):
        ident = self.init()["harness_id"]
        autre = self.coffre / "Archives" / "Vieux.md"
        autre.parent.mkdir()
        autre.write_text(self.COLLISION, encoding="utf-8")
        preuve = m.prouver(self.autorite, "Alpha", "fil-1", "association")
        self.refuse_sans_rien_changer(lambda: m.lier(
            self.autorite, "Alpha", "fil-1", ident, str(self.coffre / "Alpha"), "association", preuve=preuve))

    def test_formes_indirectes_refusees(self):
        for entete in ("a: 1\n? harness_fils\n: [fil-1]", "a:\n  ? harness_fils\n  : 1", "x: &nom harness_fils",
                       "x: 1\n*nom : [fil-1]", "x: *nom", "<<: *defaut", "x: !!str harness_fils", "x: 1\n!t y: 1",
                       "x:\n- &a y", "x: [a, &b c]", "x: {? harness_fils: 1}", "x: [a,\n  *b]", "x: {\"k\":*b}",
                       "x: 1\n...\nharness_fils: [fil-1]", "x: 1\n--- !t\ny: 2", "%YAML 1.2\nx: 1",
                       "x:\n- a: |\n    texte\n  b: *nom"):
            note = f"---\n{entete}\n---\ncorps\n"
            with self.assertRaises(m.Refus, msg=entete):
                m.lire_entete(note)
            with self.assertRaises(m.Refus, msg=entete):
                m.ecrire_entete(note, {"harness_niveau": "light"})

    def test_ponctuation_ordinaire_acceptee(self):
        for entete in ('resume: "! attention * & ? "', "titre: Tom & Jerry !", "u: https://x.test/?a&b=*",
                       "d: |\n  * puce\n  & et\n  ? doute\n\n  ! fin", "d: >-\n    *gras*", "l: [\"&a\", 'b*c', d!]",
                       "q: 'une ligne\n  * sa suite'", 'q: "il dit \\"*\\""', "s: x  # &commentaire", "t: quoi ?",
                       "tags:\n- a\n- -1", 'suivant: "[[Alpha - 01 Discovery]]"'):
            self.assertEqual(m.lire_entete(f"---\n{entete}\nharness_niveau: light\n---\n"),
                             {"harness_niveau": "light"}, entete)

    def test_les_entetes_du_classeur_genere_restent_acceptes(self):
        outil = Path(__file__).resolve().parents[1] / "scripts/vault/vault_projets.py"
        subprocess.run([sys.executable, "-B", str(outil), "nouveau", "Gamma"], check=True, capture_output=True,
                       env={**os.environ, "VAULT_PROJETS": str(self.coffre), "HARNESS_CONF": str(self.dehors / "x")})
        notes = list((self.coffre / "Gamma").rglob("*.md"))
        self.assertGreater(len(notes), 20)
        for note in notes:
            self.assertEqual(m.lire_entete(note.read_text(encoding="utf-8")), {}, str(note))


class RepriseProuveeTest(NoteJetable):
    """Seul un temporaire dont le journal prouve la création est retiré."""

    RESSEMBLANT = ".Alpha.md.harness-tmp-" + "0" * 32

    def temporaires(self):
        return sorted(n for n in os.listdir(self.note.parent) if n.startswith(".Alpha.md.harness-tmp-"))

    def coupure(self):
        """Une initialisation coupée au moment de remplacer la note ; rend le temporaire laissé."""
        ConflitsEtRepriseTest.interrompre(self, self.init, "replace")
        [temporaire] = self.temporaires()
        return self.note.parent / temporaire

    def conserve_et_signale(self, fichier, contenu):
        resultat = self.init()
        self.assertEqual(fichier.read_bytes(), contenu)
        self.assertEqual(resultat["residus"], [fichier.name])
        self.assertEqual(m.lire(self.autorite, "Alpha")["residus"], [fichier.name])

    def test_fichier_ressemblant_sans_journal_conserve_et_signale(self):
        fichier = self.note.parent / self.RESSEMBLANT
        fichier.write_bytes(b"fichier du relecteur\n")
        self.conserve_et_signale(fichier, b"fichier du relecteur\n")

    def test_temporaire_journalise_retire_a_la_relance(self):
        self.coupure()
        self.assertNotIn("residus", self.init())
        self.assertEqual(self.fichiers(), ["Alpha.md"])
        self.assertNotIn(".harness-tmp", os.listdir(self.autorite))

    def test_temporaire_retravaille_apres_la_coupure_conserve(self):
        temporaire = self.coupure()
        temporaire.write_bytes(b"retravaille\n")
        self.conserve_et_signale(temporaire, b"retravaille\n")

    def test_autre_fichier_pose_sous_le_nom_journalise_conserve(self):
        temporaire = self.coupure()
        contenu = temporaire.read_bytes()
        copie = self.note.parent / "copie"
        copie.write_bytes(contenu)
        copie.replace(temporaire)
        self.conserve_et_signale(temporaire, contenu)

    def test_journal_remplace_par_un_lien_refuse(self):
        (self.note.parent / ".harness-tmp").symlink_to(self.dehors, target_is_directory=True)
        self.refuse_sans_rien_changer(self.init)
        self.assertEqual(os.listdir(self.dehors), ["secret.md"])


class LigneDeCommandeTest(NoteJetable):
    def setUp(self):
        super().setUp()
        self.sorties = []

    def lancer(self, *arguments, code=0, entree="", brut=False):
        outil = Path(__file__).resolve().parents[1] / "scripts/vault/vault_projets.py"
        resultat = subprocess.run(
            [sys.executable, "-B", str(outil), "metadonnees", "--autorite", str(self.autorite), *arguments],
            env={**os.environ, "VAULT_PROJETS": str(self.dehors), "HARNESS_CONF": str(self.dehors / "absent.conf")},
            text=True, capture_output=True, input=entree)
        self.sorties.append(resultat.stdout + resultat.stderr)
        self.assertEqual(resultat.returncode, code, resultat.stdout + resultat.stderr)
        if code == 2:
            return resultat.stderr
        return resultat.stdout.strip() if brut else json.loads(resultat.stdout)

    def test_preuve_lue_sur_l_entree_ou_dans_un_fichier_sans_fuite_du_secret(self):
        ident = self.lancer("initialiser", "Alpha", "--role", "initialisation")["harness_id"]
        lier = ["lier", "Alpha", "--role", "association", "--id", ident, "--racine", str(self.coffre / "Alpha")]
        preuve = self.lancer("prouver", "Alpha", "--role", "association", "--fil", "fil-1", brut=True)
        self.lancer(*lier, "--fil", "invente", code=2)
        self.lancer(*lier, "--fil", "fil-1", "--preuve", preuve, code=2)
        self.lancer(*lier, "--fil", "fil-1", "--preuve-fichier", str(self.autorite / "secret-fils"), code=2)
        self.assertTrue(self.lancer(*lier, "--fil", "fil-1", entree=preuve + "\n")["ecrit"])
        fichier = self.dehors / "preuve"
        fichier.write_text(preuve, encoding="utf-8")
        self.assertFalse(self.lancer(*lier, "--fil", "fil-1", "--preuve-fichier", str(fichier))["ecrit"])
        secret = (self.autorite / "secret-fils").read_bytes()
        for sortie in self.sorties:
            self.assertNotIn(secret.hex(), sortie)
            self.assertNotIn(repr(secret)[2:-1], sortie)

    def test_collision_inverifiable_message_generique(self):
        ident = self.lancer("initialiser", "Alpha", "--role", "initialisation")["harness_id"]
        autre = self.coffre / "Beta" / "Beta.md"
        autre.write_text("---\nharness_fils: [fil-fictif\n---\n", encoding="utf-8")
        avant = self.note.read_bytes()
        preuve = self.lancer("prouver", "Alpha", "--role", "association", "--fil", "fil-1", brut=True)
        diagnostic = self.lancer(
            "lier", "Alpha", "--role", "association", "--fil", "fil-1", "--id", ident,
            "--racine", str(self.coffre / "Alpha"), entree=preuve, code=2)
        self.assertEqual(self.note.read_bytes(), avant)
        self.assertEqual(diagnostic, "Refus : collision de rattachement invérifiable\n")

    def test_parcours_complet(self):
        ident = self.lancer("initialiser", "Alpha", "--role", "initialisation")["harness_id"]
        empreinte = self.lancer("lire", "Alpha")["empreinte"]
        self.lancer("qualifier", "Alpha", "--role", "qualification", "--empreinte", empreinte,
                    "--valeurs", '{"harness_niveau": "light"}')
        conflit = self.lancer(
            "qualifier", "Alpha", "--role", "qualification", "--empreinte", empreinte,
            "--valeurs", '{"harness_niveau": "advanced"}', code=3)
        self.assertEqual((conflit["ecrit"], conflit["motif"]), (False, "conflit"))
        preuve = self.lancer("prouver", "Alpha", "--role", "association", "--fil", "fil-1", brut=True)
        self.lancer("lier", "Alpha", "--role", "association", "--fil", "fil-1", "--id", ident,
                    "--racine", str(self.coffre / "Alpha"), entree=preuve)
        self.assertEqual(self.lancer("lire", "Alpha")["metadonnees"]["harness_fils"], ["fil-1"])

    def test_refus_sans_trace_technique(self):
        for arguments in (("initialiser", "Alpha", "--role", "qualification"), ("lire", "../dehors"),
                          ("qualifier", "Alpha", "--role", "qualification", "--valeurs", "pas du json"),
                          ("qualifier", "Alpha", "--role", "qualification", "--valeurs", "[1]")):
            erreur = self.lancer(*arguments, code=2)
            self.assertTrue(erreur.startswith("Refus"), erreur)
            self.assertNotIn("Traceback", erreur)


if __name__ == "__main__":
    unittest.main()
