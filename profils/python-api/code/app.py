"""Démonstration d'un projet sans Next.js : une petite API en bibliothèque standard."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def repondre(chemin):
    if chemin == "/sante":
        return 200, {"etat": "ok"}
    return 404, {"erreur": "introuvable"}


class Requete(BaseHTTPRequestHandler):
    def do_GET(self):
        code, corps = repondre(self.path)
        contenu = json.dumps(corps).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(contenu)))
        self.end_headers()
        self.wfile.write(contenu)


if __name__ == "__main__":
    # Écoute sur ce PC seulement. L'ouvrir au réseau se décide au cadrage.
    ThreadingHTTPServer(("127.0.0.1", 8000), Requete).serve_forever()
