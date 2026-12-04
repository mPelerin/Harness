"""Socle, niveaux et résolveur (scripts/niveaux.py), sur des projets jetables."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest

from test_gel_comportement import arbre, environnement


RACINE = Path(__file__).resolve().parents[1]
OUTIL = RACINE / "scripts/niveaux.py"
PORTES = {"porte-1", "porte-2", "porte-3"}
LIEUX = PORTES | {"cadrage", "verifier", "revue", "pre-vol"}
sys.path.insert(0, str(RACINE / "scripts/vault"))
from structure import SECTIONS  # noqa: E402
sys.path.insert(0, str(RACINE / "scripts"))

NOTES = {note[0] for section in SECTIONS for note in section["notes"]}


def donnees(nom):
    return tomllib.loads((RACINE / "methode" / nom).read_text(encoding="utf-8"))


class ProjetJetable(unittest.TestCase):
    """Un classeur créé par le générateur actuel : c'est le "projet ancien", sans métadonnées."""

    def setUp(self):
        temporaire = TemporaryDirectory()
        self.addCleanup(temporaire.cleanup)
        self.vault = Path(temporaire.name).resolve()
        self.conf = self.vault / "harness.conf"
        self.env = environnement(self.vault, VAULT_PROJETS=str(self.vault), HARNESS_CONF=str(self.conf))
        r = subprocess.run([sys.executable, str(RACINE / "scripts/vault/vault_projets.py"), "nouveau", "ancien"],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.projet = self.vault / "ancien"
        self.note = self.projet / "ancien.md"

    def outil(self, *arguments, code=0):
        r = subprocess.run([sys.executable, str(OUTIL), *map(str, arguments)],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def resoudre(self, cible=None, code=0):
        return json.loads(self.outil("resoudre", cible or self.projet, "--json", code=code))

    def metadonnees(self, lignes):
        texte = self.note.read_text(encoding="utf-8")
        self.note.write_text(texte.replace("---\n", "---\n" + lignes, 1), encoding="utf-8")


class DonneesTest(unittest.TestCase):
    def test_aucune_porte_nouvelle(self):
        titres = re.findall(r"^## Porte (\d)", (RACINE / "methode/portes.md").read_text(encoding="utf-8"), re.M)
        self.assertEqual({f"porte-{n}" for n in titres}, PORTES)
        self.assertEqual(set(donnees("socle.toml")["portes"]), PORTES)

    def test_le_socle_cite_des_sources_et_des_lieux_existants(self):
        for controle in donnees("socle.toml")["controle"]:
            self.assertIn(controle["ou"], LIEUX)
            self.assertTrue((RACINE / controle["source"]).is_file(), controle["source"])

    def test_les_niveaux_ne_citent_que_des_notes_et_des_angles_existants(self):
        niveaux = donnees("niveaux.toml")
        self.assertEqual(niveaux["ordre"], ["light", "standard", "advanced"])
        for nom in niveaux["ordre"]:
            niveau = niveaux["niveaux"][nom]
            self.assertLessEqual(set(niveau["documents"]) - {"*"}, NOTES, nom)
            self.assertLessEqual(set(niveau["documents_remplis"]), NOTES, nom)
            self.assertLessEqual(set(niveau["revue_angles"]), set(range(1, 9)), nom)
            for controle in niveau.get("controle", []):
                self.assertIn(controle["ou"], LIEUX)


class ProjetAncienTest(ProjetJetable):
    def test_reste_valide_et_se_comporte_comme_avant(self):
        self.conf.write_text("NIVEAU_DEFAUT=light\n", encoding="utf-8")  # ne vaut qu'à la qualification
        avant = arbre(self.projet)
        r = self.resoudre()
        self.assertEqual((r["niveau"], r["niveau_applique"], r["incubation"]), ("standard", "standard", False))
        self.assertEqual((r["risques"], r["techno"], r["mobile"], r["alertes"]), ([], "", "", []))
        self.assertEqual(r["revue"], {"angles": list(range(1, 9)), "angles_sans_logique": [1, 4, 7],
                                      "autre_modele": "sensible"})
        self.assertEqual((r["documents"], r["documents_remplis"]), (["*"], []))
        self.assertEqual({c["origine"] for c in r["controles"]}, {"socle"})
        self.assertEqual(arbre(self.projet), avant)


class NiveauxTest(ProjetJetable):
    def test_chaque_niveau_garde_le_socle_et_les_trois_portes(self):
        socle = [c["texte"] for c in donnees("socle.toml")["controle"]]
        original = self.note.read_text(encoding="utf-8")
        for niveau in ("light", "standard", "advanced"):
            self.note.write_text(original, encoding="utf-8")
            self.metadonnees(f'harness_niveau: "{niveau}"  # choisi\n')
            r = self.resoudre()
            self.assertEqual(r["niveau_applique"], niveau)
            self.assertEqual(set(r["portes"]), PORTES)
            self.assertEqual([c["texte"] for c in r["controles"] if c["origine"] == "socle"], socle)

    def test_light_allege_et_advanced_renforce(self):
        self.metadonnees("harness_niveau: light\n")
        light = self.resoudre()
        self.assertNotIn("*", light["documents"])
        self.assertLess(len(light["revue"]["angles"]), 8)
        self.note.write_text(self.note.read_text(encoding="utf-8").replace("light", "advanced"), encoding="utf-8")
        fort = self.resoudre()
        self.assertEqual(fort["revue"]["angles_sans_logique"], list(range(1, 9)))
        self.assertEqual(fort["revue"]["autre_modele"], "toujours")
        self.assertIn("Sécurité", fort["documents_remplis"])

    def test_niveau_mal_ecrit_arrete_sans_deviner(self):
        self.metadonnees("harness_niveau: avancé\n")
        avant = arbre(self.projet)
        self.assertIn("harness_niveau", self.outil("resoudre", self.projet, code=2))
        self.assertEqual(arbre(self.projet), avant)

    def test_note_trouvee_dans_un_dossier_au_nom_different(self):
        arbre_de_ticket = self.vault / "12-export"
        self.projet.rename(arbre_de_ticket)
        self.assertEqual(self.resoudre(arbre_de_ticket)["niveau"], "standard")

    def test_une_note_qui_n_est_pas_un_projet_est_refusee(self):
        self.outil("resoudre", self.projet / "ancien - 02 Cadrage.md", code=2)

    def test_affichage_lisible(self):
        sortie = self.outil("resoudre", self.projet)
        self.assertIn("Niveau appliqué : standard (non renseigné)", sortie)
        self.assertIn("Modules de risque : aucun", sortie)
        self.assertIn("[porte-1]", sortie)


MODULES = ["donnees-personnelles", "paiement", "authentification", "publication-publique", "mobile"]


class ModulesTest(ProjetJetable):
    def test_les_cinq_modules_demandes_sans_porte_nouvelle_ni_dependance(self):
        modules = donnees("risques.toml")
        self.assertLessEqual(set(MODULES), set(modules))
        for nom, module in modules.items():
            self.assertEqual(set(module), {"titre", "question", "revue_angles", "documents", "controle"}, nom)
            self.assertLessEqual(set(module["documents"]), NOTES, nom)
            self.assertLessEqual(set(module["revue_angles"]), set(range(1, 9)), nom)
            for controle in module["controle"]:
                self.assertIn(controle["ou"], LIEUX)

    def test_toutes_les_combinaisons_ne_font_qu_additionner(self):
        import itertools
        import niveaux
        ajouts = lambda r: {(c["origine"], c["texte"]) for c in r["controles"]}
        base = niveaux.resoudre({"harness_niveau": "light"})
        seuls = {m: niveaux.resoudre({"harness_niveau": "light", "harness_risques": [m]}) for m in MODULES}
        for m, r in seuls.items():
            self.assertEqual({origine for origine, _ in ajouts(r) - ajouts(base)}, {f"risque:{m}"})
        for taille in range(len(MODULES) + 1):
            for combo in itertools.permutations(MODULES, taille):
                r = niveaux.resoudre({"harness_niveau": "light", "harness_risques": list(combo)})
                self.assertEqual(ajouts(r), ajouts(base).union(*(ajouts(seuls[m]) for m in combo)))
                self.assertEqual(set(r["revue"]["angles"]),
                                 set(base["revue"]["angles"]).union(*(seuls[m]["revue"]["angles"] for m in combo)))
                self.assertEqual(r["alertes"], [])

    def test_un_module_ajoute_angles_et_documents_meme_en_light(self):
        self.metadonnees("harness_niveau: light\nharness_risques:\n  - donnees-personnelles\n")
        r = self.resoudre()
        self.assertEqual(r["risques"], ["donnees-personnelles"])
        self.assertIn(5, r["revue"]["angles"])
        self.assertIn(5, r["revue"]["angles_sans_logique"])
        self.assertIn("Juridique et données", r["documents"])
        self.assertIn("Juridique et données", r["documents_remplis"])

    def test_donnees_personnelles_seul_n_exige_pas_de_comptes(self):
        import niveaux

        def rappels(module):
            r = niveaux.resoudre({"harness_risques": [module]})
            return " ".join(c["texte"] for c in r["controles"] if c["origine"] == f"risque:{module}")

        seul = rappels("donnees-personnelles")
        for phrase in re.split(r"(?<=\.)\s+", seul):
            if "compte" in phrase:
                self.assertTrue(phrase.startswith(("Sans compte", "Si le projet a une authentification")), phrase)
        self.assertIn("Sans compte", seul)
        self.assertIn("Si le projet a une authentification", seul)
        self.assertIn("deux comptes", rappels("authentification"))

    def test_module_inconnu_signale_sans_perdre_les_autres(self):
        self.metadonnees('harness_risques: [paiment, "paiement"]\n')
        r = self.resoudre(code=1)
        self.assertIn("paiment", r["alertes"][0])
        self.assertIn("risque:paiement", {c["origine"] for c in r["controles"]})


class MobileEtIncubationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import niveaux
        cls.resoudre = staticmethod(niveaux.resoudre)

    def mobile(self, valeur):
        r = self.resoudre({"harness_mobile": valeur} if valeur else {})
        return [c for c in r["controles"] if c["origine"] == f"mobile:{valeur}"], r

    def test_chaque_qualification_mobile(self):
        qualifications = donnees("niveaux.toml")["mobile"]
        self.assertEqual(list(qualifications), ["aucun", "responsive", "pwa", "natif", "a-qualifier"])
        for valeur in ("", "aucun"):
            self.assertEqual(self.mobile(valeur)[0], [], valeur)
        for valeur in ("responsive", "pwa", "natif"):
            controles, r = self.mobile(valeur)
            self.assertIn("porte-2", {c["ou"] for c in controles}, valeur)
            self.assertIn(8, r["revue"]["angles"])
        self.assertEqual([c["ou"] for c in self.mobile("a-qualifier")[0]], ["cadrage"])

    def test_incubation_allege_sans_toucher_au_socle_ni_aux_modules(self):
        r = self.resoudre({"harness_niveau": "advanced", "harness_incubation": True, "harness_risques": ["paiement"]})
        light = self.resoudre({"harness_niveau": "light", "harness_risques": ["paiement"]})
        self.assertEqual((r["niveau"], r["niveau_applique"]), ("advanced", "light"))
        for cle in ("portes", "revue", "documents", "documents_remplis", "prevol_strict"):
            self.assertEqual(r[cle], light[cle], cle)
        origines = {c["origine"] for c in r["controles"]}
        self.assertEqual(origines, {"socle", "risque:paiement", "incubation"})


class QualificationTest(ProjetJetable):
    def texte(self):
        return self.note.read_text(encoding="utf-8")

    def ajoutees(self, avant):
        """Les lignes ajoutées à la note. Toutes les lignes d'origine doivent rester, dans l'ordre."""
        gardees, nouvelles = avant.splitlines(), []
        for ligne in self.texte().splitlines():
            if gardees and ligne == gardees[0]:
                gardees.pop(0)
            else:
                nouvelles.append(ligne)
        self.assertEqual(gardees, [])
        return nouvelles

    def test_deux_executions_la_seconde_ne_change_rien(self):
        avant = self.texte()
        self.outil("qualifier", self.projet)
        self.assertEqual(self.ajoutees(avant), [
            "harness_niveau: standard", "harness_risques: []", "harness_techno:",
            "harness_mobile: a-qualifier", "harness_incubation: false"])
        premier = arbre(self.projet)
        self.conf.write_text("NIVEAU_DEFAUT=advanced\nPROFIL_TECHNO_DEFAUT=nextjs\n", encoding="utf-8")
        self.assertIn("déjà à jour", self.outil("qualifier", self.projet))
        self.assertEqual(arbre(self.projet), premier)

    def test_les_defauts_de_l_instance_servent_a_la_premiere_qualification(self):
        self.conf.write_text('NIVEAU_DEFAUT=light\nMODULES_RISQUE_DEFAUT="paiement, mobile"\n'
                             "PROFIL_TECHNO_DEFAUT=python-api\n", encoding="utf-8")
        self.outil("qualifier", self.projet, "--risque", "authentification")
        r = self.resoudre()
        self.assertEqual((r["niveau"], r["techno"], r["mobile"]), ("light", "python-api", "a-qualifier"))
        self.assertEqual(r["risques"], ["paiement", "mobile", "authentification"])

    def test_defaut_ou_demande_invalide_n_ecrit_rien(self):
        avant = arbre(self.projet)
        self.conf.write_text("NIVEAU_DEFAUT=moyen\n", encoding="utf-8")
        self.assertIn("moyen", self.outil("qualifier", self.projet, code=2))
        self.conf.unlink()
        for options in (["--risque", "paiment"], ["--techno", "next\nprod: x"], ["--mobile", "oui"]):
            self.outil("qualifier", self.projet, *options, code=2)
        self.assertEqual(arbre(self.projet), avant)

    def test_conserve_les_cles_inconnues_et_l_identite(self):
        self.metadonnees("harness_id: 11111111-2222-4333-8444-555555555555\nharness_racine: x/y\n"
                         "perso:\n  - a\n")
        avant = self.texte()
        self.outil("qualifier", self.projet, "--niveau", "advanced", "--techno", "autre:rust")
        self.assertEqual(len(self.ajoutees(avant)), 5)
        self.assertEqual(self.resoudre()["techno"], "autre:rust")

    def test_n_ecrase_jamais_une_valeur_choisie(self):
        self.outil("qualifier", self.projet, "--niveau", "advanced", "--techno", "nextjs", "--mobile", "pwa")
        avant = arbre(self.projet)
        for options in (["--niveau", "light"], ["--techno", "python-api"], ["--mobile", "aucun"],
                        ["--incubation", "true"]):
            self.assertIn("conservé", self.outil("qualifier", self.projet, *options, code=1))
        self.assertEqual(arbre(self.projet), avant)

    def test_complete_ce_qui_etait_vide_et_ajoute_un_module(self):
        self.metadonnees("harness_risques:\n- paiement\nharness_techno: ''\nharness_mobile: a-qualifier\n")
        self.outil("qualifier", self.projet, "--techno", "nextjs", "--mobile", "responsive", "--risque", "mobile")
        r = self.resoudre()
        self.assertEqual((r["risques"], r["techno"], r["mobile"]), (["paiement", "mobile"], "nextjs", "responsive"))
        self.assertIn("déjà à jour", self.outil("qualifier", self.projet, "--risque", "paiement"))

    def test_essai_n_ecrit_rien(self):
        avant = arbre(self.projet)
        self.assertIn("essai", self.outil("qualifier", self.projet, "--essai"))
        self.assertEqual(arbre(self.projet), avant)

    def test_monter_est_explicite_et_ne_descend_jamais(self):
        self.assertIn("déjà à jour", self.outil("monter", self.projet, "standard"))
        self.outil("qualifier", self.projet, "--niveau", "standard", "--incubation", "true")
        self.assertEqual(self.resoudre()["niveau_applique"], "light")
        self.outil("monter", self.projet, "light", code=1)
        self.outil("monter", self.projet, "standard")
        r = self.resoudre()
        self.assertEqual((r["niveau_applique"], r["incubation"]), ("standard", False))
        self.outil("monter", self.projet, "advanced")
        avant = arbre(self.projet)
        self.assertIn("déjà à jour", self.outil("monter", self.projet, "advanced"))
        self.outil("monter", self.projet, "standard", code=1)
        self.assertEqual(arbre(self.projet), avant)

    def test_cles_entre_guillemets_lues_et_jamais_doublees(self):
        valeurs = {"harness_niveau": "advanced", "harness_risques": "[paiement]", "harness_techno": "nextjs",
                   "harness_mobile": "pwa", "harness_incubation": "false"}
        original = self.texte()
        for ecriture in ('"{}":', "'{}':", '"{}" :', "{} :"):
            self.note.write_text(original, encoding="utf-8")
            self.metadonnees("".join(f"{ecriture.format(c)} {v}\n" for c, v in valeurs.items()))
            r = self.resoudre()
            self.assertEqual((r["niveau"], r["risques"], r["techno"], r["mobile"]),
                             ("advanced", ["paiement"], "nextjs", "pwa"), ecriture)
            avant = arbre(self.projet)
            self.assertIn("déjà à jour", self.outil("qualifier", self.projet))
            self.outil("qualifier", self.projet, "--niveau", "light", code=1)
            self.assertEqual(arbre(self.projet), avant, ecriture)
            self.outil("qualifier", self.projet, "--risque", "mobile")
            for cle in valeurs:
                self.assertEqual(self.texte().count(cle), 1, f"{ecriture} {cle}")

    def test_cle_entre_guillemets_en_liste_sur_plusieurs_lignes(self):
        self.metadonnees('"harness_risques":\n  - paiement\n')
        self.outil("qualifier", self.projet, "--risque", "mobile")
        self.assertEqual(self.resoudre()["risques"], ["paiement", "mobile"])
        self.assertEqual(self.texte().count("harness_risques"), 1)

    def test_meme_cle_avec_et_sans_guillemets_arrete(self):
        self.metadonnees('harness_niveau: light\n"harness_niveau": advanced\n')
        avant = arbre(self.projet)
        self.assertIn("deux fois", self.outil("qualifier", self.projet, code=2))
        self.assertEqual(arbre(self.projet), avant)

    def test_fins_de_ligne_windows_gardees(self):
        self.note.write_bytes(self.note.read_bytes().replace(b"\n", b"\r\n"))
        self.outil("qualifier", self.projet)
        octets = self.note.read_bytes()
        self.assertEqual(octets.count(b"\n"), octets.count(b"\r\n"))
        self.assertIn("déjà à jour", self.outil("qualifier", self.projet))

    def test_une_note_liee_ailleurs_n_est_pas_ecrite(self):
        ailleurs = self.vault / "ailleurs.md"
        self.note.rename(ailleurs)
        self.note.symlink_to(ailleurs)
        avant = ailleurs.read_bytes()
        self.outil("qualifier", self.projet, code=2)
        self.assertEqual(ailleurs.read_bytes(), avant)

    def test_le_verificateur_du_vault_accepte_la_note_qualifiee(self):
        self.outil("qualifier", self.projet, "--risque", "paiement")
        r = subprocess.run([sys.executable, str(RACINE / "scripts/vault/vault_projets.py"),
                            "verifier", str(self.projet)], env=self.env, capture_output=True, text=True)
        # Classeur jetable sans "modele" : seules les propriétés de la note nous intéressent.
        self.assertIn("propriétés manquantes : 0", r.stdout)


if __name__ == "__main__":
    unittest.main()
