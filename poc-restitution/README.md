# Pont ChatGPT vers Hermès (serveur de test)

Serveur MCP (le protocole qui permet à ChatGPT d'appeler des outils) sans dépendance, à l'écoute sur 127.0.0.1 seulement.

## Essai local

```sh
./lancer-essai.sh /chemin/vers/cible.json   # faux Hermès, port 18762
node --test                                 # depuis ce dossier
```

Le démarrage exige un chemin de cible et un mode. Rien n'est choisi par défaut.

En mode réel, la cible doit être la référence figée dans `server.mjs` (profil orchestrator, projet p_1cebc2e2, dossier /srv/paseo-phase-06/lot2-espace-test). Sinon le démarrage échoue. Une cible de test n'est admise qu'avec `--faux`, hors port 18761.

```sh
node http.mjs --cible /chemin/vers/cible.json --faux
node http.mjs --cible /chemin/vers/cible.json --cle /chemin/vers/fichier-de-cle
```

Le port vient de `PASEO_POC_PORT` (18762 sinon). Le faux Hermès refuse le port 18761, réservé à l'unité dédiée.

## Outils

| Outil | Entrée | Effet |
| --- | --- | --- |
| `hermes_mission_ouvrir` | `cible` (projet_id, dossier, profil), `brief` (500 caractères au plus), `mission_id` facultatif | Ouvre la mission, ou retrouve la même |
| `hermes_mission_etat` | `mission_id` | Donne l'état |
| `hermes_mission_resultat` | `mission_id` | Donne le résultat s'il est prêt |

Le serveur crée lui-même `mission_id`. Un identifiant inconnu, expiré ou venu d'un autre fil reçoit la même réponse, "Mission indisponible dans ce fil".

Chaque appel doit porter `openai/session` et `openai/subject`, deux chaînes non vides. Sinon les trois outils refusent.

Sans `mission_id`, le même brief dans le même fil retrouve la mission déjà ouverte. Pour une seconde exécution, changez le brief.

La restitution se fait par **consultation**. Le résultat est lu quand le fil le demande. Le serveur n'envoie rien de lui-même.

## Prouvé

- Avec le faux Hermès, par les tests : cible comparée champ par champ, mission liée à son fil, une seule exécution par mission, expiration après une heure, trace sans brief ni clé.
- Le scénario ChatGPT visible a été prouvé auparavant, avec le serveur de départ. Il n'a pas été rejoué avec ce code.

## Bloqué

**Aucun envoi réel n'est possible.** L'API Hermès `/v1/runs` n'accepte ni projet ni dossier (constat du 2026-12-04, noté dans `cible.json`). Une mission envoyée par là ne serait pas rattachée au projet. Le port réel répond donc `RATTACHEMENT_NON_PROUVE` avant toute requête et avant de lire la clé.

Pour débloquer, il faut une preuve native du rattachement. Le code HTTP du port réel suit la [documentation Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server) (page sans date, lue le 2026-12-04). Il n'a jamais été essayé contre le service.

Rien n'est prouvé sur la restitution en arrière-plan.

## Limites

- Les missions vivent en mémoire. Un redémarrage les oublie.
- Le caractère inoffensif du brief n'est pas contrôlé, seule sa longueur l'est.
- Le widget et les outils `mission_test_*` du serveur de départ ne sont pas repris.

## Geste manuel restant

1. L'unité dédiée doit lancer ce code avec `--cible` et un mode. L'ancienne commande sans option ne démarre plus.
2. Après le remplacement du code, rafraîchissez le connecteur dans l'interface ChatGPT pour qu'il relise la liste des outils.
