#!/usr/bin/env python3
"""Budgets indicatifs et détection de boucles à partir d'événements locaux."""
import argparse
from datetime import datetime, timezone
import json
import sys

BUDGETS = {'dev': {'faible':(8,2),'normale':(15,3),'haute':(30,4)}, 'revue': {'faible':(4,2),'normale':(8,2),'haute':(15,3)}}

def date(s):
    d = datetime.fromisoformat(s.replace('Z','+00:00'))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)

def surveiller(events, now):
    if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
        raise ValueError('événements illisibles')
    errors, relances, dernier_sha, dernier_diff = {}, 0, None, None
    motifs = []; decision = 'continuer'; point = None; progres_depuis_point = False
    for e in events:
        typ = e.get('type')
        if typ == 'point-etape':
            point = e; progres_depuis_point = False
        elif typ in ('commit','diff'):
            val = e.get('sha') if typ == 'commit' else e.get('cle')
            if val and val != (dernier_sha if typ == 'commit' else dernier_diff):
                if typ == 'commit': dernier_sha = val
                else: dernier_diff = val
                errors.clear(); relances = 0; progres_depuis_point = True
        elif typ == 'erreur':
            cle = e.get('cle')
            if isinstance(cle, str) and cle:
                errors[cle] = errors.get(cle, 0) + 1
                if errors[cle] >= 3:
                    decision = 'arbitrer'; motifs.append('boucle improductive : erreur répétée trois fois')
                elif errors[cle] == 2 and decision != 'arbitrer':
                    decision = 'avertir'; motifs.append('erreur répétée deux fois')
        elif typ == 'relance':
            relances += 1
            if relances >= 2:
                decision = 'arbitrer'; motifs.append('deux relances sans progrès')
    if point and not progres_depuis_point and decision == 'continuer':
        minutes = point.get('minutes_avant_point_etape')
        if isinstance(minutes, (int,float)) and not isinstance(minutes, bool) and minutes >= 0 and (now-date(point['t'])).total_seconds() > minutes*60:
            decision = 'avertir'; motifs.append('budget dépassé sans progrès')
    return {'decision':decision, 'motifs':motifs}

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('budget'); b.add_argument('--complexite',required=True,choices=('faible','normale','haute')); b.add_argument('--role',required=True,choices=('dev','correction','revue','re-revue'))
    s=sub.add_parser('surveiller'); s.add_argument('--evenements',required=True); s.add_argument('--maintenant')
    a=p.parse_args()
    try:
        if a.cmd == 'budget':
            minutes, relances=BUDGETS['dev' if a.role=='dev' else 'revue'][a.complexite]
            print(json.dumps({'minutes_avant_point_etape':minutes,'relances_max':relances,'regle':'point d’étape, pas arrêt ; continuer tant que le progrès est constaté'},ensure_ascii=False)); return 0
        with open(a.evenements,encoding='utf-8') as f: events=json.load(f)
        result=surveiller(events,date(a.maintenant) if a.maintenant else datetime.now(timezone.utc))
        print(json.dumps(result,ensure_ascii=False)); return {'continuer':0,'avertir':4,'arbitrer':3}[result['decision']]
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print('surveillance impossible : '+str(exc),file=sys.stderr); return 1

if __name__ == '__main__': sys.exit(main())
