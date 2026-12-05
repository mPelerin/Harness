#!/usr/bin/env python3
"""Niveau d'un projet : ce qu'il active, d'après sa note du vault.

  niveaux.py resoudre PROJET [--json]    affiche portes, revue, documents et contrôles ; ne modifie rien
  niveaux.py qualifier PROJET [--niveau N] [--risque ID]... [--techno T] [--mobile M] [--incubation true|false] [--essai]
        ajoute les métadonnées absentes ou vides ; ne remplace jamais une valeur choisie
  niveaux.py monter PROJET NIVEAU [--essai]
        monte de niveau et sort de l'incubation ; ne descend jamais

PROJET : le dossier du projet (ou d'un worktree), ou directement sa note.
Les données sont dans methode/ : socle.toml (invariant), niveaux.toml et risques.toml (modules).
Les métadonnées sont décrites dans docs/metadonnees-projet.md.
Codes de sortie : 0 conforme, 1 refus ou alerte, 2 note ou valeur illisible.
"""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile
import tomllib

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts/vault"))
from vault_projets import lire_conf, lire_fm  # noqa: E402

CLES = ("harness_niveau", "harness_risques", "harness_techno", "harness_mobile", "harness_incubation")


class Illisible(Exception):
    pass


def donnees(nom):
    return tomllib.loads((RACINE / "methode" / nom).read_text(encoding="utf-8"))


# ---------- la note ----------

def note_projet(chemin):
    chemin = Path(chemin)
    if chemin.is_dir():
        dossier = chemin.resolve()
        directe = dossier / f"{dossier.name}.md"
        # Dans un worktree, le dossier porte le nom du ticket : on cherche la note par son type.
        candidates = [directe] if directe.is_file() else [
            p for p in sorted(dossier.glob("*.md")) if lire_fm(p.read_text(encoding="utf-8")).get("type") == "projet"]
        if len(candidates) != 1:
            raise Illisible(f"{dossier} : {len(candidates)} note projet trouvée, il en faut une. Donnez son chemin.")
        chemin = candidates[0]
    if not chemin.is_file():
        raise Illisible(f"note introuvable : {chemin}")
    if lire_fm(chemin.read_bytes().decode("utf-8").replace("\r\n", "\n")).get("type") != "projet":
        raise Illisible(f"{chemin} n'est pas une note projet (en-tête sans \"type: projet\").")
    return chemin


def blocs(lignes):
    """Les clés de l'en-tête : clé -> (première ligne, ligne de fin exclue, valeur, lignes de suite)."""
    if not lignes or lignes[0].rstrip() != "---":
        raise Illisible("la note n'a pas d'en-tête.")
    fin = next((i for i in range(1, len(lignes)) if lignes[i].rstrip() == "---"), None)
    if fin is None:
        raise Illisible("l'en-tête de la note n'est pas fermé.")
    trouves = {}
    i = 1
    while i < fin:
        # YAML admet la clé nue ou entre guillemets : les trois écritures désignent la même.
        m = re.match(r"""(?:"([^"]*)"|'([^']*)'|([A-Za-z_][\w-]*))\s*:(.*)$""", lignes[i].rstrip("\r\n"))
        if not m:
            i += 1
            continue
        cle = m[1] or m[2] or m[3] or ""
        j = i + 1
        while j < fin and re.match(r"\s|-(\s|$)|#", lignes[j]):
            j += 1
        while j > i + 1 and re.match(r"\s*(#.*)?$", lignes[j - 1].rstrip("\r\n")):
            j -= 1
        if cle in trouves and cle in CLES:
            raise Illisible(f"{cle} apparaît deux fois dans l'en-tête.")
        trouves[cle] = (i, j, m[4].strip(), lignes[i + 1:j])
        i = j
    return trouves, fin


def scalaire(brut):
    m = re.match(r"""(["'])(.*?)\1\s*(#.*)?$""", brut)
    valeur = m[2] if m else re.sub(r"(^|\s)#.*$", "", brut).strip()
    return "" if valeur in ("~", "null") else valeur.strip()


def valeur(cle, brut, suite):
    """Valeur d'une clé du harness. None : clé présente mais vide."""
    suite = [s.strip() for s in suite if s.strip() and not s.strip().startswith("#")]
    simple = scalaire(brut)
    if cle == "harness_risques":
        if simple:
            if suite:
                raise Illisible(f"{cle} : liste illisible.")
            if simple.startswith("["):
                if not simple.endswith("]"):
                    raise Illisible(f"{cle} : crochet non fermé.")
                simple = simple[1:-1]
            return [x for x in (scalaire(x.strip()) for x in simple.split(",")) if x]
        if not all(s.startswith("-") for s in suite):
            raise Illisible(f"{cle} : liste illisible.")
        return [x for x in (scalaire(s[1:].strip()) for s in suite) if x] if suite else None
    if suite:
        raise Illisible(f"{cle} : une seule valeur attendue.")
    if not simple:
        return None
    if cle == "harness_incubation":
        if simple.lower() not in ("true", "false"):
            raise Illisible(f"{cle} : \"{simple}\" n'est ni true ni false.")
        return simple.lower() == "true"
    niveaux = donnees("niveaux.toml")
    admises = {"harness_niveau": niveaux["ordre"], "harness_mobile": list(niveaux["mobile"])}.get(cle)
    if admises and simple not in admises:
        raise Illisible(f"{cle} : \"{simple}\" inconnu. Valeurs : {', '.join(admises)}.")
    return simple


def lire_meta(note):
    trouves, _ = blocs(note.read_bytes().decode("utf-8").splitlines(keepends=True))
    return {cle: valeur(cle, trouves[cle][2], trouves[cle][3]) for cle in CLES if cle in trouves}


# ---------- résolution ----------

def union(*listes):
    """Réunion sans doublon, dans l'ordre d'apparition."""
    return list(dict.fromkeys(x for liste in listes for x in liste))


def resoudre(meta):
    niveaux = donnees("niveaux.toml")
    modules = donnees("risques.toml")
    socle = donnees("socle.toml")
    declare = meta.get("harness_niveau") or "standard"
    incubation = meta.get("harness_incubation") or False
    applique = niveaux["incubation"]["niveau_applique"] if incubation else declare
    niveau = niveaux["niveaux"][applique]
    controles = [{"ou": c["ou"], "texte": c["texte"], "origine": "socle"} for c in socle["controle"]]
    controles += [{**c, "origine": f"niveau:{applique}"} for c in niveau.get("controle", [])]
    risques = union(meta.get("harness_risques") or [])
    actifs = [modules[r] for r in risques if r in modules]
    for nom in risques:
        if nom in modules:
            controles += [{**c, "origine": f"risque:{nom}"} for c in modules[nom]["controle"]]
    alertes = [f"module de risque inconnu : \"{r}\". Ses contrôles ne sont pas appliqués. "
               f"Modules connus : {', '.join(modules)}." for r in risques if r not in modules]
    mobile = meta.get("harness_mobile") or ""
    qualification = niveaux["mobile"].get(mobile, {})
    controles += [{**c, "origine": f"mobile:{mobile}"} for c in qualification.get("controle", [])]
    if incubation:
        controles += [{**c, "origine": "incubation"} for c in niveaux["incubation"]["controle"]]
    ajouts_angles = [m["revue_angles"] for m in actifs] + [qualification.get("revue_angles", [])]
    ajouts_documents = [m["documents"] for m in actifs]
    documents = niveau["documents"]
    return {
        "niveau": declare, "niveau_renseigne": bool(meta.get("harness_niveau")),
        "niveau_applique": applique, "incubation": incubation,
        "risques": risques,
        "techno": meta.get("harness_techno") or "", "mobile": mobile,
        "portes": socle["portes"],
        "revue": {"angles": sorted(union(niveau["revue_angles"], *ajouts_angles)),
                  "angles_sans_logique": sorted(union(niveau["revue_angles_sans_logique"], *ajouts_angles)),
                  "autre_modele": niveau["revue_autre_modele"]},
        "prevol_strict": niveau["prevol_strict"],
        "documents": documents if documents == ["*"] else union(documents, *ajouts_documents),
        "documents_remplis": union(niveau["documents_remplis"], *ajouts_documents),
        "controles": controles, "alertes": alertes,
    }


def afficher(note, r):
    suite = lambda liste, vide: ", ".join(map(str, liste)) if liste else vide
    toutes = "toutes les notes du classeur"
    lignes = [
        f"Projet : {note}",
        f"Niveau appliqué : {r['niveau_applique']}" + ("" if r["niveau_renseigne"] else " (non renseigné)"),
        f"Incubation : {'oui, niveau déclaré ' + r['niveau'] if r['incubation'] else 'non'}",
        f"Modules de risque : {suite(r['risques'], 'aucun')}",
        f"Technologie : {r['techno'] or 'non renseignée'}",
        f"Mobile : {r['mobile'] or 'non renseigné'}",
        f"Portes : {suite(r['portes'], '')}",
        f"Revue : angles {suite(r['revue']['angles'], '')} ; sans logique : "
        f"{suite(r['revue']['angles_sans_logique'], '')} ; autre modèle : {r['revue']['autre_modele']}",
        f"Pré-vol strict : {r['prevol_strict']}",
        f"Documents à remplir : {toutes if r['documents'] == ['*'] else suite(r['documents'], 'aucun')}",
        f"Jamais déclarés obsolètes : {suite(r['documents_remplis'], 'aucune note imposée')}",
        "Contrôles :",
        *[f"- [{c['ou']}] {c['texte']} ({c['origine']})" for c in r["controles"]],
        *[f"ATTENTION : {a}" for a in r["alertes"]],
    ]
    print("\n".join(lignes))


def cmd_resoudre(a):
    note = note_projet(a.projet)
    r = resoudre(lire_meta(note))
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        afficher(note, r)
    return 1 if r["alertes"] else 0


# ---------- qualification : seule partie qui écrit ----------

def conf(cle):
    return lire_conf(cle).strip().strip("\"'").strip()


def defaut(cle):
    """Valeur posée à la première qualification : harness.conf de l'instance, sinon un défaut sûr."""
    if cle == "harness_niveau":
        return conf("NIVEAU_DEFAUT") or "standard"
    if cle == "harness_risques":
        return [x for x in re.split(r"[\s,\[\]]+", conf("MODULES_RISQUE_DEFAUT")) if x]
    if cle == "harness_techno":
        return conf("PROFIL_TECHNO_DEFAUT")
    return "a-qualifier" if cle == "harness_mobile" else False


def controler(cle, v):
    """Refuse une valeur avant qu'elle entre dans la note."""
    if cle == "harness_niveau" and v not in donnees("niveaux.toml")["ordre"]:
        raise Illisible(f"niveau inconnu : \"{v}\". Valeurs : {', '.join(donnees('niveaux.toml')['ordre'])}.")
    if cle == "harness_mobile" and v not in donnees("niveaux.toml")["mobile"]:
        raise Illisible(f"qualification mobile inconnue : \"{v}\". Valeurs : {', '.join(donnees('niveaux.toml')['mobile'])}.")
    if cle == "harness_risques":
        inconnus = [x for x in v if x not in donnees("risques.toml")]
        if inconnus:
            raise Illisible(f"module de risque inconnu : {', '.join(inconnus)}. Modules : {', '.join(donnees('risques.toml'))}.")
    if cle == "harness_techno" and v and not re.fullmatch(r"[^\W_](?:[\w.+:-]{0,62}[\w+])?", v):
        raise Illisible(f"technologie illisible : {v!r}. Un identifiant sans espace, par exemple python-api ou autre:rust.")


def precise_le_choix_neutre(techno):
    """autre:NOM ou un profil connu. Un identifiant sans profil reste un conflit."""
    return techno.startswith("autre:") or (RACINE / "profils" / techno / "profil.toml").is_file()


def preparer(actuel, demandes):
    """Ce qu'il faut ajouter. Une valeur déjà choisie n'est jamais remplacée : elle part en conflit."""
    changements, conflits = {}, []
    for cle in CLES:
        demande = demandes.get(cle)
        if demande is not None:
            controler(cle, demande)
        if cle not in actuel:
            v = defaut(cle)
            if cle == "harness_risques":
                v = union(v, demande or [])
            elif demande is not None:
                v = demande
            controler(cle, v)
        elif demande is None:
            continue
        elif cle == "harness_risques":
            v = union(actuel[cle] or [], demande)
            if v == actuel[cle]:
                continue
        elif actuel[cle] == demande or (cle, demande) == ("harness_techno", "autre") \
                and str(actuel[cle]).startswith("autre:"):
            continue
        elif actuel[cle] is None or (cle, actuel[cle]) == ("harness_mobile", "a-qualifier") \
                or (cle, actuel[cle]) == ("harness_techno", "autre") and precise_le_choix_neutre(demande):
            v = demande  # vide, ou resté à préciser
        else:
            conflits.append(f"{cle} : {rendu(cle, actuel[cle])} conservé, {rendu(cle, demande)} demandé.")
            continue
        changements[cle] = v
    return changements, conflits


def rendu(cle, v):
    if cle == "harness_risques":
        return f"[{', '.join(v)}]"
    if isinstance(v, bool):
        return "true" if v else "false"
    return json.dumps(v, ensure_ascii=False) if v and cle == "harness_techno" else v


def ecrire_meta(note, changements, essai):
    """Remplace ou ajoute les seules clés citées. Le reste de la note reste à l'octet près."""
    if not changements:
        print(f"déjà à jour : {note}")
        return 0
    if note.is_symlink():
        raise Illisible(f"{note} est un lien : rien n'est écrit à travers un lien.")
    original = note.read_bytes()
    lignes = original.decode("utf-8").splitlines(keepends=True)
    trouves, fin = blocs(lignes)
    saut = "\r\n" if lignes[0].endswith("\r\n") else "\n"
    nouvelles = {cle: f"{cle}: {rendu(cle, v)}".rstrip() + saut for cle, v in changements.items()}
    lignes[fin:fin] = [nouvelles[cle] for cle in changements if cle not in trouves]
    for cle in sorted((c for c in changements if c in trouves), key=lambda c: trouves[c][0], reverse=True):
        debut, apres = trouves[cle][:2]
        lignes[debut:apres] = [nouvelles[cle]]
    print(f"{'[essai] écrirait dans' if essai else 'Écrit dans'} {note} :")
    print("".join(f"  {ligne.rstrip()}\n" for ligne in nouvelles.values()), end="")
    if essai:
        return 0
    with tempfile.NamedTemporaryFile(dir=note.parent, prefix=".harness-", delete=False) as f:
        temporaire = Path(f.name)
        f.write("".join(lignes).encode("utf-8"))
    try:
        temporaire.chmod(note.stat().st_mode & 0o777)
        if note.read_bytes() != original:
            raise Illisible(f"{note} a changé pendant l'écriture. Rien n'est écrit, relancez.")
        temporaire.replace(note)
    finally:
        temporaire.unlink(missing_ok=True)
    return 0


def cmd_qualifier(a):
    note = note_projet(a.projet)
    demandes = {"harness_niveau": a.niveau, "harness_risques": a.risque, "harness_techno": a.techno or None,
                "harness_mobile": a.mobile,
                "harness_incubation": None if a.incubation is None else a.incubation == "true"}
    changements, conflits = preparer(lire_meta(note), demandes)
    if conflits:
        print("\n".join(conflits))
        print("Rien n'est écrit. Pour monter de niveau : niveaux.py monter. "
              "Pour tout autre changement, modifiez vous-même la note.")
        return 1
    return ecrire_meta(note, changements, a.essai)


def cmd_monter(a):
    note = note_projet(a.projet)
    meta = lire_meta(note)
    ordre = donnees("niveaux.toml")["ordre"]
    declare = meta.get("harness_niveau") or "standard"
    incubation = meta.get("harness_incubation") or False
    if ordre.index(a.niveau) < ordre.index(declare):
        print(f"Refus : {note} est déclaré {declare}. La commande monter ne baisse jamais un niveau.")
        return 1
    changements = {} if a.niveau == declare else {"harness_niveau": a.niveau}
    if incubation:
        changements["harness_incubation"] = False
    return ecrire_meta(note, changements, a.essai)


def lancer(arguments=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("resoudre")
    r.add_argument("projet")
    r.add_argument("--json", action="store_true")
    r.set_defaults(f=cmd_resoudre)
    q = sp.add_parser("qualifier")
    q.add_argument("projet")
    q.add_argument("--niveau")
    q.add_argument("--risque", action="append", help="un module, option répétable")
    q.add_argument("--techno")
    q.add_argument("--mobile")
    q.add_argument("--incubation", choices=("true", "false"))
    q.add_argument("--essai", action="store_true")
    q.set_defaults(f=cmd_qualifier)
    m = sp.add_parser("monter")
    m.add_argument("projet")
    m.add_argument("niveau", choices=donnees("niveaux.toml")["ordre"])
    m.add_argument("--essai", action="store_true")
    m.set_defaults(f=cmd_monter)
    a = ap.parse_args(arguments)
    try:
        return a.f(a)
    except (Illisible, UnicodeDecodeError) as e:
        print(f"Arrêt : {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(lancer())
