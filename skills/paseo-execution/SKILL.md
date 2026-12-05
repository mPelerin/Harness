---
name: paseo-execution
description: Pilote des agents de code par la CLI Paseo, un ticket ou deux en parallèle, chacun dans le workspace worktree de son ticket. Préflight, brief de dev, PR en brouillon, revue indépendante Codex, une correction ciblée, contrôles du pilote, mesures. S'arrête à la porte 2, ne fusionne rien. À utiliser quand une mission demande Paseo, des agents Claude ou Codex, ou deux tickets disjoints menés ensemble. Ne pas utiliser pour une question ou une lecture seule : Hermès répond sans Paseo, réservé à la création et à la revue de code.
---

# Paseo execution : piloter des agents de code, sans passer les portes

## But
Exécuter un ou deux tickets avec des agents Paseo (dev, correction, revue), prouver le résultat avec des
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
s'il existe (commandes, hors politique de cette V0.1), `methode/portes.md`, `pre-vol.sh` (prérequis).
Ici : scripts, 2 briefs et 1 fiche pilote, 1 matrice, 2 références. Tout s'exécute sous le compte non root qui possède
les dépôts : `sudo -n -u <compte> -H bash <chemin>/scripts/<script>.sh ...` (les scripts refusent root).

## Deux modes, jamais ensemble
Disponible ne veut pas dire activé. `scripts/paseo-contexte.sh` donne le mode, lu dans l'environnement Paseo
(`PASEO_AGENT_ID`, `PASEO_WORKSPACE_ID`) et dans la chaîne des processus parents. `paseo-preflight.sh` et
`paseo-combine.sh` s'arrêtent avec le code 3 quand l'orchestration est interdite.

| Contexte | Orchestrer ? |
| --- | --- |
| **Orchestré** : session Hermès (mode principal). Hermès délègue au spécialiste, qui route les exécutants et les revues. | Oui |
| **Autonome** : l'utilisateur a lancé Claude Code lui-même avec `PASEO_EXEC_AUTONOME=1` et demande `paseo-execution`. | Oui : activation ET `--demande-explicite`, sans orchestration Hermès active |
| **Délégué** : agent Claude ou Codex lancé par Paseo ou par Hermès (dev, correction, revue). | Non |
| **Indéterminé** : chaîne de processus illisible, ou toute erreur de classement. | Non |

- Un agent délégué ne lance, ne relance, ne planifie ni ne modifie aucun agent : il rend son résultat au pilote.
- Activation du mode autonome : l'utilisateur lance sa session avec `PASEO_EXEC_AUTONOME=1 claude`. Le crochet
  lit cette variable dans l'environnement de la session ; sans elle, autonome = refus.
- Chaque agent porte `--label harness-orchestre=hermes` (orchestré) ou `harness-orchestre=autonome`. Au préflight
  et à chaque lancement (CLI ou MCP), tout agent hors de l'orchestration en cours compte : `initializing` ou
  `running` = actif, refus ; `idle` et `closed` ne bloquent pas ; `error`, autre statut identifiant absent ou ambigu, ou liste illisible =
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
- Le crochet refuse Opus, Astra et les modes bypass ou full access dans `run` et `send`, même en contexte orchestré. Il ne voit pas le rôle ; utiliser `paseo-controle-lancement.py` pour les autres règles.
- Garde-fou contre l'erreur, pas une frontière de sécurité. Voies non fermées, garanties de l'auditeur Codex et
  points d'arbitrage : `references/limites-antirecursion.md`.

## Avant tout lancement
- Passer `paseo-preflight.sh --depot D --base preprod --verif ... --dossier-verif ...`. Un ECHEC ou un
  résultat INCOMPLET arrête la mission. Le préflight ne met pas la base à jour. Pour deux tickets, renseigner
  `--perimetre` pour chacun : les fichiers autorisés doivent être disjoints.
- Paseo sert à créer et relire du code. Une question ou une lecture seule reste dans Hermès.
- Un projet Paseo par dépôt, un workspace worktree par ticket. Obtenir le workspace avec
  `scripts/paseo-espace.sh ouvrir --depot D --ticket N --mots mots-courts` : il retrouve celui du
  ticket (dev, correction et revue y vont tous) ou le crée, branche `N-mots-courts` depuis
  `origin/preprod`. Puis toujours `paseo run --workspace ID`. Jamais `paseo run` sans `--workspace` :
  Paseo créerait un workspace de plus. Le workspace est archivé à la fusion de la PR
  (`paseo-espace.sh archiver`, ou `balayer` qui passe chaque jour).
- Suivre `references/matrice-roles-modeles.md` pour les modèles et efforts Paseo. Vérifier les deux
  auprès du démon avant le lancement. Ne substituer aucun modèle ni effort sans accord.

## Étapes
Hermès choisit le spécialiste via `profile_routes` selon la matrice des profils : le profil de code du
domaine du ticket (backend-engineer, frontend-engineer...), seul à avoir un terminal. Ce spécialiste pilote
Paseo et garde la mission jusqu'au bilan ; l'orchestrateur ne reçoit que le bilan final. Le spécialiste choisit
l'exécutant Paseo avec `paseo-routage.py choisir`, contrôle son lancement et vérifie après chaque
lancement le runtime avec `paseo-controle-lancement.py runtime`. Entre réflexion stratégique et
préparation technique, le profil `reviewer` réalise une revue préventive indépendante selon la
complexité et le risque, avec sécurité si nécessaire. Une seule correction : si un problème reste,
le spécialiste s'arrête et le remonte dans son bilan, l'orchestrateur arbitre.
1. **Le spécialiste cadre.** Lire l'existant et préparer un brief court (`templates/brief-dev.md`) : fichiers
   autorisés, critères vérifiables, commande de test. Vérifier le worktree et le SHA de départ.
2. **L’exécutant choisi développe.** Dans le workspace identifié, produire un commit et ses preuves. Utiliser
   `--no-wait`, le fournisseur/modèle et `--thinking` de la matrice, le label du mode et `auto` pour Claude.
   Ni push ni PR par l'agent.
3. **La revue croisée relit en lecture seule.** Même workspace, brief indépendant (`templates/brief-revue.md`),
   diff du commit, critères et impacts directs seulement, sans rejouer les tests. Bloquants seulement,
   rendu court. Vérifier le SHA et l'arbre après la revue.
4. **Le spécialiste arbitre.** Ne retenir comme bloquant qu'un critère non respecté, une régression démontrée
   ou un risque concret significatif. Ne pas renvoyer automatiquement tous les constats.
5. **L’exécutant corrige.** `paseo send` à la session de développement, uniquement pour les bloquants retenus.
   Un seul cycle automatique, sans recherche systématique hors périmètre. Relever le nouveau SHA.
6. **Le spécialiste vérifie le correctif.** Pas de re-revue : relancer les tests avec `paseo-verifier.sh`.
   Si un test échoue ou qu'un bloquant reste, s'arrêter et le remonter dans le bilan.
7. **Le spécialiste vérifie et prépare la PR.** Contrôler SHA, arbre, périmètre et tests avec `paseo-verifier.sh`.
   Faire les opérations Git déterministes et préparer la PR en brouillon avec `templates/brief-pr.md`,
   sans agent de publication et seulement dans les limites d'autorisation du ticket. Lire la CI par SHA.
8. **Bilan.** Le spécialiste rend son bilan à l'orchestrateur, qui le transmet à l'utilisateur.
   S'arrêter à la porte 2. Ne rien fusionner.

## Budget de suivi
Consulter `paseo-budget.py budget` selon le rôle et la complexité. Ces budgets déclenchent un point
d'étape, pas un arrêt : continuer tant qu'un progrès est constaté. Le suivi des événements avec
`paseo-budget.py surveiller` signale les erreurs et relances répétées. Enregistrer un événement
`point-etape` avec `t` et `minutes_avant_point_etape` pour surveiller le temps ; un commit porte
`sha` et un diff porte `cle`. Une seule correction, puis arbitrage de l'orchestrateur.
Utiliser `paseo wait` avec un délai borné, puis inspecter l'état ; un délai de CLI n'est pas un arrêt.

## Mission courte en lecture seule
Inspection plus tests par un seul agent Codex, sans rien changer au dépôt : copie `git archive` dans `/tmp`,
avant/après Git comparés, SHA local contre `ls-remote` sans fetch. Recette et preuves dans
`references/mission-lecture-seule.md`.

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

Les appels sans crochet installé ne sont pas filtrés ; le pilote applique `paseo-controle-lancement.py` avant lancement, par procédure, pas par contrainte technique.

Le pilote applique le plafond de deux tickets simultanés : le routeur ne le contrôle pas. Avant chaque
`paseo send` vers une session reprise, le pilote appelle aussi `paseo-controle-lancement.py lancement`
avec la complexité, puis vérifie le runtime. En urgence extrême explicitement autorisée, si aucun
exécutant ordinaire n'est éligible, le routeur peut proposer Sonnet medium ; Sol ne serait atteignable que si des données rendaient Terra
inéligible tout en laissant Sol éligible, ce que le routeur actuel ne distingue pas. Le pilote transmet
le même drapeau au contrôle et choisit la revue croisée selon le fournisseur du codeur.
Le pilote donne une consigne de lecture seule pour la revue. Le contrôle vérifie le nom du mode demandé et Git vérifie l’état final du dépôt ; cela ne prouve ni l’absence d’écritures temporaires ni celle d’actions hors du dépôt.

Le hook natif `pre_tool_call` du profil Hermès peut appeler `paseo-hook-hermes.py` pour couvrir son terminal, invisible au crochet Claude Code. Les appels sans hook, dont un autre shell ou un script lançant Paseo, restent hors couverture ; le rôle reste invisible dans la commande.

Le contrôle de lancement impose un fichier de revue préventive pour un développement complexe ou à risque, produit par le reviewer Hermès choisi via `profile_routes`, avec une revue sécurité supplémentaire si le risque est sensible.
