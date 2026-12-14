#!/usr/bin/env python3
import ast,unittest
from pathlib import Path
def functions(filename,names,extra=None):
 tree=ast.parse(Path(__file__).with_name(filename).read_text())
 nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
 ns=extra or {};exec(compile(ast.Module(body=nodes,type_ignores=[]),'checked-functions','exec'),ns);return ns
class CandidateProof(unittest.TestCase):
 def trial(self,app='krusader-340'):
  return {'profile':app,'execution_id':'100','status':'ROLLBACK_REHEARSAL_PASSED','published':True,'others_unchanged':True,'image_backup_verified':True,'data_backup_verified':True,'candidate_image':'sha256:new','rollback':{'success':True,'restored_tree_verified':True}}
 def applied(self,app='krusader-340'):
  return {'profile':app,'execution_id':'100','mode':'apply','ok':True,'published':True,'others_unchanged':True,'candidate_image':'sha256:new','image_after':'sha256:new'}
 def enroll(self,rows):
  return functions('low-app-update.py',['enrollment_proof'])['enrollment_proof'](rows,'krusader-340')
 def test_same_execution_ordered_proof_is_valid(self):
  self.assertEqual(self.enroll([self.trial(),self.applied()])[0]['candidate_image'],'sha256:new')
 def test_other_target_apply_cannot_enroll(self):
  with self.assertRaises(AssertionError):self.enroll([self.trial(),self.applied('qdirstat-340')])
 def test_changed_candidate_cannot_enroll(self):
  r=self.applied();r['candidate_image']='sha256:untested'
  with self.assertRaises(AssertionError):self.enroll([self.trial(),r])
 def test_candidate_not_running_cannot_enroll(self):
  r=self.applied();r['image_after']='sha256:old'
  with self.assertRaises(AssertionError):self.enroll([self.trial(),r])
 def test_apply_before_restore_cannot_enroll(self):
  with self.assertRaises(AssertionError):self.enroll([self.applied(),self.trial()])
 def test_failed_restore_stops_before_apply(self):
  calls=[]
  def one(app,mode,eid):
   calls.append(mode);r=self.trial();r['rollback']['success']=False;return r
  with self.assertRaises(AssertionError):functions('low-app-update.py',['qualify'],{'one':one})['qualify']('krusader-340','100')
  self.assertEqual(calls,['rehearse'])
 def test_failed_apply_stops_before_enable(self):
  calls=[]
  def one(app,mode,eid):
   calls.append(mode)
   if mode=='rehearse':return self.trial()
   r=self.applied();r['ok']=False;return r
  with self.assertRaises(AssertionError):functions('low-app-update.py',['qualify'],{'one':one})['qualify']('krusader-340','100')
  self.assertEqual(calls,['rehearse','apply'])
 def test_candidate_drift_is_rejected_before_install(self):
  fn=functions('low-app-update-engine.py',['assert_qualified_candidate'])['assert_qualified_candidate']
  with self.assertRaises(AssertionError):fn('sha256:untested','sha256:tested')
  fn('sha256:tested','sha256:tested')
class QueuePublication(unittest.TestCase):
 def render(self,enrolled):
  import re,html
  p={'ct':340,'node':'pc6','name':'krusader'}
  r={'ok':True,'version_after':'v26.12.1','execution_id':'100'}
  x={'profiles':{'krusader-340':p},'enrolled':enrolled,'history':{'krusader-340':[r]}}
  ns={'re':re,'html':html,'x':x,'esc':lambda v:html.escape(str(v)),'version_state':lambda r:('current','v26.12.1')}
  fn=functions('low-app-map-publish.py',['update_app_queue'],ns)['update_app_queue']
  source='<section id="update-batch-50"><p>0 av 50 er oppdatert</p><tr data-queue-state="pending"><td>krusader</td><td>pc6 / 340</td><td>26.09.1</td><td>Ukjent</td><td>26.12.1</td><td>Venter</td></tr></section>'
  return source,fn(source)
 def test_only_enrolled_verified_app_counts(self):
  old,new=self.render({'krusader-340':{}});self.assertIn('1 av 50 er oppdatert',new)
 def test_apply_without_daily_enrollment_does_not_count(self):
  old,new=self.render({});self.assertEqual(old,new)
if __name__=='__main__':unittest.main()
