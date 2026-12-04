#!/usr/bin/env python3
"""Contrôle strict avant lancement et contrôle de l'agent observé."""
import argparse
import json
import sys

MODELES = {'claude': {'claude-haiku-5-5', 'claude-sonnet-5-5'}, 'codex': {'gpt-6.1-terra', 'gpt-6.2-sol'}}

def refuse(message):
    print(message, file=sys.stderr)
    return 1

def main():
    p = argparse.ArgumentParser(); s = p.add_subparsers(dest='cmd', required=True)
    l = s.add_parser('lancement')
    for opt in ('role', 'provider', 'model', 'thinking', 'mode'): l.add_argument('--'+opt, required=True)
    l.add_argument('--catalogue'); l.add_argument('--urgence-extreme-autorisee', action='store_true')
    r = s.add_parser('runtime')
    for opt in ('attendu-provider', 'attendu-model', 'attendu-thinking', 'agent'): r.add_argument('--'+opt, required=True)
    a = p.parse_args()
    try:
        if a.cmd == 'runtime':
            with open(a.agent, encoding='utf-8') as f: agent = json.load(f)
            if not isinstance(agent, dict): return refuse('agent illisible')
            agent = agent.get('agent', agent)
            if not isinstance(agent, dict): return refuse('agent illisible')
            provider = agent.get('provider'); model = agent.get('model'); thinking = agent.get('thinking')
            if (provider, model, thinking) != (a.attendu_provider, a.attendu_model, a.attendu_thinking): return refuse('runtime différent ou invérifiable')
            print('runtime conforme'); return 0
        mode = a.mode.lower().replace('_','-').replace(' ','-')
        if 'bypass' in mode or 'full-access' in mode: return refuse('mode interdit')
        if a.provider not in MODELES or a.model not in MODELES[a.provider]: return refuse('modèle ou fournisseur interdit')
        if a.role not in ('dev','correction','revue','re-revue'): return refuse('rôle invalide')
        if a.role in ('dev','correction'):
            if a.model in ('claude-sonnet-5-5','gpt-6.2-sol') and not a.urgence_extreme_autorisee: return refuse('urgence extrême non autorisée')
            efforts = {'claude-haiku-5-5':('low','medium'), 'gpt-6.1-terra':('medium','high'), 'claude-sonnet-5-5':('medium',), 'gpt-6.2-sol':('medium',)}
            if a.thinking not in efforts[a.model]: return refuse('effort interdit')
        elif a.model not in ('claude-sonnet-5-5','gpt-6.2-sol') or a.thinking != 'medium': return refuse('modèle ou effort de revue interdit')
        if not a.catalogue: return refuse('catalogue absent : effort non vérifié')
        with open(a.catalogue, encoding='utf-8') as f: catalogue = json.load(f)
        models = catalogue if isinstance(catalogue, list) else catalogue.get('models', [])
        if not isinstance(models, list): return refuse('catalogue illisible')
        if not any(isinstance(m, dict) and m.get('id') == a.model and a.thinking in m.get('thinkingOptionIds', []) for m in models): return refuse('modèle ou effort absent du catalogue')
        print('lancement conforme'); return 0
    except (OSError, ValueError, TypeError) as exc: return refuse('contrôle impossible : '+str(exc))

if __name__ == '__main__': sys.exit(main())
