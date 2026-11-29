#!/usr/bin/env python3
"""Read-only media probes; bounded guest-only recovery. Invoked by forced SSH."""
import concurrent.futures, fcntl, json, os, pathlib, re, shlex, subprocess, time
import urllib.request, urllib.parse
STATE=pathlib.Path('/var/lib/media-recovery')
REMOTE=['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias=pc9','-o','UserKnownHostsFile=/etc/pve/nodes/pc9/ssh_known_hosts','-o','GlobalKnownHostsFile=/dev/null','-o','HostKeyAlgorithms=rsa-sha2-512,rsa-sha2-256','root@10.0.0.103']
SERVICES={'emby':('pc6',200,'http://10.0.0.150:8096'),'tunarr-pc6':('pc6',250,'http://10.0.0.123:8005'),'tunarr-pc9':('pc9',106,'http://10.0.0.122:8005')}
EMBY_STABLE_SERIES='4.10'
def decide(s,healthy,dependency,now):
 s['failures']=0 if healthy else s.get('failures',0)+1
 if healthy:return 'healthy'
 if not dependency:return 'blocked'
 if s['failures']<3:return 'observe'
 attempts=[t for t in s.get('attempts',[]) if now-t<86400]
 if len(attempts)>=2:return 'max-attempts'
 if attempts and now-attempts[-1]<1800:return 'cooldown'
 return 'repair'
def command(node,args,timeout=20):
 # Final action boundary: never permit Emby or an unexpected node/VMID.
 # A stopped CT250 may be started; CT106 and CT114 are reboot-only while running.
 if args[:2]==['pct','reboot'] and (len(args)!=3 or (node,args[2]) not in {('pc6','250'),('pc9','106'),('pc9','114')}):
  raise RuntimeError('reboot target not allowlisted')
 if args[:2]==['pct','start'] and (len(args)!=3 or (node,args[2]) not in {('pc6','250')}):
  raise RuntimeError('start target not allowlisted')
 cmd=args if node=='pc6' else REMOTE+[shlex.join(args)]
 r=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
 if r.returncode:raise RuntimeError('command failed: '+r.stderr[-180:])
 return r.stdout.strip()
def fetch(url,limit=1048576):
 with urllib.request.urlopen(url,timeout=8) as r:
  if r.status not in (200,206):raise RuntimeError('HTTP status')
  return r.read(limit)
def hls(base):
 # Lightweight check: API + web UI only. Opening a real HLS stream here started an
 # ffmpeg transcode on every probe (every 5 min), which never went idle.
 channels=json.loads(fetch(base+'/api/channels'))
 if not channels:raise RuntimeError('no channels configured')
 fetch(base+'/web/',4096)
 return {'channel':channels[0]['id'],'channels':len(channels),'api':True}
def probe(fn):
 try:return {'ok':True,'detail':fn()}
 except Exception as e:return {'ok':False,'detail':str(e)[:220]}
def installed_images():
 """Return only the running image references; no registry access or mutation."""
 result={}
 for name,(node,ct,_base) in SERVICES.items():
  container='emby' if name=='emby' else 'tunarr'
  value=probe(lambda node=node,ct=ct,container=container: command(
   node,['pct','exec',str(ct),'--','docker','inspect',container,'--format','{{.Config.Image}}']))
  result[name]=value['detail'] if value['ok'] else {'error':value['detail']}
 return result
def version_key(value):
 match=re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?',value)
 return tuple(int(item or 0) for item in match.groups()) if match else None
def json_url(url,headers=None):
 request=urllib.request.Request(url,headers=headers or {})
 with urllib.request.urlopen(request,timeout=20) as response:
  return json.load(response)
def emby_latest():
 tags=json_url('https://hub.docker.com/v2/repositories/emby/embyserver/tags?page_size=100').get('results',[])
 versions=[item.get('name','') for item in tags]
 stable=[tag for tag in versions if tag.startswith(EMBY_STABLE_SERIES+'.') and version_key(tag)]
 if not stable:raise RuntimeError('no stable Emby '+EMBY_STABLE_SERIES+' tag found')
 return max(stable,key=version_key)
def tunarr_latest():
 token=json_url('https://ghcr.io/token?service=ghcr.io&scope=repository%3Achrisbenincasa%2Ftunarr%3Apull').get('token')
 if not token:raise RuntimeError('GHCR token missing')
 tags=json_url('https://ghcr.io/v2/chrisbenincasa/tunarr/tags/list?n=10000',{'Authorization':'Bearer '+token}).get('tags',[])
 versions=[tag for tag in tags if version_key(tag)]
 return max(versions,key=version_key)
def image_tag(ref):
 return ref.rsplit(':',1)[-1] if isinstance(ref,str) and ':' in ref else None
def version_audit(state,images,now):
 """Daily upstream check, cached so the five-minute health probe never hammers registries."""
 cached=state.get('_version_audit',{})
 targets=cached.get('targets') if cached.get('checked_at',0)>now-86400 else None
 errors=[]
 if not targets:
  targets={}
  for source,fetcher in (('emby',emby_latest),('tunarr',tunarr_latest)):
   try:targets[source]=fetcher()
   except Exception as exc:errors.append(source+': '+str(exc)[:160])
  if targets:
   cached={'checked_at':now,'targets':targets,'errors':errors}
   state['_version_audit']=cached
  else:
   cached={'checked_at':now,'targets':{},'errors':errors}
 status={}
 for name,current in images.items():
  source='emby' if name=='emby' else 'tunarr'
  target=(cached.get('targets') or {}).get(source)
  tag=image_tag(current)
  status[name]={'installed':tag,'latest_stable':target,
                'outdated':bool(tag and target and version_key(tag) and version_key(target) and version_key(tag)<version_key(target))}
 signature=sorted(name+':'+item['installed']+'>'+str(item['latest_stable'])
                  for name,item in status.items() if item['outdated'])
 previous=state.get('_version_notice')
 notify=bool(signature and signature!=previous)
 if signature:state['_version_notice']=signature
 else:state.pop('_version_notice',None)
 return {'checked_at':cached.get('checked_at'), 'errors':cached.get('errors',[]),
         'services':status, 'outdated':bool(signature), 'notify':notify}
# Bounded traversal only under this existing media folder. No writes, full-tree scans or symlink traversal.
READ_CODE="""import os,json,sys
root=sys.argv[1]
assert os.listdir(root) # a stale bind root can still pass a direct file read
if len(sys.argv)>2:
 p=os.path.join(root,sys.argv[2])
 with open(p,'rb') as f: assert len(f.read(4096))>0
 print('read4096');sys.exit()
stack=[(root,0)];count=0
while stack and count<1000:
 d,depth=stack.pop()
 with os.scandir(d) as entries:
  for e in entries:
   count+=1
   if count>1000:break
   if e.is_file(follow_symlinks=False) and e.name.lower().endswith(('.mkv','.mp4','.avi','.ts')):
    with open(e.path,'rb') as f: assert len(f.read(4096))>0
    print(os.path.relpath(e.path,root));sys.exit()
   if depth<5 and e.is_dir(follow_symlinks=False):stack.append((e.path,depth+1))
raise RuntimeError('no bounded sample found')
"""
def host_read(node):
 mounts=json.loads(command(node,['findmnt','-J','-t','nfs,nfs4','-T','/mnt/pve/Tower-media']))
 mount=mounts['filesystems'][0]
 if mount['source']!='10.0.0.101:/mnt/user/media':raise RuntimeError('unexpected NFS source')
 return command(node,['timeout','12','python3','-c',READ_CODE,'/mnt/pve/Tower-media/3 Folder Emby/James Bond'])
def guest_probe(name,sample):
 node,ct,base=SERVICES[name]
 root='/media/james-bond' if ct==106 else '/media/3 Folder Emby/James Bond'
 command(node,['pct','exec',str(ct),'--','timeout','12','python3','-c',READ_CODE,root,sample])
 if name=='emby':
  # Verify the Docker bind as used by Emby too, not just the LXC namespace.
  path='/mnt/3 Folder Emby/James Bond/'+sample
  command(node,['pct','exec',str(ct),'--','docker','exec','emby','sh','-c','test "$(head -c 4096 "$1" | wc -c)" -gt 0','probe',path])
  info=json.loads(fetch(base+'/System/Info/Public'))
  if not info.get('Version'):raise RuntimeError('invalid Emby API response')
  return {'api':True,'media_read':True}
 return hls(base)

# --- Emby CT200 config-backup mount watch (added 2026-11-22) --------------
# The backup target is PVE bind mount mp1 (/mnt/pve/Tower-media/Emby Backup ->
# /var/lib/emby-backups). If Unraid replaces that folder the bind goes stale
# ("Stale file handle") and every nightly backup fails silently. Repair never
# restarts Emby: it re-binds the folder inside CT200's mount namespace from its
# existing /media (mp0) view of the same NFS export and re-runs a missed backup.
BK_CT=200; BK_NAME='pc6-ct200-emby'; BK_MNT='/var/lib/emby-backups'; BK_SRC='/media/Emby Backup'
BK_STATE='/var/lib/emby-backup-state'; BK_MAX_AGE=26*3600; BK_RERUN_AGE=20*3600
def _ct(args,timeout=20,stdin=None):
 return subprocess.run(['pct','exec',str(BK_CT),'--']+args,input=stdin,capture_output=True,text=True,timeout=timeout)
def backup_status():
 mount_ok=_ct(['timeout','8','sh','-c','mountpoint -q "$1" && ls "$1/ct200-config-snapshots" >/dev/null','x',BK_MNT],15).returncode==0
 r=_ct(['cat',BK_STATE+'/last_success'])
 try:last=float(r.stdout.strip())
 except ValueError:last=0.0
 failed=_ct(['systemctl','is-failed','--quiet','emby-config-backup.service']).returncode==0
 return {'mount_ok':mount_ok,'last_success':last,'service_failed':failed}
def backup_rebind():
 pid=subprocess.run(['lxc-info','-n',str(BK_CT),'-p','-H'],capture_output=True,text=True,timeout=10).stdout.strip()
 if not pid.isdigit():raise RuntimeError('CT200 init pid unavailable')
 script='umount -l "$1" 2>/dev/null; mount --bind "$2" "$1" && mount -o remount,bind,rw "$1"'
 r=subprocess.run(['nsenter','-t',pid,'-m','--','sh','-c',script,'x',BK_MNT,BK_SRC],capture_output=True,text=True,timeout=30)
 if r.returncode:raise RuntimeError('rebind failed: '+r.stderr[-180:])
 return 'rebound'
def backup_run():
 r=_ct(['systemctl','start','emby-config-backup.service'],600)
 if r.returncode:raise RuntimeError('backup run failed: '+r.stderr[-180:])
 return 'backup-ran'
def emby_backup_watch(state,host_ok,identity_ok,now):
 s=state.setdefault('emby-backup',{})
 attempts=[t for t in s.get('attempts',[]) if now-t<86400]
 st=backup_status(); acts=[]
 age=now-st['last_success'] if st['last_success'] else None
 healthy=st['mount_ok'] and age is not None and age<BK_MAX_AGE and not st['service_failed']
 decision='healthy'
 if not healthy:
  if not (host_ok and identity_ok):decision='blocked'
  elif len(attempts)>=3:decision='max-attempts'
  elif attempts and now-attempts[-1]<1800:decision='cooldown'
  else:
   s['attempts']=attempts+[now];attempts=s['attempts'];save(STATE/'state.json',state)
   if not st['mount_ok']:acts.append(probe(backup_rebind))
   st=backup_status()
   age=now-st['last_success'] if st['last_success'] else None
   if st['mount_ok'] and (age is None or age>BK_RERUN_AGE or st['service_failed']):
    acts.append(probe(backup_run));st=backup_status()
    age=time.time()-st['last_success'] if st['last_success'] else None
   healthy=st['mount_ok'] and age is not None and age<BK_MAX_AGE and not st['service_failed']
   decision='recovered' if healthy else 'repair-failed'
 s['failures']=0 if healthy else s.get('failures',0)+1
 detail={'mount_ok':st['mount_ok'],'last_success_age_h':round(age/3600,1) if age is not None else None,
         'service_failed':st['service_failed'],'repairs_24h':len(attempts)}
 watch=json.dumps({'at':now,'ok':healthy,'decision':decision,**detail})
 try:_ct(['sh','-c','cat > "$1.tmp" && mv "$1.tmp" "$1"','x',BK_STATE+'/watch.json'],15,watch)
 except Exception:pass
 return {'ok':healthy,'detail':detail,'decision':decision,'failures':s['failures']},acts
# --- Navidrome CT114 music watch (added 2026-11-29) --------------------------
# Root cause seen 2026-11-28/29: a PVE bind mount of a *subfolder* of Tower-media
# goes stale when Unraid changes that folder's NFS fileid ("fileid changed" in the
# node's kernel log); binds of the whole share root (/mnt/pve/Tower-media) heal.
# CT114 therefore binds the share root read-only as /media and Navidrome reads
# /media/z Music. The check lists the music folder (a read through a cached path
# can pass on a stale root) and reads one audio file in the LXC and through the
# navidrome container, plus the API ping. Locked LXC binds cannot be re-bound in
# place, so repair is a gated reboot of CT114 only: decide() = 3 failed runs,
# max 2 reboots/24 h, 30 min cooldown, blocked unless the pc9 host mount is
# healthy and the CT identity matches. Emby/Tunarr are unaffected.
ND_NODE='pc9'; ND_CT=114; ND_NAME='pc9-ct114-navidrome'
ND_MUSIC='/media/z Music'; ND_PING='http://10.0.0.172:4533/ping'
ND_READ="""import os,sys
root=sys.argv[1];assert os.listdir(root)
stack=[(root,0)];count=0
while stack and count<2000:
 d,depth=stack.pop()
 with os.scandir(d) as entries:
  for e in entries:
   count+=1
   if count>2000:break
   if e.is_file(follow_symlinks=False) and e.name.lower().endswith(('.flac','.mp3','.m4a','.ogg','.opus','.wav','.aac')):
    with open(e.path,'rb') as f: assert len(f.read(4096))>0
    print(os.path.relpath(e.path,root));sys.exit()
   if depth<6 and e.is_dir(follow_symlinks=False):stack.append((e.path,depth+1))
raise SystemExit('no bounded audio sample found')
"""
def nd_probe():
 sample=command(ND_NODE,['pct','exec',str(ND_CT),'--','timeout','15','python3','-c',ND_READ,ND_MUSIC],30)
 command(ND_NODE,['pct','exec',str(ND_CT),'--','docker','exec','navidrome','sh','-c','ls "$1" >/dev/null && test "$(head -c 4096 "$1/$2" | wc -c)" -gt 0','probe',ND_MUSIC,sample],30)
 fetch(ND_PING,4096)
 return {'music_list':True,'audio_read':True,'container_read':True,'api':True}
def navidrome_watch(state,host_ok,inventory,now):
 s=state.setdefault('navidrome',{})
 guest=next((v for v in inventory if v.get('vmid')==ND_CT and v.get('node')==ND_NODE and v.get('name')==ND_NAME),None)
 identity=bool(guest and guest.get('status')=='running')
 result=probe(nd_probe) if host_ok and identity else {'ok':False,'detail':'host dependency or identity unavailable'}
 decision=decide(s,result['ok'],host_ok and identity,now);acts=[]
 if decision=='repair':
  fresh=probe(lambda:host_read(ND_NODE))
  current=json.loads(command('pc6',['pvesh','get','/cluster/resources','--type','vm','--output-format','json']))
  cg=next((v for v in current if v.get('vmid')==ND_CT and v.get('node')==ND_NODE and v.get('name')==ND_NAME),None)
  if not fresh['ok'] or not (cg and cg.get('status')=='running'):decision='blocked'
  else:
   s['attempts']=[t for t in s.get('attempts',[]) if now-t<86400]+[now];save(STATE/'state.json',state)
   acts.append({'reboot':probe(lambda:command(ND_NODE,['pct','reboot',str(ND_CT)],100))})
   until=time.monotonic()+120
   while time.monotonic()<until:
    time.sleep(5);result=probe(nd_probe)
    if result['ok']:break
   decision='recovered' if result['ok'] else 'repair-failed'
   if result['ok']:s['failures']=0
 return {**result,'decision':decision,'failures':s['failures']},acts
def run():
 STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
 with open(STATE/'lock','w') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return {'ok':True,'skipped':'locked','notify':False}
  path=STATE/'state.json'
  state=json.loads(path.read_text()) if path.exists() else {}
  now=time.time();hosts={n:probe(lambda n=n:host_read(n)) for n in ('pc6','pc9')}
  emby=probe(lambda:json.loads(fetch(SERVICES['emby'][2]+'/System/Info/Public')))
  results={};actions=[]
  # Verify current identities on every invocation; fail closed on moves/renumbering.
  inventory=json.loads(command('pc6',['pvesh','get','/cluster/resources','--type','vm','--output-format','json']))
  for name,(node,ct,base) in SERVICES.items():
   expected={200:'pc6-ct200-emby',250:'pc6-ct250-tunarr',106:'pc9-ct106-tunarr'}[ct]
   guest=next((v for v in inventory if v.get('vmid')==ct and v.get('node')==node and v.get('name')==expected),None)
   identity=bool(guest and guest.get('status')=='running')
   # CT250 is explicitly an always-on service: a verified stopped instance is actionable.
   startable=bool(name=='tunarr-pc6' and guest and guest.get('status')=='stopped')
   dep=hosts[node]['ok'] and (identity or startable) and (name=='emby' or (emby['ok'] and results.get('emby',{}).get('ok',False)))
   result=probe(lambda:guest_probe(name,hosts[node]['detail'])) if hosts[node]['ok'] and identity else {'ok':False,'detail':'guest stopped; controlled start eligible' if startable else 'host dependency or identity unavailable'}
   s=state.setdefault(name,{})
   decision=decide(s,result['ok'],dep,now)
   # Emby is observation/notification only, regardless of failure duration.
   if name=='emby' and not result['ok'] and dep:decision='observe'
   if decision=='repair' and actions:decision='deferred-one-repair-per-run'
   if decision=='repair':
    # Fresh dependency/identity check before each single guest reboot.
    attempts=[t for t in s.get('attempts',[]) if now-t<86400]
    if len(attempts)>=2:decision='max-attempts'
    elif attempts and now-attempts[-1]<1800:decision='cooldown'
    else:
     fresh=probe(lambda:host_read(node))
     current=json.loads(command('pc6',['pvesh','get','/cluster/resources','--type','vm','--output-format','json']))
     current_guest=next((v for v in current if v.get('vmid')==ct and v.get('node')==node and v.get('name')==expected),None)
     still_target=bool(current_guest and (current_guest.get('status')=='running' or (name=='tunarr-pc6' and current_guest.get('status')=='stopped')))
     upstream=probe(lambda:guest_probe('emby',hosts['pc6']['detail']))['ok']
     if not fresh['ok'] or not still_target or not upstream:decision='blocked'
     else:
      s['attempts']=attempts+[now]
      save(path,state) # Count even failed reboot requests; survive crashes.
      action='start' if name=='tunarr-pc6' and current_guest.get('status')=='stopped' else 'reboot'
      repair=probe(lambda:command(node,['pct',action,str(ct)],100))
      actions.append({'service':name,action:repair})
      if repair['ok']:
       until=time.monotonic()+100
       while time.monotonic()<until:
        time.sleep(5);result=probe(lambda:guest_probe(name,fresh['detail']))
        if result['ok']:break
      decision='recovered' if result['ok'] else 'repair-failed'
   results[name]={**result,'decision':decision,'failures':s['failures']}
  ct200=next((v for v in inventory if v.get('vmid')==BK_CT and v.get('node')=='pc6' and v.get('name')==BK_NAME),None)
  try:
   bres,bacts=emby_backup_watch(state,hosts['pc6']['ok'],bool(ct200 and ct200.get('status')=='running'),now)
  except Exception as e:
   bres,bacts={'ok':False,'detail':str(e)[:220],'decision':'check-error','failures':0},[]
  results['emby-backup']=bres
  try:
   nres,nacts=navidrome_watch(state,hosts['pc9']['ok'],inventory,now)
  except Exception as e:
   nres,nacts={'ok':False,'detail':str(e)[:220],'decision':'check-error','failures':0},[]
  results['navidrome']=nres
  if nacts:actions.append({'service':'navidrome','steps':nacts})
  if bacts:actions.append({'service':'emby-backup','steps':bacts})
  ok=all(x['ok'] for x in results.values())
  images=installed_images()
  versions=version_audit(state,images,now)
  notify=bool(actions) or versions['notify'] or (not ok and (now-state.get('_last_notice',0)>=3600)) or (ok and state.get('_down',False))
  if notify:state['_last_notice']=now
  state['_down']=not ok;state['_last_check']=now
  report={'ok':ok,'hosts':hosts,'services':results,'actions':actions,'notify':notify,
          'installed_images':images,'version_audit':versions,'at':now}
  save(path,state);save(STATE/'latest.json',report)
  with open(STATE/'events.jsonl','a') as f:f.write(json.dumps(report)+'\n')
  return report

def save(path,data):
 tmp=path.with_suffix('.tmp')
 with open(tmp,'w') as f:
  os.chmod(tmp,0o600);f.write(json.dumps(data,indent=2));f.flush();os.fsync(f.fileno())
 os.replace(tmp,path)
 directory=os.open(path.parent,os.O_RDONLY)
 try:os.fsync(directory)
 finally:os.close(directory)
if __name__=='__main__':
 try:print(json.dumps(run()))
 except Exception as e:print(json.dumps({'ok':False,'notify':True,'error':str(e)[:250]}))
