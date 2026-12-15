import ast,copy,types,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class PublicationObservation(unittest.TestCase):
 def setUp(self):
  src=(ROOT/'pc7-ct130-hermes/drift-vakt/homelab_drift_check.py').read_text()
  tree=ast.parse(src);keep={'has_publication_transition','resample_publication_snapshot','check_map'}
  self.ns={'datetime':datetime,'timezone':timezone,'time':types.SimpleNamespace(sleep=lambda _:None)}
  exec(compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],[]),'observation','exec'),self.ns)
  self.calls=0;self.pauses=[]
 def report(self,issues=None):
  return {'source':'/opt/moved-services/nettkart-repo','generated':datetime.now(timezone.utc).isoformat(),'issues':issues or []}
 def critical(self,key='map:unpushed'):return {'key':key,'level':'kritisk','title':'measured issue'}
 def resample(self,report,refresh):
  return self.ns['resample_publication_snapshot'](report,refresh,pause=self.pauses.append)
 def test_completed_publication_is_remeasured(self):
  old=self.report([self.critical()])
  def refresh():self.calls+=1;return self.report()
  result=self.resample(old,refresh)
  self.assertEqual(result['issues'],[]);self.assertEqual(self.calls,1);self.assertEqual(self.pauses,[])
  self.assertTrue(old['issues'])
 def test_genuine_unpushed_commit_remains_critical_and_bounded(self):
  old=self.report([self.critical()])
  def refresh():self.calls+=1;return self.report([self.critical()])
  result=self.resample(old,refresh)
  self.assertTrue(self.ns['has_publication_transition'](result));self.assertEqual(self.calls,5);self.assertEqual(len(self.pauses),4)
 def test_other_map_critical_is_retained_in_fresh_snapshot(self):
  result=self.resample(self.report([self.critical()]),lambda:self.report([self.critical('map:branch')]))
  self.assertEqual(result['issues'][0]['key'],'map:branch')
 def test_nonpublication_finding_is_not_reclassified(self):
  report=self.report([self.critical('map:branch')])
  def forbidden():raise AssertionError('must not refresh unrelated finding')
  self.assertIs(self.resample(report,forbidden),report)
 def test_refresh_error_keeps_original_critical(self):
  old=self.report([self.critical()])
  def failed():raise TimeoutError()
  self.assertIs(self.resample(old,failed),old)
 def test_invalid_provenance_keeps_original_critical(self):
  old=self.report([self.critical()]);fresh=self.report();fresh['source']='/unexpected'
  self.assertIs(self.resample(old,lambda:fresh),old)
 def test_stale_empty_snapshot_does_not_clear_critical(self):
  old=self.report([self.critical()]);fresh=self.report();fresh['generated']=(datetime.now(timezone.utc)-timedelta(minutes=2)).isoformat()
  self.assertIs(self.resample(old,lambda:fresh),old)
 def test_global_unrelated_critical_survives_map_refresh(self):
  existing=[self.critical('storage:real-full')]
  responses=iter([self.report([self.critical()]),self.report()])
  self.ns.update({'CT120_JSON':'fixed-url','http_json':lambda *a,**k:next(responses),'refresh_current_map_snapshot':lambda:self.report(),'age_hours':lambda _:0,'issue':lambda key,level,area,title,detail='',fix='':existing.append({'key':key,'level':level})})
  self.ns['check_map']();self.assertEqual(existing,[self.critical('storage:real-full')])
class ReviewPhase(unittest.TestCase):
 def test_scope_control_proposal_and_rules_preserved(self):
  source=(ROOT/'pc7-ct130-hermes/hermes-ko/hermes_ko.py').read_text()
  tree=ast.parse(source);keep={'p_vurder','p_rett','avgjort'}
  ns={'REGLER':'RULES'}
  exec(compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],[]),'prompts','exec'),ns)
  t={'tittel':'TITLE','kategori':'infra','ressurser':['RESOURCE'],'oppgave':'SCOPE','kontroll':'CONTROL','forslag':'APPROVED','vilkar':'CONDITION'}
  prompt=ns['p_vurder'](t,'PROPOSAL','')
  self.assertTrue(all(v in prompt for v in ['SCOPE','CONTROL','PROPOSAL','etter utføring','5. Forslaget vil ikke få kontrollkommandoen til å gå.']))
  retry=ns['p_rett'](t,'FAILURE')
  self.assertTrue(all(v in retry for v in ['SCOPE','CONTROL','APPROVED','CONDITION','RESOURCE','FAILURE']))
if __name__=='__main__':unittest.main()
