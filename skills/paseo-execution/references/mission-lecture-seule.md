# Mission courte en lecture seule (inspection + tests par un agent Codex)

Pour une revue demandée où un agent inspecte le code et lance les tests, sans rien changer au
dépôt : pas de worktree, pas de PR. Une seule session. Une simple question sur le code ne passe pas
par Paseo : Hermès la traite seul. Après le rapport, archiver le workspace créé pour la copie
jetable (`paseo workspace archive <id>`).

## Avant
1. Contexte : `sudo -n -u <compte> -H bash <skill>/scripts/paseo-contexte.sh` doit dire "orchestré".
2. Git du dépôt, toujours sous le compte d'exécution (`git -C D`), en lecture : `status --porcelain=v1 -b`,
   `rev-parse HEAD preprod main`, `for-each-ref --format='%(refname) %(objectname)'` (sauvé dans un fichier
   `/tmp/...`), `worktree list`, `ls-remote origin refs/heads/preprod refs/heads/main`.
3. Ne pas lancer `paseo-preflight.sh --avancer` : cette option est refusée en V0.1. Contrôler à la main
   fournisseurs et modèle (`paseo provider models codex`), et l'absence d'agent actif, statut `initializing` ou `running`
   (`paseo ls -g --label harness-orchestre=hermes --json`).
4. SHA local différent du SHA distant (`ls-remote`) : tester le SHA local, le dire en tête du compte rendu,
   ne rien synchroniser. Un `[behind N]` dans `status -b` est la trace d'une référence distante locale périmée.

## Copie jetable
- `install -d -m 755 /tmp/<mission>` puis `install -d -m 755 -o <compte> -g <compte> /tmp/<mission>/sortie /tmp/<mission>/src`.
- `git -C D archive --format=tar SHA -o /tmp/<mission>/sortie/src.tar`, puis `tar -xf ... -C /tmp/<mission>/src`
  (sous ce compte). `git archive` ne touche ni index ni références.
- Cette copie n'est pas un dépôt : écrire dans le brief "aucune commande Git".
- Utiliser la copie même quand le checkout est propre et égal au SHA : c'est ce qui garantit zéro écriture dans le dépôt.

## Lancement
`paseo run --no-wait --json --provider codex/gpt-6.2-sol --mode auto-review --cwd /tmp/<mission>/src
--label harness-orchestre=hermes --label mission=<nom> --title "..." "$(cat /tmp/<mission>/brief.md)"`,
sortie JSON dans `sortie/` ou redirigée vers un fichier lisible. Sans `--workspace`, Paseo crée seul un workspace
pour un dossier non Git. Puis `paseo wait ID --timeout 4m`.
Le brief fixe : utilisateur et dossier à relever, commande de test exacte avec `PYTHONDONTWRITEBYTECODE=1` et
`python3`, rubriques du rapport (nombre lancés/réussis/échoués, code retour, approbations demandées,
modifications de fichiers), "inconnu" plutôt qu'une invention, interdiction de lancer un agent.

## Preuves à relever
- `paseo inspect ID` : Model, Mode, CreatedAt/UpdatedAt (durée), LastUsage, `PendingPermissions`.
  Le modèle effectif se cite d'après inspect, pas d'après la demande.
- `paseo logs ID --tail N` : commandes lancées par l'agent et son rapport ; la sortie brute des tests n'y est
  pas. Relancer soi-même les tests sur la copie pour recouper le nombre rapporté.
- Relancer avec `env PYTHONDONTWRITEBYTECODE=1 python3 -m unittest ...` : l'option `-I` ignore cette variable
  et écrit des `__pycache__` (sans conséquence dans la copie, mais à noter).
- Après : mêmes commandes Git qu'avant ; `diff` des deux listes de références doit être vide, `status` et
  `worktree list` identiques, `HEAD` inchangé.
- `CostUsd` à 0 sur un abonnement n'est pas un coût réel : le dire. Approbations manuelles : `PendingPermissions`
  vide + déclaration de l'agent = 0 côté agent ; compter à part celles du pilote (Smart auto-approuve parfois
  un `python3 -c` de lecture : ce n'est pas une approbation humaine).
- Ne pas fermer la session sans accord : elle reste `idle`.
