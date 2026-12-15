import ast, json, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'scripts/low-app-update-engine.py'

class MetubeQualification(unittest.TestCase):
    def test_profile_and_allowlist(self):
        profiles = json.loads((ROOT/'scripts/low-app-profiles.json').read_text())
        p = profiles['metube']
        self.assertEqual((p['ct'], p['node'], p['image']), (123, 'pc6', 'ghcr.io/alexta69/metube:latest'))
        self.assertEqual(p['rw'], ['/opt/metube/Cookies', '/media/metube/.metube'])
        self.assertEqual(p['mounts'], [['/opt/metube/Cookies','/cookies',True,'bind'], ['/media/metube/.metube','/downloads',True,'bind']])
        workflow = json.loads((ROOT/'automations/low-app-update/workflow.json').read_text())
        code = next(n for n in workflow['nodes'] if n['id'] == 'validate')['parameters']['jsCode']
        self.assertIn('"metube"', code)

    def setUp(self):
        tree = ast.parse(ENGINE.read_text())
        names = {'digest_file','tree','root_guard','atomic_restore_roots'}
        ns = {'Path':Path, 'os':__import__('os'), 'json':json, 'hashlib':__import__('hashlib')}
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[]), str(ENGINE), 'exec'), ns)
        self.ns = ns

    def test_root_guard_rejects_cross_device(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)/'data'; backup = Path(d)/'backup'; root.mkdir(); backup.mkdir()
            original = Path.stat
            try:
                Path.stat = lambda self, **kwargs: type('S', (), {'st_dev': 1 if self == root else 2, 'st_mode': 0o40700, 'st_size': 0, 'st_uid': 0, 'st_gid': 0})()
                with self.assertRaises(AssertionError): self.ns['root_guard'](root, backup)
            finally: Path.stat = original

    def test_tree_preserves_symlink_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); (root/'file').write_text('x'); (root/'link').symlink_to('file')
            result = self.ns['tree'](root)
            self.assertEqual(result['link']['kind'], 'link')
            self.assertEqual(result['link']['target'], 'file')

if __name__ == '__main__': unittest.main()
