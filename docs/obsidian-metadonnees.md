# Métadonnées de projet dans Obsidian

Chaque projet porte ses informations dans le frontmatter (l'en-tête entre deux lignes `---`) de sa note `<racine>/<Nom>.md`. La note synchronisée fait foi. Il n'existe ni base ni copie des métadonnées à côté.

Le code est dans `scripts/vault/metadonnees.py`. Il tourne sous Linux et macOS, sans bibliothèque à installer.

## Contrat

| Clé | Valeurs | Écrite par le rôle |
| --- | --- | --- |
| `harness_id` | UUID v4, créé une fois | initialisation |
| `harness_racine` | chemin relatif au coffre, pour information | initialisation |
| `harness_niveau` | `light`, `standard`, `advanced` | qualification |
| `harness_risques` | liste d'identifiants de modules de risque | qualification |
| `harness_techno` | texte libre ou vide | qualification |
| `harness_mobile` | `aucun`, `responsive`, `pwa`, `natif`, `a-qualifier` | qualification |
| `harness_incubation` | `true` ou `false` | qualification |
| `harness_fils` | liste des fils rattachés au projet | association |

Un fil est une conversation d'agent, repérée par un identifiant que le module ne cherche pas à interpréter.

Les autres clés et le corps de la note restent tels quels.

## Autorité

Les droits sont écrits dans `<DOSSIER_AUTORITE>/autorisations.json`, un fichier propre à chaque installation. Le module refuse un dossier placé dans le coffre.

```json
{
  "coffre": "/chemin/absolu/du/coffre",
  "projets": {
    "Mon-appli": {"roles": ["initialisation", "qualification", "association"]}
  }
}
```

La clé d'un projet est sa racine, relative au coffre. Vous écrivez les entrées et les rôles à la main.

À la première initialisation, le module ajoute `identite`, une empreinte SHA-256 du `harness_id` et de la racine. L'identifiant lui-même n'est écrit que dans la note, qui reste la source de vérité. L'empreinte sert seulement à repérer une modification.

Un `harness_id` supprimé ou modifié dans une note déjà initialisée bloque toutes les opérations, y compris quand la note entière a disparu. Rien n'est restauré automatiquement. Retrouvez la bonne version de la note dans l'historique LiveSync. Un identifiant que l'autorité ne connaît pas n'est jamais adopté. Pour une deuxième autorité sur un projet déjà initialisé, recopiez vous-même la valeur `identite`.

Une autorité au premier format, avec `harness_id` en clair, est convertie à la première écriture.

## Rôles

`initialisation` crée la note si elle manque, ou ajoute `harness_id` et `harness_racine` absents.

`qualification` écrit les cinq clés de qualification d'un projet déjà initialisé.

`association` rattache un fil. C'est un troisième droit, parce qu'aucun des deux rôles précédents ne doit écrire `harness_fils`. Le module vérifie la preuve de fil, le `harness_id` annoncé, la racine du fil, la valeur de `harness_racine` et qu'aucune autre note du coffre ne porte déjà ce fil.

La lecture demande seulement que le projet ait au moins un rôle dans l'autorité.

### Un fichier d'autorité par rôle

Le rôle est choisi par celui qui lance la commande. La séparation tient uniquement au fichier d'autorité qu'on lui fournit. Nous recommandons un fichier distinct par rôle, chacun dans son dossier, qui n'accorde que ce rôle.

L'autorité d'initialisation produit `identite` et `secret-fils`. Recopiez la valeur `identite` dans les deux autres. Pour celle d'association, copiez aussi le secret avec `cp -p`, qui garde le mode 0600 et n'affiche rien. Les autorités de qualification et d'association peuvent être en lecture seule pour l'agent qui les utilise. Celle d'initialisation doit rester modifiable.

## Preuve de fil

Un fil ne se rattache qu'avec une preuve remise par celui qui le lance. C'est une signature (HMAC-SHA256) du fil, du `harness_id` et de la racine. Elle ne vaut ni pour un autre fil ni pour un autre projet.

`initialiser` crée le secret `secret-fils` dans le dossier d'autorité, lisible par son seul propriétaire (mode 0600). Il n'est jamais écrit dans une note ni affiché. `prouver` calcule la preuve et l'affiche. Envoyez-la directement à `lier` par un tube ou un fichier. Il n'existe pas d'option pour la passer en argument, car les arguments sont visibles dans la liste des processus.

Qui peut lire le secret peut fabriquer des preuves. Les fils ne doivent donc pas avoir accès au dossier d'autorité.

## Utilisation

```bash
V="scripts/vault/vault_projets.py metadonnees --autorite /chemin/autorite"
python3 $V initialiser Mon-appli --role initialisation
python3 $V lire Mon-appli
python3 $V qualifier Mon-appli --role qualification --valeurs '{"harness_niveau": "light"}' --empreinte EMPREINTE
python3 $V prouver Mon-appli --role association --fil ID_DU_FIL | python3 $V lier Mon-appli --role association --fil ID_DU_FIL --id HARNESS_ID --racine /chemin/absolu/du/coffre/Mon-appli
```

`lier` lit la preuve sur l'entrée standard, ou dans le fichier donné par `--preuve-fichier`.

`lire` rend une empreinte, un résumé du contenu de la note. Repassez-la avec `--empreinte` pour refuser l'écriture si la note a changé entre-temps. Le code de sortie vaut 0 si tout va bien, 2 pour un refus et 3 pour un conflit. Un conflit répond `{"ecrit": false, "motif": "conflit", "message": "..."}`.

Le coffre vient de l'autorité. Les réglages `VAULT_PROJETS` et `RACINE_PROJETS` ne sont pas utilisés par cette sous-commande.

## Garde

Le garde est la porte d'accès à la racine d'un projet. Il refuse les chemins absolus, `..`, les liens symboliques (même ceux qui restent à l'intérieur), les fichiers à liens durs, la racine remplacée par un lien, les caractères invisibles ou sans définition (catégories Unicode Cc, Cf, Cs, Co, Cn), les sélecteurs de variation, les noms hors forme NFC, les fausses barres obliques, le mélange d'alphabets dans un même nom et deux noms qui ne diffèrent que par la casse ou la forme Unicode.

`harness_racine` ne donne aucun droit. La modifier ne change pas l'endroit où le module écrit.

La racine est ouverte une seule fois, et tous les fichiers sont manipulés à partir de cette ouverture. Juste avant de remplacer la note, le module vérifie que le dossier ouvert est toujours celui qui se trouve à l'emplacement attendu. Un déplacement dans le très court instant qui suit cette vérification ne peut pas être détecté.

## Conflits et reprise

Chaque écriture verrouille le fichier `.harness.verrou` de la racine. Deux écrivains du module passent donc l'un après l'autre, même avec des autorités différentes. Ce fichier reste en place : excluez-le de Git.

La note est écrite dans un fichier temporaire puis remplacée d'un seul coup. Juste avant ce remplacement, le module relit la note et compare son contenu, son numéro de fichier (inode) et son type. Si elle a changé ou est devenue un lien symbolique, rien n'est écrit. Un fichier voisin comme `Mon-appli.conflict...`, `Mon-appli.sync-conflict-...` ou `Mon-appli (Conflicted copy ...)` bloque toute écriture. Comparez les deux versions, gardez la bonne, supprimez l'autre, puis relancez.

Avant de créer un fichier temporaire, le module note son intention dans le dossier `.harness-tmp/`, puis le numéro de fichier obtenu. Excluez aussi ce dossier de Git.

Après une coupure, relancez la même commande. Un temporaire abandonné n'est retiré que si ce journal prouve que le module l'a créé (même numéro de fichier et contenu annoncé, ou fichier vide). Tout autre fichier au nom ressemblant est gardé et cité dans la réponse sous `residus`. Ouvrez-le, puis supprimez-le vous-même s'il est inutile. Un temporaire à moitié écrit entre dans ce cas.

Si la relance annonce un conflit à cause de `--empreinte`, l'écriture avait peut-être abouti. Vérifiez avec `lire`.

## Limites connues

Écart avec la V2, constaté le 4 décembre 2026 : le module ne connaît aucun dossier d'incubation. La V2 demande que la qualification puisse écrire dans le seul dossier qui lui est attribué sous `_Harness/Onboarding`, puis que l'initialisation puisse créer le dossier du projet et y transférer l'incubation. Ici, `harness_incubation` est une simple valeur vrai ou faux. La qualification écrit des clés dans la note d'un projet déjà initialisé, et aucun transfert n'existe.

Le rôle est choisi par le lanceur et le module ne l'authentifie pas. Voir "Un fichier d'autorité par rôle".

Un commentaire en fin de ligne sur une propriété `harness_` que le module modifie est perdu. Il en va de même d'un commentaire placé à l'intérieur d'une liste réécrite.

Avec plusieurs autorités d'association, deux rattachements simultanés du même fil à deux projets ne se voient pas. Gardez-en une seule.

Le garde protège ce qui passe par le module. Il ne remplace pas les droits du système sur le coffre.

LiveSync, Obsidian et les éditeurs ne prennent pas le verrou du module. Un changement arrivé entre la dernière comparaison et le remplacement est écrasé sans message. Cette fenêtre est très courte mais réelle. Elle ne peut pas être fermée sans un verrou côté LiveSync. En cas de doute, l'ancienne version se cherche dans l'historique LiveSync.

Deux appareils hors ligne peuvent rattacher le même fil à deux projets. La collision n'apparaît qu'après la synchronisation, au prochain rattachement de ce fil.

Le nommage des fichiers de conflit de LiveSync n'a pas été trouvé dans sa documentation. Les motifs reconnus sont ceux cités plus haut. Un conflit gardé seulement dans la base de LiveSync, sans fichier, reste invisible.

La recherche de collision relit les notes `.md` du coffre, hors dossiers cachés et `node_modules`.

Seules les formes simples de l'en-tête sont comprises pour les clés `harness_` (texte, vrai ou faux, liste). Toute autre forme est refusée. Un en-tête qui contient une clé complexe (`? `), une ancre (`&`), un alias (`*`), une étiquette (`!`), une directive ou un second document est refusé en entier, même si ces signes ne touchent pas une clé `harness_`. Entre guillemets ou au milieu d'un texte, ils restent permis. Une clé entre guillemets écrite avec un échappement, par exemple `"harness\x5ffils"`, n'est pas reconnue : le module ne la voit pas.

Un nom de dossier avec une espace insécable, un emoji composé ou à sélecteur de variation, ou un mélange latin et grec est refusé.

Le remplacement garde le mode, les droits étendus (ACL) et les attributs du fichier. Une note sans ACL n'en reçoit pas des droits par défaut du dossier. Le propriétaire devient le compte qui écrit.

Entre deux opérations, la substitution d'une racine par un autre vrai dossier n'est repérée que par le `harness_id` de sa note.
