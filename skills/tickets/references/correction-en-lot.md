# Corriger un lot de tickets existants

À utiliser pour des corrections liées : dépendances, preuves, sensibilité ou critères d’acceptation. Le feu vert du lot autorise la correction des tickets, pas leur exécution.

## Avant de proposer

- Relire les issues, les notes, les Specs et le Plan de travail. Utiliser les numéros GitHub réels pour les références ; distinguer les identifiants du plan.
- Rapprocher les critères de leur source. Relever les critères manquants et les doublons. Un critère déplacé garde une destination explicite dans le ticket d’origine. Un contrôle utile répété n’est pas un doublon à supprimer.
- Un critère qui dépend d’un livrable ultérieur reste dans le ticket qui peut le prouver. Distinguer une preuve d’intégration de la preuve en usage réel, sans créer de dépendance circulaire.
- Contrôler que les dépendances ne forment pas de cycle avant et après correction. Présenter l’impact sur l’ordre de travail et signaler les hypothèses comme telles.

## Présenter et appliquer

- Distinguer les corrections de rédaction des changements de décision (preuve, sensibilité, dépendance ou autorisation). Présenter l’avant/après par ticket et attendre l’accord explicite sur le lot.
- Préparer les changements à blanc avant toute écriture. Vérifier que les textes à remplacer correspondent à l’état relu et que la destination de chaque critère est définie.
- Après accord, conserver les versions d’origine, modifier le corps de l’issue et la note correspondante, puis indiquer brièvement la correction. Reporter les décisions dans leur journal. Ne pas modifier une note de suivi GitHub générée.

## Prouver la correction

Relire les issues et les notes après écriture. Vérifier que les critères concordent, que leurs destinations sont tracées, que les dépendances restent sans cycle et que les statuts et autorisations n’ont pas changé par effet de bord.
