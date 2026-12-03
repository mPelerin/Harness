#!/usr/bin/env bash
# paseo-preflight.sh : contrôles avant de lancer des agents Paseo sur un ou plusieurs tickets.
# Ne modifie rien, sauf avec --avancer (git merge --ff-only de la base, sur la base propre).
# À lancer sous baptiste : sudo -n -u baptiste -H bash paseo-preflight.sh ...
#
# Usage :
#   paseo-preflight.sh --depot DOSSIER [--base preprod] [--avancer] [--sans-reseau]
#       [--verif "python3 -m unittest" --dossier-verif code]
#       [--perimetre NOM=chemin,chemin ...]   (un par ticket, au moins deux pour tester l'intersection)
#       [--modele fournisseur/modele ...]     (ex. claude/claude-opus-5-5, codex/gpt-6.2-sol)
#       [--paseo]                              (le démon répond)
#       [--demande-explicite]                  (mode autonome : l'utilisateur a demandé paseo-execution)
#
# Refuse (code 3) dans une session déléguée ou de contexte indéterminé : voir paseo-contexte.sh.
# Contrôles : contexte, dépôt et base, retard sur origin, commande de vérification trouvée (python3 et non
# python), périmètres de fichiers disjoints, démon et modèles Paseo.
#
# Codes de sortie : 0 tout est bon, 1 au moins un ECHEC, 2 usage ou paramètre invalide,
# 3 orchestration interdite dans ce contexte.

set -uo pipefail
DIR_SCRIPT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=paseo-lib.sh
. "$DIR_SCRIPT/paseo-lib.sh"
refuser_root

explicite=0; depot=""; base="preprod"; avancer=0; reseau=1; verif=""; dossier_verif=""; paseo=0
noms=(); listes=(); modeles=()

while [ $# -gt 0 ]; do
  case "$1" in
    --depot) [ $# -ge 2 ] || usage_et_sortie; depot="$2"; shift 2 ;;
    --base) [ $# -ge 2 ] || usage_et_sortie; base="$2"; shift 2 ;;
    --avancer) avancer=1; shift ;;
    --sans-reseau) reseau=0; shift ;;
    --verif) [ $# -ge 2 ] || usage_et_sortie; verif="$2"; shift 2 ;;
    --dossier-verif) [ $# -ge 2 ] || usage_et_sortie; dossier_verif="$2"; shift 2 ;;
    --perimetre)
      [ $# -ge 2 ] || usage_et_sortie
      [[ "$2" =~ ^[A-Za-z0-9_-]+=.+$ ]] || die "--perimetre attend NOM=chemin,chemin : $2"
      noms+=("${2%%=*}"); listes+=("${2#*=}"); shift 2 ;;
    --modele)
      [ $# -ge 2 ] || usage_et_sortie
      motif_modele='^[a-z0-9-]+/[]A-Za-z0-9._[-]+$'
      [[ "$2" =~ $motif_modele ]] || die "--modele attend fournisseur/modele : $2"
      modeles+=("$2"); shift 2 ;;
    --paseo) paseo=1; shift ;;
    --demande-explicite) explicite=1; shift ;;
    -h|--help) usage_et_sortie ;;
    *) die "option inconnue : $1" ;;
  esac
done

[ -n "$depot" ] || usage_et_sortie
exiger_orchestration "$explicite"
valider_dossier "--depot" "$depot"
valider_ref "--base" "$base"
[ -z "$dossier_verif" ] || valider_chemin_relatif "$dossier_verif"
[ -z "$verif" ] || valider_commande "--verif" "$verif"

# --- Dépôt et base -----------------------------------------------------------
if ! racine="$(git -C "$depot" rev-parse --show-toplevel 2>/dev/null)"; then
  echec "$depot n'est pas un dépôt git lisible par $(id -un)"
  printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"; exit 1
fi
ok "dépôt : $racine"
[ "${CONTEXTE_MODE:-}" != "autonome" ] || verifier_pas_de_concurrence

if git -C "$racine" rev-parse --verify --quiet "refs/heads/$base^{commit}" >/dev/null; then
  ok "base locale $base = $(git -C "$racine" rev-parse --short "refs/heads/$base")"
else
  echec "la branche $base n'existe pas en local"
fi

if [ "$reseau" -eq 1 ]; then
  if git -C "$racine" fetch --quiet origin "$base" 2>/dev/null; then
    distante="$(git -C "$racine" rev-parse --verify --quiet "refs/remotes/origin/$base^{commit}" || true)"
    locale="$(git -C "$racine" rev-parse --verify --quiet "refs/heads/$base^{commit}" || true)"
    if [ -z "$distante" ]; then
      echec "origin/$base introuvable"
    elif [ "$distante" = "$locale" ]; then
      ok "$base local égal à origin/$base"
    elif git -C "$racine" merge-base --is-ancestor "$locale" "$distante"; then
      retard="$(git -C "$racine" rev-list --count "$locale..$distante")"
      branche_courante="$(git -C "$racine" branch --show-current)"
      if [ "$avancer" -eq 1 ] && [ "$branche_courante" = "$base" ] \
         && [ -z "$(git -C "$racine" status --porcelain)" ]; then
        if git -C "$racine" merge --ff-only --quiet "origin/$base"; then
          ok "$base avancé de $retard commit(s) (ff-only)"
        else
          echec "ff-only a échoué"
        fi
      else
        avis "$base local en retard de $retard commit(s) : git merge --ff-only origin/$base (--avancer le fait si $base est l'arbre courant et propre)"
      fi
    elif git -C "$racine" merge-base --is-ancestor "$distante" "$locale"; then
      avancee="$(git -C "$racine" rev-list --count "$distante..$locale")"
      avis "$base local en avance de $avancee commit(s) sur origin : non poussé"
    else
      echec "$base local et origin/$base ont divergé : décision humaine"
    fi
    defaut="$(git -C "$racine" ls-remote --symref origin HEAD 2>/dev/null | sed -n 's|^ref: refs/heads/\([^[:space:]]*\)[[:space:]]*HEAD$|\1|p')"
    if [ -n "$defaut" ]; then
      if [ "$defaut" = "main" ]; then ok "branche par défaut du dépôt distant : main"
      else echec "branche par défaut du dépôt distant : $defaut (attendu : main)"; fi
    fi
  else
    echec "git fetch origin $base impossible (réseau, droits ou remote absent)"
  fi
else
  avis "réseau ignoré (--sans-reseau) : retard sur origin non contrôlé"
fi

# --- Commande de vérification -------------------------------------------------
verifier_mot() {
  local mot="$1" source="$2"
  if command -v "$mot" >/dev/null 2>&1; then ok "commande de vérification trouvée : $mot ($source)"
  else echec "commande de vérification introuvable : $mot ($source)"; fi
}

if [ -n "$verif" ]; then
  read -r -a mots <<< "$verif"
  verifier_mot "${mots[0]}" "--verif"
  if [ -n "$dossier_verif" ] && [ ! -d "$racine/$dossier_verif" ]; then
    echec "dossier de vérification absent : $dossier_verif"
  fi
fi

if [ -f "$racine/AGENTS.md" ]; then
  # Premier mot de chaque commande de la section "Commandes de vérification" (les "&&" séparent).
  while IFS= read -r ligne; do
    IFS='&' read -r -a morceaux <<< "$ligne"
    for morceau in "${morceaux[@]}"; do
      read -r -a mots <<< "$morceau"
      [ "${#mots[@]}" -gt 0 ] || continue
      [ "${mots[0]}" = "cd" ] && continue
      verifier_mot "${mots[0]}" "AGENTS.md"
    done
  done < <(awk '
    /^## Commandes de vérification/ {dedans=1; next}
    /^## / {dedans=0}
    dedans && !/^```/ && NF > 0 {print}
  ' "$racine/AGENTS.md")
else
  avis "AGENTS.md absent : commande de vérification non contrôlée"
fi

# --- Périmètres de fichiers disjoints ----------------------------------------
if [ "${#noms[@]}" -gt 0 ]; then
  declare -a tous=()
  for i in "${!noms[@]}"; do
    IFS=',' read -r -a chemins <<< "${listes[$i]}"
    for c in "${chemins[@]}"; do
      c="${c%/}"
      valider_chemin_relatif "$c"
      tous+=("${noms[$i]}|$c")
      case "$c" in
        README.md|AGENTS.md|CLAUDE.md|.github|.github/*)
          avis "${noms[$i]} touche un fichier commun ($c) : à régler avant le lancement" ;;
      esac
    done
  done
  conflits=0
  for a in "${!tous[@]}"; do
    for b in "${!tous[@]}"; do
      [ "$a" -lt "$b" ] || continue
      na="${tous[$a]%%|*}"; pa="${tous[$a]#*|}"
      nb="${tous[$b]%%|*}"; pb="${tous[$b]#*|}"
      [ "$na" != "$nb" ] || continue
      if [ "$pa" = "$pb" ] || [[ "$pa" == "$pb"/* ]] || [[ "$pb" == "$pa"/* ]]; then
        echec "périmètres qui se recouvrent : $na ($pa) et $nb ($pb)"; conflits=1
      fi
    done
  done
  [ "$conflits" -eq 0 ] && ok "périmètres disjoints : ${#noms[@]} ticket(s), ${#tous[@]} chemin(s)"
fi

# --- Paseo --------------------------------------------------------------------
if [ "$paseo" -eq 1 ] || [ "${#modeles[@]}" -gt 0 ]; then
  if ! command -v paseo >/dev/null 2>&1; then
    echec "paseo introuvable dans le PATH de $(id -un)"
  elif paseo status 2>&1 | grep -q '^localDaemon: running'; then
    ok "démon Paseo : en marche ($(paseo --version 2>/dev/null))"
    for m in "${modeles[@]}"; do
      fournisseur="${m%%/*}"; modele="${m#*/}"
      if paseo provider models "$fournisseur" 2>/dev/null | awk 'NR > 1 {print $1}' | grep -Fxq -- "$modele"; then
        ok "modèle disponible : $m"
      else
        echec "modèle absent chez $fournisseur : $modele"
      fi
    done
  else
    echec "le démon Paseo ne répond pas pour $(id -un)"
  fi
fi

printf 'RESULTAT %s ECHEC(S)\n' "$NB_ECHECS"
[ "$NB_ECHECS" -eq 0 ]
