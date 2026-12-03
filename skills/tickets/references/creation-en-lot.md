# Créer un lot de tickets (plus de cinq)

À lire quand le découpage validé tient dans une note de proposition (fiches complètes, critères recopiés) et que le "go" vaut pour tout le lot.

## Avant de créer

1. **Contrôler les critères recopiés contre leur source.** Une proposition recopie souvent les critères des Specs en les coupant ("..." en fin de ligne). Chaque critère porte un identifiant (`XXX-NN-An`) : le rechercher dans la ligne `Critères d'acceptation` des Specs (cellule séparée par `<br>`), vérifier que le texte tronqué est un préfixe du texte complet, puis le remplacer par le texte complet. Comparer aussi les autres critères au mot près : un écart signale une proposition périmée. Pourquoi : un agent qui réalise le ticket ne relira pas les Specs ; un critère coupé est un critère deviné.
2. **Appliquer les exceptions du plan avant d'écrire les corps.** Si le plan déroge à la définition commune pour un ticket (par exemple CI verte impossible tant que la CI n'existe pas), remplacer la ligne commune par l'exception et ses contrôles de remplacement, dans l'issue comme dans la note. Ne rien changer d'autre : périmètre, dépendances, estimations et marques "sensible" restent ceux validés.
3. **Valider à blanc.** Produire tous les corps et notes sans appeler GitHub : 0 critère tronqué, 0 écart avec les Specs, aucune dépendance citant un ticket pas encore créé, aucun `Closes`/`Fixes`/`Resolves` suivi d'un numéro (le mot seul, dans une règle écrite, n'est pas un problème : tester le motif avec un chiffre derrière), 0 doublon dans `gh issue list`.

## Créer

- Un script unique, relançable : il écrit un fichier d'état (plan → numéro, url, note) après chaque issue et saute ce qui est déjà fait. Une coupure en cours de lot ne crée alors ni doublon ni trou.
- Ordre : celui des dépendances, pas celui des numéros du plan. Dans "Dépend de", remplacer chaque code du plan par `#<n> (T<xx>)` avec le numéro rendu par GitHub ; les dépendances non-tickets (jalon, avis, accord) restent en texte.
- Par ticket : `gh issue create` → lire le numéro dans l'adresse rendue → `gh issue edit` pour ajouter la ligne `Note :` → écrire la note (refuser d'écraser un fichier existant).
- Un ticket sensible reçoit dans l'issue et la note : "second go écrit avant le code".
- Notes en `agent: local`, `execution: En attente` : la création ne lance rien.

## Vérifier (preuve du bilan)

Un tableau code du plan / issue / note, relu depuis GitHub et le disque, pas depuis le script : titre commence par le code, `numero` et `issue` de la note égaux au numéro, ligne `Note :` de l'issue égale au nom du fichier, étiquette présente, nombre de critères, "Dépend de" et "Sensible" lus. Puis rattachement au Project (voir l'étape 5). Enfin, passer la note de proposition en `statut: cree` et y ajouter le tableau de correspondance ; noter le "go" au journal des décisions.
