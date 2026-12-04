# Anti-récursion : ce qui est fermé, ce qui ne l'est pas

Garde-fou contre l'erreur d'un agent, pas une frontière de sécurité contre un agent qui chercherait à tromper
les contrôles. Chaque voie restée ouverte est écrite ici. Les points marqués **arbitrage demandé avant
fusion** attendent une décision de l'utilisateur.

## Règles appliquées

| Contexte | Action sur un agent existant (send, stop, mode, permission...) | Lancement (run, create_agent, planning, heartbeat, workspace, run_schedule_once) |
| --- | --- | --- |
| Orchestré (Hermès, chaîne complète jusqu'à init) | permise | permis si aucun agent actif hors de l'orchestration `harness-orchestre=hermes` |
| Autonome activé (`PASEO_EXEC_AUTONOME=1` posé par l'utilisateur au lancement de la session) | permise | permis si aucun agent actif hors de l'orchestration `harness-orchestre=autonome` ; les scripts exigent en plus `--demande-explicite` |
| Autonome non activé | refusée | refusé |
| Délégué (`PASEO_AGENT_ID`, `PASEO_WORKSPACE_ID`, ou démon Paseo parmi les parents) | refusée | refusé |
| Indéterminé (un parent illisible, `status` ou `cmdline` absent, chaîne coupée ou trop longue) | refusée | refusé |

- Ordre de lecture du contexte : variables Paseo, puis chaîne de processus. Une chaîne qui n'atteint pas
  init est indéterminée avant tout autre signal (Hermès ou Paseo vus en route ne comptent pas).
- Concurrence, au préflight et au lancement (CLI et MCP) : on compare tous les agents (`paseo ls -g --json`)
  à ceux de l'orchestration en cours (`--label harness-orchestre=<mode>`). Parmi les autres (autre mode, sans
  label, autre outil) : `initializing` ou `running` = actif, refus ; `idle` et `closed` ne bloquent pas ;
  `error`, statut absent ou inconnu, liste illisible, `paseo` absent ou en erreur = ambigu, refus. Les agents
  de l'orchestration en cours ne bloquent jamais : le pilote relance ses agents de dev et de revue. Le
  préflight fait ce contrôle avant toute commande Git sur le dépôt.
- Toute erreur = refus, dans tous les contextes, orchestré compris : JSON illisible, `tool_input` absent ou
  qui n'est pas un objet, outil shell sans commande ou commande vide, guillemet non fermé, imbrication trop
  profonde, `python3` introuvable, script du crochet absent (la commande posée finit par `|| exit 2`).

## Voies couvertes par le crochet

- MCP : tout outil dont le nom commence par `mcp__` et contient `paseo`, casse ignorée (`mcp__paseo__`,
  `mcp__Paseo__`, `mcp__team_paseo__`, `mcp__team-paseo__`). Consultation seule permise partout (`list_*`,
  `get_agent_*`, `inspect_*`, `schedule_logs`, `capture_terminal`) ; tout autre outil, connu ou nouveau, est une
  action ou un lancement. Lancements : `create_agent`, `create_schedule`, `create_heartbeat`, `create_workspace`,
  `run_schedule_once`, `resume_schedule`. Actions : `send_agent_prompt`, `send_terminal_keys`, `update_agent`,
  `set_agent_mode`, `respond_to_permission`, `kill_agent`, `archive_agent`, et le reste. Le filtre posé dans Claude Code est `Bash|mcp__.*[Pp][Aa][Ss][Ee][Oo].*`.
- CLI : toute sous-commande de `paseo` hors consultation (`ls`, `logs`, `inspect`, `wait`, `status`, `usage`,
  `provider ls|models|diagnostic`, `agent ls|logs|inspect|wait`, `terminal ls|capture|create`,
  `schedule ls|inspect|logs`, `permit ls`, `workspace ls`, `--version`, `--help`). Suivie à travers `;`, `&&`,
  `||`, `|`, `&`, les retours à la ligne et `\` en fin de ligne, `(...)`, `{ ...; }`, les mots-clés
  `if then else elif fi do done while until case esac ! time`, les redirections placées avant la commande
  (`2>/dev/null paseo ...`), `$(...)`, `` `...` ``, `<(...)`, `>(...)` hors apostrophes simples, `eval`,
  `sudo`, `env`, `xargs`, `timeout`, `nice`, `nohup`, `exec`, `bash|sh|zsh -c`, et une commande déjà découpée
  en liste (format possible de Codex). Entre apostrophes simples, `$(...)` n'est pas exécuté par le shell et
  ne compte pas.

## Voies non fermées (arbitrage demandé avant fusion)

1. Interpréteurs et outils non suivis : `python3 -c`, `node -e`, `perl -e`, `ssh hôte paseo ...`,
   `find -exec`, `watch`, `env -S`, un alias, une fonction définie plus tôt, un script écrit dans un fichier
   puis lancé. Les suivre tous demanderait d'interdire Bash, ce qui casserait le développement.
2. Appel direct de l'API du démon (socket ou port local) sans passer par la CLI ni le MCP.
3. Variables falsifiées : un agent qui retire `PASEO_AGENT_ID` de son propre environnement ou pose
   `PASEO_EXEC_TEST=1` pour un faux `/proc` trompe la détection des scripts lancés par lui. Le crochet, lui,
   lit l'environnement de la session et non celui de la commande.
4. Une action (`send`, `stop`...) en contexte permis n'est pas rattachée à son agent cible : le crochet ne
   vérifie pas que l'agent visé appartient à l'orchestration en cours.
5. Un agent `idle` peut repartir à tout moment : `idle` ne bloque pas, par choix, pour qu'une ancienne
   session ouverte n'interdise pas toute mission.
6. `paseo ls -g` sans `--all` ni `--background` : un agent archivé ou d'arrière-plan n'est pas regardé. La
   différence entre les deux listes repose sur le champ `id` de la sortie JSON de Paseo, relevé sur la
   doublure et non sur le vrai démon dans ce lot.
7. Faux positifs assumés (refus à tort, jamais passage à tort) : un `paseo run` cité dans le corps d'un
   heredoc, ou dans un `$(...)` entre guillemets doubles d'un message.
8. Filtre Claude Code : il suppose que `matcher` est une expression régulière appliquée au nom entier ; un
   nom d'outil qui contiendrait `paseo` hors du préfixe `mcp__` ne passe pas par le crochet.
9. Fermer ces voies pour de bon demande une règle côté démon Paseo (par exemple ne pas injecter le MCP dans les
   agents) : non fait, le MCP Paseo est conservé.

## Codex 0.173.0

Vérifié sans rien installer (`codex --help` et chaînes du binaire installé) : Codex a des crochets
`PreToolUse` (fonction `codex_hooks`), lus dans un fichier `hooks.json`, avec le même protocole que Claude Code
(JSON sur l'entrée standard, code 2 et un motif sur la sortie d'erreur = refus), et une approbation de chaque
crochet par empreinte (`trusted_hash`) dans la configuration de l'utilisateur.

Non vérifié : l'emplacement exact du fichier, la clé de la fonction à activer, le nom des outils shell et MCP
tel que Codex le passe au crochet (le classeur traite `Bash`, `shell`, `exec_command`, `local_shell`,
`unified_exec` comme des outils shell), le format de `tool_input.command` (texte ou liste ; les deux sont
acceptés). D'où un matcher `.*` : le classeur laisse passer tout ce qui n'est pas Paseo.

Procédure, par l'utilisateur seulement : `paseo-installer-crochet.sh --codex` écrit le bloc sur la sortie
standard ; le relire, le poser dans la configuration de Codex, l'approuver dans Codex, puis essayer dans un agent
délégué jetable qu'un lancement est refusé et qu'une consultation passe. Le script n'écrit jamais dans `~/.codex`.

## Auditeur Codex en lecture seule

- Ce que les mécanismes natifs garantissent, d'après leur conception (hypothèse, non essayée dans ce lot) : le
  bac à sable `read-only` de Codex empêche l'écriture de fichiers par les commandes shell de l'agent ; il ne
  s'applique pas aux appels MCP, exécutés par le démon Paseo hors du bac à sable. Le mode Paseo de la revue
  (`auto-review`) règle les approbations, pas les outils disponibles.
- Ce qui n'est pas garanti nativement : qu'un auditeur ne lance pas d'agent par le MCP Paseo. Tant que le
  crochet Codex n'est pas posé et approuvé, cette garantie repose sur le brief, et le contrôle après coup
  `paseo-verifier.sh --sha` (HEAD identique, arbre propre) ne voit que les fichiers, pas un agent lancé.
- Non vérifié en session réelle dans ce lot : ni le bac à sable `read-only` face à la socket du démon, ni le
  crochet Codex. **Arbitrage demandé avant fusion** : poser le crochet Codex, ou accepter cette limite.

## Vérificateur et CI

- Une seule page de 100 contrôles par SHA : au-delà, INCOMPLET (pas de pagination).
- Contrôles requis lus dans les règles (`rules/branches/<base>`) seulement. Liste vide = INCOMPLET : la
  protection de branche classique n'est pas lue, donc un dépôt sans règle ne peut jamais être déclaré vert par
  ce script. **Arbitrage demandé avant fusion** : lire aussi la protection classique (droits d'administration
  souvent nécessaires) ou garder ce refus.

## Hors du skill

`site/*.html` du moteur garde des liens vers l'adresse du dépôt public sur GitHub. Présents avant ce lot, non
modifiés : c'est l'adresse publique du dépôt lui-même, pas une donnée de l'instance.

Les appels sans crochet installé ne sont pas filtrés ; le pilote applique `paseo-controle-lancement.py` avant lancement, par procédure, pas par contrainte technique.

Le hook natif `pre_tool_call` du profil Hermès peut appeler `paseo-hook-hermes.py` pour couvrir son terminal, invisible au crochet Claude Code. Les appels sans hook, dont un autre shell ou un script lançant Paseo, restent hors couverture ; le rôle reste invisible dans la commande.
