#!/usr/bin/env bash
# paseo-installer-crochet.sh : pose (ou retire) le crochet anti-délégation de paseo-execution dans les
# réglages de Claude Code, sans toucher au reste du fichier.
#
# Usage :
#   paseo-installer-crochet.sh [--essai] [--retirer] [--settings FICHIER] [--contexte FICHIER]
#   paseo-installer-crochet.sh --codex [--contexte FICHIER]
#
#   --essai            montre ce qui serait fait, n'écrit rien
#   --retirer          enlève le crochet (et lui seul)
#   --settings FICHIER réglages visés (défaut : ~/.claude/settings.json ; obligatoire en root)
#   --contexte FICHIER paseo-contexte.sh à brancher (défaut : celui qui est à côté de ce script ; chemin du moteur installé)
#   --codex            écrit sur la sortie standard le bloc de crochets au format Codex (hooks.json), sans rien
#                      écrire nulle part : à relire, poser et approuver soi-même (voir references/limites-antirecursion.md)
#
# Ce que ça fait : ajoute sous hooks.PreToolUse une entrée "Bash|mcp__paseo__.*" qui lance
# paseo-contexte.sh --hook-claude (le script voisin de celui-ci), suivi de "|| exit 2" : un crochet absent ou en
# erreur refuse au lieu de laisser passer. Les autres réglages et les autres crochets
# restent tels quels. Relancé, il ne crée aucun doublon et ne refait pas de sauvegarde. Avant toute écriture,
# une copie est posée à côté : settings.json.bak.AAAAMMJJTHHMMSS.
# C'est un garde-fou contre l'erreur d'un agent délégué, pas une frontière de sécurité contre un agent
# qui truque son environnement.

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

ESSAI=0; RETIRER=0; CODEX=0; SETTINGS=""; CONTEXTE="$DIR_SCRIPT/paseo-contexte.sh"
while [ $# -gt 0 ]; do
  case "$1" in
    --essai) ESSAI=1 ;;
    --retirer) RETIRER=1 ;;
    --codex) CODEX=1 ;;
    --settings) shift; SETTINGS="${1:-}"; [ -n "$SETTINGS" ] || { echo "ECHEC --settings demande un fichier" >&2; exit 2; } ;;
    --contexte) shift; CONTEXTE="${1:-}"; [ -n "$CONTEXTE" ] || { echo "ECHEC --contexte demande un fichier" >&2; exit 2; } ;;
    -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
    *) echo "ECHEC option inconnue : $1" >&2; exit 2 ;;
  esac
  shift
done

if [ -z "$SETTINGS" ] && [ "$CODEX" -eq 0 ]; then
  if [ "$(id -u)" -eq 0 ]; then
    echo "ECHEC en root, indiquer --settings : le réglage appartient à l'utilisateur, pas à root" >&2; exit 2
  fi
  SETTINGS="$HOME/.claude/settings.json"
fi
case "$CONTEXTE" in /*) ;; *) echo "ECHEC --contexte demande un chemin absolu" >&2; exit 2 ;; esac
[ -f "$CONTEXTE" ] || { echo "ECHEC script introuvable : $CONTEXTE" >&2; exit 2; }
case "$CONTEXTE" in *[\"\'\\\ ]*|*$'\n'*) echo "ECHEC chemin du crochet avec un espace ou un guillemet" >&2; exit 2 ;; esac

export CROCHET_SETTINGS="$SETTINGS" CROCHET_CONTEXTE="$CONTEXTE" CROCHET_ESSAI="$ESSAI" CROCHET_RETIRER="$RETIRER" CROCHET_CODEX="$CODEX"
exec python3 -I -c '
import copy, datetime, json, os, shutil, sys, tempfile

chemin = os.environ["CROCHET_SETTINGS"]
contexte = os.environ["CROCHET_CONTEXTE"]
essai = os.environ["CROCHET_ESSAI"] == "1"
retirer = os.environ["CROCHET_RETIRER"] == "1"
MARQUE = "paseo-contexte.sh --hook-claude"
# Filtre Claude Code (expression régulière, sans option de casse) : Bash et tout outil MCP dont le nom
# contient paseo, quelle que soit la casse (mcp__Paseo__..., mcp__team_paseo__..., mcp__team-paseo__...).
MATCHER = "Bash|mcp__.*[Pp][Aa][Ss][Ee][Oo].*"
COMMANDE = "bash " + contexte + " --hook-claude || exit 2"

if os.environ["CROCHET_CODEX"] == "1":
    # Codex 0.173.0 : même protocole (JSON sur stdin, code 2 = refus). Matcher large : les noms d outils de
    # Codex (shell, MCP) ne sont pas vérifiés ici, le classeur ignore ce qui n est pas Paseo.
    print(json.dumps({"hooks": {"PreToolUse": [{"matcher": ".*", "hooks": [
        {"type": "command", "command": COMMANDE, "timeout": 10}]}]}}, indent=2, ensure_ascii=False))
    sys.exit(0)

def die(msg):
    print("ECHEC " + msg, file=sys.stderr)
    sys.exit(2)

existe = os.path.exists(chemin)
if existe:
    try:
        with open(chemin, encoding="utf-8") as f:
            avant = json.load(f)
    except Exception as e:
        die("réglages illisibles, rien n est modifié : %s" % e)
    if not isinstance(avant, dict):
        die("réglages inattendus (pas un objet JSON), rien n est modifié")
else:
    if retirer:
        print("OK     fichier absent, rien à retirer")
        sys.exit(0)
    avant = {}

apres = copy.deepcopy(avant)
hooks = apres.setdefault("hooks", {})
if not isinstance(hooks, dict):
    die("hooks n est pas un objet, rien n est modifié")
pre = hooks.setdefault("PreToolUse", [])
if not isinstance(pre, list):
    die("hooks.PreToolUse n est pas une liste, rien n est modifié")

def est_le_notre(h):
    return isinstance(h, dict) and MARQUE in str(h.get("command", ""))

def est_a_nous(groupe):
    if not isinstance(groupe, dict) or not isinstance(groupe.get("hooks"), list):
        return False
    return any(est_le_notre(h) for h in groupe["hooks"])

def retirer_les_notres(liste):
    # enlève nos crochets ; garde les autres crochets d un groupe mixte
    propre = []
    for groupe in liste:
        if not est_a_nous(groupe):
            propre.append(groupe)
            continue
        reste = [h for h in groupe["hooks"] if not est_le_notre(h)]
        if reste:
            g = dict(groupe); g["hooks"] = reste
            propre.append(g)
    return propre

voulu = {"matcher": MATCHER, "hooks": [{"type": "command", "command": COMMANDE, "timeout": 10}]}
nos_groupes = [g for g in pre if est_a_nous(g)]

if retirer:
    pre[:] = retirer_les_notres(pre)
    action = "retiré" if nos_groupes else "absent"
elif len(nos_groupes) == 1 and nos_groupes[0] == voulu:
    action = "déjà installé"
else:
    pre[:] = retirer_les_notres(pre)
    pre.append(voulu)
    action = "mis à jour" if nos_groupes else "installé"

if not pre:
    del hooks["PreToolUse"]
if not hooks:
    del apres["hooks"]

# Contrôle : rien d autre que hooks.PreToolUse n a bougé, et aucun autre crochet n a disparu.
a1 = {k: v for k, v in avant.items() if k != "hooks"}
a2 = {k: v for k, v in apres.items() if k != "hooks"}
h1 = {k: v for k, v in avant.get("hooks", {}).items() if k != "PreToolUse"}
h2 = {k: v for k, v in apres.get("hooks", {}).items() if k != "PreToolUse"}
def autres(donnees):
    # chaque crochet qui n est pas le nôtre, avec son filtre : un groupe mixte garde les siens
    return [(g.get("matcher"), json.dumps(h, sort_keys=True)) for g in donnees.get("hooks", {}).get("PreToolUse", [])
            if isinstance(g, dict) and isinstance(g.get("hooks"), list) for h in g["hooks"] if not est_le_notre(h)]
autres_avant, autres_apres = autres(avant), autres(apres)
if a1 != a2 or h1 != h2:
    die("controle interne : un autre reglage aurait change, rien n est ecrit")
if autres_avant != autres_apres:
    die("controle interne : un autre crochet aurait change, rien n est ecrit")

if apres == avant:
    print("OK     %s : %s, rien à écrire (%s)" % ("crochet", action, chemin))
    sys.exit(0)
if essai:
    print("ESSAI  crochet %s dans %s (rien n est ecrit)" % (action, chemin))
    sys.exit(0)

dossier = os.path.dirname(os.path.abspath(chemin))
os.makedirs(dossier, exist_ok=True)
if existe:
    horodatage = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S")
    sauvegarde = "%s.bak.%s" % (chemin, horodatage)
    numero = 1
    while os.path.exists(sauvegarde):   # deux lancements dans la même seconde : jamais écraser une sauvegarde
        numero += 1
        sauvegarde = "%s.bak.%s-%d" % (chemin, horodatage, numero)
    shutil.copy2(chemin, sauvegarde)
    mode = os.stat(chemin).st_mode & 0o777
    print("OK     sauvegarde : " + sauvegarde)
else:
    mode = 0o600
fd, tmp = tempfile.mkstemp(prefix=".settings.", dir=dossier)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(apres, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.chmod(tmp, mode)
    if existe:
        st = os.stat(chemin)
        try:
            os.chown(tmp, st.st_uid, st.st_gid)
        except PermissionError:
            pass
    os.replace(tmp, chemin)
except BaseException:
    if os.path.exists(tmp):
        os.unlink(tmp)
    raise
with open(chemin, encoding="utf-8") as f:
    relu = json.load(f)
if relu != apres:
    die("relecture differente de ce qui devait etre ecrit : " + chemin)
print("OK     crochet %s dans %s" % (action, chemin))
'
