import unittest,tempfile,tarfile,io,hashlib,importlib.util
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('pkgengine',Path(__file__).with_name('ct-package-update-engine.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ArchivePolicy(unittest.TestCase):
 def check(self,name='usr/libexec/docker/cli-plugins/docker-compose',script=False,link=False,binary_sha=None):
  stream=io.BytesIO()
  with tarfile.open(fileobj=stream,mode='w') as t:
   a=tarfile.TarInfo('./'+name)
   if link:a.type=tarfile.SYMTYPE;a.linkname='/etc/passwd';t.addfile(a)
   else:a.size=3;t.addfile(a,io.BytesIO(b'CLI'))
  data=stream.getvalue()
  class Process:
   def __init__(self,*a,**kw):self.stdout=io.BytesIO(data)
   def wait(self,**kw):return 0
  def fake(args,*a,**kw):
   if args[1]=='-f':return {'Package':'docker-compose-plugin','Version':'5.8.1','Architecture':'amd64'}[args[-1]]
   if args[1]=='--control' and script:(Path(args[-1])/'postinst').write_text('restart services')
   return ''
  with tempfile.TemporaryDirectory() as d,patch.object(m,'run',side_effect=fake),patch.object(m.sp,'Popen',Process):
   return m.validate_deb(Path(d)/'package.deb','5.8.1',binary_sha)
 def test_expected_cli_payload(self):self.check(binary_sha=hashlib.sha256(b'CLI').hexdigest())
 def test_system_file_rejected(self):
  with self.assertRaises(AssertionError):self.check(name='etc/passwd')
 def test_symlink_rejected(self):
  with self.assertRaises(AssertionError):self.check(link=True)
 def test_maintainer_script_rejected(self):
  with self.assertRaises(AssertionError):self.check(script=True)
 def test_original_binary_mismatch_rejected(self):
  with self.assertRaises(AssertionError):self.check(binary_sha='0'*64)
if __name__=='__main__':unittest.main()
