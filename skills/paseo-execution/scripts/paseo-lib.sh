#!/usr/bin/env bash
# paseo-lib.sh : fonctions communes aux scripts paseo-*.sh. Se source, ne se lance pas.
# Aucune commande n'est construite avec du texte venu de l'extérieur : les arguments
# restent des arguments (jamais eval, jamais bash -c).

PASEO_EXEC_VERSION="0.1"

# Les scripts tournent sous le compte non root qui possède les dépôts et les worktrees :
# un git lancé en root y crée des fichiers root ou répond "dubious ownership".
refuser_root() {
  if [ "$(id -u)" -eq 0 ]; then
    echo "ECHEC refus de root : lancer sous le compte qui possède les dépôts, sudo -n -u <compte> -H bash <script> ..." >&2
    exit 2
  fi
}

# La CLI paseo est souvent installée dans ~/.local/bin. Ajoutée en fin de PATH : un PATH choisi reste prioritaire.
PATH="$PATH:$HOME/.local/bin"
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

# --- Contexte d'exécution ------------------------------------------------------------------------------
# Deux signaux natifs, sans infrastructure ajoutée :
#   1. les variables PASEO_AGENT_ID et PASEO_WORKSPACE_ID, posées par Paseo dans tout agent qu'il lance
#      (relevées dans un agent Claude et dans un agent Codex) ;
#   2. la chaîne des processus parents (/proc/<pid>/status et cmdline, premiers arguments seulement) : "Paseo Daemon"
#      au sommet d'un agent délégué, le shell de l'outil terminal d'Hermès au sommet d'une session orchestrée.
# Résultat sur la sortie standard : mode|raison. Modes :
#   orchestre    Hermès, sans agent entre lui et le script            -> orchestration permise
#   autonome     chaîne lisible jusqu'à init, ni Hermès ni Paseo      -> permise si l'utilisateur l'a activée
#                (PASEO_EXEC_AUTONOME=1 posé au lancement de la session) et sans orchestration concurrente
#   delegue      sous Paseo, ou un agent lancé par Hermès             -> interdite
#   indetermine  chaîne illisible, coupée ou trop profonde            -> interdite
# C'est un garde-fou contre l'erreur, pas contre un agent qui falsifierait son environnement.
detecter_contexte() {
  local racine="/proc" pid="$$" ppid profondeur=0 args a0 a1 a2 nom
  local vu_paseo=0 vu_hermes=0 vu_agent=0 agent_sous_hermes=0 atteint_init=0
  if [ -n "${PASEO_AGENT_ID:-}${PASEO_WORKSPACE_ID:-}" ]; then
    echo "delegue|variable PASEO_AGENT_ID ou PASEO_WORKSPACE_ID présente"; return 0
  fi
  if [ "${PASEO_EXEC_TEST:-}" = "1" ]; then   # arbre de processus fabriqué, pour les tests seulement
    racine="${PASEO_EXEC_PROC:-/proc}"; pid="${PASEO_EXEC_PID:-$$}"
  fi
  while [ "$profondeur" -lt 40 ]; do
    [ -r "$racine/$pid/status" ] || break
    ppid="$(awk '/^PPid:/ {print $2}' "$racine/$pid/status" 2>/dev/null)"
    [[ "$ppid" =~ ^[0-9]+$ ]] || break
    # Seuls les premiers arguments comptent : le texte d'une commande lancée par un shell (argument de bash -c)
    # peut citer n'importe quel mot et ne prouve rien.
    [ -r "$racine/$pid/cmdline" ] || break
    args=(); mapfile -d '' -t args < "$racine/$pid/cmdline" 2>/dev/null || break
    a0="${args[0]:-}"; a1="${args[1]:-}"; a2="${args[2]:-}"
    nom="${a0##*/}"; [ "$nom" = "node" ] && nom="${a1##*/}"
    case "$a0" in 'Paseo Daemon'*) vu_paseo=1 ;; esac
    case "$nom" in claude|codex|codex.js) vu_agent=1 ;; esac
    if [[ "$a1" == "-c" && "$a2" =~ ^source\ [^\ ]*/hermes-snap-[0-9a-f]+\.sh ]] \
       || [[ "$a0" == */.hermes/tools/python* && "$a1" == "-I" ]] || [ "${a0##*/}" = "hermes" ]; then
      vu_hermes=1; [ "$vu_agent" -eq 1 ] && agent_sous_hermes=1
    fi
    if [ "$pid" -eq 1 ] || [ "$ppid" -le 1 ]; then atteint_init=1; break; fi
    pid="$ppid"; profondeur=$((profondeur + 1))
  done
  # Chaîne incomplète ou illisible : indéterminé, avant tout autre signal.
  if [ "$atteint_init" -ne 1 ]; then echo "indetermine|chaîne de processus illisible ou incomplète"
  elif [ "$vu_paseo" -eq 1 ]; then echo "delegue|processus parent Paseo Daemon"
  elif [ "$agent_sous_hermes" -eq 1 ]; then echo "delegue|agent Claude ou Codex lancé par Hermès"
  elif [ "$vu_hermes" -eq 1 ]; then echo "orchestre|session Hermès, sans agent intermédiaire"
  elif [ "$atteint_init" -eq 1 ]; then echo "autonome|chaîne lisible jusqu'à init, sans Hermès ni Paseo"
  else echo "indetermine|chaîne de processus illisible ou incomplète"; fi
}

# Activation du mode autonome : PASEO_EXEC_AUTONOME=1, posée par l'utilisateur au lancement de sa session
# (PASEO_EXEC_AUTONOME=1 claude). Le crochet la lit dans l'environnement de la session, pas dans la commande.
autonome_active() { [ "${PASEO_EXEC_AUTONOME:-}" = "1" ]; }

# À appeler au début d'un script qui prépare un lancement d'agents. $1 = 1 si l'agent transmet la demande
# de l'utilisateur (--demande-explicite). Autonome : activation ET demande. Code 3 quand c'est interdit.
exiger_orchestration() {
  local demande="${1:-0}" r mode raison
  r="$(detecter_contexte)"; mode="${r%%|*}"; raison="${r#*|}"
  case "$mode" in
    orchestre) ok "contexte : orchestré par Hermès ($raison)" ;;
    autonome)
      if [ "$demande" -eq 1 ] && autonome_active; then ok "contexte : autonome, activé et demandé explicitement ($raison)"
      else printf 'ECHEC  contexte autonome : il faut PASEO_EXEC_AUTONOME=1 posé par l utilisateur ET --demande-explicite\n'; exit 3; fi ;;
    *) printf 'ECHEC  contexte %s : orchestration interdite (%s)\n' "$mode" "$raison"; exit 3 ;;
  esac
  CONTEXTE_MODE="$mode"
}

# Jamais deux orchestrations. Chaque agent lancé porte harness-orchestre=hermes (Hermès) ou
# harness-orchestre=autonome ; $1 = la valeur de l'orchestration EN COURS. Tout agent qui ne la porte pas
# (autre mode, sans label, autre outil) compte : initializing ou running = actif, refus ; idle et closed ne
# bloquent pas ; error, statut inconnu ou liste illisible = ambigu, refus. Les agents de l'orchestration en
# cours ne bloquent jamais : le pilote garde ses agents de dev et de revue.
verifier_pas_de_concurrence() {
  local propre="harness-orchestre=$1" tous miens etat
  command -v paseo >/dev/null 2>&1 || { echec "paseo introuvable : concurrence non contrôlable"; return; }
  if ! tous="$(paseo ls -g --json 2>/dev/null)" || ! miens="$(paseo ls -g --label "$propre" --json 2>/dev/null)" \
     || ! etat="$(jq -nr --argjson tous "$tous" --argjson miens "$miens" '
         def ids_valides:
           all(.[]; (.id | if type == "string" then test("^[^[:space:][:cntrl:]]+$") else false end))
           and ((map(.id) | unique | length) == length);
         if ($tous | type) != "array" or ($miens | type) != "array" then "illisible"
         elif ($tous | ids_valides | not) or ($miens | ids_valides | not)
              or (([$miens[].id] - [$tous[].id]) | length > 0) then "ids_ambigus"
         else [$miens[].id] as $ids | [$tous[] | select(.id as $i | ($ids | index($i)) == null)] as $autres
           | if any($autres[]; (.status | IN("initializing", "running", "idle", "closed")) | not) then "ambigu"
             else [$autres[] | select(.status == "initializing" or .status == "running")] | length | tostring end
         end' 2>/dev/null)"; then
    etat="illisible"
  fi
  case "$etat" in
    0) ok "aucun agent actif hors de l'orchestration $propre" ;;
    ids_ambigus) echec "identifiant d’agent absent ou ambigu : concurrence non contrôlable, refus" ;;
    ambigu) echec "état ambigu (statut error ou inconnu) d'un agent hors de l'orchestration $propre : refus, décision humaine" ;;
    ''|illisible|*[!0-9]*) echec "liste des agents Paseo illisible : concurrence non contrôlable" ;;
    *) echec "$etat agent(s) actif(s) (initializing ou running) hors de l'orchestration $propre : pas de concurrence" ;;
  esac
}
