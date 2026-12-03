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


# ---------- frontmatter ----------
# shortcut: sous-ensemble de YAML (scalaires et listes simples) pour les seules clés harness_*, sans
# dépendance ; toute autre forme est refusée. Passer à un analyseur YAML si le contrat gagne des objets.

CLE = re.compile(r"(harness_\w+):(?=\s|$)")
CLE_AMBIGUE = re.compile(r"""["']harness_|harness_\w*[ \t]+:|harness_\w*:(?=\S)""")


def _decouper(texte):
    """(lignes, rang du --- fermant), ou rang None si la note n'a pas d'en-tête."""
    lignes = texte.split("\n")
    if lignes[0].removeprefix("﻿").rstrip() != "---":
        return lignes, None
    for rang in range(1, len(lignes)):
        if lignes[rang].rstrip() == "---":
            return lignes, rang
    raise Refus("en-tête ouvert mais jamais fermé")


def _blocs(lignes, fin):
    """{clé harness_* : (première ligne, ligne suivant sa valeur)}."""
    utiles = [l for l in lignes[1:fin] if l.strip() and not l.lstrip().startswith("#")]
    if utiles and utiles[0][0] in " \t{[?":
        raise Refus("en-tête d'une forme non prise en charge")
    blocs = {}
    for rang in range(1, fin):
        if CLE_AMBIGUE.match(lignes[rang]):
            raise Refus(f"clé harness écrite d'une forme ambiguë : {lignes[rang].strip()!r}")
        trouve = CLE.match(lignes[rang])
        if not trouve:
            continue
        if trouve[1] in blocs:
            raise Refus(f"clé en double : {trouve[1]}")
        apres = rang + 1
        for suivant in range(rang + 1, fin):
            ligne = lignes[suivant].rstrip()
            if not ligne or ligne.lstrip().startswith("#"):
                continue
            if not (ligne[0] in " \t" or ligne == "-" or ligne.startswith("- ")):
                break
            apres = suivant + 1
        blocs[trouve[1]] = (rang, apres)
    return blocs


def _scalaire(texte):
    if texte.startswith('"'):
        valeur, fin = json.JSONDecoder().raw_decode(texte)
        if texte[fin:].strip() and not texte[fin:].lstrip().startswith("#"):
            raise Refus(f"valeur non prise en charge : {texte!r}")
        return valeur
    if texte.startswith("'"):
        trouve = re.fullmatch(r"'((?:[^']|'')*)'\s*(?:#.*)?", texte)
        if not trouve:
            raise Refus(f"valeur non prise en charge : {texte!r}")
        return trouve[1].replace("''", "'")
    texte = re.split(r"(?:^|\s)#", texte)[0].rstrip()
    if texte[:1] in tuple("[]{}|>&*!%@`,") or ": " in texte or texte.endswith(":"):
        raise Refus(f"valeur non prise en charge : {texte!r}")
    return texte


def _valeur(lignes, debut, apres):
    tete = lignes[debut].split(":", 1)[1].strip()
    if tete.startswith("#"):
        tete = ""
    suite = [l.strip() for l in lignes[debut + 1:apres] if l.strip() and not l.strip().startswith("#")]
    if suite:
        if tete or any(not (l == "-" or l.startswith("- ")) for l in suite):
            raise Refus(f"valeur sur plusieurs lignes non prise en charge : {lignes[debut].strip()!r}")
        return [_scalaire(l[1:].strip()) for l in suite]
    if tete.startswith("["):
        try:
            liste, fin = json.JSONDecoder().raw_decode(tete)
            reste = tete[fin:].strip()
        except ValueError:
            trouve = re.fullmatch(r"\[(.*)\]\s*(?:#.*)?", tete)
            if not trouve:
                raise Refus(f"liste non prise en charge : {tete!r}")
            liste = [_scalaire(x.strip()) for x in trouve[1].split(",") if x.strip()]
            reste = ""
        if (reste and not reste.startswith("#")) or any(not isinstance(x, str) for x in liste):
            raise Refus(f"liste non prise en charge : {tete!r}")
        return liste
    if tete in ("true", "false"):
        return tete == "true"
    valeur = _scalaire(tete)
    return None if valeur in ("", "null", "~") and tete[:1] not in ('"', "'") else valeur


def lire_entete(texte):
    """Les seules clés harness_* de la note."""
    lignes, fin = _decouper(texte)
    if fin is None:
        return {}
    try:
        return {cle: _valeur(lignes, *bornes) for cle, bornes in _blocs(lignes, fin).items()}
    except ValueError as erreur:
        raise Refus(f"valeur illisible dans l'en-tête : {erreur}") from erreur


def _rendre(cle, valeur):
    if isinstance(valeur, bool):
        return f"{cle}: {'true' if valeur else 'false'}"
    if cle in ("harness_id", "harness_niveau", "harness_mobile"):
        return f"{cle}: {valeur}"
    return f"{cle}: {json.dumps(valeur, ensure_ascii=False)}"


def ecrire_entete(texte, valeurs):
    """Remplace ou ajoute les clés données ; tout le reste de la note est rendu à l'identique."""
    lignes, fin = _decouper(texte)
    if fin is None:
        marque = "﻿" if texte.startswith("﻿") else ""
        saut = "\r\n" if "\r\n" in texte else "\n"
        entete = ["---", *(_rendre(c, v) for c, v in valeurs.items()), "---", ""]
        return marque + saut.join(entete) + texte.removeprefix(marque)
    retour = "\r" if lignes[0].endswith("\r") else ""
    blocs = _blocs(lignes, fin)
    lignes[fin:fin] = [_rendre(c, v) + retour for c, v in valeurs.items() if c not in blocs]
    # de bas en haut : les rangs des blocs précédents restent valables
    for cle in sorted(valeurs.keys() & blocs.keys(), key=blocs.get, reverse=True):
        debut, apres = blocs[cle]
        lignes[debut:apres] = [_rendre(cle, valeurs[cle]) + retour]
    return "\n".join(lignes)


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
