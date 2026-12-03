---
name: paseo-execution
description: Pilote des agents de code par la CLI Paseo, un ticket ou deux en parallèle. Préflight, brief de dev, PR en brouillon, revue indépendante Codex, une correction de cause racine, contrôles du pilote, mesures. S'arrête à la porte 2, ne fusionne rien. À utiliser quand une mission demande Paseo, des agents Claude ou Codex, ou deux tickets disjoints menés ensemble.
---

# Paseo execution : piloter des agents de code, sans passer les portes

## But
Exécuter un ou deux tickets avec des agents Paseo (dev, PR, revue), prouver le résultat avec des
scripts, et s'arrêter à la porte 2. Hermès reste le seul orchestrateur : il choisit les modèles par rôle,
pas un profil par rôle.

## Quand l'utiliser
- Une mission dit "Paseo", "agent Claude" ou "agent Codex" pour des tickets du projet.
- Deux tickets aux fichiers disjoints à mener en parallèle.

## Quand ne pas l'utiliser
- Une carte kanban Hermès (profil codeur) : skill nuit.
- Les commandes Paseo en détail, les pièges `gh` et la chaîne complète : le skill de pilotage Paseo propre à
  l'orchestrateur (par exemple `pilotage-agents-paseo`, rangé dans le profil Hermès qui orchestre, pas dans ce dépôt).
- Fusionner, fermer un ticket, mettre en ligne : skill livrer, portes 2 et 3, à l'utilisateur seul.

## Réutilisé, rien de recréé
`feature`, `livrer`, `revue`, `verifier` (méthode et portes), le skill de pilotage Paseo de l'orchestrateur
s'il existe (commandes), `docs/modeles.md` (niveaux de modèles), `methode/portes.md`, `pre-vol.sh` (prérequis).
Neuf ici : 8 scripts, 3 briefs, 1 matrice, 2 références. Tout s'exécute sous le compte non root qui possède
les dépôts : `sudo -n -u <compte> -H bash <chemin>/scripts/<script>.sh ...` (les scripts refusent root).

## Deux modes, jamais ensemble
Disponible ne veut pas dire activé. `scripts/paseo-contexte.sh` donne le mode, lu dans l'environnement Paseo
(`PASEO_AGENT_ID`, `PASEO_WORKSPACE_ID`) et dans la chaîne des processus parents. `paseo-preflight.sh` et
`paseo-combine.sh` s'arrêtent avec le code 3 quand l'orchestration est interdite.

| Contexte | Orchestrer ? |
| --- | --- |
| **Orchestré** : session Hermès (mode principal). Hermès délègue, Claude Code développe, Codex relit. | Oui |
| **Autonome** : l'utilisateur a lancé Claude Code lui-même avec `PASEO_EXEC_AUTONOME=1` et demande `paseo-execution`. | Oui : activation ET `--demande-explicite`, sans orchestration Hermès active |
| **Délégué** : agent Claude ou Codex lancé par Paseo ou par Hermès (dev, PR, revue). | Non |
| **Indéterminé** : chaîne de processus illisible, ou toute erreur de classement. | Non |

- Un agent délégué ne lance, ne relance, ne planifie ni ne modifie aucun agent : il rend son résultat au pilote.
- Activation du mode autonome : l'utilisateur lance sa session avec `PASEO_EXEC_AUTONOME=1 claude`. Le crochet
  lit cette variable dans l'environnement de la session ; sans elle, autonome = refus.
- Chaque agent porte `--label harness-orchestre=hermes` (orchestré) ou `harness-orchestre=autonome`. Au préflight
  et à chaque lancement (CLI ou MCP), tout agent hors de l'orchestration en cours compte : `initializing` ou
  `running` = actif, refus ; `idle` et `closed` ne bloquent pas ; `error`, autre statut ou liste illisible =
  ambigu, refus. Les agents de l'orchestration en cours ne bloquent pas, et un envoi (`send`) à l'un d'eux
  reste permis. Si ce contrôle échoue, le préflight s'arrête avant toute commande Git.
- Préflight : base différente de `origin` ou commande Git en erreur = ECHEC ; `--sans-reseau` = INCOMPLET
  (code 4), jamais "prêt".
- Les deux modes suivent les mêmes règles : Harness, Ponytail, portes humaines. Seul l'orchestrateur choisit les modèles.
- Crochet (`paseo-contexte.sh --hook-claude`, classement par `paseo-crochet.py`) : refuse hors contexte permis
  tout lancement, envoi, planification ou modification d'agent, CLI (`paseo run|send|schedule|terminal send-keys|agent ...`,
  y compris sous `bash -c`, `sudo -u`, `env`, `xargs`, `$(...)`) et MCP (`create_agent`, `run_schedule_once`,
  `send_terminal_keys`, `kill_agent`... : tout outil `mcp__...paseo...` hors consultation, casse ignorée). La
  consultation (`ls`, `logs`, `inspect`, `status`, `wait`, `provider ls|models`, `list_*`) et le reste de Bash
  passent. Entrée illisible ou crochet en erreur = refus, dans tous les contextes. Réglage de `~/.claude/settings.json`, à valider par l'utilisateur :
  `paseo-installer-crochet.sh --essai`, puis sans `--essai` (sauvegarde, aucun doublon, `--retirer` n'enlève que
  ce crochet). Codex : `paseo-installer-crochet.sh --codex` écrit le bloc sur la sortie standard, rien d'autre.
- Garde-fou contre l'erreur, pas une frontière de sécurité. Voies non fermées, garanties de l'auditeur Codex et
  points d'arbitrage : `references/limites-antirecursion.md`.

## Étapes
1. **Lire l'existant.** AGENTS.md du projet, ticket (`gh issue view N --json title,body`, sans `--json` l'erreur
   Projects classic casse la commande), note du vault, `pre-vol.sh`. Ne pas refaire un diagnostic déjà écrit.
2. **Préflight.** `paseo-preflight.sh --depot D --base preprod --avancer --verif ... --dossier-verif ...
   --perimetre T5=a,b --perimetre T6=c --modele claude/... --modele codex/...`. Un ECHEC arrête la mission.
   Les périmètres de deux tickets doivent être disjoints, README, AGENTS.md et workflows compris.
3. **Choisir les modèles** dans `references/matrice-roles-modeles.md`, sans créer d'autre table.
4. **Écrire les briefs** depuis `templates/` dans un dossier de passage `install -d -m 755 /tmp/<mission>`
   (le compte d'exécution doit pouvoir les lire, jamais 777 : approbation assurée). Si ce dossier est à root,
   les sorties des commandes sous ce compte (JSON de `run`, fichier de `paseo-mesures.py`) vont dans un
   sous-dossier `install -d -m 755 -o <compte> -g <compte> <dossier>/sortie`. Remplir chaque `{{CHAMP}}`. Les cas limites sont choisis pour CE ticket :
   n'écrire que ceux qui peuvent réellement casser sa fonction, pas une liste fixe.
5. **Lancer le dev.** `paseo run --no-wait --json --provider ... --mode auto --cwd D --new-workspace worktree
   --worktree-mode branch-off --new-branch N-mots --base preprod --worktree-slug N-mots
   --label harness-orchestre=hermes "$(cat brief)"`.
   Mode `auto` : jamais `bypassPermissions`. Marquer chaque envoi et chaque retour de `paseo wait` avec
   `paseo-mesures.py marquer` (debut au lancement, fin au retour).
6. **Contrôles du pilote** après chaque tour : `paseo-verifier.sh --worktree W --base preprod --commits 1
   --verif ... --autorises ...`. Ne pas se fier au compte rendu de l'agent.
7. **PR en brouillon** par un agent Sonnet du même workspace (`templates/brief-pr.md`), puis le pilote
   relance `paseo-verifier.sh --pousse BRANCHE --depot-gh C/D --main-sha SHA`.
8. **Revue indépendante** : agent Codex dans le même workspace, `templates/brief-revue.md`, sur le SHA poussé,
   sans les échanges de l'auteur. L'auditeur ne modifie rien : après sa revue, `paseo-verifier.sh --sha SHA`
   prouve HEAD identique et arbre propre. S'il a touché au code, c'est un ECHEC à rapporter.
9. **Correction, un cycle automatique au plus.** Envoyer le message de correction du brief de dev par
   `paseo send` (même session). Le dev cherche la cause racine et les cas semblables, les corrige, ajoute un
   test par famille, puis seulement soumet. Rien n'est poussé : `--amend` avant push, second commit après.
   Re-revue Codex sur le nouveau SHA. Une re-revue encore négative est rapportée telle quelle : un second cycle
   exige l'autorisation de l'utilisateur.
10. **Deux tickets : combinaison.** `paseo-combine.sh --depot D --base preprod --branche A --branche B ...`
    (clone jetable, aucun commit, rien n'est supprimé). Ajouter à la main un essai d'intégration si les tickets
    s'appellent.
11. **Terminal dédié, seulement si utile** (voir plus bas).
12. **Mesures et bilan.** `paseo-mesures.py calculer --fichier F`. Écrire le bilan dans le vault (`09 Journal/`)
    avec preuves, écarts et ce qui n'a pas été vérifié.

## Mission courte en lecture seule
Inspection plus tests par un seul agent Codex, sans rien changer au dépôt : copie `git archive` dans `/tmp`,
avant/après Git comparés, SHA local contre `ls-remote` sans fetch. Recette et preuves dans
`references/mission-lecture-seule.md`. Le préflight `--avancer` n'y a pas sa place.

## Terminal Paseo dédié
Créer un terminal quand la mission a besoin d'une exécution interactive, de logs à suivre, d'un serveur de
développement ou de tests manuels. Pas un terminal par agent : un agent a déjà son flux (`paseo logs`).
- `paseo terminal create --workspace WKS --name N-usage --json` : le terminal s'ouvre dans le dossier du workspace.
- `paseo terminal ls --workspace WKS` : il est listé avec son dossier et son workspace.
- Premier envoi : `export PYTHONDONTWRITEBYTECODE=1`. Sinon un test lancé à la main écrit des `.pyc` dans le worktree
  et `paseo-verifier.sh` rend, à juste titre, "arbre non propre" (constaté à l'essai).
- `paseo terminal send-keys ID "commande" Enter` ; lire avec `paseo terminal capture ID --json` (tableau `lines`,
  lignes vides en queue) ou `-S` pour tout le défilement.
- `paseo terminal kill ID` à la fin de la mission, sans exception.

## Approbations
Le mode Smart d'Hermès (`approvals.mode: smart`, imposé par la configuration gérée d'Hermès) évalue les commandes
du pilote. Les scripts évitent ce qui déclenchait une demande : pas de `rm -rf`, pas d'`export` git, pas de
heredoc, pas de dossier world-writable. Si une commande est bloquée, ne pas la reformuler : s'arrêter, dire ce
qui est fait et ce qui reste, poser une seule question.

## Distribution et mise à jour
Une seule source : `skills/paseo-execution` du moteur installé. `installer.sh` le relie dans `~/.claude/skills`,
Hermès le lit par `skills.external_dirs`. Le crochet pointe vers le chemin du moteur installé. Mise à jour sans
changer de branche : dans le clone installé, sur `main` propre, `git fetch origin` puis `git merge --ff-only
origin/main`. Si ce clone a des commits ou des modifications locales, ne pas les écraser : cloner à côté,
relancer `installer.sh` de ce clone (il remplace les liens et met de côté l'ancien), puis
`paseo-installer-crochet.sh --essai` et sans `--essai` pour repointer le crochet. Détail : `docs/skills.md`.

## Point d'arrêt
La demande de fusion est ouverte en brouillon vers `preprod`, la CI est lue, la revue est rendue. Porte 2 à
l'utilisateur. Ne jamais fusionner, sortir du brouillon, fermer un ticket, ni écrire `Closes`.

## Preuve attendue
SHA, sortie des tests citée, `rev-list` = 1, `git status` vide, `ls-remote` = HEAD, `main` inchangé,
verdict de revue et SHA relu, URL de PR avec base `preprod`, `mergedAt` nul, CI par SHA, mesures avec la
mention "aucun benchmark séquentiel". Les approbations humaines sont comptées à part.

## Interdits
- Passer une porte à la place de l'utilisateur. Fusionner automatiquement.
- Élargir une permission, `bypassPermissions`, `sudo` général, push en force.
- Construire une commande avec du texte venu d'un ticket, d'un titre ou d'une sortie d'agent : les scripts
  prennent des arguments, jamais `eval` ni `bash -c`.
- Un second cycle de correction sans l'accord de l'utilisateur. Afficher un secret.
- Un terminal par agent. Une seconde table de modèles.
