# Gabarit de projet

Le socle commun à tous les projets du harness. Il ne suppose aucune technologie. Vous n'avez rien à copier à la main : `nouveau-projet` (ou `scripts/profils.py appliquer`) le pose avec le profil choisi dans `profils/` et les outils MCP (`mcp/`).

```bash
nouveau-projet mon-appli --profil nextjs
nouveau-projet mon-api --profil python-api
nouveau-projet mon-outil --profil autre:rust
```

Ce README n'est pas copié dans les projets.

## Ce qu'il contient

| Fichier | À quoi il sert |
| --- | --- |
| `AGENTS.md` | Les règles du projet pour l'agent. Le skill cadrage le remplit. |
| `CLAUDE.md` | Une seule ligne, `@AGENTS.md`, pour que Claude Code lise les mêmes règles qu'OpenCode. |
| `.github/PULL_REQUEST_TEMPLATE.md` | Le modèle de demande de fusion : fait, preuves, fiche QA, et le numéro du ticket (sans `Closes #`). |
| `.github/ISSUE_TEMPLATE/fonction.md` | Le modèle de ticket pour une nouvelle fonction. |
| `.github/ISSUE_TEMPLATE/bug.md` | Le modèle de ticket pour un bug. |
| `.gitignore` | Empêche les fichiers de secrets `.env` d'entrer dans le dépôt. |
| `LICENCES-TIERS.md` | La licence des textes repris de kit-agents-ia. À garder. |

## Les profils

| Profil | Ce qu'il ajoute |
| --- | --- |
| `nextjs` | Lint, format, tests, hooks Git, `npm run verifier`, la CI, Dependabot, et le déploiement Coolify désactivé par défaut et jamais joué en vrai |
| `python-api` | Démonstration sans Next.js : une petite API, ses tests et la CI, sans bibliothèque à installer |
| `autre` | Aucun code. Le socle et les questions à trancher au cadrage |

Un profil est un dossier de `profils/` avec un fichier `profil.toml`, et au besoin `racine/` et `code/`.

## Bon à savoir

GitHub ne lit les modèles du dossier `.github/` que s'ils sont à la racine du dépôt, sur la branche principale.
Dans le dépôt harness, ils dorment donc. Ils s'activent une fois copiés dans un vrai projet.
