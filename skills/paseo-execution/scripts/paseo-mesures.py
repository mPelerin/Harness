#!/usr/bin/env python3
"""paseo-mesures.py : durées d'agents et chevauchement de tickets, à partir d'horodatages relevés.

Deux commandes, bibliothèque standard seulement :

  paseo-mesures.py marquer  --fichier F --ticket 5 --role dev --evenement debut|fin [--utc 2026-12-02T22:33:02Z]
      Ajoute une ligne "utc,ticket,role,evenement" (heure UTC actuelle si --utc est absent).
      A appeler à l'envoi de chaque prompt (debut) et au retour de `paseo wait` (fin).

  paseo-mesures.py calculer --fichier F [--json]
      Apparie debut/fin pour chaque couple (ticket, role), puis calcule : temps actif par ticket,
      union, intersection (au moins deux tickets en même temps), somme/union, maximum de sessions
      simultanées. Un debut sans fin ou une fin sans debut est une erreur (code 1).

Les durées viennent des retours de `paseo wait`, jamais de `paseo inspect` (UpdatedAt couvre l'attente).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

NOM = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
EVENEMENTS = ("debut", "fin")
AVERTISSEMENTS = (
    "Aucun benchmark séquentiel : ce n'est pas un gain mesuré par rapport à une exécution séquentielle.",
    "Durées = intervalles de tours (debut = envoi, fin = retour de paseo wait, borne haute de quelques secondes).",
    "CostUsd de Paseo : cumul ou dernier tour, non précisé. Ne pas additionner en total ferme.",
)


def lire_instant(texte: str) -> datetime:
    instant = datetime.fromisoformat(texte.strip().replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError(f"horodatage sans fuseau : {texte!r}")
    return instant.astimezone(timezone.utc)


def valider_nom(libelle: str, valeur: str) -> str:
    if not NOM.match(valeur):
        raise ValueError(f"{libelle} invalide (lettres, chiffres, _ et - seulement) : {valeur!r}")
    return valeur


def marquer(fichier: Path, ticket: str, role: str, evenement: str, utc: str | None) -> str:
    valider_nom("ticket", ticket)
    valider_nom("role", role)
    if evenement not in EVENEMENTS:
        raise ValueError(f"evenement invalide : {evenement!r}")
    instant = lire_instant(utc) if utc else datetime.now(timezone.utc)
    ligne = f"{instant.strftime('%Y-%m-%dT%H:%M:%SZ')},{ticket},{role},{evenement}"
    with fichier.open("a", encoding="utf-8") as sortie:
        sortie.write(ligne + "\n")
    return ligne


def lire_sessions(fichier: Path) -> list[tuple[str, str, datetime, datetime]]:
    en_cours: dict[tuple[str, str], datetime] = {}
    sessions: list[tuple[str, str, datetime, datetime]] = []
    for numero, brut in enumerate(fichier.read_text(encoding="utf-8").splitlines(), start=1):
        if not brut.strip() or brut.lstrip().startswith("#"):
            continue
        morceaux = [m.strip() for m in brut.split(",")]
        if len(morceaux) != 4:
            raise ValueError(f"ligne {numero} : 4 champs attendus (utc,ticket,role,evenement)")
        utc, ticket, role, evenement = morceaux
        valider_nom("ticket", ticket)
        valider_nom("role", role)
        instant = lire_instant(utc)
        cle = (ticket, role)
        if evenement == "debut":
            if cle in en_cours:
                raise ValueError(f"ligne {numero} : debut déjà ouvert pour {ticket}/{role}")
            en_cours[cle] = instant
        elif evenement == "fin":
            if cle not in en_cours:
                raise ValueError(f"ligne {numero} : fin sans debut pour {ticket}/{role}")
            debut = en_cours.pop(cle)
            if instant < debut:
                raise ValueError(f"ligne {numero} : fin avant debut pour {ticket}/{role}")
            sessions.append((ticket, role, debut, instant))
        else:
            raise ValueError(f"ligne {numero} : evenement inconnu {evenement!r}")
    if en_cours:
        ouverts = ", ".join(f"{t}/{r}" for t, r in sorted(en_cours))
        raise ValueError(f"debut sans fin : {ouverts}")
    return sessions


def fusionner(intervalles: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    fusion: list[tuple[datetime, datetime]] = []
    for debut, fin in sorted(intervalles):
        if fusion and debut <= fusion[-1][1]:
            fusion[-1] = (fusion[-1][0], max(fusion[-1][1], fin))
        else:
            fusion.append((debut, fin))
    return fusion


def duree(intervalles: list[tuple[datetime, datetime]]) -> float:
    return sum((fin - debut).total_seconds() for debut, fin in intervalles)


def temps_au_moins(intervalles: list[tuple[datetime, datetime]], seuil: int) -> tuple[float, int]:
    """Temps passé avec au moins `seuil` intervalles ouverts, et maximum simultané."""
    evenements = []
    for debut, fin in intervalles:
        evenements.append((debut, 1))
        evenements.append((fin, -1))
    evenements.sort(key=lambda e: (e[0], e[1]))  # une fin avant un debut au même instant
    ouverts = maximum = 0
    total = 0.0
    precedent: datetime | None = None
    for instant, delta in evenements:
        if precedent is not None and ouverts >= seuil:
            total += (instant - precedent).total_seconds()
        ouverts += delta
        maximum = max(maximum, ouverts)
        precedent = instant
    return total, maximum


def calculer(sessions: list[tuple[str, str, datetime, datetime]]) -> dict:
    if not sessions:
        raise ValueError("aucune session")
    par_ticket: dict[str, list[tuple[datetime, datetime]]] = defaultdict(list)
    par_role: dict[str, float] = defaultdict(float)
    for ticket, role, debut, fin in sessions:
        par_ticket[ticket].append((debut, fin))
        par_role[f"{ticket}/{role}"] += (fin - debut).total_seconds()
    union_ticket = {t: fusionner(i) for t, i in par_ticket.items()}
    actif = {t: duree(i) for t, i in union_ticket.items()}
    somme = sum(actif.values())
    union_globale = fusionner([i for liste in union_ticket.values() for i in liste])
    union = duree(union_globale)
    chevauchement, _ = temps_au_moins([i for liste in union_ticket.values() for i in liste], 2)
    _, max_sessions = temps_au_moins([(d, f) for _, _, d, f in sessions], 1)
    return {
        "tickets": {t: round(s, 1) for t, s in sorted(actif.items())},
        "sessions_s": {k: round(v, 1) for k, v in sorted(par_role.items())},
        "somme_s": round(somme, 1),
        "union_s": round(union, 1),
        "chevauchement_s": round(chevauchement, 1),
        "chevauchement_sur_union": round(chevauchement / union, 3) if union else 0.0,
        "somme_sur_union": round(somme / union, 2) if union else 0.0,
        "max_sessions_simultanees": max_sessions,
        "premier_debut": min(s[2] for s in sessions).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dernier_fin": max(s[3] for s in sessions).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "avertissements": list(AVERTISSEMENTS),
    }


def texte(resultat: dict) -> str:
    lignes = [f"Mission : {resultat['premier_debut']} à {resultat['dernier_fin']} (UTC)"]
    for ticket, secondes in resultat["tickets"].items():
        lignes.append(f"Temps actif du ticket {ticket} : {secondes:g} s")
    lignes += [
        f"Somme des tickets : {resultat['somme_s']:g} s ; union : {resultat['union_s']:g} s ; ratio somme/union : {resultat['somme_sur_union']:g}",
        f"Au moins deux tickets en même temps : {resultat['chevauchement_s']:g} s ({resultat['chevauchement_sur_union']:.0%} de l'union)",
        f"Maximum de sessions simultanées : {resultat['max_sessions_simultanees']}",
    ]
    lignes += [f"Session {k} : {v:g} s" for k, v in resultat["sessions_s"].items()]
    lignes += [f"Note : {a}" for a in resultat["avertissements"]]
    return "\n".join(lignes)


def principal(argv: list[str] | None = None) -> int:
    analyseur = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sous = analyseur.add_subparsers(dest="commande", required=True)
    m = sous.add_parser("marquer")
    m.add_argument("--fichier", required=True, type=Path)
    m.add_argument("--ticket", required=True)
    m.add_argument("--role", required=True)
    m.add_argument("--evenement", required=True, choices=EVENEMENTS)
    m.add_argument("--utc")
    c = sous.add_parser("calculer")
    c.add_argument("--fichier", required=True, type=Path)
    c.add_argument("--json", action="store_true")
    args = analyseur.parse_args(argv)
    try:
        if args.commande == "marquer":
            print(marquer(args.fichier, args.ticket, args.role, args.evenement, args.utc))
        else:
            resultat = calculer(lire_sessions(args.fichier))
            print(json.dumps(resultat, ensure_ascii=False, indent=2) if args.json else texte(resultat))
    except (ValueError, OSError) as erreur:
        print(f"ECHEC  {erreur}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(principal())
