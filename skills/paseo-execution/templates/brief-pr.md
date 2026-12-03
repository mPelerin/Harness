Fiche réservée au pilote Hermès pour le ticket #{{NUMERO}} : {{TITRE}}, dépôt {{DEPOT}}, branche {{BRANCHE}}. Ne délègue pas la publication. Ne pousse et ne prépare la PR que si le périmètre le permet.

## Contrôles avant de pousser
1. `git status --short` vide, `git rev-list --count {{BASE}}..HEAD` égal à {{NB_COMMITS}}.
2. `git diff --name-only {{BASE}}...HEAD` ne contient que : {{FICHIERS_AUTORISES}}.
3. Depuis `{{DOSSIER_VERIF}}` : `{{COMMANDE_VERIF}}` réussit.
Si un contrôle échoue, arrête-toi et dis lequel. Ne corrige rien.

## Publication
1. `git push -u origin {{BRANCHE}}`. Jamais `--force`. Jamais une autre branche.
2. Corps de la demande de fusion dans le fichier {{FICHIER_CORPS}}, selon `.github/PULL_REQUEST_TEMPLATE.md` :
   aucun `<...>` restant, ligne `Ticket : #{{NUMERO}}`, jamais Closes, Fixes ni Resolves.
3. `gh pr create --draft --base {{BASE}} --head {{BRANCHE}} --title "{{TITRE_PR}}" --body-file {{FICHIER_CORPS}}`.
4. Si une mise à jour du corps est nécessaire : `gh pr edit` échoue (Projects classic), utilise
   `gh api -X PATCH repos/{{DEPOT}}/pulls/NUMERO_PR -F body=@{{FICHIER_CORPS}}`.

## Contrôles après
`gh api repos/{{DEPOT}}/pulls/NUMERO_PR --jq '{draft,merged,state,base:.base.ref,sha:.head.sha}'` :
draft vrai, merged faux, base {{BASE}}, sha égal à `git rev-parse HEAD`.
`git ls-remote origin refs/heads/{{BRANCHE}}` égal à HEAD. Ne fusionne rien, ne sors pas du brouillon,
n'active aucune fusion automatique, ne ferme aucun ticket.

## Compte rendu
URL de la PR, SHA poussé, les trois sorties de contrôle, ce que tu n'as pas pu vérifier.
