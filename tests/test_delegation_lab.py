from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.vault.delegation_lab import ExecuteurLab, RefusLab  # noqa: E402


class DelegationLabTest(unittest.TestCase):
    def setUp(self):
        self.alpha = ExecuteurLab("alpha", operations={"lire", "qualifier_niveau"})
        self.beta = ExecuteurLab("beta", operations={"lire"})

    def lire(self, executeur, projet):
        return executeur.executer({"project": projet, "operation": "lire"})

    def ecriture(self, projet, revision=0):
        return {"project": projet, "operation": "qualifier_niveau", "niveau": "advanced", "revision": revision}

    def test_ecriture_revisionnee_limitee_a_la_note_du_projet(self):
        avant = self.lire(self.alpha, "alpha")
        beta = self.lire(self.beta, "beta")
        self.assertEqual(avant["revision"], 0)
        resultat = self.alpha.executer(self.ecriture("alpha", avant["revision"]))
        self.assertEqual(resultat, {"project": "alpha", "revision": 1})
        apres = self.lire(self.alpha, "alpha")
        self.assertIn("harness_niveau: standard\n", avant["note"])
        self.assertEqual(apres["note"], avant["note"].replace(
            "harness_niveau: standard\n", "harness_niveau: advanced\n"))
        with self.assertRaisesRegex(RefusLab, "^revision_obsolete$"):
            self.alpha.executer(self.ecriture("alpha", avant["revision"]))
        self.assertEqual(self.lire(self.alpha, "alpha"), apres)
        self.assertEqual(self.lire(self.beta, "beta"), beta)

    def test_refus_sans_effet_hors_projet_ou_capacite(self):
        alpha = self.lire(self.alpha, "alpha")
        beta = self.lire(self.beta, "beta")
        for executeur, requete in (
            (self.alpha, {"project": "beta", "operation": "lire"}),
            (self.alpha, self.ecriture("beta")),
            (self.beta, self.ecriture("beta")),
            (self.alpha, {"project": "alpha", "operation": "archiver"}),
        ):
            with self.subTest(requete=requete):
                with self.assertRaisesRegex(RefusLab, "^delegation_refusee$"):
                    executeur.executer(requete)
        self.assertEqual(self.lire(self.alpha, "alpha"), alpha)
        self.assertEqual(self.lire(self.beta, "beta"), beta)

    def test_entree_stricte_et_revision_obligatoire(self):
        avant = self.lire(self.alpha, "alpha")
        sans_revision = self.ecriture("alpha")
        del sans_revision["revision"]
        for requete in (sans_revision, self.ecriture("alpha", False),
                        dict(self.ecriture("alpha"), niveau="personnalise"),
                        {"project": "alpha", "operation": "lire", "path": "note.md"}):
            with self.subTest(requete=requete):
                with self.assertRaisesRegex(RefusLab, "^requete_invalide$"):
                    self.alpha.executer(requete)
        self.assertEqual(self.lire(self.alpha, "alpha"), avant)

    def test_capacites_copiees_a_la_creation(self):
        operations = {"lire"}
        executeur = ExecuteurLab("alpha", operations=operations)
        operations.add("qualifier_niveau")
        with self.assertRaisesRegex(RefusLab, "^delegation_refusee$"):
            executeur.executer(self.ecriture("alpha"))
        self.assertEqual(self.lire(executeur, "alpha")["revision"], 0)


if __name__ == "__main__":
    unittest.main()
