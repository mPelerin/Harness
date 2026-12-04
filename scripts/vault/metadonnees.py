"""Métadonnées harness_* d'un projet, dans le frontmatter de sa note Obsidian.

La note synchronisée est la source de vérité. Les droits viennent d'un fichier hors du coffre,
<DOSSIER_AUTORITE>/autorisations.json. Contrat et limites : docs/obsidian-metadonnees.md.
"""
import contextlib, errno, functools, hashlib, hmac, json, os, re, stat, sys, types, unicodedata, uuid
from pathlib import Path

FICHIER_AUTORITE = "autorisations.json"
SECRET = "secret-fils"
VERROU = ".harness.verrou"
ATELIER = ".harness-tmp"
ACL = "system.posix_acl_access"
IDENTITE_ALTEREE = ("harness_id supprimé ou modifié dans une note déjà initialisée. Rien n'est restauré "
                    "automatiquement : retrouvez la bonne version de la note dans l'historique LiveSync.")
IDENTITE_INCONNUE = ("harness_id présent dans la note mais non confirmé par cette autorité : jamais adopté ni "
                     "écrasé. Après une initialisation interrompue, relancez initialiser.")
CLES_ROLE = {
    "initialisation": ("harness_id", "harness_racine"),
    "qualification": ("harness_niveau", "harness_risques", "harness_techno", "harness_mobile", "harness_incubation"),
    "association": ("harness_fils",),
}
BARRES_TROMPEUSES = set("\u2044\u2215\u29f8")
ALPHABETS = {"LATIN", "CYRILLIC", "GREEK", "ARMENIAN", "CHEROKEE", "FULLWIDTH", "MATHEMATICAL"}
TEMPORAIRE = ".{}.harness-tmp-"
# suite du nom de la note : note.conflict..., note.sync-conflict-..., note (Conflicted copy ...)
SUITE_DE_CONFLIT = re.compile(r"(?:\.md)?[ ._-]*(?:sync-)?\(?conflict| \([^)]*conflicted copy", re.I)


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
    if lignes[0].removeprefix("\ufeff").rstrip() != "---":
        return lignes, None
    for rang in range(1, len(lignes)):
        if lignes[rang].rstrip() == "---":
            return lignes, rang
    raise Refus("en-tête ouvert mais jamais fermé")


def _refuser_yaml_indirect(lignes):
    """Échoue fermé : clé complexe, ancre, alias, étiquette ou second document peuvent cacher une clé harness_."""
    guillemet, crochets, texte_long = "", 0, None
    for ligne in lignes:
        retrait = len(ligne) - len(ligne.lstrip(" "))
        if texte_long is not None:  # contenu d'un texte | ou > : rien n'y est interprété
            cle, contenu = texte_long
            if not ligne.strip():
                continue
            if retrait > cle and (contenu is None or retrait >= contenu):
                texte_long = (cle, retrait if contenu is None else contenu)
                continue
            texte_long = None
        if not guillemet and not crochets and re.match(r"%|(?:---|\.\.\.)(?=\s|$)", ligne):
            raise Refus("en-tête à plusieurs documents ou à directive : refusé")
        debut, rang = not guillemet, 0  # debut : une valeur peut commencer ici, un indicateur y aurait un sens
        while rang < len(ligne):
            c, apres = ligne[rang], ligne[rang + 1:rang + 2]
            seul = apres == "" or apres.isspace()
            if guillemet:
                if (c == "\\" and guillemet == '"') or (c == guillemet == "'" and apres == "'"):
                    rang += 1
                elif c == guillemet:
                    guillemet = ""
            elif c.isspace():
                pass
            elif c == "#" and (rang == 0 or ligne[rang - 1].isspace()):
                break
            elif debut and (c in "&*!" or (c == "?" and seul)):
                raise Refus(f"en-tête avec clé complexe, ancre, alias ou étiquette : refusé ({ligne.strip()!r})")
            elif debut and c == "-" and seul:
                pass
            elif debut and c in "\"'":
                guillemet, debut = c, False
            elif debut and c in "[{":
                crochets += 1
            elif debut and not crochets and re.fullmatch(r"[|>][0-9+-]*\s*(?:#.*)?\s*", ligne[rang:]):
                texte_long = (retrait, None)
                break
            elif crochets and c in "]}":
                crochets, debut = crochets - 1, False
            elif crochets and c == ",":
                debut = True
            else:
                debut = c == ":" and (seul or crochets > 0)
            rang += 1


def _blocs(lignes, fin):
    """{clé harness_* : (première ligne, ligne suivant sa valeur)}."""
    _refuser_yaml_indirect(lignes[1:fin])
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
    valeur = _scalaire(tete)
    if tete[:1] not in ('"', "'"):
        if valeur in ("true", "false"):
            return valeur == "true"
        if valeur in ("", "null", "~"):
            return None
    return valeur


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
        marque = "\ufeff" if texte.startswith("\ufeff") else ""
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


def _selecteur_de_variation(c):
    """Invisible, mais de catégorie Mn : il échappe au contrôle des catégories C."""
    return 0xFE00 <= ord(c) <= 0xFE0F or 0xE0100 <= ord(c) <= 0xE01EF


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
        if (not _texte_sur(nom) or unicodedata.normalize("NFC", nom) != nom or len(alphabets) > 1
                or any(map(_selecteur_de_variation, nom))):
            raise Refus(f"nom Unicode trompeur : {relatif!r}")
    return noms


def _identite(harness_id, racine):
    """Ce que l'autorité retient d'une identité : de quoi la contrôler, pas de quoi la restaurer."""
    return hashlib.sha256(json.dumps([harness_id, racine]).encode("utf-8")).hexdigest()


def _concorde(harness_id, racine, empreinte):
    return isinstance(harness_id, str) and _identite(harness_id, racine) == empreinte


def charger(dossier):
    """Lit et valide l'autorité d'une installation."""
    try:
        dossier = Path(dossier).resolve(strict=True)
        fichier = dossier / FICHIER_AUTORITE
        infos = fichier.lstat()
        if not stat.S_ISREG(infos.st_mode) or infos.st_nlink > 1:
            raise Refus(f"l'autorité doit être un fichier ordinaire, sans lien : {fichier}")
        brut = fichier.read_bytes()
        donnees = json.loads(brut)
        declare = Path(donnees["coffre"])
        coffre = declare.resolve(strict=True)
        projets = donnees["projets"]
        if not declare.is_absolute() or not coffre.is_dir() or not isinstance(projets, dict):
            raise ValueError("coffre absolu et table des projets attendus")
        if dossier.is_relative_to(coffre):
            raise Refus(f"l'autorité ne doit jamais être dans le coffre : {dossier}")
        identites, ancien_format = [], False
        for racine, fiche in projets.items():
            if any(n.startswith(".") or n == "node_modules" for n in parties(racine)):
                raise Refus(f"racine non autorisée : {racine!r}")
            roles = fiche["roles"]
            if not isinstance(roles, list) or any(r not in list(CLES_ROLE) for r in roles):
                raise ValueError(f"rôles inconnus pour {racine}")
            if "harness_id" in fiche:  # ancien format, identifiant en clair : remplacé par son empreinte
                ident = fiche.pop("harness_id")
                if str(uuid.UUID(ident)) != ident or uuid.UUID(ident).version != 4:
                    raise ValueError(f"harness_id invalide pour {racine}")
                identites.append(ident)
                fiche["identite"], ancien_format = _identite(ident, racine), True
            if any(c in fiche and not re.fullmatch("[0-9a-f]{64}", fiche[c])
                   for c in ("identite", "identite_en_attente")):
                raise ValueError(f"empreinte d'identité invalide pour {racine}")
        if len(identites) != len(set(identites)):
            raise ValueError("deux projets portent le même harness_id")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as erreur:
        raise Refus(f"autorité illisible ou invalide : {erreur}") from erreur
    return {"dossier": dossier, "coffre": coffre, "projets": projets, "brut": brut, "donnees": donnees,
            "ancien_format": ancien_format}


@contextlib.contextmanager
def garde(autorite, projet, relatif, ecriture=False):
    """Ouvre le dossier parent de `relatif` dans la racine de `projet` et rend (descripteur, nom).
    En écriture, ce dossier est verrouillé le temps de l'opération et la reprise y est faite.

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
        except OSError as erreur:
            raise Refus(f"chemin inaccessible : {cible} ({erreur.strerror})") from erreur
        with _verrou_racine(fd) if ecriture else contextlib.nullcontext():
            if ecriture:
                _reprendre(fd)
            _controler_fichier(fd, noms[-1])
            yield fd, noms[-1]
    finally:
        os.close(fd)


@contextlib.contextmanager
def _verrou_racine(fd):
    """Verrou commun à tous les écrivains d'une racine, quelle que soit leur autorité."""
    import fcntl
    try:
        ouvert = os.open(VERROU, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o666, dir_fd=fd)
    except OSError as erreur:
        raise Refus(f"verrou de la racine inutilisable : {VERROU} ({erreur.strerror})") from erreur
    try:
        if not stat.S_ISREG(os.fstat(ouvert).st_mode):
            raise Refus(f"verrou de la racine inutilisable : {VERROU} n'est pas un fichier ordinaire")
        fcntl.flock(ouvert, fcntl.LOCK_EX)
        yield
    finally:
        os.close(ouvert)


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


# ---------- écriture atomique, conflits, reprise ----------

def _ouvrir_atelier(fd):
    try:
        return os.open(ATELIER, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
    except FileNotFoundError:
        raise
    except OSError as erreur:
        raise Refus(f"dossier du journal inutilisable : {ATELIER} ({erreur.strerror})") from erreur


def _noter(atelier, jeton, **trace):
    ouvert = os.open(jeton, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o666, dir_fd=atelier)
    with open(ouvert, "wb") as flux:
        flux.write(json.dumps(trace).encode("utf-8") + b"\n")
        flux.flush()
        os.fsync(flux.fileno())


def _reprendre(fd):
    """Après interruption, retire les seuls temporaires que le journal prouve avoir créés. Sous verrou."""
    try:
        atelier = _ouvrir_atelier(fd)
    except FileNotFoundError:
        return
    try:
        for jeton in os.listdir(atelier):
            if re.fullmatch("[0-9a-f]{32}", jeton) and _solder(fd, atelier, jeton):
                os.unlink(jeton, dir_fd=atelier)
    finally:
        os.close(atelier)
    with contextlib.suppress(OSError):  # reste en place tant qu'une trace n'est pas soldée
        os.rmdir(ATELIER, dir_fd=fd)


def _solder(fd, atelier, jeton):
    """Vrai si cette trace n'a plus d'objet. Le temporaire n'est retiré que sur preuve."""
    trace = {}
    for ligne in _instantane(atelier, jeton)[0].splitlines():
        with contextlib.suppress(ValueError, TypeError):  # dernière ligne coupée
            trace.update(json.loads(ligne))
    nom = trace.get("nom")
    if not isinstance(nom, str) or "/" in nom:
        return False
    temporaire = TEMPORAIRE.format(nom) + jeton
    try:
        infos = os.stat(temporaire, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return True
    if not stat.S_ISREG(infos.st_mode):
        return False
    if "inode" not in trace:  # coupure avant d'avoir noté l'inode : seul un fichier encore vide est le nôtre
        prouve = infos.st_size == 0 and infos.st_nlink == 1
    else:  # même inode, et rien à perdre : autre nom sur le même contenu, fichier vide ou contenu annoncé
        prouve = trace["inode"] == [infos.st_dev, infos.st_ino] and (
            infos.st_nlink > 1 or infos.st_size == 0
            or _empreinte(_instantane(fd, temporaire)[0]) == trace.get("empreinte"))
    if prouve:
        os.unlink(temporaire, dir_fd=fd)
    return prouve


def _residus(fd, nom):
    """Fichiers au nom de temporaire restés à côté de `nom` : conservés, à examiner par un humain."""
    return sorted(e for e in os.listdir(fd) if e.startswith(TEMPORAIRE.format(nom)))


def _instantane(fd, nom):
    """(contenu, (périphérique, inode)) du fichier ordinaire, ou (None, None) s'il n'existe pas."""
    try:
        ouvert = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except FileNotFoundError:
        return None, None
    except OSError as erreur:
        if erreur.errno != errno.ELOOP:
            raise
        raise Conflit(f"{nom} est devenu un lien symbolique") from erreur
    infos = os.fstat(ouvert)
    if not stat.S_ISREG(infos.st_mode):
        os.close(ouvert)
        raise Conflit(f"{nom} n'est plus un fichier ordinaire")
    with open(ouvert, "rb") as flux:
        return flux.read(), (infos.st_dev, infos.st_ino)


def _texte(octets):
    try:
        return (octets or b"").decode("utf-8")
    except UnicodeDecodeError as erreur:
        raise Refus("la note n'est pas en UTF-8") from erreur


def _empreinte(octets):
    return None if octets is None else hashlib.sha256(octets).hexdigest()


def _conflits(fd, nom):
    tige = nom.removesuffix(".md")
    return sorted(e for e in os.listdir(fd)
                  if e != nom and e.startswith(tige) and SUITE_DE_CONFLIT.match(e[len(tige):]))


def _refuser_conflits(fd, nom):
    trouves = _conflits(fd, nom)
    if trouves:
        raise Conflit(f"fichier de conflit de synchronisation à résoudre d'abord : {', '.join(trouves)}")


def _copier_droits(fd, nom, vers):
    """Reporte sur le remplaçant le mode, les listes de droits (ACL) et les attributs de l'original."""
    try:
        origine = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    except OSError as erreur:
        raise Conflit(f"{nom} a changé pendant l'opération ({erreur.strerror})") from erreur
    try:
        attributs = os.listxattr(origine) if hasattr(os, "listxattr") else ()
        if ACL not in attributs and hasattr(os, "removexattr"):
            try:  # le remplaçant a pu hériter des droits par défaut du dossier
                os.removexattr(vers, ACL)
            except OSError as erreur:
                if erreur.errno not in (errno.ENODATA, errno.ENOTSUP):
                    raise
        os.fchmod(vers, stat.S_IMODE(os.fstat(origine).st_mode))
        for attribut in attributs:
            if attribut == ACL or attribut.startswith("user."):
                os.setxattr(vers, attribut, os.getxattr(origine, attribut))
    finally:
        os.close(origine)


def _verifier_dossier(fd, chemin):
    """Refuse si le descripteur ouvert au départ n'est plus le dossier qui se trouve à `chemin`."""
    try:
        la = os.lstat(chemin)
    except OSError:
        la = None
    ici = os.fstat(fd)
    if la is None or os.path.realpath(chemin) != str(chemin) or (la.st_dev, la.st_ino) != (ici.st_dev, ici.st_ino):
        raise Refus(f"la racine liée a été déplacée ou remplacée pendant l'opération : {chemin}")


def _ecrire_atomique(fd, dossier, nom, nouveau, ancien, mode=0o666):
    """Remplace `nom` d'un seul coup, seulement s'il est resté celui de l'instantané `ancien`.

    Tout passe par le descripteur `fd`, dont on revérifie qu'il est toujours à l'emplacement `dossier`.
    """
    jeton = uuid.uuid4().hex
    temporaire = TEMPORAIRE.format(nom) + jeton
    neuf = ancien[0] is None
    with contextlib.suppress(FileExistsError):
        os.mkdir(ATELIER, dir_fd=fd)
    atelier = _ouvrir_atelier(fd)
    try:
        _noter(atelier, jeton, nom=nom, empreinte=_empreinte(nouveau))  # l'intention, avant la création
        # un fichier neuf suit le masque et les droits par défaut du dossier, comme toute autre note
        ouvert = os.open(temporaire, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode if neuf else 0o600, dir_fd=fd)
        try:
            with open(ouvert, "wb") as flux:
                infos = os.fstat(flux.fileno())
                _noter(atelier, jeton, inode=[infos.st_dev, infos.st_ino])
                flux.write(nouveau)
                flux.flush()
                if not neuf:
                    _copier_droits(fd, nom, flux.fileno())
                os.fsync(flux.fileno())
            _refuser_conflits(fd, nom)
            _verifier_dossier(fd, dossier)
            # shortcut: la synchro ne prend pas notre verrou ; il reste un instant entre cette relecture et le
            # remplacement. À revoir si Obsidian offre un jour une écriture conditionnelle.
            if _instantane(fd, nom) != ancien:
                raise Conflit(f"{nom} a changé pendant l'opération : relire puis recommencer")
            if neuf:
                try:
                    os.link(temporaire, nom, src_dir_fd=fd, dst_dir_fd=fd)  # échoue si la note est apparue
                except FileExistsError as erreur:
                    raise Conflit(f"{nom} est apparu pendant l'opération : relire puis recommencer") from erreur
            else:
                os.replace(temporaire, nom, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(temporaire, dir_fd=fd)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(jeton, dir_fd=atelier)
        os.close(atelier)
        with contextlib.suppress(OSError):  # un autre journal peut encore s'y trouver
            os.rmdir(ATELIER, dir_fd=fd)
    os.fsync(fd)


@contextlib.contextmanager
def _verrou(dossier):
    """Une seule écriture à la fois par installation."""
    import fcntl  # Linux et macOS : importé ici pour que vault_projets.py reste utilisable ailleurs
    try:
        fd = os.open(dossier, os.O_RDONLY | os.O_DIRECTORY)
    except OSError as erreur:
        raise Refus(f"dossier d'autorité inaccessible : {erreur}") from erreur
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


# ---------- preuve de fil ----------

def _creer_secret(droits, fd):
    """Un secret par autorité. Il ne va ni dans une note, ni dans une sortie, ni dans un journal."""
    if _instantane(fd, SECRET)[0] is None:
        _ecrire_atomique(fd, droits["dossier"], SECRET, os.urandom(32), (None, None), mode=0o600)


def _preuve(fd, fil, harness_id, racine):
    try:
        infos = os.stat(SECRET, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError as erreur:
        raise Refus("secret de fil absent : lancez initialiser avec cette autorité") from erreur
    if not stat.S_ISREG(infos.st_mode) or infos.st_nlink > 1 or infos.st_mode & 0o077:
        raise Refus(f"{SECRET} doit être un fichier ordinaire, sans lien, en 0600")
    secret = _instantane(fd, SECRET)[0]
    if len(secret) != 32:
        raise Refus(f"{SECRET} invalide")
    return hmac.new(secret, json.dumps([fil, harness_id, racine]).encode("utf-8"), hashlib.sha256).hexdigest()


def prouver(autorite, projet, fil, role):
    """Preuve que celui qui lance un fil lui remet. Elle ne vaut que pour ce fil et ce projet."""
    if not _texte_sur(fil):
        raise Refus(f"identifiant de fil invalide : {fil!r}")
    droits = charger(autorite)
    if role != "association" or role not in _fiche(droits, projet)["roles"]:
        raise Refus(f"seul le rôle association, accordé par l'autorité, délivre une preuve (reçu : {role!r})")
    harness_id = lire(autorite, projet)["metadonnees"].get("harness_id")
    if harness_id is None:
        raise Refus("projet non initialisé : lancez initialiser")
    fd = os.open(droits["dossier"], os.O_RDONLY | os.O_DIRECTORY)
    try:
        return _preuve(fd, fil, harness_id, projet)
    finally:
        os.close(fd)


# ---------- opérations ----------

VALEURS_PERMISES = {
    "harness_niveau": lambda v: v in ("light", "standard", "advanced"),
    "harness_risques": lambda v: isinstance(v, list) and all(map(_texte_sur, v)) and len(set(v)) == len(v),
    "harness_techno": lambda v: v == "" or _texte_sur(v),
    "harness_mobile": lambda v: v in ("aucun", "responsive", "pwa", "natif", "a-qualifier"),
    "harness_incubation": lambda v: isinstance(v, bool),
}


def _nom_note(projet):
    return f"{str(projet).rsplit('/', 1)[-1]}.md"


def _fiche(autorite, projet):
    fiche = autorite["projets"].get(projet)
    if not fiche or not fiche["roles"]:
        raise Refus(f"aucun droit sur ce projet dans l'autorité : {projet!r}")
    return fiche


@contextlib.contextmanager
def _modification(autorite, projet, role, operation, empreinte):
    """Droits, verrou, garde, reprise et contrôle de concurrence communs à toute écriture."""
    if role != operation:
        raise Refus(f"le rôle {role!r} ne peut pas faire cette opération (rôle requis : {operation})")
    with _verrou(autorite) as fd_autorite:
        _reprendre(fd_autorite)
        droits = charger(autorite)
        fiche = _fiche(droits, projet)
        if role not in fiche["roles"]:
            raise Refus(f"rôle {role} non accordé à {projet} par l'autorité")
        droits["lu"] = _instantane(fd_autorite, FICHIER_AUTORITE)
        if droits["lu"][0] != droits["brut"]:
            raise Conflit("l'autorité a changé pendant la lecture : recommencer")
        if droits["ancien_format"]:
            _ecrire_autorite(droits, fd_autorite)
        with garde(droits, projet, _nom_note(projet), ecriture=True) as (fd, nom):
            _refuser_conflits(fd, nom)
            lu = _instantane(fd, nom)
            octets = lu[0]
            if empreinte is not None and empreinte != _empreinte(octets):
                raise Conflit(f"{nom} a changé depuis votre lecture : relire puis recommencer")
            texte = _texte(octets)
            yield types.SimpleNamespace(
                droits=droits, fiche=fiche, fd_autorite=fd_autorite, projet=projet, nom=nom, octets=octets,
                texte=texte, residus=_residus(fd, nom),
                entete=lire_entete(texte),
                ecrire=lambda neuf: _ecrire_atomique(
                    fd, droits["coffre"] / projet, nom, neuf.encode("utf-8"), lu))


def _compte_rendu(residus, **resultat):
    if residus:
        resultat["residus"] = residus
    return resultat


def _ecrire_autorite(droits, fd):
    nouveau = (json.dumps(droits["donnees"], ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    _ecrire_atomique(fd, droits["dossier"], FICHIER_AUTORITE, nouveau, droits["lu"])
    droits["lu"] = _instantane(fd, FICHIER_AUTORITE)


def _controler_identite(note):
    attendue = note.fiche.get("identite")
    if attendue is None:
        raise Refus("projet non initialisé dans cette autorité : lancez initialiser")
    if not _concorde(note.entete.get("harness_id"), note.projet, attendue):
        raise Refus(IDENTITE_ALTEREE)


def lire(autorite, projet):
    droits = charger(autorite)
    fiche = _fiche(droits, projet)
    with garde(droits, projet, _nom_note(projet)) as (fd, nom):
        octets = _instantane(fd, nom)[0]
        if octets is None:
            raise Refus(f"note absente : {projet}/{nom}")
        entete = lire_entete(_texte(octets))
        attendue, presente = fiche.get("identite"), entete.get("harness_id")
        if attendue is not None and not _concorde(presente, projet, attendue):
            raise Refus(IDENTITE_ALTEREE)
        if attendue is None and presente is not None:
            raise Refus(IDENTITE_INCONNUE)
        return _compte_rendu(_residus(fd, nom), metadonnees=entete, empreinte=_empreinte(octets),
                             conflits=_conflits(fd, nom))


def _repondre_au_conflit(operation):
    """Un conflit n'est pas une panne : la note n'est pas écrite et la réponse le dit."""
    @functools.wraps(operation)
    def enveloppe(*arguments, **options):
        try:
            return operation(*arguments, **options)
        except Conflit as conflit:
            return {"ecrit": False, "motif": "conflit", "message": str(conflit)}
    return enveloppe


@_repondre_au_conflit
def initialiser(autorite, projet, role, empreinte=None):
    """Crée la note ou ajoute harness_id et harness_racine absents."""
    with _modification(autorite, projet, role, "initialisation", empreinte) as note:
        confirmee, presente = note.fiche.get("identite"), note.entete.get("harness_id")
        if confirmee is not None:
            _controler_identite(note)  # supprimé ou modifié : refus, aucune restauration
        elif presente is not None and not _concorde(presente, projet, note.fiche.get("identite_en_attente")):
            raise Refus(IDENTITE_INCONNUE)
        _creer_secret(note.droits, note.fd_autorite)
        identite = presente if presente is not None else str(uuid.uuid4())
        ajouts = {c: v for c, v in (("harness_id", identite), ("harness_racine", projet))
                  if note.entete.get(c) is None}
        depart = note.texte if note.octets is not None else f"# {note.nom.removesuffix('.md')}\n"
        neuf = ecrire_entete(depart, ajouts) if ajouts else None
        if confirmee is None and presente is None:
            # trace d'intention : après une coupure, la relance saura confirmer la note écrite
            note.fiche["identite_en_attente"] = _identite(identite, projet)
            _ecrire_autorite(note.droits, note.fd_autorite)
        if neuf is not None:
            note.ecrire(neuf)
        if confirmee is None:
            note.fiche["identite"] = note.fiche.pop("identite_en_attente")
            _ecrire_autorite(note.droits, note.fd_autorite)
        return _compte_rendu(note.residus, harness_id=identite, ecrit=neuf is not None)


@_repondre_au_conflit
def qualifier(autorite, projet, valeurs, role, empreinte=None):
    """Écrit les clés de qualification, et elles seules."""
    hors = sorted(set(valeurs) - set(CLES_ROLE["qualification"]))
    if hors:
        raise Refus(f"clés hors du rôle qualification : {', '.join(hors)}")
    for cle, valeur in valeurs.items():
        if not VALEURS_PERMISES[cle](valeur):
            raise Refus(f"valeur hors contrat pour {cle} : {valeur!r}")
    with _modification(autorite, projet, role, "qualification", empreinte) as note:
        _controler_identite(note)
        ajouts = {c: v for c, v in valeurs.items() if c not in note.entete or note.entete[c] != v}
        if ajouts:
            note.ecrire(ecrire_entete(note.texte, ajouts))
        return _compte_rendu(note.residus, ecrit=bool(ajouts))


def _autre_porteur(coffre, fil, sauf):
    """Première autre note du coffre qui porte déjà ce fil. Aucun registre : les notes sont relues."""
    def illisible(erreur):
        raise Refus(f"coffre illisible, collision invérifiable : {erreur.filename}")

    for dossier, sous_dossiers, fichiers in os.walk(coffre, onerror=illisible):
        sous_dossiers[:] = [d for d in sous_dossiers if not d.startswith(".") and d != "node_modules"]
        for chemin in (Path(dossier, f) for f in sorted(fichiers) if f.lower().endswith(".md")):
            if chemin == sauf or chemin.is_symlink() or not chemin.is_file():
                continue
            octets = chemin.read_bytes()
            if b"harness_fils" not in octets:
                continue
            try:
                fils = lire_entete(octets.decode("utf-8")).get("harness_fils") or []
            except (Refus, ValueError) as erreur:
                raise Refus(f"collision invérifiable, en-tête illisible dans {chemin} : {erreur}") from erreur
            if fil in (fils if isinstance(fils, list) else [fils]):
                return chemin
    return None


@_repondre_au_conflit
def lier(autorite, projet, fil, harness_id, racine, role, empreinte=None, preuve=None):
    """Rattache un fil (identifiant opaque) au projet, sur preuve et après vérification identité et racine."""
    if not _texte_sur(fil):
        raise Refus(f"identifiant de fil invalide : {fil!r}")
    with _modification(autorite, projet, role, "association", empreinte) as note:
        _controler_identite(note)
        if harness_id != note.entete["harness_id"]:
            raise Refus("le fil annonce un harness_id qui n'est pas celui du projet")
        attendue = _preuve(note.fd_autorite, fil, harness_id, projet)
        if not hmac.compare_digest(attendue.encode(), str(preuve or "").encode("utf-8", "replace")):
            raise Refus("preuve de fil absente ou invalide")
        reelle = note.droits["coffre"] / projet
        if not os.path.isabs(racine) or Path(os.path.realpath(racine)) != reelle:
            raise Refus(f"la racine du fil n'est pas la racine liée du projet : {racine}")
        if note.entete.get("harness_racine") != projet:
            raise Refus("harness_racine de la note ne correspond pas à la racine liée")
        autre = _autre_porteur(note.droits["coffre"], fil, reelle / note.nom)
        if autre:
            raise Refus("collision de rattachement : ce fil est déjà lié")
        fils = note.entete.get("harness_fils") or []
        if not isinstance(fils, list):
            raise Refus("harness_fils doit être une liste")
        if fil in fils:
            return _compte_rendu(note.residus, ecrit=False)
        note.ecrire(ecrire_entete(note.texte, {"harness_fils": [*fils, fil]}))
        return _compte_rendu(note.residus, ecrit=True)


# ---------- ligne de commande : vault_projets.py metadonnees ----------

def ajouter_commandes(analyseur):
    analyseur.add_argument("--autorite", required=True, help="dossier de autorisations.json, hors du coffre")
    actions = analyseur.add_subparsers(dest="action", required=True)
    for nom in ("lire", "initialiser", "qualifier", "prouver", "lier"):
        action = actions.add_parser(nom, allow_abbrev=False)
        action.add_argument("projet", help="racine du projet, relative au coffre, telle que dans l'autorité")
        if nom != "lire":
            action.add_argument("--role", required=True)
        if nom not in ("lire", "prouver"):
            action.add_argument("--empreinte", help="empreinte rendue par lire")
        if nom == "qualifier":
            action.add_argument("--valeurs", required=True, help="objet JSON des clés harness_ à écrire")
        if nom in ("prouver", "lier"):
            action.add_argument("--fil", required=True)
        if nom == "lier":
            action.add_argument("--id", required=True, help="harness_id annoncé par le fil")
            action.add_argument("--racine", required=True, help="chemin absolu de la racine du fil")
            action.add_argument("--preuve-fichier", help="fichier de la preuve ; sinon lue sur l'entrée standard")
    analyseur.set_defaults(f=executer)


def executer(a):
    try:
        if a.action == "lire":
            resultat = lire(a.autorite, a.projet)
        elif a.action == "initialiser":
            resultat = initialiser(a.autorite, a.projet, a.role, a.empreinte)
        elif a.action == "qualifier":
            valeurs = json.loads(a.valeurs)
            if not isinstance(valeurs, dict):
                raise Refus("--valeurs attend un objet JSON")
            resultat = qualifier(a.autorite, a.projet, valeurs, a.role, a.empreinte)
        elif a.action == "prouver":
            print(prouver(a.autorite, a.projet, a.fil, a.role))
            return
        else:
            # jamais en argument : la liste des processus et l'historique du terminal sont lisibles
            brut = Path(a.preuve_fichier).read_bytes() if a.preuve_fichier else sys.stdin.buffer.read(200)
            preuve = brut[:200].decode("ascii", "replace").strip()
            resultat = lier(a.autorite, a.projet, a.fil, a.id, a.racine, a.role, a.empreinte, preuve)
    except (Refus, OSError, ValueError) as erreur:
        print(f"Refus : {erreur}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(resultat, ensure_ascii=False))
    if resultat.get("motif") == "conflit":
        sys.exit(3)
