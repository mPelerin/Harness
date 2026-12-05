import unittest

from app import repondre


class ApiTest(unittest.TestCase):
    def test_sante(self):
        self.assertEqual(repondre("/sante"), (200, {"etat": "ok"}))

    def test_chemin_inconnu_refuse(self):
        self.assertEqual(repondre("/autre")[0], 404)


if __name__ == "__main__":
    unittest.main()
