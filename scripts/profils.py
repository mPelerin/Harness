#!/usr/bin/env python3
"""Profils technologiques. Aucun n'est imposé : une technologie sans profil s'écrit autre:NOM.

  profils.py liste                          les profils disponibles
  profils.py questions ID                   les questions à trancher (profil neutre)
  profils.py appliquer ID DOSSIER [--essai] pose le socle et le profil, sans remplacer aucun fichier
  profils.py agents ID FICHIER              remplit les commandes d'un AGENTS.md encore à trous
  profils.py choisi DOSSIER                 profil déjà écrit dans la note, sinon PROFIL_TECHNO_DEFAUT
  profils.py verification ID                la commande qui contrôle tout le projet

ID : un dossier de profils/, ou autre:NOM.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tomllib

import niveaux
from niveaux import Illisible

RACINE = niveaux.RACINE
SOCLE = RACINE / "template-projet"
PROFILS = RACINE / "profils"


def connus():
    return sorted(p.parent.name for p in PROFILS.glob("*/profil.toml"))


def charger(ident):
    """(dossier du profil, données)."""
    niveaux.controler("harness_techno", ident)
    nom = "autre" if ident.startswith("autre:") else ident
    if nom not in connus():
        raise Illisible(f"profil inconnu : \"{ident}\". Profils : {', '.join(connus())}. "
                        "Une autre technologie s'écrit autre:NOM.")
    return PROFILS / nom, tomllib.loads((PROFILS / nom / "profil.toml").read_text(encoding="utf-8"))


def remplir_agents(texte, profil):
    """Ne touche qu'aux emplacements du gabarit : un AGENTS.md déjà rempli reste tel quel."""
    for cle, mot in (("installation", "d'installation"), ("lancement", "de lancement"),
                     ("verification", "de vérification")):
        if cle in profil:
            trou = f"<commande {mot}>"
            texte = re.sub(rf"(?m)^{re.escape(trou)}  ", lambda _: f"{profil[cle]:<{len(trou)}}  ", texte)
    if profil.get("regles_agents"):
        texte = texte.replace("<!-- profil -->\n", profil["regles_agents"].lstrip("\n"))
    return texte


def fichiers(dossier, profil):
    """Chemin dans le projet -> contenu attendu."""
    attendus = {}
    for source, prefixe in ((SOCLE, ""), (dossier / "racine", ""), (dossier / "code", "code")):
        for f in sorted(source.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts and f != SOCLE / "README.md":
                attendus[Path(prefixe) / f.relative_to(source)] = f.read_bytes()
    attendus[Path("AGENTS.md")] = remplir_agents(attendus[Path("AGENTS.md")].decode("utf-8"), profil).encode("utf-8")
    for source, destination, cle in (("claude/projet.mcp.json", ".mcp.json", "mcpServers"),
                                     ("opencode/opencode.json", "opencode.json", "mcp")):
        contenu = (RACINE / "mcp" / source).read_bytes()
        if profil.get("mcp_exclus"):
            reglages = json.loads(contenu)
            for nom in profil["mcp_exclus"]:
                reglages[cle].pop(nom, None)
            contenu = (json.dumps(reglages, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        attendus[Path(destination)] = contenu
    return attendus


def appliquer(ident, projet, essai=False):
    dossier, profil = charger(ident)
    projet = Path(projet).resolve()
    if not projet.is_dir():
        raise Illisible(f"dossier introuvable : {projet}")
    ajoutes, differents = [], []
    for relatif, contenu in fichiers(dossier, profil).items():
        cible = projet / relatif
        # Jamais à travers un lien : on n'écrit que dans le projet.
        if cible.is_symlink() or cible.parent.resolve() != cible.parent:
            differents.append(f"{relatif} (lien)")
        elif cible.exists():
            if not cible.is_file() or cible.read_bytes() != contenu:
                differents.append(str(relatif))
        else:
            ajoutes.append(str(relatif))
            if not essai:
                cible.parent.mkdir(parents=True, exist_ok=True)
                with cible.open("xb") as f:
                    f.write(contenu)
    for nom in ajoutes:
        print(f"  {'[essai] ajouterait' if essai else '[ajouté]'} {nom}")
    for nom in differents:
        print(f"  [conservé] {nom}")
    if not ajoutes:
        print(f"déjà à jour : profil {ident}, rien à ajouter.")


def questions(ident):
    _, profil = charger(ident)
    for i, question in enumerate(profil.get("questions", []), 1):
        print(f"{i}. {question}")


def choisi(projet):
    """La technologie écrite dans la note passe avant le défaut de l'instance."""
    projet = Path(projet)
    if (projet / f"{projet.name}.md").is_file():
        ecrit = niveaux.lire_meta(niveaux.note_projet(projet)).get("harness_techno")
        if ecrit:
            return ecrit if ecrit in connus() or ecrit.startswith("autre:") else "autre"
    return niveaux.conf("PROFIL_TECHNO_DEFAUT")


def lancer(arguments=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("liste")
    sp.add_parser("questions").add_argument("id")
    a = sp.add_parser("appliquer"); a.add_argument("id"); a.add_argument("dossier")
    a.add_argument("--essai", action="store_true")
    g = sp.add_parser("agents"); g.add_argument("id"); g.add_argument("fichier")
    sp.add_parser("choisi").add_argument("dossier")
    sp.add_parser("verification").add_argument("id")
    a = ap.parse_args(arguments)
    try:
        if a.cmd == "liste":
            for nom in connus():
                print(f"{nom} : {charger(nom)[1]['titre']}")
        elif a.cmd == "questions":
            questions(a.id)
        elif a.cmd == "appliquer":
            appliquer(a.id, a.dossier, a.essai)
        elif a.cmd == "verification":
            print(charger(a.id)[1].get("verification", ""))
        elif a.cmd == "agents":
            fichier = Path(a.fichier)
            fichier.write_bytes(remplir_agents(fichier.read_bytes().decode("utf-8"), charger(a.id)[1]).encode("utf-8"))
        else:
            print(choisi(a.dossier))
    except (Illisible, UnicodeDecodeError) as e:
        print(f"Arrêt : {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(lancer())
