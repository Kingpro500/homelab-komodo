#!/usr/bin/env python3
import json,sys,re,html,subprocess as sp,urllib.request
from pathlib import Path
x=json.load(sys.stdin);repo=Path('/opt/moved-services/nettkart-repo');file=repo/'docs/network-map/appversjoner.html';assert not sp.check_output(['git','-C',str(repo),'status','--short'],text=True).strip(),'dirty map source'
sp.run(['git','-C',str(repo),'log','-5','--oneline'],check=True,stdout=sys.stderr)
s=file.read_text();esc=lambda v:html.escape(str(v),quote=True);eid=x['execution_id'];rows=''
for app,p in x['profiles'].items():
 h=x['history'].get(app,[]);last=h[-1] if h else {};proof=x['enrolled'].get(app,{});rehearsals=[r for r in h if r.get('status')=='ROLLBACK_REHEARSAL_PASSED'];rehearsal=rehearsals[-1] if rehearsals else proof.get('rehearsal_proof',{})
 label='Daglig 07:00 — aktiv' if proof else 'Ikke aktivert'
 if not last:label='Planlagt — venter på prøve'
 rb='Bestått: '+str(rehearsal.get('execution_id')) if rehearsal else 'Ikke bestått'
 if last.get('status')=='CURRENT_NOOP':result='Siste image på valgt kanal — ingen omstart'
 else:result=last.get('status','Planlagt')
 backup='Verifisert image og data' if rehearsal.get('image_backup_verified') and rehearsal.get('data_backup_verified') else 'Ikke verifisert'
 vals=[app,p['node']+' / CT'+str(p['ct']),last.get('version_before','—'),last.get('candidate_version','Samme image' if last.get('same_image') else '—'),last.get('version_after','—'),backup,rb,result,label,last.get('execution_id','—'),last.get('error','')]
 rows+='<tr>'+''.join('<td>'+esc(v)+'</td>' for v in vals)+'</tr>'
block='<section id="low-app-auto-update" class="notice" data-execution-id="'+esc(eid)+'"><h2>Automatiske oppdateringer — lite kritiske apper</h2><p>Fersk publisering: n8n '+esc(eid)+'. Daglig kl. 07:00 Europe/Oslo, én app om gangen. Bare apper med bestått imagebackup, konsistent databackup, kandidathelse, kontrollert tilbakeføring og vanlig kjøring aktiveres. Ingen OS-pakker installeres av denne løypen. Dozzle (06:15) og Speedtest Tracker (06:35) har egne, tidligere verifiserte løp.</p><p>Samme image testes ved gjenoppretting og tilbakeføring; det betyr ikke at en nyere appversjon er installert. Ved vanlig daglig kontroll uten nytt image beholdes containeren uten omstart. Oppdateringer på valgt utgiverkanal måles med imageidentitet; sikkerhetsrisiko vurderes separat.</p><table id="low-app-results" class="low-app-results"><thead><tr>'+''.join('<th>'+v+'</th>' for v in ['App','Plassering','Før','Prøvd','Etter','Backup','Tilbakeføring','Resultat','Daglig','n8n-kjøring','Avvik'])+'</tr></thead><tbody>'+rows+'</tbody></table><p>Avgrensning: DNS, innlogging, databaser som egen tjeneste, nettverksstyring, n8n/Hermes/Komodo, kart/NetBox/Gitea/PKI, backup, aktiv medieavspilling og tjenester som skriver til mediebiblioteker inngår ikke i gruppen lite kritiske apper. Uavklarte kilde- eller avhengighetsavvik står deaktivert med begrunnelse i tabellen.</p></section>'
pat=r'<section id="low-app-auto-update"[^>]*>.*?</section>'
if re.search(pat,s,re.S):s=re.sub(pat,lambda _:block,s,flags=re.S)
else:
 m=re.search(r'<section id="daily-auto-overview"[^>]*>.*?</section>',s,re.S)
 if m:s=s[:m.end()]+block+s[m.end():]
 else:s=s.replace('</main>',block+'</main>')
# Update target rows only after actual runtime proof. Preserve all security details.
def update(m):
 row=m[0];cells=re.findall(r'<td>(.*?)</td>',row,re.S)
 if len(cells)==4:
  for app,p in x['profiles'].items():
   h=x['history'].get(app,[])
   if not h:continue
   r=h[-1]
   if html.unescape(re.sub('<[^>]*>','',cells[0])).strip()==p['name']+' · CT'+str(p['ct']) and r.get('version_after') and (r.get('ok') or r.get('rollback',{}).get('success')):
    good=r.get('ok') is True;cells[1]=esc(r['version_after']);cells[2]='<span class="'+('v-current' if good else 'v-new')+'">'+esc(r.get('candidate_version',r['version_after']))+'</span>';cells[3]=esc(p['image'])+' · appkontroll n8n '+esc(r['execution_id'])
    return row[:row.index('<td>')]+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
  return row
 if len(cells)!=7:return row
 for app,p in x['profiles'].items():
  name=p['name'];h=x['history'].get(app,[])
  if not h:continue
  r=h[-1]
  if not (r.get('ok') or r.get('rollback',{}).get('success')):continue
  if not cells[0].startswith(name+'<small>') or not cells[1].startswith(p['node']+' / '+str(p['ct'])):continue
  v=r.get('version_after')
  if not v:continue
  current=r.get('ok') is True
  cells[2]='<span class="'+('v-current' if current else 'v-installed')+'">'+esc(v)+'</span>'
  if current:
   cells[3]='<span class="v-current">'+esc(v)+'</span><small>Siste kontrollerte image på utgiverens latest-kanal</small>'
   cells[4]='Siste kontrollerte image'
  cells[6]=re.sub(r'<p>Automatisk appkontroll .*?</p>','',cells[6],flags=re.S)+'<p>Automatisk appkontroll '+esc(app)+': n8n '+esc(r['execution_id'])+', imageidentitet og apphelse verifisert. '+('Ingen nyere image; ingen omstart.' if r['status']=='CURRENT_NOOP' else 'Backup og tilbakeføring spores i tabellen øverst.')+'</p>'
  prefix=row[:row.index('<td>')]
  if current:prefix=re.sub(r'data-status="[^"]*"','data-status="current"',prefix)
  if r['status']=='UPDATED':
   prefix=re.sub(r'data-risk="[^"]*"','data-risk="unknown"',prefix)
   cells[5]=re.sub(r'<span class="risk-[^"]*">.*?</span>','<span class="risk-unknown">Uavklart etter oppdatering</span>',cells[5],count=1,flags=re.S)
   cells[5]+='<p>Risiko må vurderes mot nytt image; tidligere kilder og vurdering er beholdt.</p>'
  return prefix+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
 return row
s=re.sub(r'<tr\b[^>]*>.*?</tr>',update,s,flags=re.S)
main=re.search(r'<table id="versions">.*?</table>',s,re.S)
if main:
 active=re.findall(r'<tr\b(?=[^>]*data-state="running")[^>]*>.*?</tr>',main[0],re.S)
 for cls,status,label in [('v-new','outdated','aktive med nyere utgave'),('v-current','current','aktive på siste kontrollerte')]:
  count=sum('data-status="'+status+'"' in row for row in active)
  s=re.sub(r'(<b class="'+cls+r'">)\d+(</b>'+label+')',lambda m:m[1]+str(count)+m[2],s)
file.write_text(s)
sp.run(['/usr/local/sbin/nettkart-publish','Lite kritiske apper: prøver og daglig status n8n '+eid,'--av','codex'],check=True,stdout=sys.stderr)
live=urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html',timeout=15).read().decode();assert 'id="low-app-auto-update" class="notice" data-execution-id="'+eid+'"' in live
print('published')
