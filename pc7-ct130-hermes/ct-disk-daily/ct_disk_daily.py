#!/usr/bin/env python3
"""Hermes daily root-filesystem usage: read Proxmox, publish compact CT labels."""
import json
import shlex
import subprocess
import urllib.request
from datetime import datetime, timezone

APPLY = r'''
import json, re, subprocess, sys
from pathlib import Path
from html import escape
p = json.load(sys.stdin)
repo = Path('/opt/moved-services/nettkart-repo')
assert not subprocess.check_output(['git','-C',str(repo),'status','--porcelain'], text=True).strip(), 'Map worktree is dirty; retry later'
page = repo/'docs/network-map/nettverkskart.html'
state = repo/'docs/network-map/ct-disk.json'
old = json.loads(state.read_text()) if state.exists() else {'containers':{}}
rows = {}
for g in p['guests']:
    if g['type'] != 'lxc': continue
    k = str(g['vmid'])
    r = {'vmid':g['vmid'], 'node':g['node'], 'status':g['status'], 'checked_at':p['checked_at']}
    if g['status'] == 'running' and g.get('maxdisk',0)>0 and isinstance(g.get('disk'),(int,float)):
        r.update(used=g['disk'],total=g['maxdisk'],measured_at=p['checked_at'])
    elif k in old['containers']:
        for f in ('used','total','measured_at'):
            if f in old['containers'][k]: r[f]=old['containers'][k][f]
    rows[k]=r
src=page.read_text()
count=[0]
def label(m):
    opening,vmid,header=m.group(1),m.group(2),m.group(3)
    if 'tag-ct' not in header: return m.group(0)
    r=rows.get(vmid)
    count[0]+=1
    if r and 'used' in r:
        used,total=r['used'],r['total']; pct=100*used/total
        text='Disk /: %.1f / %.1f GiB · %.0f %% · %.1f GiB ledig' % (used/2**30,total/2**30,pct,(total-used)/2**30)
        if r['status']!='running': text+=' · siste måling (CT '+r['status']+')'
        color='#fca5a5' if pct>=95 else '#fbbf24' if pct>=80 else '#a7b6c9'
        detail='Rotfilsystem / fra Proxmox. Målt '+r['measured_at']+'. Eksterne NFS- og bind-mounts er ikke inkludert.'
    else:
        status=r['status'] if r else 'ikke i Proxmox-inventaret'
        text='Disk /: ingen fersk måling · '+status
        color='#a7b6c9'; detail='Kontrollert '+p['checked_at']+'. Stoppede eller ukjente CT-er rapporteres aldri som 0 % brukt.'
    return opening+header+'<div class="ct-disk" style="font-size:10px;line-height:1.35;margin:2px 0 5px;color:'+color+'" title="'+escape(detail,quote=True)+'">'+escape(text)+'</div>'
pattern=r'(<div class="vm-frame" data-vmid="(\d+)">\s*)(<div class="vm-h">.*?</div>)(?:<div class="ct-disk"[^>]*>.*?</div>)?'
out=re.sub(pattern,label,src,flags=re.S)
assert count[0]>40 and count[0]==len(re.findall(r'<div class="vm-frame" data-vmid="\d+">\s*<div class="vm-h"><span class="tag tag-ct"',src)), 'Unexpected CT layout'
assert src.count('class="ct-method"') == out.count('class="ct-method"'), 'CT status changed'
page.write_text(out)
state.write_text(json.dumps({'checked_at':p['checked_at'],'source':'Proxmox cluster/resources; root filesystem only','containers':rows},ensure_ascii=False,indent=2)+'\n')
subprocess.run(['/usr/local/sbin/nettkart-publish','Daglig CT-diskbruk fra Hermes: brukt, total, prosent og ledig i liten skrift','--av','hermes','--berort','alle CT-kort'],cwd=repo,check=True,timeout=70)
live=Path('/srv/nettkart/www/nettverkskart.html').read_text()
assert live.count('class="ct-disk"')==count[0], 'Published disk labels differ'
assert live==page.read_text(), 'Source/live differ'
print(json.dumps({'ok':True,'ct_cards':count[0],'measured':sum('used' in r and r['status']=='running' for r in rows.values()),'without_fresh_measurement':sum(r['status']!='running' for r in rows.values()),'checked_at':p['checked_at']}))
'''

def ssh(command, data=None, timeout=85):
    result = subprocess.run(['ssh','-i','/home/hermes/.ssh/id_ed25519_hermes','-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','ConnectTimeout=8','root@10.0.0.120',command],input=data,text=True,capture_output=True,timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr[-3000:]+result.stdout[-1000:])
    return result.stdout

def main():
    with urllib.request.urlopen('http://10.0.0.135:9118/drift',timeout=15) as r:
        drift=json.load(r)
    if drift['level']=='kritisk': raise RuntimeError('Red drift guard: daily map publication stopped')
    guests=json.loads(ssh('pvesh get /cluster/resources --type vm --output-format json',timeout=30))
    assert len(guests)>40, 'Incomplete cluster inventory'
    payload=json.dumps({'checked_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),'guests':guests})
    print(ssh('pct exec 120 -- python3 -c '+shlex.quote(APPLY),payload))

if __name__=='__main__':
    main()
