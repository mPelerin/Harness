#!/usr/bin/env bash
# paseo-verifier.sh : les contrôles du pilote sur un worktree, à lancer après un agent. Ne modifie rien.
# On ne se fie pas au compte rendu de l'agent : on relance, on compte, on compare.
# À lancer sous baptiste : sudo -n -u baptiste -H bash paseo-verifier.sh ...
#
# Usage :
#   paseo-verifier.sh --worktree DOSSIER --base preprod
#       [--commits 1]                         (nombre attendu de commits depuis la base, 1 par défaut)
#       [--sha SHA]                           (le HEAD doit commencer par ce SHA : revue sans changement)
#       [--verif "python3 -m unittest" --dossier-verif code]
#       [--autorises chemin,chemin]           (fichiers ou dossiers que le ticket a le droit de toucher)
#       [--pousse BRANCHE]                    (origin doit porter BRANCHE au même SHA que HEAD)
#       [--depot-gh compte/depot]             (runs de CI de ce SHA, lus avec gh api)
#       [--main-sha SHA]                      (origin/main ne doit pas avoir bougé)
#
# Après une revue : --sha <SHA relu> sans --commits prouve que l'auditeur n'a rien modifié
# (HEAD identique, arbre propre).
#
# Codes de sortie : 0 tout est bon, 1 au moins un ECHEC, 2 usage ou paramètre invalide.

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=paseo-lib.sh
. "$DIR_SCRIPT/paseo-lib.sh"
refuser_root

wt=""; base=""; commits=1; commits_donnes=0; sha=""; verif=""; dossier_verif=""; autorises=""
pousse=""; depot_gh=""; main_sha=""

while [ $# -gt 0 ]; do
  case "$1" in
    --worktree) [ $# -ge 2 ] || usage_et_sortie; wt="$2"; shift 2 ;;
    --base) [ $# -ge 2 ] || usage_et_sortie; base="$2"; shift 2 ;;
    --commits)
      [ $# -ge 2 ] || usage_et_sortie
      [[ "$2" =~ ^[0-9]+$ ]] || die "--commits attend un entier : $2"
      commits="$2"; commits_donnes=1; shift 2 ;;
    --sha) [ $# -ge 2 ] || usage_et_sortie; sha="$2"; shift 2 ;;
    --verif) [ $# -ge 2 ] || usage_et_sortie; verif="$2"; shift 2 ;;
    --dossier-verif) [ $# -ge 2 ] || usage_et_sortie; dossier_verif="$2"; shift 2 ;;
    --autorises) [ $# -ge 2 ] || usage_et_sortie; autorises="$2"; shift 2 ;;
    --pousse) [ $# -ge 2 ] || usage_et_sortie; pousse="$2"; shift 2 ;;
    --depot-gh) [ $# -ge 2 ] || usage_et_sortie; depot_gh="$2"; shift 2 ;;
    --main-sha) [ $# -ge 2 ] || usage_et_sortie; main_sha="$2"; shift 2 ;;
    -h|--help) usage_et_sortie ;;
    *) die "option inconnue : $1" ;;
  esac
done

[ -n "$wt" ] && [ -n "$base" ] || usage_et_sortie
valider_dossier "--worktree" "$wt"
valider_ref "--base" "$base"
[ -z "$sha" ] || valider_sha "--sha" "$sha"
[ -z "$pousse" ] || valider_ref "--pousse" "$pousse"
[ -z "$depot_gh" ] || valider_depot_gh "--depot-gh" "$depot_gh"
[ -z "$main_sha" ] || valider_sha "--main-sha" "$main_sha"
[ -z "$dossier_verif" ] || valider_chemin_relatif "$dossier_verif"
[ -z "$verif" ] || valider_commande "--verif" "$verif"
# Après une revue, --sha seul : pas de comptage de commits.
[ -z "$sha" ] || [ "$commits_donnes" -eq 1 ] || commits=-1

if ! racine="$(git -C "$wt" rev-parse --show-toplevel 2>/dev/null)"; then
  echec "$wt n'est pas un dépôt git lisible par $(id -un)"
  printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"; exit 1
fi
head_sha="$(git -C "$racine" rev-parse HEAD)"
ok "worktree : $racine ; branche $(git -C "$racine" branch --show-current) ; HEAD ${head_sha:0:12}"

# --- Base ----------------------------------------------------------------------
if git -C "$racine" rev-parse --verify --quiet "refs/heads/$base^{commit}" >/dev/null; then
  base_ref="refs/heads/$base"
elif git -C "$racine" rev-parse --verify --quiet "refs/remotes/origin/$base^{commit}" >/dev/null; then
  base_ref="refs/remotes/origin/$base"
else
  echec "base introuvable : $base"
  printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"; exit 1
fi

# --- SHA attendu et arbre propre ----------------------------------------------
if [ -n "$sha" ]; then
  case "$head_sha" in
    "$sha"*) ok "HEAD identique au SHA relu ($sha)" ;;
    *) echec "HEAD ${head_sha:0:12} différent du SHA relu $sha" ;;
  esac
fi
etat="$(git -C "$racine" status --porcelain)"
if [ -z "$etat" ]; then ok "git status vide"
else echec "arbre non propre : $(printf '%s' "$etat" | head -n 5 | tr '\n' ';')"; fi

# --- Commits -------------------------------------------------------------------
if [ "$commits" -ge 0 ]; then
  n="$(git -C "$racine" rev-list --count "$base_ref..HEAD")"
  if [ "$n" -eq "$commits" ]; then ok "rev-list $base..HEAD = $n commit(s)"
  else echec "rev-list $base..HEAD = $n commit(s), attendu $commits"; fi
fi
if git -C "$racine" log --format=%B "$base_ref..HEAD" | grep -Eiq '\b(close[sd]?|fix(e[sd])?|resolve[sd]?)[[:space:]]+#[0-9]+'; then
  echec "un message de commit contient Closes/Fixes/Resolves #N"
else
  ok "aucun Closes/Fixes/Resolves dans les messages"
fi

# --- Fichiers touchés -------------------------------------------------------------
mapfile -t touches < <(git -C "$racine" diff --name-only "$base_ref...HEAD")
if [ "${#touches[@]}" -gt 0 ]; then
  ok "fichiers touchés (${#touches[@]}) : ${touches[*]}"
fi
if [ -n "$autorises" ]; then
  IFS=',' read -r -a permis <<< "$autorises"
  hors=0
  for f in "${touches[@]}"; do
    admis=0
    for p in "${permis[@]}"; do
      valider_chemin_relatif "$p"
      p="${p%/}"
      if [ "$f" = "$p" ] || [[ "$f" == "$p"/* ]]; then admis=1; break; fi
    done
    [ "$admis" -eq 1 ] || { echec "fichier hors périmètre : $f"; hors=1; }
  done
  [ "$hors" -eq 0 ] && ok "tous les fichiers touchés sont dans le périmètre"
fi

# --- Tests, relancés par le pilote ---------------------------------------------------
if [ -n "$verif" ]; then
  cible="$racine"; [ -z "$dossier_verif" ] || cible="$racine/$dossier_verif"
  if [ -d "$cible" ]; then
    sortie="$(lancer_commande "$cible" "$verif" 2>&1)"; code=$?
    derniere="$(printf '%s\n' "$sortie" | awk 'NF {l=$0} END {print l}')"
    if [ "$code" -eq 0 ]; then ok "tests : code 0, dernière ligne \"$derniere\""
    else echec "tests : code $code, dernière ligne \"$derniere\""; fi
  else
    echec "dossier de vérification absent : ${dossier_verif:-.}"
  fi
fi

# --- Ce qui est sur GitHub ------------------------------------------------------------
if [ -n "$pousse" ]; then
  distant="$(git -C "$racine" ls-remote origin "refs/heads/$pousse" 2>/dev/null | awk '{print $1}')"
  if [ -z "$distant" ]; then echec "origin ne porte pas la branche $pousse"
  elif [ "$distant" = "$head_sha" ]; then ok "ls-remote origin $pousse = HEAD (${head_sha:0:12})"
  else echec "ls-remote origin $pousse = ${distant:0:12}, HEAD = ${head_sha:0:12}"; fi
fi
if [ -n "$main_sha" ]; then
  main_distant="$(git -C "$racine" ls-remote origin refs/heads/main 2>/dev/null | awk '{print $1}')"
  case "$main_distant" in
    "$main_sha"*) ok "main inchangé (${main_distant:0:12})" ;;
    *) echec "main a bougé : ${main_distant:0:12}, attendu $main_sha" ;;
  esac
fi
if [ -n "$depot_gh" ]; then
  if resume="$(gh api "repos/$depot_gh/actions/runs?head_sha=$head_sha" \
      --jq '"\(.total_count) run(s) : " + ([.workflow_runs[] | "\(.name)=\(.status)/\(.conclusion // "-")"] | join(", "))' 2>&1)"; then
    case "$resume" in
      "0 run"*) avis "CI de ${head_sha:0:12} : aucun run à $(date -u +%H:%M) UTC (ne pas conclure \"absente\" avant 15 min)" ;;
      *failure*|*cancelled*|*timed_out*) echec "CI de ${head_sha:0:12} : $resume" ;;
      *in_progress*|*queued*) avis "CI de ${head_sha:0:12} : $resume" ;;
      *) ok "CI de ${head_sha:0:12} : $resume" ;;
    esac
  else
    avis "CI illisible (gh api) : ${resume:0:120}"
  fi
fi

printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"
[ "$NB_ECHECS" -eq 0 ]
