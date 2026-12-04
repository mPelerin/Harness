# Comment écrire un skill du harness

Le modèle à copier est `skills/test-harness/SKILL.md`.
Ces règles ont été vérifiées le 12 nov. 2026 pour Claude Code et OpenCode.

## Emplacement

- Un dossier par skill, dans `skills/`, au premier niveau.
- Dans ce dossier, un fichier nommé exactement `SKILL.md`, en majuscules.
- installer.sh pose un lien par skill dans `~/.claude/skills/`. Les deux agents lisent ce dossier.

## En-tête (entre les deux lignes "---")

| Champ | Règle |
| --- | --- |
| name | Identique au nom du dossier. Minuscules, chiffres et tirets seulement. Pas d'accent. 64 caractères au plus. |
| description | Dit ce que fait le skill ET quand l'utiliser. 1024 caractères au plus. C'est elle qui déclenche le skill. |

Pas d'autre champ dans l'en-tête, sauf besoin prouvé. Un champ propre à un seul agent casse l'agnostique.

## Corps du skill, toujours dans cet ordre

1. **But** : une ou deux phrases.
2. **Quand l'utiliser** : les demandes qui le déclenchent.
3. **Quand ne pas l'utiliser** : les cas voisins qui prêtent à confusion.
4. **Étapes** : numérotées, une action par étape.
5. **Point d'arrêt** : où l'agent s'arrête et attend l'utilisateur.
6. **Preuve attendue** : ce que la réponse doit contenir pour être valable.
7. **Interdits** : ce que le skill ne fait jamais.

## Style

- En français. Phrases courtes.
- Moins de 200 lignes par SKILL.md. Le détail va dans un sous-dossier `references/`.
- Un seul skill par étape de la méthode. 10 skills au plus au départ.

## Skills avec scripts

| Skill | Ce qu'il apporte | Contrôles |
| --- | --- | --- |
| `paseo-execution` | Pilotage d'agents Paseo jusqu'à la porte 2 : préflight, vérification, combinaison, mesures, crochet anti-délégation (`skills/paseo-execution/scripts/`) | `tests/test_paseo_execution.py`, sans démon ni GitHub (doublures) |

Les scripts de `paseo-execution` refusent root et tournent sous le compte qui possède les dépôts. Le crochet
est un réglage de l'utilisateur, posé par `paseo-installer-crochet.sh` (essai d'abord, sauvegarde, retrait
ciblé). Ses limites sont dans `skills/paseo-execution/references/limites-antirecursion.md`.

## Mettre à jour le moteur installé

Les skills ne sont pas copiés : `installer.sh` pose un lien par skill vers le clone du moteur. Mettre le clone
à jour suffit, sans changer de branche :

1. `git -C <moteur> status --short` vide et `git -C <moteur> branch --show-current` égal à `main`.
2. `git -C <moteur> fetch origin` puis `git -C <moteur> merge --ff-only origin/main`. Un refus veut dire qu'il y
   a des commits locaux : ne pas forcer.
3. Si le clone a des commits ou des modifications locales à garder : cloner le moteur dans un nouveau dossier,
   relancer `scripts/installer.sh` de ce nouveau clone (il remplace les liens et met l'ancien de côté), puis
   repointer les réglages qui citent un chemin : le crochet Paseo (`paseo-installer-crochet.sh --essai`, puis
   sans `--essai`) et, si Hermès lit les skills du moteur, son réglage `skills.external_dirs`, qui doit viser
   le dossier `skills/` du nouveau clone (réglage de l'instance, à changer par l'utilisateur). Vérifier ensuite
   que la liste des skills d'Hermès montre chaque skill une seule fois. L'ancien clone reste intact pour
   revenir en arrière.

Pour essayer une nouvelle version sans toucher à l'active, ou annuler une installation : [niveaux.md](niveaux.md),
rubrique "Installer à côté, puis revenir en arrière".

## Sources

- OpenCode, skills : https://opencode.ai/docs/skills
- Spécification Agent Skills : https://agentskills.io/specification
- Claude Code, skills : https://code.claude.com/docs/en/skills
