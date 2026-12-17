# Summarise latest tick for ALL LUMI sensors that zmon logs (watch list is everything); print DROP if silent > 120 min.
import json
W={'00:15:8d:00:07:e6:88:46','00:15:8d:00:07:e6:73:a9','00:15:8d:00:07:ee:21:32','00:15:8d:00:08:08:8a:9d','00:15:8d:00:05:88:ce:4a','00:15:8d:00:09:45:b9:75','00:15:8d:00:09:1e:71:ce','54:ef:44:10:00:91:b9:c4'}
rows=[json.loads(l) for l in open('/root/zigbee-monitor/zmon.jsonl')]
last={};parents={}
for r in rows:
  if True:  # alle LUMI-sensorer (tidl. fast liste W)
    if not r.get('hb_parent') and r.get('nbr_parent'): r['hb_parent']=r['nbr_parent'][0][0]
    last[r['ieee']]=r
    if r['hb_parent']: parents.setdefault(r['ieee'],[]).append(r['hb_parent'])
import datetime as dt
age=(dt.datetime.now()-dt.datetime.strptime(rows[-1]['ts'],'%Y-%m-%d %H:%M:%S')).total_seconds()/60
if age>20: print(f'DROP LOGGER STALE {age:.0f} min')
if last and all((r['last_seen_min'] or 0)>120 for r in last.values()): print('DROP ALLE STILLE - sjekk zigbee.db-skjema (ZHA-oppdatering?)')
for i,r in last.items():
  ch=[];[ch.append(p) for p in parents.get(i,[]) if not ch or ch[-1]!=p]
  flag='DROP' if (r['last_seen_min'] or 0)>120 else 'ok'
  print(f"{flag} {r['ts']} {r['name']} [{i[-5:]}] seen={r['last_seen_min']}m batt={r['batt_mV']}mV/{r.get('batt_pct')}% parent={r['hb_parent']} route={r['route']} parent_hist={ch}")
