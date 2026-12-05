import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
P=Path(__file__).resolve().parents[1]/'skills/paseo-execution/scripts/paseo-budget.py'

def run(*args): return subprocess.run([sys.executable,str(P),*args],capture_output=True,text=True)
class Budget(unittest.TestCase):
    def test_budget(self):
        for c,n in [('faible',8),('normale',15),('haute',30)]: self.assertEqual(json.loads(run('budget','--role','dev','--complexite',c).stdout)['minutes_avant_point_etape'],n)
    def test_evenements(self):
        cases=[([{'type':'erreur','cle':'x'}]*2,4),([{'type':'erreur','cle':'x'}]*3,3),([{'type':'relance'}]*2,3),([{'type':'point-etape','t':'2026-01-01T00:00:00Z','minutes_avant_point_etape':1}],4),([{'type':'point-etape','t':'2026-01-01T00:00:00Z','minutes_avant_point_etape':1},{'type':'commit','sha':'a'}],0),([{'type':'erreur','cle':'x'},{'type':'erreur','cle':'x'},{'type':'commit','sha':'a'},{'type':'erreur','cle':'x'}],0),([{'type':'erreur','cle':'x'}]*3 + [{'type':'diff','cle':'nouveau'}],0),([{'type':'diff','cle':'a'},{'type':'diff','cle':'b'}]+sum(([{'type':'erreur','cle':'x'},{'type':'diff','cle':k}] for k in ('a','b','a','b')),[]),3)]
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'e'
            for events,code in cases:
                f.write_text(json.dumps(events)); r=run('surveiller','--evenements',str(f),'--maintenant','2026-01-02T00:00:00Z');self.assertEqual(r.returncode,code,r.stderr)
if __name__=='__main__': unittest.main()
