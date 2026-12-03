#!/usr/bin/env python3
"""Métadonnées harness_* d'un projet, dans le frontmatter de sa note Obsidian.

La note synchronisée est la source de vérité. Les droits viennent d'un fichier hors du coffre,
<DOSSIER_AUTORITE>/autorisations.json. Contrat et limites : docs/obsidian-metadonnees.md.
"""
import contextlib, json, os, re, stat, unicodedata, uuid
from pathlib import Path

FICHIER_AUTORITE = "autorisations.json"
CLES_ROLE = {
    "initialisation": ("harness_id", "harness_racine"),
    "qualification": ("harness_niveau", "harness_risques", "harness_techno", "harness_mobile", "harness_incubation"),
    "association": ("harness_fils",),
}
BARRES_TROMPEUSES = set("⁄∕⧸")
ALPHABETS = {"LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "FULLWIDTH", "MATHEMATICAL"}


class Refus(Exception):
    """Opération refusée : la note n'est pas modifiée."""


class Conflit(Refus):
    """La note a changé, ou un fichier de conflit de synchronisation l'accompagne."""


# ---------- garde ----------

def _texte_sur(texte):
    """Texte sur une ligne, sans caractère invisible, de contrôle ou d'espacement exotique."""
    return (isinstance(texte, str) and 0 < len(texte) <= 200 and texte == texte.strip()
            and not any(c != " " and unicodedata.category(c)[0] in "CZ" for c in texte))


def parties(relatif):
    """Découpe un chemin relatif en noms sûrs, ou refuse."""
    if not isinstance(relatif, str) or not relatif or relatif.startswith("/") or "\\" in relatif:
        raise Refus(f"chemin relatif attendu : {relatif!r}")
    noms = relatif.split("/")
    for nom in noms:
        large = unicodedata.normalize("NFKC", nom)
        if nom in ("", ".", "..") or large in (".", "..") or set(large) & {"/", "\\"} or set(nom) & BARRES_TROMPEUSES:
            raise Refus(f"chemin qui sort de la racine : {relatif!r}")
        alphabets = {unicodedata.name(c, "?").split()[0] for c in nom if c.isalpha()} & ALPHABETS
        if not _texte_sur(nom) or unicodedata.normalize("NFC", nom) != nom or len(alphabets) > 1:
            raise Refus(f"nom Unicode trompeur : {relatif!r}")
    return noms


def charger(dossier):
    """Lit et valide l'autorité d'une installation."""
    try:
        dossier = Path(dossier).resolve(strict=True)
        fichier = dossier / FICHIER_AUTORITE
        brut = fichier.read_bytes()
        donnees = json.loads(brut)
        declare = Path(donnees["coffre"])
        coffre = declare.resolve(strict=True)
        projets = donnees["projets"]
        if not declare.is_absolute() or not coffre.is_dir() or not isinstance(projets, dict):
            raise ValueError("coffre absolu et table des projets attendus")
        for chemin in (dossier, fichier.resolve()):
            if chemin.is_relative_to(coffre):
                raise Refus(f"l'autorité ne doit jamais être dans le coffre : {chemin}")
        identites = []
        for racine, fiche in projets.items():
            if any(n.startswith(".") or n == "node_modules" for n in parties(racine)):
                raise Refus(f"racine non autorisée : {racine!r}")
            roles = fiche["roles"]
            if not isinstance(roles, list) or any(r not in list(CLES_ROLE) for r in roles):
                raise ValueError(f"rôles inconnus pour {racine}")
            if "harness_id" in fiche:
                ident = fiche["harness_id"]
                if str(uuid.UUID(ident)) != ident or uuid.UUID(ident).version != 4:
                    raise ValueError(f"harness_id invalide pour {racine}")
                identites.append(ident)
        if len(identites) != len(set(identites)):
            raise ValueError("deux projets portent le même harness_id")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as erreur:
        raise Refus(f"autorité illisible ou invalide : {erreur}") from erreur
    return {"dossier": dossier, "coffre": coffre, "projets": projets, "brut": brut}


@contextlib.contextmanager
def garde(autorite, projet, relatif):
    """Ouvre le dossier parent de `relatif` dans la racine de `projet` et rend (descripteur, nom).

    Seule porte d'accès à une racine. Aucun lien symbolique n'est suivi, et le descripteur
    reste sur le dossier contrôlé même si quelqu'un le remplace ensuite.
    """
    if projet not in autorite["projets"]:
        raise Refus(f"projet absent de l'autorité : {projet!r}")
    noms = parties(projet) + parties(relatif)
    cible = autorite["coffre"].joinpath(*noms)
    if Path(os.path.realpath(cible)) != cible:
        raise Refus(f"lien symbolique sur le chemin, sortie de la racine possible : {cible}")
    try:
        fd = os.open(autorite["coffre"], os.O_RDONLY | os.O_DIRECTORY)
    except OSError as erreur:
        raise Refus(f"coffre inaccessible : {erreur}") from erreur
    try:
        try:
            for rang, nom in enumerate(noms):
                _refuser_sosie(fd, nom)
                if rang < len(noms) - 1:
                    suivant = os.open(nom, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                    os.close(fd)
                    fd = suivant
            _controler_fichier(fd, noms[-1])
        except OSError as erreur:
            raise Refus(f"chemin inaccessible : {cible} ({erreur.strerror})") from erreur
        yield fd, noms[-1]
    finally:
        os.close(fd)


def _refuser_sosie(fd, nom):
    cle = lambda n: unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", n).casefold())
    for autre in os.listdir(fd):
        if autre != nom and cle(autre) == cle(nom):
            raise Refus(f"nom trompeur : {nom!r} ressemble à {autre!r}, déjà présent")


def _controler_fichier(fd, nom):
    try:
        infos = os.stat(nom, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISREG(infos.st_mode):
        raise Refus(f"{nom} n'est pas un fichier ordinaire")
    if infos.st_nlink > 1:
        raise Refus(f"{nom} porte un lien dur : son contenu est partagé avec un autre chemin")
