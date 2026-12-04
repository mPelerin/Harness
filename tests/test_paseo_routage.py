import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = ROOT / 'skills/paseo-execution/scripts'

def call(script, *args, data=None):
    return subprocess.run([sys.executable, str(S / script), *args], input=json.dumps(data) if data is not None else None, text=True, capture_output=True)

def usage(c, d):
    return [{'sourceId': p, 'report': {'status': 'available', 'windows': [{'id': '5h', 'usedPct': n}]}} for p, n in [('claude',c),('codex',d)] if n is not None]

class Routage(unittest.TestCase):
    def test_bornes(self):
        for n, b in [(59.9,'normal'),(60,'favoriser-autre'),(79.9,'favoriser-autre'),(80,'reserve-prioritaire'),(89.9,'reserve-prioritaire'),(90,'bascule')]:
            with self.subTest(n=n):
                r=call('paseo-routage.py','etat',data=usage(n, 1)); self.assertEqual(json.loads(r.stdout)['claude']['bande'],b)
    def test_choix(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'usage.json'
            for values, expected, code in [((None,None),None,3),((None,20),'codex',0),((90,10),'codex',0),((10,20),'claude',0)]:
                f.write_text(json.dumps(usage(*values)))
                r=call('paseo-routage.py','choisir','--role','dev','--usage',str(f))
                self.assertEqual(r.returncode,code, r.stderr)
                if expected: self.assertEqual(json.loads(r.stdout)['fournisseur'],expected)
    def test_revue(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'u'; f.write_text(json.dumps(usage(10,20)))
            for codeur, expected in [('codex','claude'),('claude','codex')]:
                r=call('paseo-routage.py','choisir','--role','revue','--codeur',codeur,'--usage',str(f)); self.assertEqual(json.loads(r.stdout)['fournisseur'],expected)
    def test_controle(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'c'; f.write_text(json.dumps([{'id':'gpt-6.2-sol','thinkingOptionIds':['medium']}]))
            args=['lancement','--role','dev','--provider','codex','--model','gpt-6.2-sol','--thinking','medium','--mode','auto','--catalogue',str(f)]
            self.assertEqual(call('paseo-controle-lancement.py',*args).returncode,1)
            self.assertEqual(call('paseo-controle-lancement.py',*args,'--urgence-extreme-autorisee').returncode,0)
            self.assertEqual(call('paseo-controle-lancement.py',*args[:-2],'--catalogue',str(f),'--urgence-extreme-autorisee','--mode','bypass').returncode,1)
    def test_crochet(self):
        for cmd in ["bash -c 'paseo run --model opus'",'sudo -u nobody paseo send --mode bypass']:
            r=call('paseo-crochet.py',data={'tool_name':'Bash','tool_input':{'command':cmd}}); self.assertEqual(r.stdout.strip(),'erreur')

if __name__ == '__main__': unittest.main()
