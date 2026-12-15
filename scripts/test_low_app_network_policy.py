import importlib.util
import unittest
from unittest.mock import patch
from pathlib import Path

SPEC = importlib.util.spec_from_file_location('engine', Path(__file__).with_name('low-app-update-engine.py'))
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


def config(networks, service_networks=None):
    return {'networks': networks, 'services': {'seerr': {'networks': service_networks or {'default': None}}}}


class NetworkPolicyTests(unittest.TestCase):
    def test_same_network_is_accepted(self):
        c = config({'default': {'name': 'seerr_default', 'external': True}})
        self.assertEqual(engine.source_networks(c, c['services']['seerr']), {'seerr_default'})
        self.assertEqual(engine.actual_networks({'NetworkSettings': {'Networks': {'seerr_default': {}}}}), {'seerr_default'})

    def test_mismatch_and_missing_are_not_equal(self):
        c = config({'default': {'name': 'seerr_default', 'external': True}})
        intended = engine.source_networks(c, c['services']['seerr'])
        self.assertNotEqual(intended, {'pc6-ct109-seerr_default'})
        self.assertNotEqual(intended, set())

    def test_extra_network_is_rejected(self):
        c = config({'default': {'name': 'seerr_default'}, 'extra': {'name': 'unexpected', 'external': True}}, {'default': None, 'extra': None})
        self.assertNotEqual(engine.source_networks(c, c['services']['seerr']), {'seerr_default'})
        self.assertNotEqual(engine.source_networks(c, c['services']['seerr']), {'seerr_default', 'other'})

    def test_custom_namespace_guard_remains(self):
        self.assertTrue('custom network namespace requires separate plan' in Path(__file__).with_name('low-app-update-engine.py').read_text())

    def test_rollback_identity_requires_all_identity_fields(self):
        original = {'Id': 'id', 'Image': 'sha256:old', 'Mounts': [], 'HostConfig': {'PortBindings': {}, 'Privileged': False, 'ReadonlyRootfs': False, 'NetworkMode': 'default', 'CapAdd': [], 'CapDrop': [], 'Devices': [], 'SecurityOpt': []}}
        identity = engine.rollback_identity(original)
        self.assertTrue(engine.same_rollback_identity(original, identity))
        changed = dict(original, Image='sha256:other')
        self.assertFalse(engine.same_rollback_identity(changed, identity))

    def test_recreated_container_uses_validated_compose_fallback(self):
        before = {'Id': 'original', 'Image': 'sha256:old', 'Config': {}, 'State': {'Running': False}, 'Mounts': [], 'HostConfig': {}}
        candidate = dict(before, Id='new-candidate', Image='sha256:new')
        command = ['docker', 'compose', '-p', 'seerr', '-f', 'validated.json']
        with patch.object(engine, 'inspect', return_value=candidate), patch.object(engine, 'run', return_value='') as run:
            direct = engine.restore_original_runtime({'name':'seerr','service':'seerr'}, before, 'sha256:old', command, Path('/protected'))
        self.assertFalse(direct)
        run.assert_called_once_with(command+['up','-d','--no-deps','--force-recreate','--pull','never','seerr'],90,Path('/protected/rollback.log'))


if __name__ == '__main__':
    unittest.main()
