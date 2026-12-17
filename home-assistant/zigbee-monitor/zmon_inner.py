# Runs INSIDE the homeassistant container. Read-only. Prints one JSON line per LUMI device.
import sqlite3,json,time,struct
now=time.time()
reg=json.load(open('/config/.storage/core.device_registry'))['data']['devices']
name={};model={}
for x in reg:
  for i in x['identifiers']:
    if i[0]=='zha': name[i[1]]=x.get('name_by_user') or x.get('name'); model[i[1]]=x.get('model')
c=sqlite3.connect('file:/config/zigbee.db?mode=ro',uri=True)
dev={r[0]:(r[1],r[3]) for r in c.execute('select ieee,nwk,status,last_seen from zigbee_devices_v17')}
nwk2={v[0]:k for k,v in dev.items()}
nm=lambda n:(name.get(nwk2.get(n),'?') if n else 'Coordinator')+f' ({n:#06x})'
def ff01(b):
  out={};i=0
  try:
    while i<len(b):
      tag=b[i];t=b[i+1];i+=2
      L={0x10:1,0x20:1,0x21:2,0x22:3,0x23:4,0x24:5,0x25:6,0x27:8,0x28:1,0x29:2,0x2a:3,0x2b:4,0x39:4}[t]
      v=b[i:i+L];i+=L
      out[tag]=int.from_bytes(v,'little',signed=t in(0x28,0x29,0x2a,0x2b))
  except Exception as e: out['err']=str(e)
  return out
rel={r[0]:r[1] for r in c.execute('select ieee,relays from relays_v17')}
for ieee in name:
  if not str(model.get(ieee,'')).startswith('lumi.'): continue
  if model[ieee].startswith('lumi.plug'): continue
  hb=c.execute("select value,last_updated from attributes_cache_v17 where ieee=? and cluster_id=0 and attr_id=65281 and manufacturer_code is null",(ieee,)).fetchone()
  f=ff01(hb[0]) if hb and isinstance(hb[0],bytes) else {}
  pw={r[0]:r[1] for r in c.execute("select attr_id,value from attributes_cache_v17 where ieee=? and cluster_id=1 and attr_id in (32,33) and manufacturer_code is null",(ieee,))}
  batt_pct=round(pw[33]/2) if isinstance(pw.get(33),(int,float)) and pw[33]<=200 else None
  batt_mv=f.get(1) or (round(pw[32]*100) if isinstance(pw.get(32),(int,float)) else None)
  meas=c.execute("select max(last_updated) from attributes_cache_v17 where ieee=? and cluster_id in (1026,1029,1027)",(ieee,)).fetchone()[0]
  r=rel.get(ieee); route=[nm(struct.unpack('<H',r[1+2*k:3+2*k])[0]) for k in range(r[0])] if r else None
  par=[(name.get(p,p),q) for p,q in c.execute("select device_ieee,lqi from neighbors_v17 where ieee=? and relationship=1",(ieee,))]
  ls=dev.get(ieee,(None,0))[1]
  print(json.dumps({'ts':time.strftime('%Y-%m-%d %H:%M:%S'),'ieee':ieee,'name':name[ieee],'model':model[ieee],
   'last_seen_min':round((now-ls)/60,1) if ls else None,
   'hb_min':round((now-hb[1])/60,1) if hb else None,'meas_min':round((now-meas)/60,1) if meas else None,
   'batt_mV':batt_mv,'batt_pct':batt_pct,'hb_parent':nm(f[10]) if 10 in f else None,'hb_5':f.get(5),
   'route':route,'nbr_parent':par},ensure_ascii=False))
