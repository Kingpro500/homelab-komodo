import base64
import copy
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('guard', Path(__file__).with_name('homelab_drift_check.py'))
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class WorkflowPublication(unittest.TestCase):
    def setUp(self):
        self.path = 'pc8-ct310-n8n/workflows/varsel-digest.json'
        self.source = {'id': 'test', 'nodes': [{'parameters': {'code': 'new'}}], 'connections': {}, 'settings': {}}
        self.live = dict(copy.deepcopy(self.source), active=True, activeVersionId='v1', versionId='v1',
                         activeVersion={'versionId': 'v1', 'nodes': copy.deepcopy(self.source['nodes']), 'connections': {}})

    def check(self):
        content = base64.b64encode(json.dumps(self.source).encode()).decode()
        with patch.object(guard, 'gh', return_value={'content': content}), patch.object(guard, 'http_json', return_value=self.live):
            return guard.n8n_workflow_is_published(self.path, 'sha')

    def test_verified_publication(self):
        self.assertTrue(self.check())

    def test_draft_is_not_publication(self):
        self.live['versionId'] = 'v2'
        self.assertFalse(self.check())

    def test_old_published_nodes_are_not_accepted(self):
        self.live['activeVersion']['nodes'] = []
        self.assertFalse(self.check())

    def test_inactive_workflow_is_not_accepted(self):
        self.live['active'] = False
        self.assertFalse(self.check())

    def test_wrong_settings_are_not_accepted(self):
        self.live['settings'] = {'timezone': 'wrong'}
        self.assertFalse(self.check())

    def test_api_failure_stays_red(self):
        with patch.object(guard, 'gh', side_effect=RuntimeError('unreachable')):
            self.assertFalse(guard.n8n_workflow_is_published(self.path, 'sha'))

    def test_compose_is_never_exempted(self):
        self.path = 'pc8-ct310-n8n/docker-compose.yml'
        self.assertFalse(self.check())


if __name__ == '__main__':
    unittest.main()
