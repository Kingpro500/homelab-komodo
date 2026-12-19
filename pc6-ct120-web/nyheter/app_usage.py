"""Aggregate network-map navigation, separately from news usage. No client IDs stored."""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs

KEYS = {'emby', 'pc1', 'pc6', 'pc7', 'pc8', 'pc9', 'pinchflat', 'metube',
        'appversjoner', 'driftsrapport', 'nyheter', 'nettbruk', 'koito',
        'diskrapporter', 'linjekvalitet', 'vikunja', 'appstatistikk'}
LINE = re.compile(r'^(\S+) "([^"\r\n]*)"$')


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, path)


def write_app_usage(data='/data', logs='/logs'):
    data, logs = Path(data), Path(logs)
    state_path = data / 'app-usage-state.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {
        'inode': None, 'offset': 0, 'since': datetime.now().astimezone().isoformat(), 'days': {}}
    path = logs / 'app-ping.log'
    if path.exists():
        with path.open('rb') as stream:
            stat = os.fstat(stream.fileno())
            if state['inode'] != stat.st_ino or stat.st_size < state['offset']:
                state['offset'] = 0
            state['inode'] = stat.st_ino
            stream.seek(state['offset'])
            # Bound work per minute and defer incomplete writes until the next pass.
            chunk = stream.read(2 * 1024 * 1024)
            last = chunk.rfind(b'\n')
            complete = chunk[:last + 1] if last >= 0 else b''
            for raw in complete.decode('utf-8', 'replace').splitlines():
                match = LINE.match(raw)
                if not match:
                    continue
                q = parse_qs(match[2])
                event, key = q.get('e', [''])[0], q.get('k', [''])[0]
                if event not in ('view', 'click') or key not in KEYS | {'kart'}:
                    continue
                if event == 'view' and key not in ('kart', 'appstatistikk'):
                    continue
                try:
                    day = datetime.fromisoformat(match[1]).astimezone().date().isoformat()
                except ValueError:
                    continue
                row = state['days'].setdefault(day, {'views': {}, 'clicks': {}})
                counts = row['views' if event == 'view' else 'clicks']
                counts[key] = counts.get(key, 0) + 1
            state['offset'] = stream.tell() - len(chunk) + len(complete)
    cutoff = (datetime.now().astimezone().date() - timedelta(days=399)).isoformat()
    state['days'] = {day: row for day, row in state['days'].items() if day >= cutoff}
    atomic_json(state_path, state)
    atomic_json(data / 'app-usage.json', {
        'updated': datetime.now().astimezone().isoformat(), 'since': state['since'],
        'days': [{'day': day, **row} for day, row in sorted(state['days'].items(), reverse=True)],
        'retention_days': 400,
    })
