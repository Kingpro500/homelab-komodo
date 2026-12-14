#!/usr/bin/env python3
"""Fixed CT134 Compose-package coordinator invoked only by authenticated n8n."""
import json,subprocess as sp,sys,os,fcntl,shlex,urllib.request
from pathlib import Path
STATE=Path('/var/lib/ct-package-update');STATE.mkdir(mode=0o700,exist_ok=True);STATE.chmod(0o700)
def load(n,default):return json.loads((STATE/n).read_text()) if (STATE/n).exists() else default
def save(n,d):
 p=STATE/n;q=p.with_suffix('.tmp');q.write_text(json.dumps(d,indent=2));q.chmod(0o600);q.replace(p)
def ct(action):
 q=urllib.request.Request('http://10.0.0.119:5678/webhook/ct-ops',data=json.dumps({'action':action,'vmid':134,'av':'codex','text':'Avgrenset Compose pakke med backup og verifisert tilbakeforing'}).encode(),headers={'Content-Type':'application/json'})
 r=json.load(urllib.request.urlopen(q,timeout=160));assert r.get('ok'), 'ct-ops '+action+' blocked';return r
def publish(eid):
 payload={'execution_id':eid,'history':load('history.json',[]),'enrolled':load('enrolled.json',{})}
 code=Path(__file__).with_name('ct-package-map-publish.py').read_text()
 r=sp.run(['flock','-w','90','/run/lock/node-version-publish.lock','pct','exec','120','--','python3','-c',code],input=json.dumps(payload),capture_output=True,text=True,timeout=180)
 assert r.returncode==0 and r.stdout.strip().endswith('published'),'package map publication failed'
def main(profile,mode,eid):
 assert profile=='ct134-compose' and mode in ['rehearse','apply','enable','daily'] and eid.isdecimal()
 os.umask(0o077);lock=open('/run/lock/low-app-update-coordinator.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 history=load('history.json',[]);enrolled=load('enrolled.json',{})
 drift=json.load(urllib.request.urlopen('http://10.0.0.135:9118/drift',timeout=15));assert drift['level']!='kritisk','red drift'
 probe=sp.run(['python3','/usr/local/sbin/green-ct-update-preflight.py','134'],capture_output=True,text=True,timeout=440)
 pre=json.loads(probe.stdout)
 assert pre.get('ok'), 'CT134 preflight blocked: '+','.join(pre.get('deviations',[]))
 if mode=='enable':
  tests=[r for r in history if r.get('status')=='ROLLBACK_REHEARSAL_PASSED' and r.get('rollback',{}).get('success') and r.get('package_backup_verified') and r.get('published')]
  assert tests,'no verified package restoration'
  good=[r for r in history if r.get('ok') and r.get('published') and int(r['execution_id'])>int(tests[-1]['execution_id']) and r.get('package_candidate')==tests[-1].get('package_candidate')]
  assert good,'no verified matching candidate apply'
  previous=dict(enrolled);enrolled[profile]={'rehearsal':tests[-1]['execution_id'],'apply':good[-1]['execution_id'],'enabled_execution':eid};save('enrolled.json',enrolled)
  try:publish(eid)
  except Exception:save('enrolled.json',previous);raise
  return {'ok':True,'published':True,'status':'DAILY_ENABLED','execution_id':eid,'profile':profile}
 if mode=='daily':assert profile in enrolled,'package canary is not enrolled';mode='apply'
 rows=json.loads(sp.check_output(['pvesh','get','/cluster/resources','--type','vm','--output-format','json'],text=True));vm=next(r for r in rows if r.get('type')=='lxc' and r.get('vmid')==134)
 assert vm['node']=='pc9' and vm['status']=='running','CT134 placement changed'
 r={'ok':False,'published':False,'profile':profile,'execution_id':eid,'status':'PACKAGE_TRANSPORT_FAILED'};marked=False
 try:
  ct('mark');marked=True
  install="from pathlib import Path;import sys;p=Path('/usr/local/sbin/ct-package-update-engine.py');p.write_text(sys.stdin.read());p.chmod(0o700)"
  a=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@10.0.0.103']
  x=sp.run(a+[shlex.join(['pct','exec','134','--','python3','-c',install])],input=Path(__file__).with_name('ct-package-update-engine.py').read_text(),capture_output=True,text=True,timeout=40);assert x.returncode==0,'fixed guest helper installation failed'
  x=sp.run(a+[shlex.join(['pct','exec','134','--','python3','/usr/local/sbin/ct-package-update-engine.py',profile,mode,eid])],capture_output=True,text=True,timeout=600)
  assert x.returncode==0,'guest transport failed'
  r=json.loads(x.stdout.strip().splitlines()[-1]);assert r.get('execution_id')==eid,'package result identity mismatch'
  history.append(r.copy());history=history[-40:];save('history.json',history)
  publish(eid);r.update(published=True,published_execution_id=eid)
 except Exception as exc:r.update(ok=False,published=False,error=str(exc) if isinstance(exc,AssertionError) else 'Package coordinator transport/publication failed')
 finally:
  if marked and (r.get('ok') or r.get('rollback',{}).get('success') or r.get('changed') is False and r.get('status') not in ['PACKAGE_TRANSPORT_FAILED','PACKAGE_ROLLBACK_FAILED']):
   try:r['ct_status']=ct('unmark')
   except Exception:r.update(ok=False,error='ct-ops unmark failed')
 if history and history[-1].get('execution_id')==eid:history[-1]=r;save('history.json',history)
 save('last-result.json',r);return r
if __name__=='__main__':
 try:r=main(*sys.argv[1:])
 except Exception as exc:r={'ok':False,'published':False,'execution_id':sys.argv[3] if len(sys.argv)>3 else None,'status':'PACKAGE_COORDINATOR_BLOCKED','error':str(exc) if isinstance(exc,AssertionError) else type(exc).__name__}
 print(json.dumps(r))
