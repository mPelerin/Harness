#!/usr/bin/env python3
"""Crochet terminal Hermès : filtre les paramètres Paseo interdits."""
import importlib.util
import json
from pathlib import Path
import re
import sys

spec = importlib.util.spec_from_file_location('paseo_crochet', Path(__file__).with_name('paseo-crochet.py'))
crochet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(crochet)

def main():
    try:
        donnees = json.load(sys.stdin)
        if not isinstance(donnees, dict) or donnees.get('tool_name') != 'terminal':
            return
        entree = donnees.get('tool_input')
        commande = entree.get('command') if isinstance(entree, dict) else None
        if not isinstance(commande, str) or not re.search(r'\bpaseo\b', commande):
            return
        verdict = crochet.classer({'tool_name': 'Bash', 'tool_input': {'command': commande}})
        if verdict == 'erreur':
            try:
                commandes = list(crochet.commandes(commande))
            except ValueError:
                return
            if any(c and Path(c[0]).name == 'paseo' and any(x in ('run', 'send', 'schedule') for x in c[1:]) for c in commandes):
                print(json.dumps({'decision':'block', 'reason':'Paramètre Paseo interdit'}))
    except (ValueError, TypeError):
        return

if __name__ == '__main__': main()
