import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = ROOT / 'skills/paseo-execution/scripts'

SANS_DONNEES = object()

def call(script, *args, data=SANS_DONNEES):
    return subprocess.run([sys.executable, str(S / script), *args], input=json.dumps(data) if data is not SANS_DONNEES else None, text=True, capture_output=True)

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

FIX = ROOT / 'tests/fixtures'

class Aides:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Path(self.tmp.name) / 'usage.json'

    def choix(self, doc, *args):
        self.f.write_text(json.dumps(doc))
        r = call('paseo-routage.py', 'choisir', '--role', 'dev', '--usage', str(self.f), *args)
        return r, json.loads(r.stdout)

    def etat(self, doc, *args):
        r = call('paseo-routage.py', 'etat', *args, data=doc)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def lancement(self, provider, model, thinking='medium', mode='auto', role='dev', extra=()):
        catalogue=FIX/('models-'+provider+'.json')
        return call('paseo-controle-lancement.py','lancement','--role',role,'--provider',provider,'--model',model,'--thinking',thinking,'--mode',mode,'--catalogue',str(catalogue),*extra)

class CasBrief(Aides, unittest.TestCase):
    def test_fixture_usage_et_hebdo(self):
        doc = json.loads((FIX / 'usage-ls.json').read_text())
        e = self.etat(doc, '--maintenant', '2026-12-04T15:53:00Z')
        self.assertEqual((e['claude']['pression'], e['claude']['fenetre_determinante']), (65, 'weekly'))
        self.assertEqual(e['codex']['pression'], 56)

    def test_portee_modele_et_fenetre_illisible(self):
        doc = usage(20, 10)
        doc[0]['report']['windows'].append({'id':'sonnet', 'scope':'model', 'usedPct':99})
        self.assertEqual(self.etat(doc)['claude']['pression'],20)
        doc[0]['report']['windows'].append({'id':'weekly', 'usedPct':None})
        self.assertEqual(self.etat(doc)['claude']['bande'],'inconnu')
        self.assertEqual(self.choix(doc)[1]['fournisseur'],'codex')
        doc[1]['report']['status'] = 'unavailable'
        self.assertEqual(self.choix(doc)[0].returncode,3)

    def test_hermes(self):
        doc = [{'provider':'claude','windows':[{'label':'hebdomadaire','used_percent':70,'resets_at':None}]}]
        self.assertEqual(self.etat(doc)['claude']['pression'],70)
        self.assertEqual(self.etat(doc)['codex']['bande'],'inconnu')

    def test_reinitialisation_hebdo_non_allege(self):
        doc = usage(80, 20)
        doc[0]['report']['windows'] = [
          {'id':'five_hour','usedPct':80,'resetsAt':'2026-12-04T12:20:00Z'},
          {'id':'weekly','usedPct':60,'resetsAt':'2026-12-04T12:20:00Z'}]
        e = self.etat(doc, '--maintenant','2026-12-04T12:00:00Z')
        self.assertEqual((e['claude']['pression'], e['claude']['fenetre_determinante']),(60,'weekly'))

    def test_missions_et_departage(self):
        r, out = self.choix(usage(40,40), '--en-cours','claude=1,codex=0')
        self.assertEqual(out['fournisseur'],'codex')
        self.assertEqual(out['etat']['claude']['pression'],43)
        self.assertEqual(self.choix(usage(40,41))[1]['fournisseur'],'claude')
        self.assertEqual(self.choix(usage(43,40))[1]['fournisseur'],'codex')
        self.assertEqual(self.choix(usage(37,40), '--en-cours','claude=1,codex=0')[1]['fournisseur'],'codex')

    def test_reserve_bascule_complexite(self):
        self.assertEqual(self.choix(usage(80,90))[0].returncode,3)
        self.assertEqual(self.choix(usage(80,90),'--priorite','prioritaire')[1]['fournisseur'],'claude')
        self.assertEqual(self.choix(usage(90,20))[1]['fournisseur'],'codex')
        r, out = self.choix(usage(1,20),'--complexite','haute')
        self.assertEqual((out['fournisseur'],out['effort']),('codex','high'))
        self.assertEqual(self.choix(usage(1,90),'--complexite','haute')[0].returncode,3)

    def test_revues_et_secours(self):
        for codeur,claude,codex,pref in [('codex',10,10,'claude'),('claude',10,10,'codex'),('codex',90,10,'codex'),('claude',10,90,'claude'),('codex',None,10,'codex'),('claude',10,None,'claude')]:
            self.f.write_text(json.dumps(usage(claude,codex)))
            r=call('paseo-routage.py','choisir','--role','revue','--codeur',codeur,'--usage',str(self.f))
            o=json.loads(r.stdout)
            self.assertEqual(o['fournisseur'],pref)
            self.assertEqual(o['independance_fournisseur'],pref != codeur)
            self.assertEqual(o['effort'],'medium' if pref == 'claude' else 'low')

    def test_modeles_et_urgence(self):
        for provider,model in [('claude','claude-opus-5-5'),('codex','gpt-6.2-astra')]:
            for role in ('dev','correction','revue','re-revue'):
                self.assertEqual(self.lancement(provider,model,role=role,extra=['--urgence-extreme-autorisee']).returncode,1)
        for provider,model in [('claude','claude-sonnet-5-5'),('codex','gpt-6.2-sol')]:
            self.assertEqual(self.lancement(provider,model).returncode,1)
            self.assertEqual(self.lancement(provider,model,extra=['--urgence-extreme-autorisee']).returncode,0)

    def test_modes_et_catalogue(self):
        for mode in ('bypassPermissions','full-access','Full Access'):
            self.assertEqual(self.lancement('codex','gpt-6.1-terra',mode=mode).returncode,1)
        self.assertEqual(self.lancement('claude','claude-haiku-5-5',thinking='ultra').returncode,1)
        p=Path(self.tmp.name)/'catalogue'; p.write_text(json.dumps([{'id':'gpt-6.1-terra','thinkingOptionIds':['low']}]))
        r=call('paseo-controle-lancement.py','lancement','--role','dev','--provider','codex','--model','gpt-6.1-terra','--thinking','medium','--mode','auto','--catalogue',str(p))
        self.assertEqual(r.returncode,1)
        r=call('paseo-controle-lancement.py','lancement','--role','dev','--provider','codex','--model','gpt-6.1-terra','--thinking','medium','--mode','auto')
        self.assertEqual(r.returncode,1)

    def test_runtime_format_reel_et_repli(self):
        args=['runtime','--attendu-provider','codex','--attendu-model','gpt-6.1-terra','--attendu-thinking','medium','--agent',str(FIX/'inspect-agent.json')]
        self.assertEqual(call('paseo-controle-lancement.py',*args).returncode,0)
        args[4]='gpt-6.2-sol'
        self.assertEqual(call('paseo-controle-lancement.py',*args).returncode,1)

    def test_crochet_enveloppes(self):
        for wrapper in ("bash -c 'paseo run {}'", 'sudo -u nobody paseo send {}', 'env X=1 paseo run {}', 'xargs paseo run {}', 'echo $(paseo run {})'):
            for argument in ('--model opus','--provider=astra','--mode bypassPermissions','--mode=full-access'):
                r=call('paseo-crochet.py',data={'tool_name':'Bash','tool_input':{'command':wrapper.format(argument)}})
                self.assertEqual(r.stdout.strip(),'erreur',wrapper.format(argument))


class RegressionB1(Aides, unittest.TestCase):
    def test_catalogue_forge(self):
        for options in ('not-medium', {'medium':False}, None):
            f=Path(self.tmp.name)/'catalogue'; f.write_text(json.dumps([{'id':'gpt-6.1-terra','thinkingOptionIds':options}]))
            r=call('paseo-controle-lancement.py','lancement','--role','dev','--provider','codex','--model','gpt-6.1-terra','--thinking','medium','--mode','auto','--catalogue',str(f))
            self.assertEqual(r.returncode,1); self.assertIn('catalogue',r.stderr)
        f.write_text('null')
        r=call('paseo-controle-lancement.py','lancement','--role','dev','--provider','codex','--model','gpt-6.1-terra','--thinking','medium','--mode','auto','--catalogue',str(f))
        self.assertEqual(r.returncode,1); self.assertNotIn('Traceback',r.stderr)

    def test_mcp(self):
        for nom, entree in [('create_agent',{'model':'gpt-6.2-astra'}),('set_agent_mode',{'mode':'bypassPermissions'}),('create_schedule',{'config':{'provider_id':'claude-opus-5-5'}})]:
            r=call('paseo-crochet.py',data={'tool_name':'mcp__paseo__'+nom,'tool_input':entree})
            self.assertEqual(r.stdout.strip(),'erreur')

    def test_mcp_champs_libres(self):
        entree={'provider':'codex', 'model':'gpt-6.1-terra', 'labels':{'model_previous':'codex/gpt-6.2-astra'}, 'title':'astra', 'initialPrompt':'bypass'}
        r=call('paseo-crochet.py',data={'tool_name':'mcp__paseo__create_agent','tool_input':entree})
        self.assertEqual(r.stdout.strip(),'lancement')
        entree['settings']={'config':{'modeId':'bypassPermissions'}}
        r=call('paseo-crochet.py',data={'tool_name':'mcp__paseo__create_agent','tool_input':entree})
        self.assertEqual(r.stdout.strip(),'erreur')

    def test_alias_cinq_heures(self):
        for alias in ('5 h', '5-hour', '5 hour'):
            doc={'provider':'claude','windows':[{'label':alias,'used_percent':80,'resets_at':'2026-12-04T12:20:00Z'}]}
            self.assertEqual(self.etat(doc,'--maintenant','2026-12-04T12:00:00Z')['claude']['pression'],40)

    def test_statut_et_structure(self):
        obj={'provider':'claude','status':'unavailable','windows':[{'label':'5h','used_percent':30}]}
        self.assertEqual(self.etat(obj)['claude']['bande'],'inconnu')
        obj['status']='ok'; self.assertEqual(self.etat(obj)['claude']['pression'],30)
        for doc in ({'providers':None}, None, 2):
            r=call('paseo-routage.py','etat',data=doc)
            self.assertEqual(r.returncode,1); self.assertNotIn('Traceback',r.stderr)
        doc=usage(10,20); doc[0]['report']['windows'][0]['usedPct']=10**400
        self.assertEqual(self.etat(doc)['claude']['bande'],'inconnu')
        doc[0]['sourceId']=[]; self.assertEqual(self.etat(doc)['codex']['pression'],20)
        doc=usage(10,20); doc[0]['report']['windows'][0]['id']=[]
        self.assertEqual(self.etat(doc)['claude']['bande'],'inconnu')

    def test_duree_et_bornes(self):
        doc=usage(80,10); w=doc[0]['report']['windows'][0]
        w.update(id='weekly_5h',durationSeconds=604800,resetsAt='2026-12-04T12:20:00Z')
        self.assertEqual(self.etat(doc,'--maintenant','2026-12-04T12:00:00Z')['claude']['pression'],80)
        w.update(id='session',durationSeconds=18000)
        self.assertEqual(self.etat(doc,'--maintenant','2026-12-04T12:00:00Z')['claude']['pression'],40)
        w['resetsAt']='2026-12-04T12:20:01Z'
        self.assertEqual(self.etat(doc,'--maintenant','2026-12-04T12:00:00Z')['claude']['pression'],80)
        self.assertEqual(self.choix(usage(42,40))[1]['fournisseur'],'claude')
        doc=usage(10,20);doc[0]['report']['windows'].append({'id':'particulier','scope':{'type':'model'},'usedPct':99})
        self.assertEqual(self.etat(doc)['claude']['pression'],10)

    def test_complexite_modes_et_revue(self):
        self.assertEqual(self.lancement('claude','claude-haiku-5-5',extra=['--complexite','haute']).returncode,1)
        self.assertEqual(self.lancement('claude','claude-sonnet-5-5',role='revue',mode='auto').returncode,0)
        self.assertEqual(self.lancement('claude','claude-sonnet-5-5',role='re-revue',mode='plan').returncode,0)
        self.assertEqual(self.lancement('codex','gpt-6.2-sol',role='revue',mode='plan').returncode,1)
        self.assertEqual(self.lancement('codex','gpt-6.2-sol',thinking='low',role='revue',mode='auto-review').returncode,0)
        self.assertEqual(self.lancement('codex','gpt-6.2-sol',role='revue',mode='auto-review').returncode,1)
        for codeur,model in [('codex','claude-sonnet-5-5'),('claude','gpt-6.2-sol')]:
            self.f.write_text(json.dumps(usage(10,20)))
            r=call('paseo-routage.py','choisir','--role','re-revue','--codeur',codeur,'--usage',str(self.f))
            self.assertEqual(r.returncode,0); self.assertEqual(json.loads(r.stdout)['modele'],model)

    def test_urgence(self):
        self.assertEqual(self.choix(usage(10,90),'--complexite','haute')[0].returncode,3)
        r,o=self.choix(usage(10,90),'--complexite','haute','--urgence-extreme-autorisee')
        self.assertEqual((o['modele'],o['effort']),('claude-sonnet-5-5','medium'));self.assertIn('urgence',o['raison'])
        self.assertEqual(self.choix(usage(10,20),'--complexite','haute','--urgence-extreme-autorisee')[1]['modele'],'gpt-6.1-terra')
        self.assertEqual(self.choix(usage(None,90),'--complexite','haute','--urgence-extreme-autorisee')[0].returncode,3)

class RevuePreventive(Aides, unittest.TestCase):
    def test_preuve(self):
        opts=['--complexite','haute']
        self.assertEqual(self.lancement('codex','gpt-6.1-terra',thinking='high',extra=opts).returncode,1)
        f=Path(self.tmp.name)/'revue';f.write_text('analyse')
        self.assertEqual(self.lancement('codex','gpt-6.1-terra',thinking='high',extra=opts+['--revue-preventive',str(f)]).returncode,1)
        for texte in ('Verdict: approuvé\nVerdict: refusé\n', 'Verdict:\napprouvé\n', 'Verdict: refusé\n', 'verdict: approuvé\nVERDICT: approuvé\n'):
            f.write_text(texte)
            self.assertEqual(self.lancement('codex','gpt-6.1-terra',thinking='high',extra=opts+['--revue-preventive',str(f)]).returncode,1)
        f.write_text('verdict: approuvée avec réserves\n')
        self.assertEqual(self.lancement('codex','gpt-6.1-terra',thinking='high',extra=opts+['--revue-preventive',str(f)]).returncode,0)
        self.assertEqual(self.lancement('codex','gpt-6.1-terra').returncode,0)
        self.assertEqual(self.lancement('codex','gpt-6.1-terra',extra=['--risque','sensible']).returncode,1)
    def test_routeur(self):
        self.assertFalse(self.choix(usage(10,20))[1]['revue_preventive_requise'])
        self.assertTrue(self.choix(usage(10,20),'--complexite','haute')[1]['revue_preventive_requise'])
        self.assertTrue(self.choix(usage(10,20),'--risque','eleve')[1]['revue_preventive_requise'])

class Releve(unittest.TestCase):
    def test_journal_et_bilan(self):
        with tempfile.TemporaryDirectory() as d:
            journal=Path(d)/'journal.jsonl'; fichier=Path(d)/'usage.json'
            r=call('paseo-routage.py','bilan','--journal',str(journal)); self.assertEqual(json.loads(r.stdout)['equilibre'],'inconnu')
            fichier.write_text(json.dumps(usage(70,20)))
            args=['releve','--usage',str(fichier),'--journal',str(journal),'--maintenant','2026-01-01T00:00:00Z']
            self.assertTrue(json.loads(call('paseo-routage.py',*args).stdout)['ajoute'])
            self.assertFalse(json.loads(call('paseo-routage.py',*args).stdout)['ajoute'])
            row=json.loads(journal.read_text());self.assertEqual(row['claude']['fenetres']['5h']['usedPct'],70)
            result=json.loads(call('paseo-routage.py','bilan','--journal',str(journal)).stdout)
            self.assertEqual((result['claude']['moyenne'],result['equilibre'],result['fournisseur_plus_charge']),(70,'desequilibre','claude'))

if __name__ == '__main__': unittest.main()
