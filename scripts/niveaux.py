#!/usr/bin/env python3
"""Niveau d'un projet : ce qu'il active, d'après sa note du vault.

  niveaux.py resoudre PROJET [--json]    affiche portes, revue, documents et contrôles ; ne modifie rien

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
import tomllib

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "scripts/vault"))
from vault_projets import lire_fm  # noqa: E402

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
        m = re.match(r"([A-Za-z_][\w-]*):(.*)$", lignes[i].rstrip("\r\n"))
        if not m:
            i += 1
            continue
        j = i + 1
        while j < fin and re.match(r"\s|-(\s|$)|#", lignes[j]):
            j += 1
        while j > i + 1 and re.match(r"\s*(#.*)?$", lignes[j - 1].rstrip("\r\n")):
            j -= 1
        if m[1] in trouves and m[1] in CLES:
            raise Illisible(f"{m[1]} apparaît deux fois dans l'en-tête.")
        trouves[m[1]] = (i, j, m[2].strip(), lignes[i + 1:j])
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


def lancer(arguments=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("resoudre")
    r.add_argument("projet")
    r.add_argument("--json", action="store_true")
    r.set_defaults(f=cmd_resoudre)
    a = ap.parse_args(arguments)
    try:
        return a.f(a)
    except (Illisible, UnicodeDecodeError) as e:
        print(f"Arrêt : {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(lancer())
