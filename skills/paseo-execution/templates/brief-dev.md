/ponytail full

Tu développes le ticket #{{NUMERO}} : {{TITRE}}, dépôt {{DEPOT}}.
Tu es dans un worktree, sur la branche {{BRANCHE}}, créée depuis {{BASE}}. Ne change pas de branche.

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

# Message de correction (à envoyer par `paseo send` quand la revue rend des constats)

Voici les constats de la revue sur le SHA {{SHA_RELU}} :
{{CONSTATS}}

Avant de corriger :
1. Pour chaque constat, trouve la cause racine : pourquoi le code ou le test le permettait.
2. Cherche les cas semblables dans le même code (même famille d'entrée, même fonction, même schéma de test).
   Liste ce que tu as cherché et trouvé, même quand tu ne trouves rien.
3. Corrige la cause, pas seulement le cas cité. Ajoute un test par famille, pas un par exemple.
4. Vérifie qu'un nouveau test échoue sur l'ancien code.

Puis soumets : {{MODE_CORRECTION}} (`git commit --amend --no-edit` si rien n'est poussé, un second commit sinon).
Même règles : un seul changement logique, pas de push, pas de PR. Compte rendu : cause racine par constat,
cas semblables cherchés, tests ajoutés, sortie complète des tests, nouveau SHA.
Ceci est le seul cycle de correction prévu. Si un défaut voisin apparaît à la re-revue, il sera rapporté tel quel.
