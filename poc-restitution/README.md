# Pont ChatGPT vers Hermès (serveur de test)

Un seul serveur MCP (le protocole qui permet à ChatGPT d'appeler des outils), sans dépendance, à l'écoute sur 127.0.0.1 seulement.

## Démarrage de l'unité

Remplacez `<CODE>` par le dossier qui reçoit le code et `<CLE>` par le fichier de clé du profil orchestrator. Seuls les chemins figurent dans la commande.

```sh
PASEO_POC_PORT=18761 /usr/bin/node --permission \
  --allow-fs-read=<CODE>/ \
  --allow-fs-read=/srv/paseo-phase-06/lot2-espace-test/cible.json \
  --allow-fs-read=<CLE> \
  <CODE>/http.mjs \
  --cible /srv/paseo-phase-06/lot2-espace-test/cible.json \
  --cle <CLE>
```

`--permission` est le contrôle d'accès de Node. Sans droit d'écriture accordé, le processus ne peut écrire aucun fichier. Il ne peut pas non plus lancer un autre programme.

Fichiers à copier dans `<CODE>` : `http.mjs`, `server.mjs`, `synthetique.mjs`, `hermes.mjs`, `mission.html`.

## Geste dans ChatGPT

Après le remplacement du code, rafraîchissez le connecteur pour qu'il relise la liste des outils.

## Essai local

```sh
./lancer-essai.sh /chemin/vers/cible.json   # faux Hermès, port 18762
node --test                                 # depuis ce dossier
```

Le démarrage exige un chemin de cible et un mode, `--faux` ou `--cle`. En mode réel, la cible doit être la référence figée dans `server.mjs` (profil orchestrator, projet p_1cebc2e2, dossier /srv/paseo-phase-06/lot2-espace-test). Le faux Hermès refuse le port 18761.

## Outils

| Outil | Entrée | Effet |
| --- | --- | --- |
| `hermes_test_declencher` | vide, `{}` | Seul envoi réel. Brief figé "Dire bonjour." |
| `hermes_mission_etat` | `mission_id` | Donne l'état |
| `hermes_mission_resultat` | `mission_id` | Donne le résultat s'il est prêt |
| `hermes_mission_ouvrir` | `cible`, `brief` (500 caractères au plus), `mission_id` facultatif | Refusé en mode réel |
| `mission_test_*` (quatre outils) et la carte | inchangés | Essai synthétique, sans Hermès |

Les outils `hermes_*` exigent `openai/session` et `openai/subject`, deux chaînes non vides. Les outils `mission_test_*` gardent leur règle d'origine, qui n'exige que la session. Les deux familles ont chacune leurs missions.

## Le déclencheur

- Un fil produit une seule exécution tant que le serveur tourne. Rappeler l'outil retrouve la mission. Après une heure, elle devient indisponible et le fil n'en relance pas.
- Au plus 100 exécutions entre deux démarrages.
- L'appelant ne choisit rien. Le corps envoyé est `{"input":"Dire bonjour.","session_id":"poc06-<mission>"}` et l'identifiant vient du serveur.
- Une seule adresse, `http://127.0.0.1:8642/p/orchestrator/v1/runs`, puis la lecture sous cette adresse. Redirection refusée, 8 secondes au plus, réponse de 64 Kio au plus.
- Sans clé lisible et bien formée, aucune requête ne part et le fil garde son essai. Après tout autre échec, la mission reste "incertaine" et rien n'est renvoyé.
- La restitution se fait par **consultation**. Le serveur ne lit et n'envoie rien de lui-même. La carte synthétique garde son propre essai d'envoi, fait par le composant dans ChatGPT.

## Prouvé

Par les tests, avec un faux serveur local et des clés de fixture : les points ci-dessus et l'isolation entre deux paires de métadonnées différentes. Cette isolation ne prouve pas d'où viennent ces paires. Un essai de bout en bout tourne sous `--permission` sans droit d'écriture.

Un résultat Hermès qui contient la valeur exacte de la clé, seule ou précédée de `Bearer`, est refusé avec `HERMES_INDISPONIBLE` sans être recopié. Une clé découpée ou encodée n'est pas reconnue.

Les outils synthétiques et la carte viennent du serveur servi. `mission.html` est identique octet pour octet et seul le mode stdio a été retiré de son serveur.

Le scénario ChatGPT visible a été prouvé auparavant avec ce serveur de départ. Il n'a pas été rejoué ici.

## Non prouvé ou bloqué

- **Le rattachement natif au projet Hermès n'est pas prouvé.** `/v1/runs` n'accepte ni projet ni dossier. Le projet et le dossier affichés décrivent la cible visée. Ils ne sont pas envoyés. `hermes_mission_ouvrir` reste donc refusé en mode réel.
- Aucune requête n'a été envoyée au vrai Hermès. Le brief "Dire bonjour." n'a servi que contre des faux.
- Rien n'est prouvé sur la restitution en arrière-plan.

## Risques résiduels ouverts : décision de l'utilisateur attendue

Les deux premiers risques ne se corrigent pas dans le code du pont. Tant qu'ils sont ouverts, ni le confinement d'Hermès ni l'authenticité du fil ne sont assurés.

- **Hermès peut agir hors du périmètre du projet.** Aucune restriction native n'existe sur `/v1/runs` pour les outils, les droits ou le dossier. La [documentation officielle](https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server) (page sans date, lue le 2026-12-04) annonce que l'agent dispose de tous ses outils, terminal compris. Le pont fige la requête, pas ce que l'agent fait ensuite. Un brief figé n'est pas un confinement. La frontière d'écriture demandée par le plan V2 n'est pas prouvée.
- **Le fil n'est pas authentifié par le pont.** Il croit la paire `openai/session` et `openai/subject` qu'il reçoit et ne vérifie pas sa provenance. Celle-ci dépend entièrement du canal authentifié du connecteur, que le pont ne contrôle pas et qui n'est pas prouvé ici. Qui peut joindre le port peut inventer une paire et déclencher le brief, au plus 100 fois par démarrage. Qui connaît la paire d'un autre fil et son `mission_id` peut lire sa mission.
- Les missions vivent en mémoire. Un redémarrage les oublie et rend un essai à chaque fil.
- Le format des réponses Hermès vient de la documentation. Il reste à confirmer au premier essai réel.
