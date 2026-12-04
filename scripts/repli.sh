#!/usr/bin/env bash
# repli.sh : annule la dernière installation du harness, d'après son journal.
#
# Ce qu'il fait, du dernier changement au premier :
#   - retire les liens que l'installation a créés ;
#   - remet en place ce qu'elle avait mis de côté ;
#   - rend aux règles générées leur contenu précédent.
#
# Ce qu'il garantit :
#   - il vérifie tout avant de commencer : si quelque chose a changé depuis, il ne touche à rien ;
#   - il n'écrase aucun fichier arrivé après l'installation ;
#   - relancé, il annule l'installation d'avant, puis répond "Rien à annuler".
#
# Usage : bash scripts/repli.sh [--essai] [--prefixe <dossier>]
#   Sans --prefixe : PREFIXE_INSTALL de harness.conf, sinon votre dossier personnel.

set -euo pipefail

aide() { echo "Usage : bash scripts/repli.sh [--essai] [--prefixe <dossier>]"; }

ESSAI=0
PREFIXE=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --essai) ESSAI=1 ;;
    --prefixe)
      [ "$#" -ge 2 ] && [ -n "$2" ] || { echo "Option --prefixe sans dossier." >&2; exit 2; }
      PREFIXE="$2"; shift ;;
    -h|--aide) aide; exit 0 ;;
    *) echo "Option inconnue : $1" >&2; aide >&2; exit 2 ;;
  esac
  shift
done

if [ "$(id -u)" -eq 0 ]; then
  echo "Arrêt : ne lancez pas ce script avec sudo ni en root." >&2
  exit 1
fi

if [ -z "$PREFIXE" ] && [ -f "$HOME/.config/harness/harness.conf" ]; then
  PREFIXE="$(sed -n 's/^PREFIXE_INSTALL=//p' "$HOME/.config/harness/harness.conf" | tail -n 1 | sed 's/[[:space:]]*$//; s/^"\(.*\)"$/\1/')"
  PREFIXE="${PREFIXE/#\~/$HOME}"
fi
if [ -n "$PREFIXE" ]; then
  PREFIXE="$(realpath -m -- "$PREFIXE")"
  ETAT="$PREFIXE/.local/state/harness"
else
  ETAT="${XDG_STATE_HOME:-$HOME/.local/state}/harness"
fi

arreter() {
  echo "  [bloqué] $*" >&2
  echo "Repli impossible sans risque : rien n'a été modifié." >&2
  exit 1
}

# En préfixe, le dossier qui porte un élément doit être là, à sa vraie place : ni déplacé,
# ni remplacé par un lien. Sinon, retirer "cet élément" toucherait autre chose.
# Dans votre dossier personnel, un dossier relié ailleurs est un réglage permis.
a_sa_place() {
  local parent
  [ -n "$PREFIXE" ] || return 0
  parent="$(dirname -- "$1")"
  case "$parent/" in "$PREFIXE"/*) ;; *) return 1 ;; esac
  [ -d "$parent" ] && [ "$(realpath -e -- "$parent")" = "$parent" ]
}

if [ -n "$PREFIXE" ]; then
  # Un journal atteint par un lien, ou disparu d'un préfixe installé, ne vaut pas "rien à annuler".
  for sous in .local .local/state .local/state/harness .local/state/harness/installations; do
    [ ! -L "$PREFIXE/$sous" ] || arreter "$PREFIXE/$sous est devenu un lien"
  done
  if [ -L "$PREFIXE/.claude/CLAUDE.md" ] && [ ! -d "$ETAT/installations" ]; then
    arreter "le dossier des journaux a disparu : $ETAT/installations"
  fi
fi

shopt -s nullglob
journaux=("$ETAT"/installations/*.journal)
if [ "${#journaux[@]}" -eq 0 ]; then
  echo "Rien à annuler : aucun journal d'installation dans $ETAT/installations."
  exit 0
fi
JOURNAL="${journaux[-1]}"   # les noms sont horodatés : le dernier est le plus récent
echo "Journal : $JOURNAL"
[ "$ESSAI" -eq 1 ] && echo "MODE ESSAI : rien ne sera modifié."

mapfile -t lignes < "$JOURNAL"

# Vrai si "chemin" avait été mis de côté et a déjà retrouvé sa place.
deja_rendu() {
  local ligne op a b
  for ligne in "${lignes[@]}"; do
    IFS=$'\t' read -r op a b <<< "$ligne"
    if [ "$op" = sauvegarde ] && [ "$a" = "$1" ] && [ ! -e "$b" ] && [ ! -L "$b" ]; then return 0; fi
  done
  return 1
}

# Vrai si "chemin" porte un lien que ce repli va retirer.
lien_a_retirer() {
  local ligne op a b
  for ligne in "${lignes[@]}"; do
    IFS=$'\t' read -r op a b <<< "$ligne"
    if [ "$op" = lien ] && [ "$a" = "$1" ] && [ -L "$a" ] && [ "$(readlink -- "$a")" = "$b" ]; then return 0; fi
  done
  return 1
}

# Journal de la version 07a26d3 : pas d'empreinte. Les règles restent admises si elles portent
# l'en-tête de l'installeur et ne sont pas plus récentes que le journal, écrit après elles.
# shortcut: une retouche qui garde l'en-tête avec une date ancienne passe ; seule l'empreinte la voit.
intact_sans_empreinte() {
  local premiere=""
  [ -f "$1" ] && [ ! "$1" -nt "$JOURNAL" ] || return 1
  IFS= read -r premiere < "$1" || return 1
  case "$premiere" in "<!-- Fichier généré par installer.sh du harness."*) return 0 ;; esac
  return 1
}

# ---------------------------------------------------------------- Vérification, sans rien changer
obstacles=0
obstacle() { echo "  [bloqué] $*" >&2; obstacles=$((obstacles + 1)); }

for ligne in "${lignes[@]}"; do
  IFS=$'\t' read -r op a b empreinte <<< "$ligne"
  elements=("$a")
  if [ "$op" = sauvegarde ] || { [ "$op" = genere ] && [ "$b" != "-" ]; }; then elements+=("$b"); fi
  deplace=""
  for element in "${elements[@]}"; do
    a_sa_place "$element" || deplace="$element"
  done
  if [ -n "$deplace" ]; then
    obstacle "$deplace : son dossier a été déplacé, remplacé par un lien, ou sort du préfixe"
    continue
  fi
  case "$op" in
    lien)
      if [ -L "$a" ] && [ "$(readlink -- "$a")" = "$b" ]; then :
      elif [ ! -e "$a" ] && [ ! -L "$a" ]; then :
      elif deja_rendu "$a"; then :
      else obstacle "$a a changé depuis l'installation"; fi ;;
    sauvegarde)
      if [ -e "$b" ] || [ -L "$b" ]; then
        if { [ -e "$a" ] || [ -L "$a" ]; } && ! lien_a_retirer "$a"; then
          obstacle "$a a changé depuis l'installation : $b ne peut pas reprendre sa place"
        fi
      elif [ ! -e "$a" ] && [ ! -L "$a" ]; then
        obstacle "sauvegarde introuvable : $b"
      fi ;;
    genere)
      # Admis : le contenu écrit par l'installation, ou celui d'avant si un repli l'a déjà rendu.
      if [ "$b" != "-" ] && [ ! -f "$b" ]; then obstacle "version précédente introuvable : $b"
      elif [ -L "$a" ]; then obstacle "$a a changé depuis l'installation : c'est devenu un lien"
      elif [ -f "$a" ] && [ "$(sha256sum < "$a")" = "$empreinte" ]; then :
      elif [ -z "$empreinte" ] && intact_sans_empreinte "$a"; then :
      elif [ "$b" = "-" ] && [ ! -e "$a" ]; then :
      elif [ "$b" != "-" ] && cmp -s -- "$a" "$b"; then :
      else obstacle "$a a changé depuis l'installation"; fi ;;
    *) obstacle "ligne de journal illisible" ;;
  esac
done
if [ "$obstacles" -gt 0 ]; then
  echo "Repli impossible sans risque : rien n'a été modifié. Réglez les points ci-dessus, puis relancez." >&2
  exit 1
fi

# ---------------------------------------------------------------- Repli, du dernier changement au premier
faire() {
  if [ "$ESSAI" -eq 1 ]; then
    echo "  [essai] $1"
  else
    echo "  $1"
    shift
    "$@"
  fi
}

for ((i = ${#lignes[@]} - 1; i >= 0; i--)); do
  IFS=$'\t' read -r op a b _ <<< "${lignes[i]}"
  case "$op" in
    lien)
      if [ -L "$a" ] && [ "$(readlink -- "$a")" = "$b" ]; then faire "retirer le lien $a" unlink -- "$a"; fi ;;
    sauvegarde)
      if [ -e "$b" ] || [ -L "$b" ]; then faire "remettre $a" mv -n -- "$b" "$a"; fi ;;
    genere)
      if [ "$b" = "-" ]; then
        faire "retirer les règles générées $a" rm -f -- "$a"
      else
        faire "rendre à $a son contenu précédent" cp -p -- "$b" "$a"
      fi ;;
  esac
done

if [ "$ESSAI" -eq 1 ]; then
  echo "C'était un essai. Relancez sans --essai pour revenir en arrière."
else
  mv -- "$JOURNAL" "${JOURNAL%.journal}.annule"
  echo "Repli terminé. Fermez puis rouvrez vos agents."
fi
