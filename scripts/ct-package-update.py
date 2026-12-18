#!/usr/bin/env python3
"""Fixed green-CT Compose-package coordinator invoked only by authenticated n8n."""
import json,subprocess as sp,sys,os,fcntl,shlex,urllib.request
from pathlib import Path
PROFILES={"ct104-compose":{"ct":104,"node":"pc9","address":"10.0.0.103"},"ct113-compose":{"ct":113,"node":"pc6","address":"10.0.0.120"},"ct114-compose":{"ct":114,"node":"pc9","address":"10.0.0.103"},"ct116-compose":{"ct":116,"node":"pc9","address":"10.0.0.103"},"ct123-compose":{"ct":123,"node":"pc6","address":"10.0.0.120"},"ct132-compose":{"ct":132,"node":"pc7","address":"10.0.0.107"},"ct133-compose":{"ct":133,"node":"pc8","address":"10.0.0.102"},"ct134-compose":{"ct":134,"node":"pc9","address":"10.0.0.103"},"ct135-compose":{"ct":135,"node":"pc9","address":"10.0.0.103"},"ct210-compose":{"ct":210,"node":"pc6","address":"10.0.0.120"},"ct340-compose":{"ct":340,"node":"pc6","address":"10.0.0.120"},"ct400-compose":{"ct":400,"node":"pc6","address":"10.0.0.120"},"ct101-compose":{"ct":101,"node":"pc6","address":"10.0.0.120"},"ct109-compose":{"ct":109,"node":"pc6","address":"10.0.0.120"},"ct117-compose":{"ct":117,"node":"pc6","address":"10.0.0.120"},"ct121-compose":{"ct":121,"node":"pc6","address":"10.0.0.120"},"ct122-compose":{"ct":122,"node":"pc6","address":"10.0.0.120"},"ct128-compose":{"ct":128,"node":"pc6","address":"10.0.0.120"},"ct143-compose":{"ct":143,"node":"pc6","address":"10.0.0.120"},"ct154-compose":{"ct":154,"node":"pc6","address":"10.0.0.120"},"ct155-compose":{"ct":155,"node":"pc6","address":"10.0.0.120"},"ct172-compose":{"ct":172,"node":"pc6","address":"10.0.0.120"},"ct215-compose":{"ct":215,"node":"pc6","address":"10.0.0.120"},"ct391-compose":{"ct":391,"node":"pc6","address":"10.0.0.120"},"ct112-compose":{"ct":112,"node":"pc7","address":"10.0.0.107"},"ct115-compose":{"ct":115,"node":"pc7","address":"10.0.0.107"},"ct124-compose":{"ct":124,"node":"pc7","address":"10.0.0.107"},"ct138-compose":{"ct":138,"node":"pc7","address":"10.0.0.107"},"ct139-compose":{"ct":139,"node":"pc7","address":"10.0.0.107"},"ct141-compose":{"ct":141,"node":"pc7","address":"10.0.0.107"},"ct126-compose":{"ct":126,"node":"pc8","address":"10.0.0.102"},"ct127-compose":{"ct":127,"node":"pc8","address":"10.0.0.102"},"ct129-compose":{"ct":129,"node":"pc8","address":"10.0.0.102"},"ct131-compose":{"ct":131,"node":"pc8","address":"10.0.0.102"},"ct136-compose":{"ct":136,"node":"pc8","address":"10.0.0.102"},"ct137-compose":{"ct":137,"node":"pc8","address":"10.0.0.102"},"ct103-compose":{"ct":103,"node":"pc9","address":"10.0.0.103"},"ct111-compose":{"ct":111,"node":"pc9","address":"10.0.0.103"},"ct250-compose":{"ct":250,"node":"pc6","address":"10.0.0.120"},"ct310-compose":{"ct":310,"node":"pc8","address":"10.0.0.102"},"ct106-compose":{"ct":106,"node":"pc9","address":"10.0.0.103"}}
BATCHES={"smokeping-batch":["ct132-compose","ct133-compose"],"compose-batch-a":["ct104-compose","ct113-compose","ct114-compose"],"compose-batch-b":["ct116-compose","ct123-compose","ct135-compose"],"compose-batch-c":["ct210-compose","ct340-compose","ct400-compose"],"compose-batch-d":["ct101-compose","ct109-compose","ct117-compose"],"compose-batch-e":["ct121-compose","ct122-compose","ct128-compose"],"compose-batch-f":["ct143-compose","ct154-compose","ct155-compose"],"compose-batch-g":["ct172-compose","ct215-compose","ct391-compose"],"compose-batch-h":["ct112-compose","ct115-compose","ct124-compose"],"compose-batch-i":["ct138-compose","ct139-compose","ct141-compose"],"compose-batch-j":["ct126-compose","ct127-compose","ct129-compose"],"compose-batch-k":["ct131-compose","ct136-compose","ct137-compose"],"compose-batch-l":["ct103-compose","ct111-compose"],"compose-remaining":["ct128-compose","ct143-compose","ct154-compose","ct155-compose","ct172-compose","ct215-compose","ct391-compose","ct112-compose","ct115-compose","ct124-compose","ct138-compose","ct139-compose","ct141-compose","ct126-compose","ct127-compose","ct129-compose","ct131-compose","ct136-compose","ct137-compose","ct103-compose","ct111-compose"]}
STATE=Path('/var/lib/ct-package-update');STATE.mkdir(mode=0o700,exist_ok=True);STATE.chmod(0o700)
def load(n,default):return json.loads((STATE/n).read_text()) if (STATE/n).exists() else default
def save(n,d):
 p=STATE/n;q=p.with_suffix('.tmp');q.write_text(json.dumps(d,indent=2));q.chmod(0o600);q.replace(p)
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

def ct(action,vmid):
 return ctops_request({'action':action,'vmid':vmid,'av':'codex','text':'Avgrenset Compose pakke med backup og verifisert tilbakeforing'},160)
def publish(eid):
 payload={'execution_id':eid,'history':load('history.json',[]),'enrolled':load('enrolled.json',{}),'profiles':{k:{'ct':v['ct'],'node':v['node']} for k,v in PROFILES.items()}}
 code=Path(__file__).with_name('ct-package-map-publish.py').read_text()
 r=sp.run(['flock','-w','90','/run/lock/node-version-publish.lock','pct','exec','120','--','python3','-c',code],input=json.dumps(payload),capture_output=True,text=True,timeout=180)
 assert r.returncode==0 and r.stdout.strip().endswith('published'),'package map publication failed'
def one(profile,mode,eid):
 assert profile in PROFILES and mode in ['rehearse','apply','enable','daily','normalize'] and eid.isdecimal()
 p=PROFILES[profile];vmid=p['ct'];node=p['node']
 os.umask(0o077)
 history=load('history.json',[]);enrolled=load('enrolled.json',{})
 drift=json.load(urllib.request.urlopen('http://10.0.0.135:9118/drift',timeout=15));assert drift['level']!='kritisk','red drift'
 probe=sp.run(['python3','/usr/local/sbin/green-ct-update-preflight.py',str(vmid)],capture_output=True,text=True,timeout=440)
 pre=json.loads(probe.stdout)
 assert pre.get('ok'), 'CT'+str(vmid)+' preflight blocked: '+','.join(pre.get('deviations',[]))
 if mode=='enable':
  trial,applied=enrollment_proof(history,profile)
  previous=dict(enrolled);enrolled[profile]={'rehearsal':trial['execution_id'],'apply':applied['execution_id'],'enabled_execution':eid,'rehearsal_proof':trial,'ct':vmid,'node':node};save('enrolled.json',enrolled)
  try:publish(eid)
  except Exception:save('enrolled.json',previous);raise
  return {'ok':True,'published':True,'status':'DAILY_ENABLED','execution_id':eid,'profile':profile}
 if mode=='daily':assert profile in enrolled,'package canary is not enrolled';mode='apply'
 qualification=''
 if mode=='apply' and profile not in enrolled:
  trials=[r for r in history if r.get('profile')==profile and r.get('status')=='ROLLBACK_REHEARSAL_PASSED' and r.get('published') and r.get('rollback',{}).get('success') and r.get('package_backup_verified') and r.get('rollback',{}).get('original_files_restored') and r.get('others_unchanged')]
  assert trials,'qualify the target before its first apply'
  qualification=trials[-1]['package_candidate']+'@'+trials[-1]['candidate_deb_sha256']
 rows=json.loads(sp.check_output(['pvesh','get','/cluster/resources','--type','vm','--output-format','json'],text=True));vm=next(r for r in rows if r.get('type')=='lxc' and r.get('vmid')==vmid)
 assert vm['node']==node and vm['status']=='running','CT placement changed'
 r={'ok':False,'published':False,'profile':profile,'execution_id':eid,'status':'PACKAGE_TRANSPORT_FAILED'};marked=False
 try:
  ct('mark',vmid);marked=True
  install="from pathlib import Path;import sys;p=Path('/usr/local/sbin/ct-package-update-engine.py');p.write_text(sys.stdin.read());p.chmod(0o700)"
  a=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+p['address']]
  x=sp.run(a+[shlex.join(['pct','exec',str(vmid),'--','python3','-c',install])],input=Path(__file__).with_name('ct-package-update-engine.py').read_text(),capture_output=True,text=True,timeout=40);assert x.returncode==0,'fixed guest helper installation failed'
  x=sp.run(a+[shlex.join(['pct','exec',str(vmid),'--','python3','/usr/local/sbin/ct-package-update-engine.py',profile,mode,eid,qualification])],capture_output=True,text=True,timeout=600)
  assert x.returncode==0,'guest transport failed'
  r=json.loads(x.stdout.strip().splitlines()[-1]);assert r.get('execution_id')==eid and r.get('ct')==vmid and r.get('profile')==profile,'package result identity mismatch';r['node']=node
  history.append(r.copy());history=history[-40:];save('history.json',history)
  publish(eid);r.update(published=True,published_execution_id=eid)
 except Exception as exc:r.update(ok=False,published=False,error=str(exc) if isinstance(exc,AssertionError) else 'Package coordinator transport/publication failed')
 finally:
  if marked and (r.get('ok') or r.get('rollback',{}).get('success') or r.get('changed') is False and r.get('status') not in ['PACKAGE_TRANSPORT_FAILED','PACKAGE_ROLLBACK_FAILED']):
   try:r['ct_status']=ct('unmark',vmid)
   except Exception:r.update(ok=False,error='ct-ops unmark failed')
 if history and history[-1].get('execution_id')==eid:history[-1]=r;save('history.json',history)
 save('last-result.json',r);return r

def enrollment_proof(history,profile):
 trials=[(i,r) for i,r in enumerate(history) if r.get('profile')==profile and r.get('status')=='ROLLBACK_REHEARSAL_PASSED' and r.get('rollback',{}).get('success') and r.get('rollback',{}).get('original_files_restored') and r.get('package_backup_verified') and r.get('others_unchanged') and r.get('published')]
 assert trials,'no verified target package restoration'
 index,trial=trials[-1]
 good=[r for r in history[index+1:] if r.get('profile')==profile and r.get('ok') and r.get('published') and r.get('package_candidate')==trial.get('package_candidate') and r.get('candidate_deb_sha256')==trial.get('candidate_deb_sha256')]
 assert good,'no verified matching target candidate apply after rehearsal'
 return trial,good[-1]
def qualify(profile,eid):
 normalization=None
 if profile=='ct250-compose':
  normalization=one(profile,'normalize',eid);assert normalization.get('ok') and normalization.get('published') and normalization.get('others_unchanged'),'plugin path repair did not pass'
 trial=one(profile,'rehearse',eid)
 assert trial.get('status')=='ROLLBACK_REHEARSAL_PASSED' and trial.get('rollback',{}).get('success') and trial.get('rollback',{}).get('original_files_restored') and trial.get('package_backup_verified') and trial.get('others_unchanged') and trial.get('published'),'target rehearsal did not pass'
 applied=one(profile,'apply',eid)
 assert applied.get('ok') and applied.get('published') and applied.get('others_unchanged'),'target apply did not pass'
 enabled=one(profile,'enable',eid)
 assert enabled.get('ok') and enabled.get('published'),'target enrollment did not pass'
 return {'ok':True,'published':True,'profile':profile,'execution_id':eid,'status':'QUALIFIED_AND_DAILY_ENABLED','stages':[trial,applied,enabled],'normalization':normalization}
def fresh_apt_evidence(profile,now=None,base=None):
 import datetime
 p=PROFILES[profile];base=Path(base) if base is not None else Path('/var/lib/node-version-check')
 f=base/(p['node']+'.json')
 try:
  assert not f.is_symlink() and f.stat().st_uid==os.geteuid() and f.stat().st_mode&0o077==0
  d=json.loads(f.read_text());assert d['schema']==1 and d['node']==p['node'] and d['published'] is True and str(d['execution_id']).isdigit()
  checked=datetime.datetime.fromisoformat(d['checked']);assert checked.tzinfo is not None
  now=now or datetime.datetime.now(datetime.timezone.utc);age=(now-checked).total_seconds()
  assert -60<=age<=7200,'APT collection is stale'
  g=d['ct'][str(p['ct'])];assert g['apt_refresh_ok'] is True and not g['errors']
  return d
 except (OSError,ValueError,KeyError,TypeError,AssertionError):return None

def readonly_current_code(profile,engine_text):
 import ast
 t=ast.parse(engine_text);names={'run','health','witnesses'}
 parts=[n for n in t.body if isinstance(n,(ast.Import,ast.ImportFrom)) or isinstance(n,ast.FunctionDef) and n.name in names]
 assignment=next(n for n in t.body if isinstance(n,ast.Assign) and any(isinstance(a,ast.Name) and a.id=='EMPTY_WORKLOADS' for a in n.targets))
 empty=ast.literal_eval(assignment.value)
 source=ast.unparse(ast.Module(body=parts,type_ignores=[]))
 suite=''
 if profile in ['ct310-compose']:
  b=engine_text.split('#SUITE-BEGIN',1)[1].split('#SUITE-END',1)[0];suite='PACKAGE='+repr('docker-compose-plugin')+'\n'+b+'\n'
 return source+'\nEMPTY_WORKLOADS='+repr(empty)+'\n'+suite+"""
before=witnesses()
installed=run(['dpkg-query','-W','-f=$'+'{Version}','docker-compose-plugin']).strip()
policy=run(['apt-cache','policy','docker-compose-plugin'])
candidate=re.search(r'^\\s*Candidate:\\s*(\\S+)',policy,re.M)
assert candidate and candidate[1]!='(none)','missing APT candidate'
candidate=candidate[1]
if installed!=candidate or PROFILE in ['ct310-compose'] and not suite_current(installed):
 print(json.dumps({'current':False,'installed':installed,'candidate':candidate}))
else:
 h=health(PROFILE)
 assert h['compose'].lstrip('v')==installed.split('-',1)[0],'Compose binary and package differ'
 assert witnesses()==before,'runtime changed during read-only check'
 print(json.dumps({'current':True,'installed':installed,'candidate':candidate,'health':h,'others_unchanged':True}))
""".replace('PROFILE',repr(profile))

def fast_current(profile,eid):
 evidence=fresh_apt_evidence(profile)
 if evidence is None:return None
 p=PROFILES[profile]
 try:
  rows=json.loads(sp.check_output(['pvesh','get','/cluster/resources','--type','vm','--output-format','json'],text=True))
  vm=next(r for r in rows if r.get('type')=='lxc' and r.get('vmid')==p['ct'])
  assert vm['node']==p['node'] and vm['status']=='running'
  code=readonly_current_code(profile,Path(__file__).with_name('ct-package-update-engine.py').read_text())
  a=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','root@'+p['address'],shlex.join(['pct','exec',str(p['ct']),'--','python3','-'])]
  x=sp.run(a,input=code,capture_output=True,text=True,timeout=60);assert x.returncode==0
  d=json.loads(x.stdout.strip().splitlines()[-1])
  if d.get('current') is not True:return None
  assert d['installed']==d['candidate'] and d['others_unchanged'] is True
  return {'ok':True,'published':False,'status':'CURRENT_NOOP','profile':profile,'ct':p['ct'],'node':p['node'],'execution_id':eid,'mode':'daily','changed':False,'package_before':d['installed'],'package_after':d['installed'],'package_candidate':d['candidate'],'version_before':d['health']['compose'],'version_after':d['health']['compose'],'pre_health':d['health'],'post_health':d['health'],'others_unchanged':True,'read_only_check':True,'apt_refresh_execution_id':evidence['execution_id'],'apt_refresh_checked':evidence['checked']}
 except Exception:return None

def daily_target(profile,mode,eid,use_fast=False):
 if use_fast:
  current=fast_current(profile,eid)
  if current is not None:return current
 return one(profile,mode,eid)

def publish_fast_results(results,eid):
 fast=[r for r in results if r.get('read_only_check') is True]
 if not fast:return
 history=load('history.json',[])
 history.extend(dict(r) for r in fast);save('history.json',history[-40:])
 publish(eid)
 for r in fast:r.update(published=True,published_execution_id=eid)
 history=load('history.json',[])
 for row in history:
  match=next((r for r in fast if r['profile']==row.get('profile') and str(row.get('execution_id'))==eid),None)
  if match:row.update(match)
 save('history.json',history[-40:])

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

def main(profile,mode,eid):
 assert eid.isdecimal() and ((profile in PROFILES and mode in ['rehearse','apply','enable','daily','qualify']) or profile=='all' and mode=='daily' or profile in BATCHES and mode=='qualify')
 os.umask(0o077);lock=acquire_coordinator_lock()
 if profile=='all' or profile in BATCHES:
  if profile=='all' and mode=='daily':
   drift=json.load(urllib.request.urlopen('http://10.0.0.135:9118/drift',timeout=15));assert drift['level']!='kritisk','red drift'
  targets=BATCHES[profile] if profile in BATCHES else [k for k in PROFILES if k in load('enrolled.json',{})]
  if profile=='compose-remaining':targets=[k for k in targets if k not in load('enrolled.json',{})]
  results=[]
  for key in targets:
   try:results.append(qualify(key,eid) if mode=='qualify' else daily_target(key,'apply',eid,profile=='all' and mode=='daily'))
   except Exception as exc:results.append({'profile':key,'ok':False,'published':False,'status':'TARGET_BLOCKED','error':str(exc) if isinstance(exc,AssertionError) else type(exc).__name__})
  if profile=='all' and mode=='daily':publish_fast_results(results,eid)
  ok=bool(results) and all(r.get('ok') and r.get('published') for r in results)
  out={'ok':ok,'published':ok,'execution_id':eid,'status':'BATCH_FINISHED' if ok else 'BATCH_HAS_BLOCKERS','results':results}
  save('batch-last-result.json',out);return out
 return qualify(profile,eid) if mode=='qualify' else one(profile,mode,eid)

if __name__=='__main__':
 try:r=main(*sys.argv[1:])
 except Exception as exc:r={'ok':False,'published':False,'execution_id':sys.argv[3] if len(sys.argv)>3 else None,'status':'PACKAGE_COORDINATOR_BLOCKED','error':str(exc) if isinstance(exc,AssertionError) else type(exc).__name__}
 print(json.dumps(r))
