# Matrice des rôles et des modèles Paseo

Politique V0.1 des agents délégués par `paseo-execution` uniquement. Elle ne s'applique pas aux
profils Hermès ni à d'autres workflows. Aucun recours automatique à Opus ou à un autre modèle.

| Rôle | Modèle | `--provider` | `--thinking` |
| --- | --- | --- | --- |
| Développement | Claude Code Sonnet 5.5 | `claude/claude-sonnet-5-5` | `high` |
| Correction | Claude Code Sonnet 5.5 | `claude/claude-sonnet-5-5` | `high` |
| Revue et re-revue | Codex GPT-6.2-sol | `codex/gpt-6.2-sol` | `medium` |

Avant tout lancement, `paseo provider models claude --json` et `paseo provider models codex --json`
doivent confirmer l'identifiant et l'effort (`thinkingOptionIds`). `paseo run --help` indique la syntaxe
locale. Pour réutiliser une session, vérifier que le modèle et l'effort attendus sont conservés.
Si l'un des deux est indisponible ou non vérifiable, s'arrêter et demander : aucune substitution silencieuse.
