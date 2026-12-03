#!/usr/bin/env bash
# paseo-combine.sh : prouve que des branches de tickets se combinent, sans toucher au dépôt réel.
# Clone jetable (mktemp -d, conservé, jamais supprimé ici), AUCUN commit (le hook de commit du poste
# refuse les adresses e-mail non autorisées, même dans un clone), pas de rm -rf, pas de config git globale.
# À lancer sous le compte non root qui possède le dépôt : sudo -n -u <compte> -H bash paseo-combine.sh ...
#
# Usage :
#   paseo-combine.sh --depot DOSSIER --base preprod --branche A --branche B [--branche C ...]
#       [--verif "python3 -m unittest" --dossier-verif code]
#       [--dans DOSSIER_PARENT]              (le clone jetable y est créé ; $TMPDIR ou /tmp par défaut)
#       [--demande-explicite]                (mode autonome : l'utilisateur a demandé paseo-execution)
#
# Contrôles : conflit deux à deux (git merge-tree), fusion de toutes les branches sans commit puis tests,
# fusion en squash l'une après l'autre puis tests, dépôt réel inchangé (références et git status).
# Un essai d'intégration entre fonctions des tickets reste à écrire à la main dans le clone conservé.
#
# Codes de sortie : 0 tout est bon, 1 au moins un ECHEC, 2 usage ou paramètre invalide,
# 3 orchestration interdite dans ce contexte (session déléguée ou indéterminée).

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=paseo-lib.sh
. "$DIR_SCRIPT/paseo-lib.sh"
refuser_root

explicite=0; depot=""; base=""; verif=""; dossier_verif=""; parent="${TMPDIR:-/tmp}"; branches=()

while [ $# -gt 0 ]; do
  case "$1" in
    --depot) [ $# -ge 2 ] || usage_et_sortie; depot="$2"; shift 2 ;;
    --base) [ $# -ge 2 ] || usage_et_sortie; base="$2"; shift 2 ;;
    --branche) [ $# -ge 2 ] || usage_et_sortie; branches+=("$2"); shift 2 ;;
    --verif) [ $# -ge 2 ] || usage_et_sortie; verif="$2"; shift 2 ;;
    --dossier-verif) [ $# -ge 2 ] || usage_et_sortie; dossier_verif="$2"; shift 2 ;;
    --dans) [ $# -ge 2 ] || usage_et_sortie; parent="$2"; shift 2 ;;
    --demande-explicite) explicite=1; shift ;;
    -h|--help) usage_et_sortie ;;
    *) die "option inconnue : $1" ;;
  esac
done

[ -n "$depot" ] && [ -n "$base" ] || usage_et_sortie
exiger_orchestration "$explicite"
[ "${#branches[@]}" -ge 2 ] || die "au moins deux --branche sont nécessaires"
valider_dossier "--depot" "$depot"
valider_dossier "--dans" "$parent"
valider_ref "--base" "$base"
for b in "${branches[@]}"; do valider_ref "--branche" "$b"; done
[ -z "$dossier_verif" ] || valider_chemin_relatif "$dossier_verif"
[ -z "$verif" ] || valider_commande "--verif" "$verif"

racine="$(git -C "$depot" rev-parse --show-toplevel 2>/dev/null)" || die "$depot n'est pas un dépôt git lisible par $(id -un)"
for r in "$base" "${branches[@]}"; do
  git -C "$racine" rev-parse --verify --quiet "refs/heads/$r^{commit}" >/dev/null \
    || die "branche locale introuvable dans le dépôt : $r"
done

instantane() { printf '%s\n%s\n' "$(git -C "$racine" for-each-ref | sha256sum | cut -c1-16)" "$(git -C "$racine" status --porcelain | sha256sum | cut -c1-16)"; }
avant="$(instantane)"

tmp="$(mktemp -d "$parent/paseo-combine.XXXXXX")" || die "mktemp a échoué dans $parent"
clone="$tmp/depot"
git clone --quiet --no-hardlinks -- "$racine" "$clone" 2>/dev/null || die "clone jetable impossible"
ok "clone jetable (conservé) : $clone"

g() { git -C "$clone" "$@"; }
tests() {
  local etiquette="$1" cible="$clone"
  [ -z "$verif" ] || {
    [ -z "$dossier_verif" ] || cible="$clone/$dossier_verif"
    local sortie code derniere
    sortie="$(lancer_commande "$cible" "$verif" 2>&1)"; code=$?
    derniere="$(printf '%s\n' "$sortie" | awk 'NF {l=$0} END {print l}')"
    if [ "$code" -eq 0 ]; then ok "$etiquette : tests code 0, \"$derniere\""
    else echec "$etiquette : tests code $code, \"$derniere\""; fi
  }
}

# --- Conflits deux à deux ----------------------------------------------------------------
g checkout --quiet --detach "origin/$base" || die "base introuvable dans le clone"
conflit=0
for i in "${!branches[@]}"; do
  for j in "${!branches[@]}"; do
    [ "$i" -lt "$j" ] || continue
    if g merge-tree --write-tree "origin/${branches[$i]}" "origin/${branches[$j]}" >/dev/null 2>&1; then
      ok "merge-tree ${branches[$i]} + ${branches[$j]} : sans conflit"
    else
      echec "merge-tree ${branches[$i]} + ${branches[$j]} : conflit"; conflit=1
    fi
  done
done

# --- Fusion de toutes les branches, sans commit ---------------------------------------------
if [ "$conflit" -eq 0 ]; then
  refs=(); for b in "${branches[@]}"; do refs+=("origin/$b"); done
  if g merge --no-commit --no-ff --quiet "${refs[@]}" >/dev/null 2>&1; then
    ok "fusion de ${#branches[@]} branches sans commit : réussie"
    tests "fusion"
  else
    echec "fusion de ${#branches[@]} branches : refusée par git"
  fi
  g merge --abort >/dev/null 2>&1 || true
  g reset --hard --quiet "origin/$base"

  # --- Fusion en squash, l'une après l'autre ----------------------------------------------------
  squash_ok=1
  for b in "${branches[@]}"; do
    g merge --squash --quiet "origin/$b" >/dev/null 2>&1 || { echec "squash de $b refusé par git"; squash_ok=0; break; }
  done
  if [ "$squash_ok" -eq 1 ]; then
    ok "squash successif de ${#branches[@]} branches : réussi"
    tests "squash"
  fi
  g reset --hard --quiet "origin/$base"
fi

# --- Dépôt réel inchangé ---------------------------------------------------------------------------
apres="$(instantane)"
if [ "$avant" = "$apres" ]; then ok "dépôt réel inchangé (références et git status)"
else echec "le dépôt réel a changé pendant le contrôle"; fi

printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"
[ "$NB_ECHECS" -eq 0 ]
