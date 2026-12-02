# Matrice des rôles et des modèles Paseo

Cette table ne décide rien : elle relie un rôle à un niveau de `docs/modeles.md` (la source de vérité),
puis à l'identifiant que Paseo expose. Pour changer un niveau, on modifie `docs/modeles.md`, pas ce fichier.

Les profils Hermès (orchestrator, verifier, etc.) ont leur propre politique, dans le fichier de politique
de l'instance (`config/modeles-hermes.json`). Elle ne s'applique pas aux agents Paseo : ne pas la copier ici.

## Rôle, niveau, identifiant

| Rôle | Niveau (docs/modeles.md) | Paseo `--provider` | Mode |
| --- | --- | --- | --- |
| Socle d'un dépôt, guider une commande | Sonnet 5.5 | `claude/claude-sonnet-5-5` | auto |
| Développement d'un ticket | Opus 5.5 | `claude/claude-opus-5-5` | auto |
| PR en brouillon (push, `gh pr create --draft`) | Sonnet 5.5 | `claude/claude-sonnet-5-5` | auto |
| Revue indépendante | Opus 5.5 | `codex/gpt-6.2-sol` | auto-review |
| Ticket sensible ou irréversible (droits, argent, données, architecture), ou revue de ce ticket | Fable 5.2 | `claude/claude-fable-5-2`, revue `codex/gpt-6.2-astra` | auto, auto-review |

Deux questions pour passer d'un niveau à l'autre, comme dans `docs/modeles.md` : une erreur coûterait-elle cher à
défaire, la tâche demande-t-elle beaucoup de réflexion ? Deux oui : Fable. Un oui : Opus. Aucun : Sonnet.
Une revue Codex ne tourne pas dans la famille du dev : c'est ce qui la rend indépendante.

## À vérifier à chaque mission

Les identifiants viennent de Paseo et changent avec les versions. Le préflight les contrôle :

```
paseo-preflight.sh --depot D --modele claude/claude-opus-5-5 --modele codex/gpt-6.2-sol
```

Un modèle absent est un ECHEC : demander à l'utilisateur, ne pas en substituer un autre.
`paseo provider ls` et `paseo provider models <fournisseur>` donnent la liste réelle.

## Preuve du modèle

`paseo inspect <agent>` donne le modèle réellement utilisé et le mode. Citer cette sortie dans le bilan,
pas la configuration voulue. Le coût (`CostUsd`) d'une session réutilisée est ambigu : ne pas l'additionner.
