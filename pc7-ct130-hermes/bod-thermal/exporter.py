"""Read-only environmental telemetry for the server closet."""
import concurrent.futures
import http.server
import json
import math
import os
import subprocess
import urllib.request

ENTITY = 'sensor.bod_temperatur'
NODES = ('pc6', 'pc7', 'pc8')
PROBE = '''for d in /sys/class/hwmon/hwmon*; do
  [ "$(cat "$d/name")" = coretemp ] || continue
  for l in "$d"/temp*_label; do
    case "$(cat "$l")" in 'Package id '*) cat "${l%_label}_input";; esac
  done
done'''

def ambient():
    url = os.environ['HASS_URL'].rstrip('/') + '/api/states/' + ENTITY
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + os.environ['HASS_TOKEN'].strip('<>')})
    with urllib.request.urlopen(req, timeout=4) as response:
        state = json.load(response)
    if state['attributes'].get('unit_of_measurement') != '°C':
        raise ValueError('Unexpected unit')
    return float(state['state'])

def package(node):
    output = subprocess.check_output(['ssh', '-oBatchMode=yes', '-oConnectTimeout=3', node, PROBE], timeout=5, stderr=subprocess.DEVNULL, text=True)
    return max(map(int, output.split())) / 1000

def safe(read):
    try:
        value = read()
        return value if math.isfinite(value) else None
    except (OSError, KeyError, ValueError, subprocess.SubprocessError):
        return None

def sample():
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        room = pool.submit(safe, ambient)
        temps = {n: pool.submit(safe, lambda n=n: package(n)) for n in NODES}
        result = [(f'source="homeassistant",sensor="{ENTITY}"', room.result(), 'bod_ambient_temperature_celsius')]
        result.extend((f'source="coretemp",node="{n}"', f.result(), 'bod_cpu_package_temperature_celsius') for n, f in temps.items())
    lines = ['# TYPE bod_thermal_source_up gauge', '# TYPE bod_ambient_temperature_celsius gauge', '# TYPE bod_cpu_package_temperature_celsius gauge']
    for labels, value, metric in result:
        lines.append(f'bod_thermal_source_up{{{labels}}} {int(value is not None)}')
        if value is not None:
            lines.append(f'{metric}{{{labels}}} {value}')
    return ('\n'.join(lines) + '\n').encode()

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/metrics':
            self.send_error(404)
            return
        body = sample()
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain; version=0.0.4; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

if __name__ == '__main__':
    http.server.HTTPServer((os.environ.get('BOD_BIND', '127.0.0.1'), 9136), Handler).serve_forever()
