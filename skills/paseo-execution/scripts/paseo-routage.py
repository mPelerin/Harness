#!/usr/bin/env python3
"""Routage déterministe à partir des quotas déclarés, sans accès réseau."""
import argparse
import datetime as dt
import json
import math
import sys

FOURNISSEURS = ('claude', 'codex')

def date(s):
    try:
        d = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except (ValueError, TypeError, AttributeError):
        return None

def bande(p):
    return 'inconnu' if p is None else 'normal' if p < 60 else 'favoriser-autre' if p < 80 else 'reserve-prioritaire' if p < 90 else 'bascule'

def etats(documents, maintenant, cours):
    valeurs = {p: [] for p in FOURNISSEURS}
    invalide = set()
    for doc in documents:
        entries = doc if isinstance(doc, list) else [doc] if isinstance(doc, dict) and 'provider' in doc else doc.get('providers') if isinstance(doc, dict) else None
        if isinstance(entries, dict):
            entries = [dict(v, provider=k) for k, v in entries.items() if isinstance(v, dict)]
        if not isinstance(entries, list): raise ValueError('structure usage illisible')
        for item in entries:
            if not isinstance(item, dict):
                continue
            p = item.get('sourceId', item.get('provider'))
            if not isinstance(p, str) or p not in valeurs:
                continue
            report = item.get('report', item)
            if not isinstance(report, dict) or ('report' in item and report.get('status') != 'available') or ('report' not in item and 'status' in report and report['status'] not in ('available', 'ok')):
                invalide.add(p); continue
            windows = report.get('windows')
            if not isinstance(windows, list):
                invalide.add(p); continue
            compte = []
            for w in windows:
                if not isinstance(w, dict):
                    invalide.add(p); continue
                scope = w.get('scope', w.get('model'))
                if scope and (isinstance(scope, dict) and (scope.get('model') or scope.get('type') in ('model', 'model-specific')) or isinstance(scope, str) and scope.lower() not in ('account', 'compte', 'global')):
                    continue
                nom = w.get('id', w.get('label', ''))
                if not isinstance(nom, str):
                    invalide.add(p); continue
                if any(x in nom.lower() for x in ('opus', 'sonnet', 'haiku', 'model:')):
                    continue
                n = w.get('usedPct', w.get('used_percent'))
                if isinstance(n, bool) or not isinstance(n, (int, float)) or not 0 <= n <= 100 or not math.isfinite(n):
                    invalide.add(p); continue
                reset = date(w.get('resetsAt', w.get('resets_at')))
                duree = w.get('durationSeconds')
                cinq_heures = duree == 18000 if 'durationSeconds' in w else nom.strip().lower() in ('five_hour', '5h', '5 h', '5-hour', '5 hour', 'session', 'current session')
                if cinq_heures and reset and dt.timedelta(0) <= reset - maintenant <= dt.timedelta(minutes=20):
                    n /= 2
                compte.append((n, nom))
            if not compte:
                invalide.add(p)
            valeurs[p].extend(compte)
    result = {}
    for p in FOURNISSEURS:
        if p in invalide or not valeurs[p]:
            result[p] = {'pression': None, 'bande': 'inconnu', 'fenetre_determinante': None}
        else:
            n, nom = max(valeurs[p])
            n += 3 * cours[p]
            result[p] = {'pression': n, 'bande': bande(n), 'fenetre_determinante': nom}
    return result

def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='commande', required=True)
    e = sub.add_parser('etat'); e.add_argument('fichier', nargs='?'); e.add_argument('--usage', action='append')
    c = sub.add_parser('choisir'); c.add_argument('--role', required=True, choices=['dev','correction','revue','re-revue']); c.add_argument('--priorite', choices=['normale','prioritaire'], default='normale'); c.add_argument('--complexite', choices=['faible','normale','haute'], default='normale'); c.add_argument('--risque', choices=('eleve','sensible')); c.add_argument('--codeur', choices=FOURNISSEURS); c.add_argument('--en-cours', default='claude=0,codex=0'); c.add_argument('--urgence-extreme-autorisee', action='store_true'); c.add_argument('--usage', action='append', required=True); c.add_argument('--maintenant')
    e.add_argument('--maintenant')
    a = parser.parse_args()
    try:
        cours = dict.fromkeys(FOURNISSEURS, 0)
        if a.commande == 'choisir':
            for pair in a.en_cours.split(','):
                k, v = pair.split('='); n = int(v)
                if k not in cours or n < 0: raise ValueError('missions invalides')
                cours[k] = n
        paths = (a.usage or []) + ([a.fichier] if getattr(a, 'fichier', None) else [])
        docs = [json.load(open(p, encoding='utf-8')) for p in paths] if paths else [json.load(sys.stdin)]
        now = date(a.maintenant) if a.maintenant else dt.datetime.now(dt.timezone.utc)
        if now is None: raise ValueError('date invalide')
        state = etats(docs, now, cours)
        if a.commande == 'etat': print(json.dumps(state, ensure_ascii=False)); return 0
        review = a.role in ('revue', 're-revue')
        if review and not a.codeur: raise ValueError('codeur requis pour la revue')
        possible = [p for p in FOURNISSEURS if state[p]['bande'] not in ('inconnu','bascule') and (state[p]['bande'] != 'reserve-prioritaire' or a.priorite == 'prioritaire')]
        urgence = False
        if not review and a.complexite == 'haute':
            ordinaires = [p for p in possible if p == 'codex']
            if not ordinaires and a.urgence_extreme_autorisee and possible:
                urgence = True
            else:
                possible = ordinaires
        if not possible:
            print(json.dumps({'erreur':'aucun fournisseur éligible : arbitrage humain', 'etat':state}, ensure_ascii=False)); return 3
        if review:
            prefere = 'claude' if a.codeur == 'codex' else 'codex'
            p = prefere if prefere in possible else possible[0]
            model = 'claude-sonnet-5-5' if p == 'claude' else 'gpt-6.2-sol'; effort = 'medium'
            independance = p != a.codeur
        else:
            p = possible[0]
            if len(possible) == 2:
                x,y = possible
                diff = state[x]['pression'] - state[y]['pression']
                p = min(possible, key=lambda q:(cours[q], q)) if abs(diff) <= 2 else min(possible, key=lambda q:state[q]['pression'])
            model = ('claude-sonnet-5-5' if p == 'claude' else 'gpt-6.2-sol') if urgence else ('claude-haiku-5-5' if p == 'claude' else 'gpt-6.1-terra')
            effort = ('low' if a.complexite == 'faible' else 'medium') if p == 'claude' else ('high' if a.complexite == 'haute' else 'medium')
            if urgence: effort = 'medium'
            independance = None
        print(json.dumps({'fournisseur':p,'modele':model,'effort':effort,'mode_conseille':'auto' if p == 'claude' else 'auto-review','raison':'urgence extrême : aucun exécutant ordinaire éligible' if urgence else 'quota éligible et rôle compatible','independance_fournisseur':independance,'revue_preventive_requise':a.complexite == 'haute' or a.risque in ('eleve','sensible'),'etat':state}, ensure_ascii=False)); return 0
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr); return 1

if __name__ == '__main__': sys.exit(main())
