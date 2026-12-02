#!/usr/bin/env bash
# paseo-lib.sh : fonctions communes aux scripts paseo-*.sh. Se source, ne se lance pas.
# Aucune commande n'est construite avec du texte venu de l'extérieur : les arguments
# restent des arguments (jamais eval, jamais bash -c).

PASEO_EXEC_VERSION="0.1"

# Les scripts tournent sous baptiste : ses dépôts et ses worktrees lui appartiennent,
# un git lancé en root y crée des fichiers root ou répond "dubious ownership".
refuser_root() {
  if [ "$(id -u)" -eq 0 ]; then
    echo "ECHEC lancer sous baptiste : sudo -n -u baptiste -H bash <script> ..." >&2
    exit 2
  fi
}

# La CLI paseo vit dans le home de baptiste.
PATH="$HOME/.local/bin:$PATH"
export PATH

usage_et_sortie() { sed -n '2,/^$/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }

ok()    { printf 'OK     %s\n' "$*"; }
avis()  { printf 'AVIS   %s\n' "$*"; }
echec() { printf 'ECHEC  %s\n' "$*"; NB_ECHECS=$((NB_ECHECS + 1)); }
NB_ECHECS=0

die() { printf 'ECHEC  %s\n' "$*" >&2; exit 2; }

# Chemin absolu, sans retour à la ligne, qui existe et est un dossier.
valider_dossier() {
  local nom="$1" valeur="$2"
  case "$valeur" in
    /*) ;;
    *) die "$nom doit être un chemin absolu" ;;
  esac
  case "$valeur" in
    *$'\n'*|*$'\r'*) die "$nom contient un retour à la ligne" ;;
  esac
  [ -d "$valeur" ] || die "$nom n'est pas un dossier : $valeur"
}

# Nom de branche ou de référence : accepté par git, ne commence pas par un tiret.
valider_ref() {
  local nom="$1" valeur="$2"
  case "$valeur" in
    ''|-*) die "$nom invalide : $valeur" ;;
  esac
  git check-ref-format --branch "$valeur" >/dev/null 2>&1 || die "$nom invalide : $valeur"
}

valider_sha() {
  local nom="$1" valeur="$2"
  [[ "$valeur" =~ ^[0-9a-f]{7,40}$ ]] || die "$nom doit être un SHA hexadécimal : $valeur"
}

# Dépôt GitHub compte/dépôt.
valider_depot_gh() {
  [[ "$2" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "$1 doit s'écrire compte/depot : $2"
}

# Chemin relatif d'un périmètre : ni absolu, ni "..", ni tiret initial, ni caractère de contrôle.
valider_chemin_relatif() {
  local p="$1"
  case "$p" in
    ''|/*|-*|..|../*|*/..|*/../*|*$'\n'*|*$'\r'*) die "chemin de périmètre invalide : $p" ;;
  esac
}

# Une commande de vérification est un texte découpé en mots, jamais passé à un shell.
# Un texte avec && ; | > < $ ` ou un retour à la ligne est refusé : utiliser --dossier-verif.
# À appeler dès la lecture des arguments : die dans un $(...) ne sortirait que du sous-shell.
valider_commande() {
  local nom="$1" texte="$2" mots
  case "$texte" in
    *'&&'*|*';'*|*'|'*|*'>'*|*'<'*|*'$'*|*'`'*|*$'\n'*)
      die "$nom trop complexe (pas de shell) : utiliser --dossier-verif" ;;
  esac
  read -r -a mots <<< "$texte"
  [ "${#mots[@]}" -gt 0 ] || die "$nom vide"
}

# Lance une commande déjà validée, dans un dossier, avec PYTHONDONTWRITEBYTECODE=1.
lancer_commande() {
  local dossier="$1" texte="$2" mots
  read -r -a mots <<< "$texte"
  (cd "$dossier" && PYTHONDONTWRITEBYTECODE=1 "${mots[@]}")
}
