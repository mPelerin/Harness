# Qualification du projet

Les valeurs vivent dans la note projet du vault. Leur sens est dans `methode/niveaux.toml`
et `methode/risques.toml` du moteur. `HARNESS` et la lecture : règle R7 du skill projet.

## Au premier entretien

Poser une série, au format de l'étape 4 du skill :

1. **Niveau** : light, standard (recommandé) ou advanced. Reprendre la ligne `pour` de chacun.
2. **Modules de risque**, plusieurs réponses possibles. Poser la `question` de chaque module.
3. **Mobile** : aucun, responsive, pwa, natif, ou à qualifier. Expliquer chaque mot par son `sens`.
4. **Incubation** : un essai aux exigences allégées, oui ou non.

Après l'accord écrit, enregistrer. `--risque` se répète, et disparaît si aucun module n'est retenu.

```bash
python3 "$HARNESS/scripts/niveaux.py" qualifier "$PROJET" --niveau standard --risque authentification --mobile responsive --incubation false
```

La commande n'ajoute que ce qui manque. "déjà à jour" : rien n'a changé. "conservé" : la note
porte déjà un autre choix, rien n'est écrit. Pour monter de niveau ou sortir de l'incubation,
sur demande : `niveaux.py monter "$PROJET" <niveau>`. Pour tout autre changement, l'utilisateur
modifie la note lui-même.

Terminer par `niveaux.py resoudre "$PROJET"` et montrer la sortie.

## La technologie, avec Contraintes techniques

Aucune pile n'est supposée. La choisir d'après les besoins, puis regarder les profils :

```bash
python3 "$HARNESS/scripts/profils.py" liste
python3 "$HARNESS/scripts/profils.py" questions autre
```

Un profil correspond : le proposer avec ses limites. Aucun : garder le profil neutre, poser
ses questions et noter la technologie sous la forme `autre:NOM`. Après l'accord :

```bash
python3 "$HARNESS/scripts/niveaux.py" qualifier "$PROJET" --techno autre:rust
```

Trancher en même temps une qualification mobile restée à "à qualifier", avec `--mobile`.
