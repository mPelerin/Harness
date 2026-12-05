#!/usr/bin/env python3
"""paseo-crochet.py : classe un appel d'outil reçu par un crochet PreToolUse (Claude Code ou Codex).

Lit le JSON du crochet sur l'entrée standard et écrit un seul mot :
  lecture     rien qui orchestre (consultation Paseo, autre outil, commande ordinaire)
  action      agit sur un agent existant (envoi, arrêt, mode, permission, touches de terminal...)
  lancement   crée ou démarre un agent, un planning, un heartbeat ou un workspace
  erreur      entrée invalide ou commande impossible à analyser : à traiter comme un refus

Classement restrictif : un outil MCP dont le nom contient "paseo" (casse ignorée) ou une sous-commande
`paseo` absente des listes de consultation compte comme une action. Les commandes enveloppées sont
suivies (sudo, env, xargs, timeout, nice, nohup, eval, bash -c, sh -c, $(...), `...`, <(...), tubes,
enchaînements, retours à la ligne, mots-clés if/then/do..., redirections). Garde-fou contre l'erreur,
pas contre un agent qui chercherait à le contourner : voir references/limites-antirecursion.md.
"""
import json
import os
import re
import shlex
import sys

# Outils MCP Paseo 0.18.2 qui ne font que lire.
LECTURE_MCP = {
    "list_agents", "list_hosts", "list_models", "list_pending_permissions", "list_profiles",
    "list_providers", "list_schedules", "list_terminals", "list_workspace_scripts", "list_workspaces",
    "get_agent_activity", "get_agent_status", "inspect_provider", "inspect_schedule", "schedule_logs",
    "capture_terminal",
}
LANCEMENT_MCP = {"create_agent", "create_schedule", "create_heartbeat", "create_workspace", "run_schedule_once",
                 "resume_schedule"}

# Sous-commandes de la CLI paseo 0.18.2.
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
LANCEMENT_CLI = {"run", "import", "clone"}
LANCEMENT_SOUS = {"agent": {"run", "import"}, "schedule": {"create", "run-once", "resume"},
                  "heartbeat": {"create"}, "workspace": {"create", "setup"}}
COMMANDES_PASEO = LECTURE_CLI | set(LECTURE_SOUS) | LANCEMENT_CLI | {
    "host", "attach", "stop", "delete", "send", "archive", "onboard", "start", "hooks", "restart", "reload",
    "pair", "daemon", "hub", "script", "plugin", "speech", "project",
}

# Outils qui exécutent une commande shell (Claude : Bash ; noms Codex possibles, non vérifiés).
SHELL_OUTILS = {"bash", "shell", "exec_command", "local_shell", "unified_exec"}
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
MOTS_CLES = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "case", "esac", "{", "}", "!",
             "select", "coproc", "[[", "]]"}
AFFECTATION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
PONCTUATION = set(";&|()<>\n")
RANG = {"lecture": 0, "action": 1, "lancement": 2}


def classe_paseo(mots):
    """mots : les arguments qui suivent `paseo`. Renvoie lecture, action ou lancement."""
    precedent_option = False
    for i, mot in enumerate(mots):
        if mot in COMMANDES_PASEO:
            if mot in LECTURE_CLI:
                return "lecture"
            if mot in LANCEMENT_CLI:
                return "lancement"
            if mot in LECTURE_SOUS:
                suite = [m for m in mots[i + 1:] if not m.startswith("-")]
                sous = suite[0] if suite else None
                if sous is None or sous in LECTURE_SOUS[mot]:
                    return "lecture"
                return "lancement" if sous in LANCEMENT_SOUS.get(mot, ()) else "action"
            return "action"
        if mot.startswith("-"):
            precedent_option = "=" not in mot
            continue
        if precedent_option:            # valeur d'une option globale (--home /x, --host h)
            precedent_option = False
            continue
        return "lancement"              # sous-commande inconnue : restrictif
    return "lecture"                    # `paseo` seul ou options seules


def substitutions(texte):
    """Contenu des $(...), <(...), >(...) et `...` hors apostrophes simples, où le shell les exécute."""
    i, n, guillemet = 0, len(texte), None
    while i < n:
        c = texte[i]
        if guillemet == "'":
            if c == "'":
                guillemet = None
        elif c == "\\":
            i += 1
        elif c == "'" and guillemet is None:
            guillemet = "'"
        elif c == '"':
            guillemet = None if guillemet == '"' else '"'
        elif c == "`":
            j = texte.find("`", i + 1)
            if j < 0:
                raise ValueError("accent grave non fermé")
            yield texte[i + 1:j]
            i = j
        elif c in "$<>" and texte[i + 1:i + 2] == "(":
            profondeur, j = 1, i + 2
            while j < n and profondeur:
                profondeur += {"(": 1, ")": -1}.get(texte[j], 0)
                j += 1
            if profondeur:
                raise ValueError("parenthèse non fermée")
            yield texte[i + 2:j - 1]
            i = j - 1
        i += 1


def sans_documents_litteraux(texte):
    """Retire uniquement les corps de documents littéraux, sans les exécuter."""
    lignes = texte.splitlines(keepends=True)
    sortie, attentes, quote = [], [], None
    for ligne in lignes:
        if attentes:
            delimiteur, tabulations = attentes[0]
            contenu = ligne.rstrip("\r\n")
            if (contenu.lstrip("\t") if tabulations else contenu) == delimiteur:
                attentes.pop(0)
            sortie.append("\n" if ligne.endswith("\n") else "")
            continue
        sortie.append(ligne)
        i = 0
        while i < len(ligne):
            c = ligne[i]
            if c == "\\" and quote != "'":
                i += 2; continue
            if quote:
                if c == quote: quote = None
                i += 1; continue
            if c in "'\"":
                quote = c; i += 1; continue
            if ligne.startswith("<<", i) and not ligne.startswith("<<<", i):
                j = i + 2
                tabulations = ligne[j:j+1] == "-"
                if tabulations: j += 1
                while j < len(ligne) and ligne[j] in " \t": j += 1
                debut = j
                while j < len(ligne) and ligne[j] not in " \t\r\n;&|<>()":
                    if ligne[j] in "'\"":
                        fin = ligne.find(ligne[j], j + 1)
                        if fin < 0: break
                        j = fin + 1
                    elif ligne[j] == "\\" and j + 1 < len(ligne): j += 2
                    else: j += 1
                try:
                    mots = shlex.split(ligne[debut:j])
                except ValueError:
                    mots = []
                if len(mots) == 1: attentes.append((mots[0], tabulations))
                i = max(j, i + 2); continue
            i += 1
    return "".join(sortie)


def commandes(texte, profondeur=0):
    """Découpe un texte de shell en commandes simples (listes de mots), sans rien exécuter."""
    if profondeur > 8:
        raise ValueError("imbrication trop profonde")
    texte = sans_documents_litteraux(texte)
    texte = texte.replace("\\\n", "")   # continuation de ligne, comme le shell
    for interieur in substitutions(texte):
        yield from commandes(interieur, profondeur + 1)
    lex = shlex.shlex(texte, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    courant, cible = [], False
    for mot in lex:                     # ValueError sur un guillemet non fermé
        if set(mot) <= PONCTUATION:
            if "<" in mot or ">" in mot:            # redirection : le mot suivant est sa cible, pas une commande
                if courant and courant[-1].isdigit():
                    courant.pop()                   # descripteur de 2>fichier
                cible = True
                continue
            yield from simple(courant, profondeur)
            courant, cible = [], False
        elif cible:
            cible = False
        else:
            courant.append(mot)
    yield from simple(courant, profondeur)


def simple(mots, profondeur):
    i = 0
    while True:
        while i < len(mots) and (AFFECTATION.match(mots[i]) or mots[i] in MOTS_CLES):
            i += 1
        if i >= len(mots):
            return
        nom = os.path.basename(mots[i])
        if nom == "function":
            i += 2                      # function nom { ... }
            continue
        if nom == "eval":
            yield from commandes(" ".join(mots[i + 1:]), profondeur + 1)
            return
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


def interdit(cle, valeur):
    cle = cle.lower().replace("-", "_")
    if not isinstance(valeur, str):
        return False
    v = valeur.lower().replace("_", "-").replace(" ", "-")
    return (("model" in cle or "provider" in cle or "fournisseur" in cle) and any(x in v for x in ("opus", "astra"))) or ("mode" in cle and ("bypass" in v or "full-access" in v))


# Les champs libres (labels, titre, prompt, etc.) ne sont pas de la configuration.
CHAMPS_MCP = {"provider", "providerid", "model", "modelid", "mode", "modeid"}
OBJETS_MCP = {"config", "configuration", "settings", "options", "agent", "agentconfig", "agentsettings", "schedule", "scheduleconfig"}
OUTILS_MCP_CONTROLES = {"create_agent", "update_agent", "set_agent_mode", "create_schedule", "update_schedule"}


def champs_interdits(obj):
    if not isinstance(obj, dict):
        return False
    for cle, valeur in obj.items():
        if not isinstance(cle, str):
            continue
        normalise = cle.lower().replace("_", "").replace("-", "")
        if normalise in CHAMPS_MCP and interdit(cle, valeur):
            return True
        if normalise in OBJETS_MCP and champs_interdits(valeur):
            return True
    return False


def classer(donnees):
    if not isinstance(donnees, dict):
        return "erreur"
    outil, entree = donnees.get("tool_name"), donnees.get("tool_input")
    if not isinstance(outil, str) or not outil or not isinstance(entree, dict):
        return "erreur"
    bas = outil.lower()
    if bas.startswith("mcp__") and "paseo" in bas:
        nom = bas.rsplit("__", 1)[-1]
        if nom in OUTILS_MCP_CONTROLES and champs_interdits(entree):
            return "erreur"
        return "lecture" if nom in LECTURE_MCP else "lancement" if nom in LANCEMENT_MCP else "action"
    if "command" not in entree:
        return "erreur" if bas in SHELL_OUTILS else "lecture"
    commande = entree["command"]
    try:
        if isinstance(commande, list) and commande and all(isinstance(c, str) for c in commande):
            liste = list(simple(commande, 0))       # Codex peut passer la commande déjà découpée
        elif isinstance(commande, str) and commande.strip():
            liste = list(commandes(commande))
        else:
            return "erreur"
    except ValueError:
        return "erreur"
    for c in liste:
        if not c or os.path.basename(c[0]) != "paseo" or not any(x in ("run", "send") for x in c[1:]):
            continue
        for i, mot in enumerate(c):
            cle, sep, valeur = mot.partition("=")
            if cle in ("--model", "--provider", "--mode"):
                valeur = valeur if sep else (c[i + 1] if i + 1 < len(c) else "")
                if interdit(cle, valeur):
                    return "erreur"
    classes = [classe_paseo(c[1:]) for c in liste if c and os.path.basename(c[0]) == "paseo"]
    return max(classes, key=RANG.get, default="lecture")


if __name__ == "__main__":
    try:
        print(classer(json.load(sys.stdin)))
    except Exception:
        print("erreur")
