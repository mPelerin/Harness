# Matrice des rôles et des modèles Paseo

| Rôle | Modèle | Fournisseur Paseo | Effort | Mode conseillé | Restriction |
| --- | --- | --- | --- | --- | --- |
| dev, correction | claude-haiku-5-5 | claude | low, medium | auto | faible ou normale |
| dev, correction | gpt-6.1-terra | codex | medium, high | auto-review (toujours passer `--mode auto-review`) | high pour complexité haute |
| dev, correction | claude-sonnet-5-5 | claude | medium | auto | urgence extrême autorisée explicitement |
| dev, correction | gpt-6.2-sol | codex | medium | auto-review (toujours passer `--mode auto-review`) | urgence extrême autorisée explicitement |
| revue, re-revue | claude-sonnet-5-5 | claude | medium | auto (`--mode auto`) | lecture seule |
| revue, re-revue | gpt-6.2-sol | codex | medium | auto-review (`--mode auto-review`) | lecture seule |

Opus et Astra sont interdits, ainsi que tout mode contenant bypass ou full access. Le catalogue
`paseo provider models` doit confirmer le modèle et l'effort : sans catalogue, refus.

La pression est le maximum des fenêtres de compte, augmenté de 3 points par mission en cours.
Une fenêtre de 5 h qui se réinitialise dans 20 minutes ou moins compte pour moitié ; la fenêtre
hebdomadaire ne bénéficie jamais de cet allègement. Les fenêtres propres à un modèle sont ignorées.
Quota absent, illisible ou non disponible : inconnu, jamais choisi.

| Pression | Bande | Décision |
| --- | --- | --- |
| moins de 60 | normal | admissible |
| 60 à moins de 80 | favoriser-autre | préférer la pression la plus basse |
| 80 à moins de 90 | reserve-prioritaire | missions prioritaires seules |
| 90 et plus | bascule | choisir l'autre fournisseur |

À rôle compatible égal, choisir la pression la plus basse. À deux points près, choisir le moins de
missions en cours puis Claude. Maximum deux tickets indépendants simultanés et deux tentatives par
problème ; ensuite, l'orchestrateur arbitre et conserve les blocages regroupés.

| Codeur | Revue préférée | Secours si indisponible |
| --- | --- | --- |
| Terra | Sonnet | Sol, indépendance fournisseur false |
| Haiku | Sol | Sonnet, indépendance fournisseur false |

Le secours conserve la lecture seule et les restrictions de modèles. Si aucun fournisseur n'est
éligible, demander un arbitrage humain. Le crochet ne voit pas le rôle : les autres règles sont
vérifiées par `paseo-controle-lancement.py`, y compris le runtime après lancement.

Le pilote donne une consigne de lecture seule ; le contrôle vérifie le nom du mode demandé et Git vérifie l’état final du dépôt, sans prouver l’absence d’écritures temporaires ni d’actions hors du dépôt. Le pilote applique la limite de deux tickets ; le routeur ne la contrôle pas. En urgence extrême autorisée, Sonnet medium est le secours actuellement atteignable si aucun exécutant ordinaire n’est éligible ; Sol ne serait atteignable que si des données rendaient Terra inéligible tout en laissant Sol éligible, distinction absente du routeur actuel ; leur revue croisée suit leur fournisseur. Avant un envoi à une session reprise, refaire le contrôle de lancement et vérifier le runtime.
