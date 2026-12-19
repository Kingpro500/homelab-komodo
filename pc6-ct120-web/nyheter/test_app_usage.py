import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from app_usage import write_app_usage


class AppUsageTest(unittest.TestCase):
    def test_incremental_partial_invalid_and_truncation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stamp = datetime.now().astimezone().isoformat()
            log = root / 'app-ping.log'
            log.write_text(f'{stamp} "e=view&k=kart"\n{stamp} "e=click&k=emby"\n'
                           f'{stamp} "e=click&k=unknown"\n{stamp} "e=view&k=emby"\n'
                           f'{stamp} "e=click&k=metube"')
            write_app_usage(root, root)
            read = lambda: json.loads((root / 'app-usage.json').read_text())['days'][0]
            self.assertEqual(read()['views'], {'kart': 1})
            self.assertEqual(read()['clicks'], {'emby': 1})
            write_app_usage(root, root)
            self.assertEqual(read()['clicks'], {'emby': 1})
            with log.open('a') as f:
                f.write('\n')
            write_app_usage(root, root)
            self.assertEqual(read()['clicks'], {'emby': 1, 'metube': 1})
            log.write_text(f'{stamp} "e=click&k=pc6"\n')
            write_app_usage(root, root)
            self.assertEqual(read()['clicks'], {'emby': 1, 'metube': 1, 'pc6': 1})
            self.assertNotIn('inode', json.loads((root / 'app-usage.json').read_text()))

    def test_empty_log_initializes_public_data(self):
        with tempfile.TemporaryDirectory() as folder:
            write_app_usage(folder, folder)
            self.assertEqual(json.loads((Path(folder) / 'app-usage.json').read_text())['days'], [])


if __name__ == '__main__':
    unittest.main()
