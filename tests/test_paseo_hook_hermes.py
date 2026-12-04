import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/paseo-execution/scripts/paseo-hook-hermes.py'

def hook(command):
    return subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps({'tool_name':'terminal','tool_input':{'command':command}}), text=True, capture_output=True)

class Hook(unittest.TestCase):
    def test_interdits(self):
        for wrap in ('{}', "bash -c '{}'", 'sudo -u nobody {}', 'env A=1 {}'):
            for option in ('--model opus', '--provider astra', '--mode bypass', '--mode full-access'):
                r=hook(wrap.format('paseo run '+option))
                self.assertEqual(json.loads(r.stdout)['decision'],'block')
    def test_document_litteral(self):
        for declaration, fin in [("<<'EOF'",'EOF'), ('<<EOF','EOF'), ('<<-EOF','\tEOF'), ('<<"EOF"','EOF')]:
            doc = 'cat ' + declaration + '\npaseo run --provider codex/gpt-6.2-astra x\n' + fin + '\n'
            self.assertEqual(hook(doc).stdout,'')
            for cmd in ('paseo run --model astra\n'+doc, doc+'paseo run --model astra\n'):
                self.assertEqual(json.loads(hook(cmd).stdout)['decision'],'block')

    def test_libre(self):
        for command in ('echo astra opus bypass', 'paseo run --title "astra opus bypass"', 'paseo run --label x=opus', 'paseo usage ls'):
            r=hook(command); self.assertEqual((r.returncode,r.stdout),(0,''))
        r=subprocess.run([sys.executable,str(SCRIPT)],input='{',text=True,capture_output=True)
        self.assertEqual((r.returncode,r.stdout),(0,''))

if __name__ == '__main__': unittest.main()
