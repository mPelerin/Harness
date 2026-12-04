# Niveaux, modules de risque et technologie

Chaque projet peut dire à quel point il faut le contrôler. La réponse est écrite dans sa note du vault. Le contrat des métadonnées est dans `metadonnees-projet.md`.

## Où sont les règles

| Fichier | Contenu |
| --- | --- |
| `methode/socle.toml` | Ce qui vaut toujours : les trois portes et les contrôles de base |
| `methode/niveaux.toml` | Les niveaux, l'incubation et la qualification mobile |
| `methode/risques.toml` | Les modules de risque |
| `profils/<nom>/profil.toml` | Les technologies |

## Les commandes

Depuis le dossier du moteur. `PROJET` est le dossier du projet dans le vault.

```bash
python3 scripts/niveaux.py resoudre PROJET                  # voir, sans rien changer
python3 scripts/niveaux.py qualifier PROJET --niveau light --risque paiement
python3 scripts/niveaux.py monter PROJET advanced           # monter, ou sortir de l'incubation
python3 scripts/profils.py liste
python3 scripts/profils.py appliquer python-api PROJET --essai
```

`qualifier` ajoute seulement ce qui manque. Lancé deux fois, il répond "déjà à jour". Une valeur déjà choisie est gardée. `monter` ne descend jamais. Pour baisser un niveau ou retirer un module, modifiez vous-même la note.

## Les niveaux

| | Light | Standard | Advanced |
| --- | --- | --- | --- |
| Portes | les trois | les trois | les trois |
| Angles de revue, changement avec logique | 1, 2, 3, 4 et 7 | les 8 | les 8 |
| Angles de revue, changement sans logique | 1, 4 et 7 | 1, 4 et 7 | les 8 |
| Relecture par un autre modèle | tickets sensibles | tickets sensibles | toujours |
| Pré-vol strict | avant délégation ou nuit | avant délégation ou nuit | avant tout lot |
| Notes à remplir | huit notes clés | toutes | toutes, et Sécurité, Plan de test, Déploiement jamais écartées |

Un ticket sensible garde ses règles complètes à tous les niveaux.

## Les modules de risque

`donnees-personnelles`, `paiement`, `authentification`, `publication-publique` et `mobile`. Chacun s'active seul. Il ajoute des angles de revue, des notes à remplir et des rappels aux portes existantes.

## Mobile et incubation

La qualification mobile vaut `aucun`, `responsive`, `pwa`, `natif` ou `a-qualifier`. Elle est séparée du module `mobile`.

En incubation, les exigences appliquées sont celles de Light. Le socle et les modules restent entiers.

## Projet déjà existant

Sans métadonnées, un projet est en `standard`, sans module, et sa technologie ne change pas. Les valeurs par défaut de votre instance ne s'appliquent qu'au moment où vous le qualifiez.

## La technologie

Aucune n'est imposée. `nextjs` et `python-api` (démonstration) sont des profils. Toute autre technologie s'écrit `autre:NOM`. Avec `--profil autre`, la note porte `autre`, à préciser ensuite par un profil connu ou par `autre:NOM`. Un profil demandé passe avant `PROFIL_TECHNO_DEFAUT`.

`nouveau-projet <nom>` sans `--profil` et sans `PROFIL_TECHNO_DEFAUT` ne crée plus d'appli Next.js. Il ouvre la mémoire du projet et laisse le choix au cadrage. Pour garder l'ancien réflexe, mettez `PROFIL_TECHNO_DEFAUT=nextjs` dans votre instance.

## Réglages de harness.conf, tous facultatifs

| Variable | Sans valeur | Rôle |
| --- | --- | --- |
| `NIVEAU_DEFAUT` | `standard` | Niveau posé à la première qualification |
| `MODULES_RISQUE_DEFAUT` | aucun | Modules posés à la première qualification, séparés par des virgules |
| `PROFIL_TECHNO_DEFAUT` | choix au cadrage | Technologie posée par défaut |
| `PREFIXE_INSTALL` | installation dans votre dossier personnel | Chemin complet d'une installation parallèle |

## Installer à côté, puis revenir en arrière

Un préfixe est un dossier qui reçoit sa propre copie des liens. Exemple : `~/harness-essai`. Votre installation active ne bouge pas.

```bash
bash scripts/installer.sh --essai --prefixe ~/harness-essai    # à blanc, rien n'est écrit
bash scripts/installer.sh --prefixe ~/harness-essai
bash scripts/verifier-install.sh --prefixe ~/harness-essai
bash scripts/repli.sh --essai --prefixe ~/harness-essai
bash scripts/repli.sh --prefixe ~/harness-essai
```

Les liens visent le clone du moteur qui lance l'installeur. Pour deux versions côte à côte, gardez deux clones.

`repli.sh` annule la dernière installation, y compris une installation faite dans votre dossier personnel avec cette version. Il vérifie tout avant de commencer. Si un fichier a changé depuis, il ne touche à rien. Une installation faite par un moteur plus ancien n'a pas de journal : ses éléments restent dans le dossier de sauvegarde daté.

Les premiers journaux de cette livraison (version `07a26d3`) n'ont pas d'empreinte. Ils restent acceptés si les règles générées portent l'en-tête de l'installeur et ne sont pas plus récentes que le journal. Une retouche qui imiterait cette date ne serait pas vue.

## Limites connues

- Lancer un agent sur le préfixe passe par `CLAUDE_CONFIG_DIR` ([documentation Claude Code](https://code.claude.com/docs/en/claude-directory), consultée le 4 décembre 2026). Ce n'est pas vérifié ici. Une recherche du même jour signale que vos règles actives peuvent être relues en plus.
- Pour OpenCode, un [signalement](https://github.com/anomalyco/opencode/issues/11534) consulté le même jour indique que les règles d'un second dossier peuvent être ignorées. Pas vérifié.
- Les commandes des skills qui citent `~/.config/harness` lisent la configuration active.
- Le parcours `nextjs` est testé avec des doublures, sans réseau.
