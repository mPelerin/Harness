#!/usr/bin/env bash
# paseo-verifier.sh : les contrôles du pilote sur un worktree, à lancer après un agent. Ne modifie rien.
# On ne se fie pas au compte rendu de l'agent : on relance, on compte, on compare.
# À lancer sous le compte non root qui possède le worktree : sudo -n -u <compte> -H bash paseo-verifier.sh ...
#
# Usage :
#   paseo-verifier.sh --worktree DOSSIER --base preprod
#       [--commits 1]                         (nombre attendu de commits depuis la base, 1 par défaut)
#       [--sha SHA]                           (le HEAD doit commencer par ce SHA : revue sans changement)
#       [--verif "python3 -m unittest" --dossier-verif code]
#       [--autorises chemin,chemin]           (fichiers ou dossiers que le ticket a le droit de toucher)
#       [--pousse BRANCHE]                    (origin doit porter BRANCHE au même SHA que HEAD)
#       [--depot-gh compte/depot]             (contrôles de CI du SHA exact et contrôles requis de la base, gh api)
#       [--main-sha SHA]                      (origin/main ne doit pas avoir bougé)
#
# Après une revue : --sha <SHA relu> sans --commits prouve que l'auditeur n'a rien modifié
# (HEAD identique, arbre propre).
#
# Lignes : OK, AVIS, ECHEC (défaut constaté) et INCOMPLET (rien de prouvé : CI absente, en attente, neutre,
# ignorée, annulée, périmée, illisible...). Seul un RESULTAT 0 prouve le succès.
# Codes de sortie : 0 tout est bon, 1 au moins un ECHEC ou INCOMPLET, 2 usage ou paramètre invalide.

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
permis=()
if [ -n "$autorises" ]; then
  IFS=',' read -r -a permis <<< "$autorises"
  for p in "${permis[@]}"; do valider_chemin_relatif "$p"; done
fi
incomplet() { printf 'INCOMPLET %s\n' "$*"; NB_ECHECS=$((NB_ECHECS + 1)); }
# Après une revue, --sha seul : pas de comptage de commits.
[ -z "$sha" ] || [ "$commits_donnes" -eq 1 ] || commits=-1

if ! racine="$(git -C "$wt" rev-parse --show-toplevel 2>/dev/null)"; then
  echec "$wt n'est pas un dépôt git lisible par $(id -un)"
  printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"; exit 1
fi
if ! head_sha="$(git -C "$racine" rev-parse --verify HEAD 2>/dev/null)"; then
  echec "HEAD illisible dans $racine"; printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"; exit 1
fi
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
controler_arbre() {   # $1 : préfixe du message
  local etat
  if ! etat="$(git -C "$racine" status --porcelain)"; then echec "${1}git status impossible"
  elif [ -z "$etat" ]; then ok "${1}git status vide"
  else echec "${1}arbre non propre : $(printf '%s' "$etat" | head -n 5 | tr '\n' ';')"; fi
}
controler_arbre ""

# --- Commits -------------------------------------------------------------------
if [ "$commits" -ge 0 ]; then
  if ! n="$(git -C "$racine" rev-list --count "$base_ref..HEAD")"; then echec "rev-list $base..HEAD impossible"
  elif [ "$n" -eq "$commits" ]; then ok "rev-list $base..HEAD = $n commit(s)"
  else echec "rev-list $base..HEAD = $n commit(s), attendu $commits"; fi
fi
if ! messages="$(git -C "$racine" log --format=%B "$base_ref..HEAD")"; then
  echec "git log $base..HEAD impossible"
elif printf '%s\n' "$messages" | grep -Eiq '\b(close[sd]?|fix(e[sd])?|resolve[sd]?)[[:space:]]+#[0-9]+'; then
  echec "un message de commit contient Closes/Fixes/Resolves #N"
else
  ok "aucun Closes/Fixes/Resolves dans les messages"
fi

# --- Fichiers touchés -------------------------------------------------------------
# --no-renames : un fichier renommé compte sous son ancien ET son nouveau nom. -z : noms bruts, accents
# compris, jamais cités ni échappés par Git.
lire_perimetre() {
  local -n chemins=$1
  local fd pid
  exec {fd}< <(git -C "$racine" diff -z --no-renames --name-only "$base_ref...HEAD") || return 1
  pid=$!
  local lecture=0
  mapfile -d '' -t chemins <&"$fd" || lecture=1
  exec {fd}<&-
  wait "$pid" && [ "$lecture" -eq 0 ]
}
references() { git -C "$racine" for-each-ref --format='%(refname) %(objectname)'; }
touches=()
if ! lire_perimetre touches; then
  echec "git diff $base...HEAD impossible : périmètre non contrôlé"
elif [ "${#touches[@]}" -gt 0 ]; then
  ok "fichiers touchés (${#touches[@]}) : $(printf '%q ' "${touches[@]}")"
fi
if [ "${#permis[@]}" -gt 0 ]; then
  hors=0
  for f in "${touches[@]}"; do
    admis=0
    for p in "${permis[@]}"; do
      p="${p%/}"
      if [ "$f" = "$p" ] || [[ "$f" == "$p"/* ]]; then admis=1; break; fi
    done
    [ "$admis" -eq 1 ] || { echec "fichier hors périmètre : $f"; hors=1; }
  done
  [ "$hors" -eq 0 ] && ok "tous les fichiers touchés sont dans le périmètre"
fi

# --- Tests, relancés par le pilote ---------------------------------------------------
if [ -n "$verif" ]; then
  refs_avant="$(references)" || echec "références illisibles avant les tests"
  cible="$racine"; [ -z "$dossier_verif" ] || cible="$racine/$dossier_verif"
  if [ -d "$cible" ]; then
    sortie="$(lancer_commande "$cible" "$verif" 2>&1)"; code=$?
    derniere="$(printf '%s\n' "$sortie" | awk 'NF {l=$0} END {print l}')"
    if [ "$code" -eq 0 ]; then ok "tests : code 0, dernière ligne \"$derniere\""
    else echec "tests : code $code, dernière ligne \"$derniere\""; fi
    # Les tests ne doivent rien changer : HEAD et arbre (donc périmètre) recontrôlés après eux.
    apres="$(git -C "$racine" rev-parse --verify HEAD 2>/dev/null)"
    [ "$apres" = "$head_sha" ] || echec "après les tests : HEAD ${apres:0:12} différent de ${head_sha:0:12}"
    controler_arbre "après les tests : "
    # Base, branches, références distantes et périmètre : rien ne doit avoir bougé.
    if ! refs_apres="$(references)" || [ "$refs_apres" != "$refs_avant" ]; then
      echec "après les tests : références modifiées ou illisibles (base, branches) : verdict de périmètre caduc"
    fi
    touches_apres=()
    if ! lire_perimetre touches_apres || [ "${#touches_apres[@]}" -ne "${#touches[@]}" ] \
       || [ "$(printf '%q ' "${touches_apres[@]}")" != "$(printf '%q ' "${touches[@]}")" ]; then
      echec "après les tests : périmètre recalculé différent ou illisible"
    fi
  else
    echec "dossier de vérification absent : ${dossier_verif:-.}"
  fi
else
  avis "tests non lancés (--verif absent) : rien n'est prouvé sur les tests"
fi

# --- Ce qui est sur GitHub ------------------------------------------------------------
if [ -n "$pousse" ]; then
  if ! distant="$(git -C "$racine" ls-remote origin "refs/heads/$pousse" 2>/dev/null | awk '{print $1}')"; then
    echec "ls-remote origin $pousse impossible"
  elif [ -z "$distant" ]; then echec "origin ne porte pas la branche $pousse"
  elif [ "$distant" = "$head_sha" ]; then ok "ls-remote origin $pousse = HEAD (${head_sha:0:12})"
  else echec "ls-remote origin $pousse = ${distant:0:12}, HEAD = ${head_sha:0:12}"; fi
fi
if [ -n "$main_sha" ]; then
  main_distant="$(git -C "$racine" ls-remote origin refs/heads/main 2>/dev/null | awk '{print $1}')" || main_distant=""
  case "${main_distant:-illisible}" in
    "$main_sha"*) ok "main inchangé (${main_distant:0:12})" ;;
    *) echec "main a bougé : ${main_distant:0:12}, attendu $main_sha" ;;
  esac
fi
if [ -n "$depot_gh" ]; then
  # Contrôles du SHA exact (check-runs : chaque job d'Actions et chaque application). Vert = tous
  # "completed/success". Échec = failure, timed_out, startup_failure. Tout le reste = INCOMPLET.
  # shortcut: une seule page de 100 contrôles ; au-delà (total_count plus grand) = INCOMPLET, paginer si ça arrive.
  if ! json="$(gh api "repos/$depot_gh/commits/$head_sha/check-runs?per_page=100" 2>/dev/null)" \
     || ! runs="$(printf '%s' "$json" | jq -r '.check_runs[] | "\(.name)\t\(.status)\t\(.conclusion // "-")\t\(.app.id // "-")"' 2>/dev/null)"; then
    incomplet "CI de ${head_sha:0:12} illisible (gh api ou réponse inattendue) : rien n'est prouvé"
  elif printf '%s\n' "$runs" | awk -F'\t' '$3 ~ /^(failure|timed_out|startup_failure)$/ {e = 1} END {exit !e}'; then
    echec "CI de ${head_sha:0:12} : $(printf '%s\n' "$runs" | awk -F'\t' '{printf "%s%s=%s/%s", NR > 1 ? ", " : "", $1, $2, $3}')"
  elif ! printf '%s' "$json" | jq -e '(.total_count | type) == "number" and .total_count == (.check_runs | length)' >/dev/null 2>&1; then
    incomplet "CI de ${head_sha:0:12} : liste partielle (total_count différent du nombre reçu), rien n'est prouvé"
  elif [ -z "$runs" ]; then
    incomplet "CI de ${head_sha:0:12} : aucun contrôle à $(date -u +%H:%M) UTC (ne pas conclure \"absente\" avant 15 min)"
  else
    resume="$(printf '%s\n' "$runs" | awk -F'\t' '{printf "%s%s=%s/%s", NR > 1 ? ", " : "", $1, $2, $3}')"
    if printf '%s\n' "$runs" | awk -F'\t' '$2 != "completed" || $3 != "success" {e = 1} END {exit !e}'; then
      incomplet "CI de ${head_sha:0:12} non verte : $resume"
    else
      ok "CI de ${head_sha:0:12} : $resume"
    fi
    # Contrôles requis par les règles de la base : chacun présent et vert sur ce SHA.
    if ! regles="$(gh api "repos/$depot_gh/rules/branches/$base" 2>/dev/null)" \
       || ! requis="$(printf '%s' "$regles" | jq -r '[.[] | select(.type == "required_status_checks") | .parameters.required_status_checks[] | "\(.context)\t\(.integration_id // "-")"] | unique | .[]' 2>/dev/null)"; then
      incomplet "contrôles requis de $base illisibles (gh api rules) : non vérifiés"
    elif [ -z "$requis" ]; then
      incomplet "aucun contrôle requis lisible pour $base (règles vides ; protection de branche classique non lue) : rien n'est prouvé"
    else
      # Un contrôle requis lié à une application (integration_id) ne compte que s'il vient de cette application.
      manquants="$(printf '%s\n' "$requis" | while IFS=$'\t' read -r c app; do
        printf '%s\n' "$runs" | awk -F'\t' -v c="$c" -v app="$app" \
          '$1 == c && $2 == "completed" && $3 == "success" && (app == "-" || $4 == app) {t = 1} END {exit !t}' || printf '%s ' "$c"
      done)"
      if [ -z "$manquants" ]; then ok "contrôles requis présents et verts : $(printf '%s\n' "$requis" | cut -f1 | tr '\n' ' ')"
      else incomplet "contrôles requis absents ou non verts sur ${head_sha:0:12} : $manquants"; fi
    fi
  fi
fi

printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"
[ "$NB_ECHECS" -eq 0 ]
