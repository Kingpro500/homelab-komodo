import ast,io,tarfile,json,os,re,tempfile,unittest
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parents[1]
class Nfs4Restore(unittest.TestCase):
 def setUp(self):
  p=ROOT/'scripts/low-app-update-engine.py';node=next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='extract_restore_data');self.calls=[]
  self.ns={'Path':Path,'tarfile':tarfile,'os':os,'re':re,'run':lambda args,*extra:self.calls.append(args)}
  exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),'exec'),self.ns)
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.src=self.root/'data';self.stage=self.root/'stage';self.stage.mkdir()
  self.archive=self.root/'data.tar';self.p={'id':'metube','ct':123,'node':'pc6','nfs4_restore_roots':[str(self.src)],'nfs4_restore_owner':[65534,65534]}
 def write_archive(self,uid=65534,attrs=None,name='data'):
  with tarfile.open(self.archive,'w',format=tarfile.PAX_FORMAT) as tar:
   member=tarfile.TarInfo(name);member.uid=uid;member.gid=65534;member.type=tarfile.DIRTYPE;member.pax_headers=attrs if attrs is not None else {'SCHILY.xattr.system.nfs4_acl':'expected-acl'};tar.addfile(member)
 def extract(self):return self.ns['extract_restore_data'](self.p,self.src,self.archive,self.stage,self.root/'log')
 def test_nfs4_acl_explicitly_restored_and_verified(self):
  self.write_archive()
  with mock.patch('os.listxattr',return_value=['system.nfs4_acl']),mock.patch('os.getxattr',side_effect=[b'old-acl',b'expected-acl']),mock.patch('os.setxattr') as setter:
   self.assertTrue(self.extract()['nfs4_acl_verified']);setter.assert_called_once();self.assertIn('--no-same-owner',self.calls[0]);self.assertIn('--no-acls',self.calls[0])
 def test_missing_acl_or_wrong_owner_rejected_before_extraction(self):
  for args in [{'uid':1000},{'attrs':{}}]:
   self.write_archive(**args)
   with self.assertRaises(AssertionError):self.extract()
  self.assertFalse(self.calls)
 def test_extra_attribute_and_traversal_rejected(self):
  for args in [{'attrs':{'SCHILY.xattr.system.nfs4_acl':'acl','SCHILY.xattr.user.unknown':'unknown'}},{'name':'data/../escape'}]:
   self.write_archive(**args)
   with self.assertRaises(AssertionError):self.extract()
  self.assertFalse(self.calls)
 def test_acl_verification_failure_rejected(self):
  self.write_archive()
  with mock.patch('os.listxattr',return_value=['system.nfs4_acl']),mock.patch('os.getxattr',return_value=b'wrong'),mock.patch('os.setxattr'):
   with self.assertRaises(AssertionError):self.extract()
 def test_local_restore_preserves_existing_flags(self):
  self.write_archive();self.p['nfs4_restore_roots']=[];self.assertEqual(self.extract()['method'],'posix');self.assertIn('--numeric-owner',self.calls[0]);self.assertIn('--acls',self.calls[0])
if __name__=='__main__':unittest.main()
