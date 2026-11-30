#!/bin/sh
# Temporary Zigbee/Aqara diagnostics logger (read-only). Remove /etc/cron.d/zigbee-monitor when done.
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
B=$(base64 -w0 /root/zigbee-monitor/zmon_inner.py)
OUT=$(timeout 90 qm guest exec 100 --timeout 80 -- docker exec homeassistant sh -c "echo $B | base64 -d | python3 -" \
 | python3 -c "import json,sys;d=json.load(sys.stdin);sys.stdout.write(d.get('out-data') or '');sys.stderr.write(d.get('err-data') or '')" 2>> /root/zigbee-monitor/zmon.err)
[ -n "$OUT" ] || exit 0
printf '%s\n' "$OUT" >> /root/zigbee-monitor/zmon.jsonl
# Also ship to VictoriaLogs (pc9-ct135-loki) for Grafana; failures are non-fatal.
printf '%s\n' "$OUT" | python3 -c "
import json,sys
for l in sys.stdin:
  d=json.loads(l);d['source']='zigbee-monitor';d['host']='pc9-vm100-ha'
  d['route']=' > '.join(d['route'] or []);d['nbr_parent']=json.dumps(d['nbr_parent'],ensure_ascii=False)
  print(json.dumps(d,ensure_ascii=False))" \
 | curl -s -m 10 -o /dev/null -w '%{http_code}' -H 'Content-Type: application/stream+json' --data-binary @- \
   'http://10.0.0.211:9428/insert/jsonline?_stream_fields=source,ieee&_msg_field=name' >> /root/zigbee-monitor/vlogs.status; echo >> /root/zigbee-monitor/vlogs.status
