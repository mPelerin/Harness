/ponytail full

Tu développes le ticket #{{NUMERO}} : {{TITRE}}, dépôt {{DEPOT}}.
Réutilise le worktree du workspace indiqué par le pilote, sur la branche {{BRANCHE}}, base {{BASE}}. Ne change pas de branche.

## Critères d'acceptation (copiés du ticket)
{{CRITERES}}

## Périmètre
Seuls ces fichiers peuvent changer : {{FICHIERS_AUTORISES}}.
Ne touche ni README, ni AGENTS.md, ni .github/.
Autre ticket mené en même temps : {{AUTRES_TICKETS}}. N'appelle pas son code et ne le suppose pas présent.

## Vérification
Depuis `{{DOSSIER_VERIF}}` : `{{COMMANDE_VERIF}}`. Cette commande a été testée sur la machine : n'en utilise pas une autre.

## Cas limites de CE ticket
{{CAS_LIMITES}}
Le pilote a choisi ces cas parce que cette fonction peut réellement les rencontrer. N'en ajoute pas d'autres
par habitude. Si tu en vois un qui peut vraiment casser ce ticket et qui n'est pas listé, traite-le et dis-le.

## Méthode
- Un test qui échoue d'abord (cite la sortie rouge), puis le code, puis la sortie verte.
- Un seul commit, des ajouts fichier par fichier (pas de `git add -A`).
- Message de commit : une ligne claire, `Ticket : #{{NUMERO}}`, jamais Closes, Fixes ou Resolves.
- Si tu écris un test d'ordre ou de tri, montre qu'il échoue avec une autre implémentation (par exemple un tri alphabétique).
- NE PAS pousser. NE PAS ouvrir de PR.

## Compte rendu
SHA du commit, sortie complète des tests, `git status --short` vide, liste des fichiers changés,
ce que tu n'as pas pu vérifier. Cite la preuve que Ponytail était actif.

---

# Message de correction (à envoyer par `paseo send` après arbitrage)

Corrige uniquement ces bloquants retenus par Hermès sur le SHA {{SHA_RELU}} :
{{CONSTATS}}

Reste dans le même worktree. Corrige le défaut, vérifie ses impacts directs et cite le test ciblé.
Ne cherche pas systématiquement des familles de défauts hors périmètre. Rends le nouveau SHA et la
preuve des tests. Ni push ni PR. C'est l'unique cycle automatique ; toute suite demande un accord humain.
