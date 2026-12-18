#!/usr/bin/env python3
"""PC6 serial coordinator; fixed profiles only, no arbitrary commands accepted."""
import fcntl,json,os,shlex,subprocess as sp,sys,time,urllib.request
from pathlib import Path
PROFILES=json.loads(Path(__file__).with_name('low-app-profiles.json').read_text());NODES={'pc6':'10.0.0.120','pc7':'10.0.0.107','pc8':'10.0.0.102','pc9':'10.0.0.103'}
BATCHES={'gui-app-batch':['krusader-340','qdirstat-340']}
STATE=Path('/var/lib/low-app-update');STATE.mkdir(mode=0o700,exist_ok=True)
def load(n,default):
 p=STATE/n;return json.loads(p.read_text()) if p.exists() else default
def save(n,x):
 p=STATE/n;tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2));tmp.chmod(0o600);tmp.replace(p)
def ctops_request(data,timeout):
 import time
 for attempt in range(30):
  q=urllib.request.Request('http://10.0.0.119:5678/webhook/ct-ops',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
  r=json.load(urllib.request.urlopen(q,timeout=timeout))
  if r.get('ok') is True:return r
  error=r.get('resultat',{}).get('error','')
  if 'en annen ct-ops-endring kjører allerede' not in error:
   raise AssertionError('ct-ops '+data['action']+' blocked: '+str(r.get('status'))+' '+str(error))
  if attempt<29:time.sleep(2)
 raise AssertionError('ct-ops '+data['action']+' busy after bounded retries')

def ctops(action,p):
 data={'action':action,'vmid':p['ct'],'av':'hermes','text':'Avgrenset appoppdatering: '+p['id']+', backup, helse og tilbakeføring'}
 return ctops_request(data,90)

def publish(eid):
 data={'execution_id':eid,'profiles':PROFILES,'history':load('history.json',{}),'enrolled':load('enrolled.json',{}),'watchtower':load('watchtower-control.json',{}),'scope':json.loads(Path(__file__).with_name('low-app-scope.json').read_text())}
 pub=Path(__file__).with_name('low-app-map-publish.py').read_text()
 p=sp.run(['flock','-w','90','/run/lock/node-version-publish.lock','pct','exec','120','--','python3','-c',pub],input=json.dumps(data),text=True,capture_output=True,timeout=150)
 assert p.returncode==0 and p.stdout.strip().endswith('published'),'map publication failed'
 return True

def watchtower_control(eid):
 p=PROFILES['it-tools'];ctops('mark',p)
 text=Path(__file__).with_name('watchtower-monitor-control.py').read_text()
 installer='import sys;from pathlib import Path;p=Path("/usr/local/sbin/watchtower-monitor-control.py");p.write_text(sys.stdin.read());p.chmod(0o700)'
 installed=sp.run(['pct','exec','340','--','python3','-c',installer],input=text,text=True,capture_output=True,timeout=30);assert installed.returncode==0
 result=sp.run(['pct','exec','340','--','python3','/usr/local/sbin/watchtower-monitor-control.py',eid],capture_output=True,text=True,timeout=240)
 r=json.loads(result.stdout.strip().splitlines()[-1]);assert r.get('execution_id')==eid
 save('watchtower-control.json',r);publish(eid);r['published']=True
 if r.get('ok') or r.get('rollback',{}).get('success'):r['ct_status']=ctops('unmark',p)
 save('watchtower-control.json',r);return r

def green_preflight(vmid):
 result=sp.run([sys.executable,str(Path(__file__).with_name('green-ct-update-preflight.py')),str(vmid)],text=True,capture_output=True,timeout=220)
 try:return json.loads(result.stdout.strip().splitlines()[-1])
 except Exception:return {'ok':False,'status':'PREFLIGHT_BLOCKED','vmid':vmid,'deviations':['preflight returned invalid result']}

def latest_release(p):
 try:
  with urllib.request.urlopen('https://github.com/'+p['release_repo']+'/releases/latest',timeout=12) as response:
   url=response.url
  if '/releases/tag/' in url:return {'latest_release':url.rsplit('/',1)[-1],'release_url':url,'release_checked':True}
 except Exception:pass
 return {'release_checked':False}

def one(app,mode,eid):
 mark=False
 p=PROFILES[app];history=load('history.json',{});enrolled=load('enrolled.json',{})
 preflight=green_preflight(p['ct'])
 if not preflight.get('ok'):
  blocked={'ok':False,'published':False,'profile':app,'execution_id':eid,'mode':mode,'status':'PREFLIGHT_BLOCKED','vmid':p['ct'],'deviations':preflight.get('deviations',[]),'identity':preflight.get('identity',{})}
  save('last-result.json',blocked);return blocked
 if app in enrolled and not enrolled[app].get('rehearsal_proof'):
  saved=next((r for r in history.get(app,[]) if r.get('execution_id')==enrolled[app]['rehearsal'] and r.get('status')=='ROLLBACK_REHEARSAL_PASSED' and r.get('published')),None)
  if saved:enrolled[app]['rehearsal_proof']=saved;save('enrolled.json',enrolled)
 if mode=='enable':
  trial,applied=enrollment_proof(history.get(app,[]),app)
  rb=[trial];good=[applied]
  previous=dict(enrolled)
  enrolled[app]={'rehearsal':rb[-1]['execution_id'],'apply':good[-1]['execution_id'],'enabled_execution':eid,'rehearsal_proof':rb[-1]};save('enrolled.json',enrolled)
  try:publish(eid)
  except Exception:
   save('enrolled.json',previous)
   raise
  return {'ok':True,'published':True,'profile':app,'execution_id':eid,'status':'DAILY_ENABLED','proof':enrolled[app]}
 qualified=''
 if mode=='apply' and app not in enrolled:
  trials=[v for v in history.get(app,[]) if v.get('status')=='ROLLBACK_REHEARSAL_PASSED' and v.get('published') and v.get('rollback',{}).get('success')]
  assert trials,'verified rehearsal required before first apply'
  qualified=trials[-1]['candidate_image']
 drift=json.load(urllib.request.urlopen('http://10.0.0.135:9118/drift',timeout=15));assert drift.get('level')!='kritisk','red drift blocks new work'
 r={'ok':False,'published':False,'profile':app,'execution_id':eid,'mode':mode,'status':'TRANSPORT_FAILED'}
 try:
  placement=json.loads(sp.check_output(['pvesh','get','/cluster/resources','--type','vm','--output-format','json'],text=True))
  target=next(g for g in placement if g.get('type')=='lxc' and g.get('vmid')==p['ct'])
  assert target['node']==p['node'] and target['status']=='running','guest placement or running state changed'
  ctops('mark',p);mark=True
  # Install only the reviewed fixed guest engine after the CT is visibly marked.
  installer='import json,sys;from pathlib import Path;d=json.load(sys.stdin);[(Path("/usr/local/sbin")/k).write_text(v) for k,v in d.items()];[(Path("/usr/local/sbin")/k).chmod(0o700 if k.endswith(".py") else 0o600) for k in d]'
  installargs=['pct','exec',str(p['ct']),'--','python3','-c',installer]
  if p['node']!='pc6':installargs=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+NODES[p['node']],shlex.join(installargs)]
  payload={k:Path(__file__).with_name(k).read_text() for k in ['low-app-update-engine.py','low-app-profiles.json']}
  installed=sp.run(installargs,input=json.dumps(payload),text=True,capture_output=True,timeout=30)
  assert installed.returncode==0,'fixed guest helper installation failed'
  if p.get('managed_compose'):
   managed='import json,sys;from pathlib import Path;d=json.load(sys.stdin);p=Path(d["path"]);p.parent.mkdir(mode=0o700,parents=True,exist_ok=True);p.write_text(json.dumps(d["compose"],indent=2));p.chmod(0o600)'
   installargs=['pct','exec',str(p['ct']),'--','python3','-c',managed]
   if p['node']!='pc6':installargs=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+NODES[p['node']],shlex.join(installargs)]
   configured=sp.run(installargs,input=json.dumps({'path':p.get('managed_compose_path',p['compose'][0]),'compose':p['managed_compose']}),text=True,capture_output=True,timeout=30)
   assert configured.returncode==0,'allowlisted standalone source installation failed' 
  args=['pct','exec',str(p['ct']),'--','python3','/usr/local/sbin/low-app-update-engine.py',app,mode,eid,qualified]
  if p['node']!='pc6':args=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+NODES[p['node']],shlex.join(args)]
  result=sp.run(args,text=True,capture_output=True,timeout=900)
  r=json.loads(result.stdout.strip().splitlines()[-1]);assert str(r.get('execution_id'))==eid,'guest result identity mismatch'
  r.update(latest_release(p))
  h=history.setdefault(app,[]);h.append(r.copy());history[app]=h[-24:];save('history.json',history)
  publish(eid);r['published']=True;r['published_execution_id']=eid
  history[app][-1]=r.copy();save('history.json',history)
 except Exception as e:r.update(ok=False,published=False,error=str(e) if isinstance(e,AssertionError) else 'Coordinator transport or publication failed')
 finally:
  if mark and (r.get('ok') or r.get('rollback',{}).get('success') or not r.get('changed',False) and r.get('status') not in ['ROLLBACK_FAILED','TRANSPORT_FAILED']):
   try:
    status=ctops('unmark',p);r['ct_status']={k:status.get(k) for k in ['status','kvalitetssjekk','ok']}
   except Exception:r.update(ok=False,error='ct-ops unmark failed; work mark retained')
 if app in history and history[app] and history[app][-1].get('execution_id')==eid:
  history[app][-1]=r.copy();save('history.json',history)
 save('last-result.json',r);return r


def enrollment_proof(history,app):
 trials=[(i,r) for i,r in enumerate(history) if r.get('profile')==app and r.get('status')=='ROLLBACK_REHEARSAL_PASSED' and r.get('rollback',{}).get('success') and r.get('rollback',{}).get('restored_tree_verified') and r.get('image_backup_verified') and r.get('data_backup_verified') and r.get('others_unchanged') and r.get('published')]
 assert trials,'verified target restore proof missing'
 index,trial=trials[-1]
 good=[r for r in history[index+1:] if r.get('profile')==app and r.get('mode')=='apply' and r.get('ok') and r.get('published') and r.get('others_unchanged') and r.get('candidate_image')==trial.get('candidate_image') and r.get('image_after')==trial.get('candidate_image')]
 assert good,'matching published candidate apply after restore missing'
 return trial,good[-1]

def qualify(app,eid):
 trial=one(app,'rehearse',eid)
 assert trial.get('status')=='ROLLBACK_REHEARSAL_PASSED' and trial.get('rollback',{}).get('success') and trial.get('rollback',{}).get('restored_tree_verified') and trial.get('published'),'target restoration did not pass'
 applied=one(app,'apply',eid)
 assert applied.get('ok') and applied.get('published') and applied.get('others_unchanged'),'target apply did not pass'
 enabled=one(app,'enable',eid)
 assert enabled.get('ok') and enabled.get('published'),'target daily enrollment did not pass'
 return {'ok':True,'published':True,'profile':app,'execution_id':eid,'status':'QUALIFIED_AND_DAILY_ENABLED','stages':[trial,applied,enabled]}

def acquire_coordinator_lock(path="/run/lock/low-app-update-coordinator.lock",timeout=300,poll=2):
 import time
 lock=open(path,"a");deadline=time.monotonic()+timeout
 while True:
  try:
   fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);return lock
  except BlockingIOError:
   if time.monotonic()>=deadline:
    lock.close();raise TimeoutError("coordinator busy; bounded wait expired without starting an update")
   time.sleep(min(poll,max(0,deadline-time.monotonic())))

def main():
 os.umask(0o077);app,mode,eid=sys.argv[1:];assert eid.isdecimal() and (app in PROFILES and mode in ['rehearse','apply','enable','qualify'] or app in BATCHES and mode=='qualify' or app=='all' and mode in ['daily','plan'] or app=='watchtower' and mode=='monitor')
 lock=acquire_coordinator_lock()
 if app in BATCHES:
  out=[]
  for key in BATCHES[app]:
   if key in load('enrolled.json',{}):continue
   try:out.append(qualify(key,eid))
   except Exception as exc:out.append({'profile':key,'ok':False,'published':False,'status':'TARGET_BLOCKED','error':str(exc) if isinstance(exc,AssertionError) else type(exc).__name__})
  ok=bool(out) and all(v.get('ok') and v.get('published') for v in out)
  r={'ok':ok,'published':ok,'execution_id':eid,'status':'BATCH_FINISHED' if ok else 'BATCH_HAS_BLOCKERS','results':out};save('batch-last-result.json',r)
 elif mode=='qualify':r=qualify(app,eid)
 elif mode=='monitor':r=watchtower_control(eid)
 elif mode=='plan':publish(eid);r={'ok':True,'published':True,'execution_id':eid,'status':'PLAN_PUBLISHED'}
 elif mode=='daily':
  approved=load('enrolled.json',{});assert approved,'no app has passed enrollment tests';out=[]
  for key in PROFILES:
   if key in approved:
    try:out.append(one(key,'apply',eid))
    except Exception:out.append({'profile':key,'ok':False,'published':False,'status':'COORDINATOR_FAILED'})
  r={'ok':all(x.get('ok') and x.get('published') for x in out),'published':all(x.get('published') for x in out),'execution_id':eid,'status':'DAILY_FINISHED','results':out}
 else:r=one(app,mode,eid)
 print(json.dumps(r))
if __name__=='__main__':
 try:main()
 except Exception as e:print(json.dumps({'ok':False,'published':False,'profile':sys.argv[1] if len(sys.argv)>1 else None,'mode':sys.argv[2] if len(sys.argv)>2 else None,'execution_id':sys.argv[3] if len(sys.argv)>3 and sys.argv[3].isdecimal() else None,'status':'COORDINATOR_PREFLIGHT_FAILED','error':str(e) if isinstance(e,AssertionError) else type(e).__name__}))
