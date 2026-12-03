# Anti-récursion : ce qui est fermé, ce qui ne l'est pas

Garde-fou contre l'erreur d'un agent, pas une frontière de sécurité contre un agent qui chercherait à tromper
les contrôles. Chaque voie restée ouverte est écrite ici. Les points marqués **arbitrage demandé avant
fusion** attendent une décision de l'utilisateur.

## Règles appliquées

| Contexte | Lancer, envoyer, planifier, modifier un agent |
| --- | --- |
| Orchestré (Hermès) | permis ; le préflight refuse si un agent `harness-orchestre=autonome` est actif |
| Autonome activé (`PASEO_EXEC_AUTONOME=1` posé par l'utilisateur au lancement de la session) | permis si aucun agent `harness-orchestre=hermes` n'est actif ; les scripts exigent en plus `--demande-explicite` |
| Autonome non activé | refusé |
| Délégué (`PASEO_AGENT_ID`, `PASEO_WORKSPACE_ID`, ou démon Paseo parmi les parents) | refusé |
| Indéterminé (chaîne de processus illisible, coupée, trop longue) | refusé |

- Concurrence : statut `initializing` ou `running` = orchestration active, refus. `idle` et `closed` ne
  bloquent pas : une session laissée ouverte n'empêche pas de travailler. `error`, statut absent ou inconnu,
  liste illisible, `paseo` absent ou en erreur = état ambigu, refus. Le préflight s'arrête alors avant tout Git.
- Toute erreur = refus : JSON illisible, champ inattendu, apostrophe non fermée, imbrication trop profonde,
  `python3` introuvable, script du crochet absent (la commande posée finit par `|| exit 2`).

## Voies couvertes par le crochet

- MCP Paseo 0.18.2 : tout outil `mcp__<serveur paseo>__<outil>` est un lancement, sauf la liste de consultation
  de `scripts/paseo-crochet.py` (`list_*`, `get_agent_*`, `inspect_*`, `schedule_logs`, `capture_terminal`).
  Donc `create_agent`, `create_schedule`, `create_heartbeat`, `create_workspace`, `run_schedule_once`,
  `send_agent_prompt`, `send_terminal_keys`, `update_agent`, `set_agent_mode`, `respond_to_permission`,
  `kill_agent`, et tout outil nouveau, sont refusés hors contexte permis.
- CLI : toute sous-commande de `paseo` hors consultation (`ls`, `logs`, `inspect`, `wait`, `status`, `usage`,
  `provider ls|models|diagnostic`, `agent ls|logs|inspect|wait`, `terminal ls|capture|create`,
  `schedule ls|inspect|logs`, `permit ls`, `workspace ls`, `--version`, `--help`). Suivie à travers `;`, `&&`,
  `||`, `|`, `(...)`, `$(...)`, `` `...` ``, `sudo`, `env`, `xargs`, `timeout`, `nice`, `nohup`, `exec`,
  `bash|sh|zsh -c`, et une commande déjà découpée en liste (format possible de Codex).

## Voies non fermées (arbitrage demandé avant fusion)

1. Interpréteurs et outils non suivis : `python3 -c`, `node -e`, `perl -e`, `ssh hôte paseo ...`,
   `find -exec`, `watch`, `env -S`, un alias, un script écrit dans un fichier puis lancé. Les suivre tous
   demanderait d'interdire Bash, ce qui casserait le développement.
2. Appel direct de l'API du démon (socket ou port local) sans passer par la CLI ni le MCP.
3. Variables falsifiées : un agent qui retire `PASEO_AGENT_ID` de son propre environnement ou pose
   `PASEO_EXEC_TEST=1` pour un faux `/proc` trompe la détection des scripts lancés par lui. Le crochet, lui,
   lit l'environnement de la session et non celui de la commande.
4. Un agent `idle` peut repartir à tout moment : `idle` ne bloque pas, par choix, pour ne pas interdire toute
   mission tant qu'une ancienne session reste ouverte.
5. `paseo ls -g` sans `--all` ni `--background` : un agent archivé ou d'arrière-plan n'est pas regardé.
6. Fermer ces voies pour de bon demande une règle côté démon Paseo (par exemple ne pas injecter le MCP dans les
   agents) : non fait, le MCP Paseo est conservé.

## Codex 0.173.0

Vérifié sans rien installer (`codex --help` et chaînes du binaire installé) : Codex a des crochets
`PreToolUse` (fonction `codex_hooks`), lus dans un fichier `hooks.json`, avec le même protocole que Claude Code
(JSON sur l'entrée standard, code 2 et un motif sur la sortie d'erreur = refus), et une approbation de chaque
crochet par empreinte (`trusted_hash`) dans la configuration de l'utilisateur.

Non vérifié : l'emplacement exact du fichier, la clé de la fonction à activer, le nom des outils shell et MCP
tel que Codex le passe au crochet, le format de `tool_input.command` (texte ou liste ; le classeur accepte les
deux). D'où un matcher `.*` : le classeur laisse passer tout ce qui n'est pas Paseo.

Procédure, par l'utilisateur seulement : `paseo-installer-crochet.sh --codex` écrit le bloc sur la sortie
standard ; le relire, le poser dans la configuration de Codex, l'approuver dans Codex, puis essayer dans un agent
délégué jetable qu'un lancement est refusé et qu'une consultation passe. Le script n'écrit jamais dans `~/.codex`.

## Auditeur Codex en lecture seule

- Ce que les mécanismes natifs garantissent, d'après leur conception (hypothèse, non essayée dans ce lot) : le
  bac à sable `read-only` de Codex empêche l'écriture de fichiers par les commandes shell de l'agent ; il ne
  s'applique pas aux appels MCP, exécutés par le démon Paseo hors du bac à sable. Le mode Paseo de la revue (`auto-review`) règle les approbations, pas les outils disponibles.
- Ce qui n'est pas garanti nativement : qu'un auditeur ne lance pas d'agent par le MCP Paseo. Tant que le
  crochet Codex n'est pas posé et approuvé, cette garantie repose sur le brief, et le contrôle après coup
  `paseo-verifier.sh --sha` (HEAD identique, arbre propre) ne voit que les fichiers, pas un agent lancé.
- Non vérifié en session réelle dans ce lot : ni le bac à sable `read-only` face à la socket du démon, ni le
  crochet Codex. **Arbitrage demandé avant fusion** : poser le crochet Codex, ou accepter cette limite.
