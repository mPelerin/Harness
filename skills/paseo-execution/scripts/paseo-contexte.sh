#!/usr/bin/env bash
# paseo-contexte.sh : dit dans quel contexte d'exécution on se trouve, et s'il permet d'orchestrer.
# Lecture seule. Peut tourner sous n'importe quel compte, y compris dans un agent délégué.
#
# Usage :
#   paseo-contexte.sh                 affiche "MODE orchestre|autonome|delegue|indetermine : raison"
#                                     code 0 si orchestre, ou autonome activé (PASEO_EXEC_AUTONOME=1) ; 3 sinon
#   paseo-contexte.sh --hook-claude   crochet PreToolUse (Claude Code, et Codex au même format) : lit le JSON
#                                     sur l'entrée standard, le classe avec paseo-crochet.py et refuse (code 2)
#                                     tout lancement, envoi, planification ou modification d'agent Paseo
#                                     (CLI ou MCP) sauf : contexte orchestré, ou autonome activé sans
#                                     orchestration Hermès active. Entrée illisible ou erreur = refus.
#
# Modes : voir detecter_contexte dans paseo-lib.sh. Orchestré : Hermès. Autonome : l'utilisateur a lancé
# sa session lui-même et l'a activée avec PASEO_EXEC_AUTONOME=1. Délégué et indéterminé : aucune délégation.
# Limites exactes : references/limites-antirecursion.md.

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=paseo-lib.sh
. "$DIR_SCRIPT/paseo-lib.sh"

resultat="$(detecter_contexte)"; mode="${resultat%%|*}"; raison="${resultat#*|}"

case "${1:-}" in
  '')
    printf 'MODE %s : %s\n' "$mode" "$raison"
    if [ "$mode" = "orchestre" ] || { [ "$mode" = "autonome" ] && autonome_active; }; then exit 0; fi
    [ "$mode" != "autonome" ] || echo "autonome non activé : l'utilisateur lance sa session avec PASEO_EXEC_AUTONOME=1" >&2
    exit 3 ;;
  --hook-claude)
    classe="$(python3 -I "$DIR_SCRIPT/paseo-crochet.py" 2>/dev/null)"
    [ "$classe" = "lecture" ] && exit 0
    # Lancement, ou classement impossible : seul un contexte qui a le droit d'orchestrer passe.
    [ "$mode" = "orchestre" ] && exit 0
    motif="contexte $mode ($raison)"
    if [ "$mode" = "autonome" ] && ! autonome_active; then
      motif="contexte autonome non activé : l'utilisateur lance sa session avec PASEO_EXEC_AUTONOME=1"
    elif [ "$mode" = "autonome" ] && [ "$classe" = "lancement" ]; then
      concurrence="$(verifier_pas_de_concurrence hermes)"
      [[ "$concurrence" == OK* ]] && exit 0       # sous-shell : on lit la ligne, pas NB_ECHECS
      motif="contexte autonome : ${concurrence#ECHEC  }"
    elif [ "$classe" != "lancement" ]; then
      motif="$motif, appel illisible"
    fi
    printf 'paseo-execution : %s. Une session déléguée, non activée ou de contexte inconnu ne lance, ne relance, ne planifie ni ne modifie aucun agent Paseo. Rendre le résultat à l orchestrateur.\n' "$motif" >&2
    exit 2 ;;
  -h|--help) sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
  *) echo "option inconnue : $1" >&2; exit 2 ;;
esac
