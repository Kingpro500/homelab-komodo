#!/usr/bin/env python3
"""Narrow controller change: existing Watchtower becomes monitor-only, same image."""
import importlib.util,json,os,subprocess as sp,sys,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('fixed_engine','/usr/local/sbin/low-app-update-engine.py');engine=importlib.util.module_from_spec(spec);spec.loader.exec_module(engine)
run=engine.run;inspect=engine.inspect
os.umask(0o077);eid=sys.argv[1];assert eid.isdecimal()
name='watchtower';project='pc6-ct340-additional-services-v2';compose='/opt/komodo/repos/homelab-komodo/pc6-ct340-additional-services/docker-compose.yml';base=['docker','compose','-p',project,'-f',compose]
backup=Path('/var/backups/low-app-update-control')/('watchtower-'+eid);backup.mkdir(mode=0o700,parents=True,exist_ok=False)
r={'ok':False,'execution_id':eid,'app':'watchtower','status':'CONTROL_FAILED','backup':str(backup),'rollback':{'attempted':False}}
changed=False;old=None
try:
 before=inspect(name);old=before['Image'];assert before['State']['Running'];w=engine.witnesses(name)
 assert before['Config']['Image']=='containrrr/watchtower:latest' and before['Config']['Labels']['com.docker.compose.project']==project
 assert all(not m['RW'] for m in before['Mounts']),'unexpected writable controller data'
 assert not any(a.startswith('--monitor-only') for a in before.get('Args',[])),'explicit monitor CLI override requires separate handling'
 cfg=json.loads(run(base+['config','--format','json']));svc=cfg['services'][name]
 imagecfg=json.loads(run(['docker','image','inspect',old]))[0]['Config'];expected=dict(e.split('=',1) for e in imagecfg.get('Env',[]) if '=' in e)
 expected.update({k:str(v) for k,v in svc.get('environment',{}).items() if v is not None});actual=dict(e.split('=',1) for e in before['Config'].get('Env',[]) if '=' in e)
 assert expected==actual,'controller source/environment differs from running state'
 (backup/'container.json').write_text(json.dumps(before));(backup/'frozen-compose.json').write_text(json.dumps(cfg));(backup/'others.json').write_text(json.dumps(w))
 image=backup/'original-image.tar';run(['docker','image','save','-o',str(image),old],120,backup/'image-save.log');engine.verify_image_archive(image,old);r['backup_verified']=True
 override=Path('/opt/low-app-update/watchtower-monitor-only.override.json');override.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 override.write_text(json.dumps({'services':{'watchtower':{'environment':{'WATCHTOWER_MONITOR_ONLY':'true'}}}}));override.chmod(0o600)
 run(['docker','image','tag',old,before['Config']['Image']]);changed=True
 run(base+['-f',str(override),'up','-d','--no-deps','--force-recreate','--pull','never',name],60,backup/'deploy.log');time.sleep(5)
 after=inspect(name);env=dict(e.split('=',1) for e in after['Config'].get('Env',[]) if '=' in e)
 assert after['State']['Running'] and after['Image']==old and env.get('WATCHTOWER_MONITOR_ONLY')=='true'
 assert {k:v for k,v in env.items() if k!='WATCHTOWER_MONITOR_ONLY'}=={k:v for k,v in actual.items() if k!='WATCHTOWER_MONITOR_ONLY'}
 assert engine.mounts_key(after)==engine.mounts_key(before) and engine.runtime_key(after)==engine.runtime_key(before)
 assert all(after['Config'].get(k)==before['Config'].get(k) for k in ['Cmd','Entrypoint','User','WorkingDir'])
 assert engine.witnesses(name)==w,'another container changed'
 help_text=run(['docker','exec',name,'/watchtower','--help'],15,backup/'health-help.log')
 assert any('--monitor-only' in line and '(default true)' in line for line in help_text.splitlines()),'monitor-only runtime parsing not confirmed'
 r.update(ok=True,status='MONITOR_ONLY_VERIFIED',image_before=old,image_after=old,monitor_only=True,others_unchanged=True)
except Exception as e:
 r['error']=str(e) if isinstance(e,AssertionError) else type(e).__name__
 if changed and old:
  r['rollback']['attempted']=True
  try:
   run(['docker','tag',old,'containrrr/watchtower:latest'])
   run(['docker','compose','-p',project,'-f',str(backup/'frozen-compose.json'),'up','-d','--no-deps','--force-recreate','--pull','never',name],60,backup/'rollback.log');time.sleep(3)
   after=inspect(name);good=after['State']['Running'] and after['Image']==old and engine.witnesses(name)==w and after['Config']['Env']==before['Config']['Env']
   r['rollback']['success']=good;r['status']='CONTROL_ROLLED_BACK' if good else 'CONTROL_ROLLBACK_FAILED'
  except Exception:r['rollback']['success']=False;r['status']='CONTROL_ROLLBACK_FAILED'
finally:(backup/'result.json').write_text(json.dumps(r,indent=2))
print(json.dumps(r))
