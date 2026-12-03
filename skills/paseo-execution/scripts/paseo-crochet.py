#!/usr/bin/env python3
"""paseo-crochet.py : classe un appel d'outil reçu par un crochet PreToolUse (Claude Code ou Codex).

Lit le JSON du crochet sur l'entrée standard et écrit un seul mot :
  lecture     rien qui orchestre (consultation Paseo, autre outil, commande ordinaire)
  lancement   lance, relance, planifie ou modifie un agent (CLI ou MCP Paseo)
  erreur      entrée illisible ou commande impossible à analyser : à traiter comme un refus

Classement restrictif : un outil MCP Paseo ou une sous-commande `paseo` absent des listes de
consultation ci-dessous compte comme un lancement. Les commandes enveloppées sont suivies
(sudo, env, xargs, timeout, nice, nohup, bash -c, sh -c, $(...), `...`, tubes et enchaînements).
Garde-fou contre l'erreur, pas contre un agent qui chercherait à le contourner : voir
references/limites-antirecursion.md.
"""
import json
import os
import re
import shlex
import sys

# Outils MCP Paseo 0.18.2 qui ne font que lire ; browser_* pilote un navigateur, pas un agent.
LECTURE_MCP = {
    "list_agents", "list_hosts", "list_models", "list_pending_permissions", "list_profiles",
    "list_providers", "list_schedules", "list_terminals", "list_workspace_scripts", "list_workspaces",
    "get_agent_activity", "get_agent_status", "inspect_provider", "inspect_schedule", "schedule_logs",
    "capture_terminal",
}
MCP = re.compile(r"^mcp__[A-Za-z0-9-]*paseo[A-Za-z0-9-]*__([A-Za-z0-9_]+)$")

# Sous-commandes de la CLI paseo 0.18.2 qui ne font que lire.
LECTURE_CLI = {"ls", "logs", "inspect", "wait", "status", "usage", "help", "-v", "--version", "-h", "--help"}
LECTURE_SOUS = {
    "agent": {"ls", "logs", "inspect", "wait", "help"},
    "terminal": {"ls", "capture", "create", "help"},
    "schedule": {"ls", "inspect", "logs", "help"},
    "provider": {"ls", "models", "diagnostic", "help"},
    "permit": {"ls", "help"},
    "workspace": {"ls", "help"},
    "heartbeat": {"help"},
}
COMMANDES_PASEO = LECTURE_CLI | set(LECTURE_SOUS) | {
    "host", "run", "import", "clone", "attach", "stop", "delete", "send", "archive", "onboard", "start",
    "hooks", "restart", "reload", "pair", "daemon", "hub", "script", "plugin", "speech", "project",
}

ENVELOPPES = {"sudo", "env", "xargs", "timeout", "nice", "nohup", "time", "command", "exec", "stdbuf", "setsid"}
OPTIONS_A_VALEUR = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "--user", "--group"},
    "env": {"-u", "--unset", "-C", "--chdir"},
    "xargs": {"-I", "-n", "-P", "-d", "-L", "-s", "-a", "-E"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "nice": {"-n"},
    "stdbuf": {"-i", "-o", "-e"},
}
SHELLS = {"bash", "sh", "dash", "zsh", "ksh"}
AFFECTATION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def lancement_paseo(mots):
    """mots : les arguments qui suivent `paseo`. Vrai si la commande n'est pas une consultation."""
    precedent_option = False
    for i, mot in enumerate(mots):
        if mot in COMMANDES_PASEO:
            if mot in LECTURE_CLI:
                return False
            if mot in LECTURE_SOUS:
                suite = [m for m in mots[i + 1:] if not m.startswith("-")]
                return not suite or suite[0] not in LECTURE_SOUS[mot]
            return True
        if mot.startswith("-"):
            precedent_option = "=" not in mot
            continue
        if precedent_option:            # valeur d'une option globale (--home /x, --host h)
            precedent_option = False
            continue
        return True                     # sous-commande inconnue : restrictif
    return False                        # `paseo` seul ou options seules


def commandes(texte, profondeur=0):
    """Découpe un texte de shell en commandes simples (listes de mots), sans rien exécuter."""
    if profondeur > 8:
        raise ValueError("imbrication trop profonde")
    for a, b in SUBSTITUTION.findall(texte):
        yield from commandes(a or b, profondeur + 1)
    lex = shlex.shlex(texte, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    courant = []
    for mot in lex:                     # ValueError sur une apostrophe non fermée
        if set(mot) <= set(";&|()<>"):
            yield from simple(courant, profondeur)
            courant = []
        else:
            courant.append(mot)
    yield from simple(courant, profondeur)


def simple(mots, profondeur):
    i = 0
    while True:
        while i < len(mots) and AFFECTATION.match(mots[i]):
            i += 1
        if i >= len(mots):
            return
        nom = os.path.basename(mots[i])
        if nom in SHELLS:
            for j in range(i + 1, len(mots)):
                if not mots[j].startswith("-"):
                    break
                if not mots[j].startswith("--") and "c" in mots[j][1:]:
                    if j + 1 < len(mots):
                        yield from commandes(mots[j + 1], profondeur + 1)
                    return
            yield mots[i:]
            return
        if nom not in ENVELOPPES:
            yield mots[i:]
            return
        i += 1
        while i < len(mots) and mots[i].startswith("-"):
            i += 2 if mots[i] in OPTIONS_A_VALEUR.get(nom, ()) else 1
        if nom == "timeout":
            i += 1                      # la durée


def classer(donnees):
    if not isinstance(donnees, dict) or not isinstance(donnees.get("tool_name"), str):
        return "erreur"
    entree = donnees.get("tool_input") or {}
    if not isinstance(entree, dict):
        return "erreur"
    m = MCP.match(donnees["tool_name"])
    if m:
        return "lecture" if m.group(1) in LECTURE_MCP else "lancement"
    commande = entree.get("command")
    if commande is None:
        return "lecture"
    try:
        if isinstance(commande, list) and all(isinstance(c, str) for c in commande):
            liste = list(simple(commande, 0))       # Codex peut passer la commande déjà découpée
        elif isinstance(commande, str):
            liste = list(commandes(commande))
        else:
            return "erreur"
    except ValueError:
        return "erreur"
    if any(os.path.basename(c[0]) == "paseo" and lancement_paseo(c[1:]) for c in liste if c):
        return "lancement"
    return "lecture"


if __name__ == "__main__":
    try:
        print(classer(json.load(sys.stdin)))
    except Exception:
        print("erreur")
