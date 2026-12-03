#!/usr/bin/env bash
# paseo-contexte.sh : dit dans quel contexte d'exécution on se trouve, et s'il permet d'orchestrer.
# Lecture seule. Peut tourner sous n'importe quel compte, y compris dans un agent délégué.
#
# Usage :
#   paseo-contexte.sh                 affiche "MODE orchestre|autonome|delegue|indetermine : raison"
#                                     code 0 si orchestre ou autonome, 3 sinon
#   paseo-contexte.sh --hook-claude   crochet PreToolUse de Claude Code : lit le JSON sur l'entrée standard et
#                                     refuse (code 2) paseo run, send, schedule, import, clone, heartbeat create,
#                                     workspace create ou agent run|send|import (et les outils MCP paseo create_agent,
#                                     send_agent_prompt, create_schedule...) quand le contexte est delegue ou indetermine
#
# Modes : voir detecter_contexte dans paseo-lib.sh. Orchestré : Hermès. Autonome : l'utilisateur a lancé
# Claude Code lui-même (activation sur demande explicite). Délégué et indéterminé : aucune délégation.

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=paseo-lib.sh
. "$DIR_SCRIPT/paseo-lib.sh"

resultat="$(detecter_contexte)"; mode="${resultat%%|*}"; raison="${resultat#*|}"

case "${1:-}" in
  '')
    printf 'MODE %s : %s\n' "$mode" "$raison"
    case "$mode" in orchestre|autonome) exit 0 ;; *) exit 3 ;; esac ;;
  --hook-claude)
    case "$mode" in orchestre|autonome) exit 0 ;; esac
    commande="$(python3 -c '
import json, re, sys
try:
    donnees = json.load(sys.stdin)
except Exception:
    donnees = {}
outil = donnees.get("tool_name", "") if isinstance(donnees, dict) else ""
commande = ((donnees.get("tool_input") or {}).get("command", "")) if isinstance(donnees, dict) else ""
motif = r"(?:^|[\s;&|(`])(?:\S*/)?paseo(?:\s+--?[\w-]+(?:[ =]\S+)?)*\s+(?:run|send|schedule|import|clone|heartbeat\s+create|workspace\s+create|agent\s+(?:run|send|import))\b"
mcp = r"^mcp__[A-Za-z0-9-]*paseo[A-Za-z0-9-]*__(?:create_agent|send_agent_prompt|create_schedule|create_heartbeat|create_workspace)$"
bloque = bool(re.match(mcp, outil)) or (isinstance(commande, str) and bool(re.search(motif, commande)))
print("oui" if bloque else "non")
' 2>/dev/null)"
    if [ "$commande" = "oui" ]; then
      printf 'paseo-execution : contexte %s (%s). Une session déléguée ou de contexte inconnu ne lance, ne relance et ne planifie aucun agent Paseo. Rendre le résultat à l orchestrateur.\n' "$mode" "$raison" >&2
      exit 2
    fi
    exit 0 ;;
  -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
  *) echo "option inconnue : $1" >&2; exit 2 ;;
esac
