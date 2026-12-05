#!/usr/bin/env bash
# paseo-espace.sh : un projet Paseo par dépôt, un workspace worktree par ticket, archivé à la fusion de sa PR.
#
#   paseo-espace.sh ouvrir   --depot D --ticket N --mots mots-courts [--base origin/preprod]
#       Rend le workspace du ticket N : le retrouve s'il existe, sinon le crée (projet Paseo compris).
#       Branche "<N>-<mots>" depuis la base, worktree créé et rangé par Paseo (~/.paseo/worktrees).
#       Sortie : lignes WORKSPACE <id>, ARBRE <dossier>, BRANCHE <nom>, ETAT retrouve|cree.
#   paseo-espace.sh archiver --depot D --ticket N
#       Archive le workspace du ticket N si la PR de sa branche est fusionnée. Paseo supprime alors le worktree ;
#       la branche reste. Refus si la PR n'est pas fusionnée.
#   paseo-espace.sh balayer
#       Archive tout workspace worktree créé par Paseo dont la PR de la branche est fusionnée.
#
# Lecture seule : ne pas appeler ce script, ne pas lancer Paseo. Paseo sert au code et à la revue.
# À lancer sous le compte non root qui possède les dépôts. Codes : 0 bon, 1 échec, 2 usage.

set -euo pipefail
. "$(dirname "$(readlink -f "$0")")/paseo-lib.sh"
refuser_root
NB_ECHECS=0

[ $# -ge 1 ] || usage_et_sortie
action="$1"; shift
depot=""; ticket=""; mots=""; base="origin/preprod"
while [ $# -gt 0 ]; do
  case "$1" in
    --depot)  [ $# -ge 2 ] || usage_et_sortie; depot="$2"; shift 2 ;;
    --ticket) [ $# -ge 2 ] || usage_et_sortie; ticket="$2"; shift 2 ;;
    --mots)   [ $# -ge 2 ] || usage_et_sortie; mots="$2"; shift 2 ;;
    --base)   [ $# -ge 2 ] || usage_et_sortie; base="$2"; shift 2 ;;
    *) usage_et_sortie ;;
  esac
done

# Workspaces worktree actifs, une ligne "id<TAB>dossier" (arrière-plan compris).
workspaces_worktree() {
  paseo workspace ls --background --json | python3 -c '
import json, sys
for w in json.load(sys.stdin):
    if w.get("isolation") == "worktree" and w.get("cwd"):
        print(w["workspaceId"] + "\t" + w["cwd"])'
}

# PR fusionnée pour cette branche ? (gh lancé dans le dépôt, qui connaît son origine)
pr_fusionnee() {
  local n
  n="$(gh pr list --repo "$(git -C "$1" remote get-url origin)" --head "$2" --state merged --json number --jq length 2>/dev/null)" || return 1
  [ "${n:-0}" -gt 0 ]
}

# Trouve le workspace du ticket : même dépôt (dossier .git commun) et branche "<N>-...".
trouver() {
  local commun id cwd b
  commun="$(readlink -f "$depot/.git")"
  while IFS=$'\t' read -r id cwd; do
    [ -d "$cwd" ] || continue
    [ "$(readlink -f "$(git -C "$cwd" rev-parse --git-common-dir 2>/dev/null)")" = "$commun" ] || continue
    b="$(git -C "$cwd" branch --show-current 2>/dev/null)"
    case "$b" in "$ticket"-*) printf '%s\t%s\t%s\n' "$id" "$cwd" "$b"; return 0 ;; esac
  done < <(workspaces_worktree)
  return 1
}

verifier_depot_ticket() {
  valider_dossier "--depot" "$depot"
  git -C "$depot" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || die "$depot n'est pas un dépôt Git (créer d'abord le dépôt du projet : nouveau-projet, puis GitHub)."
  [ "$(git -C "$depot" rev-parse --show-toplevel)" = "$(readlink -f "$depot")" ] || die "--depot doit être la racine du dépôt."
  [[ "$ticket" =~ ^[1-9][0-9]*$ ]] || die "--ticket doit être un numéro d'issue GitHub."
}

case "$action" in
  ouvrir)
    verifier_depot_ticket
    [[ "$mots" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || die "--mots : minuscules, chiffres et tirets (ex. panier-vide)."
    valider_ref "--base" "$base"
    if ligne="$(trouver)"; then
      IFS=$'\t' read -r id cwd b <<< "$ligne"; etat=retrouve
    else
      paseo project create "$depot" --json >/dev/null
      b="$ticket-$mots"
      if git -C "$depot" show-ref --verify --quiet "refs/heads/$b"; then
        mode=(--mode checkout-branch --branch "$b")        # reprise : la branche existe déjà
      else
        git -C "$depot" fetch -q origin
        mode=(--mode branch-off --new-branch "$b" --base "$base")
      fi
      sortie="$(paseo workspace create --isolation worktree --path "$depot" "${mode[@]}" \
        --worktree-slug "$b" --title "T$ticket $mots" --json)"
      id="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["workspaceId"])' "$sortie")"
      cwd="$(python3 -c 'import json,sys;print(json.loads(sys.argv[1])["cwd"])' "$sortie")"
      etat=cree
    fi
    printf 'WORKSPACE %s\nARBRE %s\nBRANCHE %s\nETAT %s\n' "$id" "$cwd" "$b" "$etat" ;;
  archiver)
    verifier_depot_ticket
    ligne="$(trouver)" || { avis "aucun workspace actif pour le ticket $ticket"; exit 0; }
    IFS=$'\t' read -r id cwd b <<< "$ligne"
    pr_fusionnee "$depot" "$b" || die "PR de $b non fusionnée : workspace $id gardé."
    paseo workspace archive "$id" >/dev/null && ok "ticket $ticket : workspace $id archivé, worktree retiré, branche $b gardée" ;;
  balayer)
    racine="$(readlink -f "$HOME/.paseo/worktrees")"
    while IFS=$'\t' read -r id cwd; do
      case "$(readlink -f "$cwd")" in "$racine"/*) ;; *) continue ;; esac   # seulement les worktrees créés par Paseo
      b="$(git -C "$cwd" branch --show-current 2>/dev/null)" || continue
      d="$(dirname "$(readlink -f "$(git -C "$cwd" rev-parse --git-common-dir)")")"
      if pr_fusionnee "$d" "$b"; then
        paseo workspace archive "$id" >/dev/null && ok "$b : workspace $id archivé" || echec "$b : archivage refusé"
      fi
    done < <(workspaces_worktree)
    [ "$NB_ECHECS" -eq 0 ] || exit 1 ;;
  *) usage_et_sortie ;;
esac
