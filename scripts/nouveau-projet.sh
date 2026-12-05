#!/usr/bin/env bash
# nouveau-projet.sh : crée un projet à partir du gabarit du harness, avec la technologie choisie.
#
# Aucune technologie n'est imposée. Le profil est celui de --profil, sinon celui de la note du
# projet, sinon PROFIL_TECHNO_DEFAUT de harness.conf. Sans aucun des trois, la commande ouvre la
# mémoire du projet et laisse le choix au cadrage.
#
# Ce qu'il fait, depuis la racine du vault des projets (le dossier qui contient _Méthode/) :
#   - il crée la mémoire du projet, <nom>/ (notes du vault), avec scripts/vault/vault_projets.py ;
#   - il enregistre la qualification dans la note (scripts/niveaux.py qualifier) ;
#   - autre:NOM : il pose les questions du profil neutre et s'arrête là ;
#   - nextjs : il crée l'appli dans <nom>/code avec le générateur officiel (version fixée), pose le
#     socle et le profil, installe Prettier, Vitest et Lefthook, fait le premier commit et vérifie ;
#   - autre profil : il pose le socle et le profil, fait le premier commit et vérifie.
#
# Ce qu'il garantit :
#   - il ne touche à rien en dehors du dossier <nom>/ ;
#   - relancé sur un projet déjà créé, il répond "Déjà à jour" et ne modifie rien ;
#   - il ne remplace jamais une valeur déjà écrite dans la note ;
#   - il s'arrête si <nom>/code existe sans premier commit ; des notes déjà présentes sont gardées.
#
# Usage : nouveau-projet <nom> [--profil ID] [--niveau N] [--risque ID]... [--mobile M] [--incubation]
#   exemple : nouveau-projet mon-appli --profil nextjs

set -euo pipefail

# Versions fixées. Pour les faire évoluer : changer ici, tester sur un projet d'essai.
V_NEXT="16.4.6"
V_PRETTIER="3.10.1"
V_VITEST="5.1.0"
V_LEFTHOOK="2.2.2"
V_NODE="24"   # même version majeure que .nvmrc et que Node sur le PC

aide() {
  echo "Usage : nouveau-projet <nom> [--profil ID] [--niveau N] [--risque ID]... [--mobile M] [--incubation]"
  echo "  Le nom s'écrit en minuscules, chiffres et tirets. Exemple : mon-appli --profil nextjs"
}

NOM=""
PROFIL_ID=""
DEMANDE=0            # au moins une option de choix donnée à la main
TECHNO_DEMANDEE=()
QUALIF=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    -h|--aide) aide; exit 2 ;;
    --profil|--niveau|--risque|--mobile)
      [ "$#" -ge 2 ] || { echo "Option $1 sans valeur." >&2; exit 2; }
      if [ "$1" = "--profil" ]; then
        PROFIL_ID="$2"
        TECHNO_DEMANDEE=(--techno "$2")
      else
        QUALIF+=("$1" "$2")
      fi
      DEMANDE=1; shift ;;
    --incubation) QUALIF+=(--incubation true); DEMANDE=1 ;;
    -*) echo "Option inconnue : $1" >&2; aide >&2; exit 2 ;;
    *) [ -z "$NOM" ] || { aide >&2; exit 2; }; NOM="$1" ;;
  esac
  shift
done

if [ -z "$NOM" ]; then
  aide
  exit 2
fi
if ! printf '%s' "$NOM" | grep -Eq '^[a-z0-9][a-z0-9-]*$'; then
  echo "Arrêt : nom refusé. Minuscules, chiffres et tirets seulement. Exemple : mon-appli" >&2
  exit 2
fi
if [ "$(id -u)" -eq 0 ]; then
  echo "Arrêt : ne lancez pas ce script avec sudo ni en root." >&2
  exit 1
fi
for outil in git python3; do
  command -v "$outil" >/dev/null || { echo "Arrêt : $outil est introuvable." >&2; exit 1; }
done

# Emplacement du dépôt harness : le dossier parent de scripts/ (le lien symbolique est suivi).
DOSSIER_SCRIPT="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd -P)"
DEPOT="$(cd -- "$DOSSIER_SCRIPT/.." && pwd -P)"
SOCLE="$DEPOT/template-projet"

niveaux() { python3 "$DEPOT/scripts/niveaux.py" "$@"; }
profils() { python3 "$DEPOT/scripts/profils.py" "$@"; }

if [ ! -d "$PWD/_Méthode" ]; then
  echo "Arrêt : lancez ce script depuis la racine du vault des projets (le dossier qui contient _Méthode/)." >&2
  exit 1
fi
PROJET="$PWD/$NOM"
CIBLE="$PROJET/code"

# ---------------------------------------------------------------- Projet déjà créé
if [ -e "$CIBLE" ]; then
  if [ -d "$PROJET/.git" ] && git -C "$PROJET" rev-parse -q --verify HEAD >/dev/null \
     && [ -n "$(find "$CIBLE" -mindepth 1 -maxdepth 1 ! -name .gitkeep -print -quit)" ]; then
    if [ "$DEMANDE" -eq 1 ]; then
      essai="$(niveaux qualifier "$PROJET" "${TECHNO_DEMANDEE[@]}" "${QUALIF[@]}" --essai)" || true
      case "$essai" in
        "déjà à jour"*) ;;
        *)
          [ -z "$essai" ] || echo "$essai"
          echo "Arrêt : ce projet existe déjà, rien n'a été modifié. Pour le qualifier : niveaux.py qualifier ou monter." >&2
          exit 1 ;;
      esac
    fi
    echo "Déjà à jour : $PROJET existe déjà. Rien n'a été modifié."
    exit 0
  fi
  echo "Arrêt : $CIBLE existe déjà. Rien n'a été modifié." >&2
  exit 1
fi
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "Arrêt : vous êtes dans un dépôt Git. Placez-vous dans un dossier qui n'en est pas un." >&2
  exit 1
fi

# ---------------------------------------------------------------- Choix de la technologie
if [ -z "$PROFIL_ID" ]; then
  PROFIL_ID="$(profils choisi "$PROJET")"
fi
TECHNO=()
if [ -n "$PROFIL_ID" ]; then
  profils questions "$PROFIL_ID" >/dev/null   # arrêt ici si le profil est inconnu
  # Un choix tapé s'écrit toujours, "autre" compris : il prime sur PROFIL_TECHNO_DEFAUT.
  if [ "${#TECHNO_DEMANDEE[@]}" -gt 0 ] || [ "$PROFIL_ID" != "autre" ]; then TECHNO=(--techno "$PROFIL_ID"); fi
fi

# Ouvre la mémoire du projet et enregistre les choix. "completer" ajoute les notes manquantes.
memoire() {
  if [ -f "$PROJET/$NOM.md" ]; then
    # La qualification d'abord : un choix contraire à la note arrête tout avant la moindre écriture.
    niveaux qualifier "$PROJET" "${TECHNO[@]}" "${QUALIF[@]}"
    [ "${1:-}" != "completer" ] || VAULT_PROJETS="$PWD" python3 "$DEPOT/scripts/vault/vault_projets.py" completer "$NOM"
  else
    VAULT_PROJETS="$PWD" python3 "$DEPOT/scripts/vault/vault_projets.py" nouveau "$NOM"
    niveaux qualifier "$PROJET" "${TECHNO[@]}" "${QUALIF[@]}"
  fi
  # Accès MCP Obsidian, si ce serveur est installé sur la machine : lecture et écriture des notes du projet.
  if command -v mcp-obsidian-acces >/dev/null 2>&1; then
    mcp-obsidian-acces "$NOM" READ_WRITE \
      || echo "Attention : accès MCP Obsidian non accordé. À faire : mcp-obsidian-acces \"$NOM\" READ_WRITE" >&2
  fi
}

premier_commit() {
  git -C "$PROJET" add .
  git -C "$PROJET" commit -q -m "Premier commit : gabarit du harness et notes du projet"
}

fin() {
  echo
  echo "OK : projet créé dans $PROJET (dépôt Git : notes à la racine, appli dans code/)"
  echo "Le reste de AGENTS.md sera rempli par le skill cadrage. D'abord, relier le dépôt GitHub :"
  echo "  git remote add origin git@github.com:<compte>/$NOM.git && git push -u origin main"
}

case "$PROFIL_ID" in
  "")
    memoire
    echo
    echo "Technologie à choisir au cadrage : aucun code n'a été créé. Profils disponibles :"
    profils liste
    echo "Ensuite : nouveau-projet $NOM --profil <id>, ou --profil autre:<nom> pour une autre technologie."
    exit 0 ;;
  autre|autre:*)
    memoire
    echo
    echo "Technologie sans profil : aucun code n'a été créé. À trancher au cadrage :"
    profils questions "$PROFIL_ID"
    exit 0 ;;
  nextjs) ;;
  *)
    echo "0/3 Mémoire du projet dans le vault"
    memoire completer
    echo "1/3 Pose du socle et du profil $PROFIL_ID"
    profils appliquer "$PROFIL_ID" "$PROJET"
    echo "2/3 Premier commit"
    git -C "$PROJET" init -q -b main
    premier_commit
    echo "3/3 Vérification complète"
    verification="$(profils verification "$PROFIL_ID")"
    (cd -- "$CIBLE" && bash -c "$verification")
    fin
    exit 0 ;;
esac

# ---------------------------------------------------------------- Profil nextjs
for outil in node npm npx; do
  command -v "$outil" >/dev/null || { echo "Arrêt : $outil est introuvable." >&2; exit 1; }
done
PROFIL="$DEPOT/profils/nextjs"
[ -d "$SOCLE" ] && [ -d "$PROFIL" ] || { echo "Arrêt : gabarit introuvable dans $DEPOT." >&2; exit 1; }

echo "0/5 Mémoire du projet dans le vault"
memoire completer

echo "1/5 Création de l'appli Next.js $V_NEXT"
cd -- "$PROJET"
npx --yes "create-next-app@$V_NEXT" code \
  --ts --eslint --app --src-dir --tailwind --use-npm \
  --import-alias "@/*" --disable-git --yes
cd -- "$CIBLE"
npm pkg set name="$NOM"

echo "2/5 Pose du socle et du profil"
# Le dépôt est le dossier du projet : socle, .github et règles à la racine, appli dans code/.
printf '\n# Captures et journaux de Playwright MCP\n.playwright-mcp/\n' >> .gitignore
printf '\n# Le modèle des variables, lui, entre dans le dépôt\n!.env.example\n' >> .gitignore
cp -r -- "$PROFIL/code/." .
# Socle, partie racine du profil, MCP et commandes de AGENTS.md. Aucun fichier en place n'est remplacé.
profils appliquer nextjs "$PROJET"
profils agents nextjs "$PROJET/AGENTS.md"
cat > README.md <<FIN
# $NOM

Projet créé avec le gabarit du harness. Le dépôt est le dossier du projet : les notes (vault Obsidian) à la racine, l'appli ici, dans \`code/\`. Les règles pour les agents sont dans \`../AGENTS.md\`.

\`\`\`bash
npm run dev        # lancer en local
npm run verifier   # tout contrôler d'un coup
\`\`\`

## Après un clone sur un autre PC

\`\`\`bash
cd code && npm ci && npx lefthook install
\`\`\`

La seconde commande active les hooks Git, c'est-à-dire les contrôles lancés avant chaque commit et chaque push.
Sans elle, ils ne tournent pas sur un dépôt cloné.
FIN

if grep -q '^<commande' "$PROJET/AGENTS.md"; then
  echo "Arrêt : la rubrique des commandes de AGENTS.md n'a pas pu être remplie." >&2
  exit 1
fi

echo "3/5 Installation de Prettier, Vitest, Lefthook et des types de Node $V_NODE"
npm install --save-dev --save-exact \
  "prettier@$V_PRETTIER" "vitest@$V_VITEST" "lefthook@$V_LEFTHOOK" \
  "@types/node@$V_NODE"

echo "4/5 Versions fixées, hooks, premier commit"
npm pkg set \
  scripts.format="prettier --write ." \
  scripts.format:check="prettier --check ." \
  scripts.typecheck="tsc --noEmit" \
  scripts.test="vitest run" \
  scripts.verifier="npm run lint && npm run format:check && npm run test && npm run build && npm run typecheck"
# Remplace chaque plage de versions (ex. ^5) par la version réellement installée.
node -e '
const fs = require("fs");
const p = JSON.parse(fs.readFileSync("package.json", "utf8"));
for (const groupe of ["dependencies", "devDependencies"]) {
  for (const nom of Object.keys(p[groupe] || {})) {
    p[groupe][nom] = JSON.parse(fs.readFileSync("node_modules/" + nom + "/package.json", "utf8")).version;
  }
}
fs.writeFileSync("package.json", JSON.stringify(p, null, 2) + "\n");
'
npm install
npx prettier --write . >/dev/null
git -C "$PROJET" init -q -b main
npx lefthook install
premier_commit

echo "5/5 Vérification complète"
npm run verifier

fin
