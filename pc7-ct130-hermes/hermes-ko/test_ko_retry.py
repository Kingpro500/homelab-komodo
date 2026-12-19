"""Regression coverage for unavailable reviewers, explicit retries and lock safety."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = module('hermes_ko_store')
        self.worker = module('hermes_ko')
        self.store.DIR = self.tmp.name
        self.store.DB = str(Path(self.tmp.name) / 'queue.sqlite3')
        self.worker.KO_DIR = self.tmp.name
        self.worker.env = lambda _: {}
        self.worker.http = lambda url, body, headers: self.store.handle(body)
        self.store.handle(dict(action='add', tittel='diagnose', oppgave='read only',
                               kontroll='true', kategori='inventory', ressurser=['ct:999']))

    def claim(self):
        return self.store.handle(dict(action='next', lane='inventory', worker_id='test-worker'))['task']

    def test_running_and_wrong_lock_retry_rejected(self):
        t = self.claim()
        self.assertFalse(self.store.handle(dict(action='retry', id='k1'))['ok'])
        self.store.handle(dict(action='update', id='k1', status='parkert',
                               worker_id=t['worker_id'], lock_id=t['lock_id']))
        self.assertFalse(self.store.handle(dict(action='retry', id='k1', worker_id='wrong', lock_id='wrong'))['ok'])
        self.assertEqual(self.store.handle(dict(action='get', id='k1'))['task']['retry_attempt'], 0)

    def test_unavailable_reviewer_parks_and_releases_locks(self):
        with patch.object(self.worker, 'subscription_worker_ready', return_value=True), \
             patch.object(self.worker, 'hermes', return_value='NO_FINAL_RESPONSE'), \
             patch.object(self.worker, 'lokal_sjekk', return_value=('HOPPET OVER', '')):
            self.worker.run('inventory')
        t = self.store.handle(dict(action='get', id='k1'))['task']
        self.assertEqual(t['status'], 'parkert')
        self.assertIn('kontrollør utilgjengelig', t['sammendrag'])
        db = self.store.connect()
        self.assertEqual(db.execute('select count(*) from locks').fetchone()[0], 0)
        self.assertEqual(db.execute("select count(*) from events where message like 'død worker%'").fetchone()[0], 0)
        db.close()

    def test_cli_retry_parked_task_and_new_budget(self):
        t = self.claim()
        self.store.handle(dict(action='update', id='k1', status='parkert', resultat='old output',
                               worker_id=t['worker_id'], lock_id=t['lock_id']))
        with patch('sys.argv', ['hermes_ko.py', 'retry', 'k1']), patch('builtins.print'):
            self.worker.main()
        t = self.store.handle(dict(action='get', id='k1'))['task']
        self.assertEqual(t['status'], 'ny')
        self.assertEqual(t['retry_attempt'], 1)
        self.assertIsNone(t['startet'])
        self.assertEqual(t['resultat'], '')
        with patch.object(self.worker, 'subscription_worker_ready', return_value=True), \
             patch.object(self.worker, 'hermes', return_value='NO_FINAL_RESPONSE'), \
             patch.object(self.worker, 'lokal_sjekk', return_value=('HOPPET OVER', '')):
            self.worker.run('inventory')
        self.assertEqual(self.worker.ACTIVE['task_id'], 'ko-k1-retry1')

    def test_api_rejection_is_not_silent(self):
        with self.assertRaisesRegex(RuntimeError, 'retry'):
            self.worker.ko('retry', id='missing')

    def test_existing_database_gets_retry_counter(self):
        db = self.store.connect()
        db.execute('alter table tasks drop column retry_attempt')
        db.close()
        self.assertEqual(self.store.handle(dict(action='get', id='k1'))['task']['retry_attempt'], 0)


if __name__ == '__main__':
    unittest.main()
