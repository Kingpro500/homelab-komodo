#!/usr/bin/env python3
import json,sys,re,html,subprocess as sp,urllib.request
from pathlib import Path
x=json.load(sys.stdin);repo=Path('/opt/moved-services/nettkart-repo');file=repo/'docs/network-map/appversjoner.html';assert not sp.check_output(['git','-C',str(repo),'status','--short'],text=True).strip(),'dirty map source'
sp.run(['git','-C',str(repo),'log','-5','--oneline'],check=True,stdout=sys.stderr)
def version_state(r):
 installed=r.get('version_after','');release=r.get('latest_release')
 def numeric(v):
  m=re.match(r'^v?(\d+(?:\.\d+)+)',v or '')
  return tuple(map(int,m[1].split('.'))) if m else None
 i=numeric(installed);n=numeric(release)
 if i is None:return 'unknown',release or 'Utgivelsesnummer ikke bekreftet'
 if n is not None and i<n:return 'outdated',release
 if r.get('candidate_image')!=r.get('image_after') and r.get('candidate_version'):return 'outdated',r['candidate_version']
 return ('current',release or installed) if r.get('post_health') else ('unknown',release or installed)
s=file.read_text();esc=lambda v:html.escape(str(v),quote=True);eid=x['execution_id'];rows=''
for app,p in x['profiles'].items():
 h=x['history'].get(app,[]);last=h[-1] if h else {};proof=x['enrolled'].get(app,{});rehearsals=[r for r in h if r.get('status')=='ROLLBACK_REHEARSAL_PASSED'];rehearsal=rehearsals[-1] if rehearsals else proof.get('rehearsal_proof',{})
 label='Daglig 07:00 — aktiv' if proof else 'Ikke aktivert'
 if not last:label='Planlagt — venter på prøve'
 rb='Bestått: '+str(rehearsal.get('execution_id')) if rehearsal else 'Ikke bestått'
 if last.get('status')=='CURRENT_NOOP':result='Siste image på valgt kanal — ingen omstart'
 else:result=last.get('status','Planlagt')
 backup='Verifisert image og data' if rehearsal.get('image_backup_verified') and rehearsal.get('data_backup_verified') else 'Ikke verifisert'
 state,latest=version_state(last)
 vals=[app,p['node']+' / CT'+str(p['ct']),rehearsal.get('version_before',last.get('version_before','—')),rehearsal.get('candidate_version') or ('Samme image' if last.get('same_image') else '—'),last.get('version_after','—'),latest,backup,rb,result,label,last.get('execution_id','—'),last.get('error','')]
 cells=[]
 for i,value in enumerate(vals):
  text=esc(value)
  if i in [4,5]:
   cls='v-current' if state=='current' else 'v-new' if i==5 and state=='outdated' else 'v-installed' if i==4 and state=='outdated' else 'v-unknown'
   text='<span class="'+cls+'">'+text+'</span>'
  cells.append('<td>'+text+'</td>')
 rows+='<tr data-profile="'+esc(app)+'" data-run="'+esc(last.get('execution_id',''))+'" data-result="'+esc(last.get('status','PLANNED'))+'">'+''.join(cells)+'</tr>'
block='<section id="low-app-auto-update" class="notice" data-execution-id="'+esc(eid)+'"><h2>Kontrollerte appoppdateringer</h2><p>Fersk publisering: n8n '+esc(eid)+'. Daglig kl. 07:00 Europe/Oslo, én app om gangen. Bare apper med bestått imagebackup, konsistent databackup, kandidathelse, kontrollert tilbakeføring og vanlig kjøring aktiveres. Ingen OS-pakker installeres av denne løypen. Dozzle (06:15) og Speedtest Tracker (06:35) har egne, tidligere verifiserte løp.</p><p>Samme image testes ved gjenoppretting og tilbakeføring; det betyr ikke at en nyere appversjon er installert. Ved vanlig daglig kontroll uten nytt image beholdes containeren uten omstart. Oppdateringer på valgt utgiverkanal måles med imageidentitet; sikkerhetsrisiko vurderes separat.</p><table id="low-app-results" class="low-app-results"><thead><tr>'+''.join('<th><button type="button" onclick="sortAutomaticVersions(this)">'+v+'</button></th>' for v in ['App','Plassering','Før prøven','Prøvd ved innmelding','Gjeldende nå','Nyeste utgave / image','Backup','Tilbakeføring','Resultat','Daglig','n8n-kjøring','Avvik'])+'</tr></thead><tbody>'+rows+'</tbody></table><p>Avgrensning for den opprinnelige lavrisikogruppen: DNS, innlogging, databaser som egen tjeneste, nettverksstyring, n8n/Hermes/Komodo, kart/NetBox/Gitea/PKI, backup, aktiv medieavspilling og tjenester som skriver til mediebiblioteker inngår ikke i gruppen lite kritiske apper. Uavklarte kilde- eller avhengighetsavvik står deaktivert med begrunnelse i tabellen.</p></section>'
scope=x.get('scope',{}).get('containers',[])
if scope:
 scope_rows=''
 for item in scope:
  category=item['category'];matched=next((a for a,p in x['profiles'].items() if p['ct']==item['ct'] and p['name']==item['app']),None)
  if matched and matched in x['enrolled']:category='Daglig oppdatering aktiv'
  scope_rows+='<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [item['app'],item['node']+' / CT'+str(item['ct']),category,item['reason']])+'</tr>'
 scope_block='<details id="low-app-scope"><summary>Oppdateringsomfang og avgrensning per tjeneste ('+str(len(scope))+' registrerte containere)</summary><table><thead><tr>'+''.join('<th><button type="button" onclick="sortAutomaticVersions(this)">'+v+'</button></th>' for v in ['App','Plassering','Omfang','Begrunnelse'])+'</tr></thead><tbody>'+scope_rows+'</tbody></table></details>'
 block=block.replace('</section>',scope_block+'</section>')
control=x.get('watchtower',{})
if control:
 text='Watchtower: '+esc(control.get('status'))+'. Samme image beholdt: '+esc(bool(control.get('image_before')) and control.get('image_before')==control.get('image_after'))+'. Imagebackup kontrollert: '+esc(control.get('backup_verified',False))+'. Andre containere uendret: '+esc(control.get('others_unchanged',False))+'. n8n '+esc(control.get('execution_id'))+('. Kontrollert til bare overvåking; n8n utfører de avgrensede oppdateringene med backup og tilbakeføring.' if control.get('ok') else '. Ikke aktivert; se kontrollresultatet og tilbakeføringsstatus.')
 if control.get('status')=='RETIRED':
  text='Watchtower avviklet 19.12.2026. Versjonsfunn varsles gjennom n8n-digesten. Container fjernet: '+esc(control.get('container_removed',False))+'. Andre containere uendret: '+esc(control.get('others_unchanged',False))
 block=block.replace('</section>','<p id="watchtower-update-control">'+text+'</p></section>')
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
    state,latest=version_state(r);cells[1]=esc(r['version_after']);cells[2]='<span class="'+('v-current' if state=='current' else 'v-new' if state=='outdated' else 'v-unknown')+'">'+esc(latest)+'</span>';cells[3]=esc(p['image'])+' · appkontroll n8n '+esc(r['execution_id'])
    return row[:row.index('<td>')]+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
  return row
 if len(cells)!=7:return row
 for app,p in x['profiles'].items():
  name=p['name'];h=x['history'].get(app,[])
  if not h:continue
  r=h[-1]
  if not (r.get('ok') or r.get('rollback',{}).get('success')):continue
  if not cells[0].startswith(name+'<small>') or not re.match(re.escape(p['node'])+r'\s*/\s*'+str(p['ct'])+r'(?!\d)',html.unescape(re.sub('<[^>]*>','',cells[1]))):continue
  v=r.get('version_after')
  if not v:continue
  state,latest=version_state(r);current=state=='current'
  cells[2]='<span class="'+('v-current' if current else 'v-installed')+'">'+esc(v)+'</span>'
  cells[3]='<span class="'+('v-current' if current else 'v-new' if state=='outdated' else 'v-unknown')+'">'+esc(latest)+'</span><small>Utgiverens release og imagekanal kontrolleres separat</small>'
  cells[4]='Siste kontrollerte versjon/image' if current else 'Utdatert' if state=='outdated' else 'Appversjon ikke bekreftet; imagekanal kontrollert'
  if r.get('image_before') and r.get('image_after'):cells[6]=cells[6].replace(esc(r['image_before']),esc(r['image_after']))
  cells[6]=cells[6].replace('Nytt image finnes for samme tag.','Imagekanal kontrollert av separat appoppdateringsløype.')
  if p.get('version_evidence_url') and r.get('image_after') in p.get('known_image_versions',{}):
   cells[6]=cells[6].replace('Versjonsnummer ikke bekreftet','Utgiverens versjonstag og kjørende image har identisk OCI-index')
   cells[6]=re.sub(r'Installasjonen inneholder ikke et bekreftet utgivelsesnummer.*?Ingen versjon er gjettet\.', 'Versjonen er bekreftet gjennom utgiverens kryptografisk identiske image-tag.',cells[6],flags=re.I|re.S)
   cells[6]=re.sub(r'<p>Versjonstagbevis.*?</p>','',cells[6],flags=re.S)+'<p>Versjonstagbevis: <a href="'+esc(p['version_evidence_url'])+'">Offisiell versjonstag med identisk OCI-index</a>.</p>' 
  cells[6]=re.sub(r'<p>Automatisk appkontroll .*?</p>','',cells[6],flags=re.S)+'<p>Automatisk appkontroll '+esc(app)+': n8n '+esc(r['execution_id'])+', imageidentitet og apphelse verifisert. '+('Ingen nyere image; ingen omstart.' if r['status']=='CURRENT_NOOP' else 'Backup og tilbakeføring spores i tabellen øverst.')+'</p>'
  app_version=r.get('post_health',{}).get('application_version')
  if app_version:
   cells[6]=re.sub(r'<p>App og imageversjon.*?</p>','',cells[6],flags=re.S)+'<p>App og imageversjon: app '+esc(app_version)+', imageutgave '+esc(v)+'.</p>'
  prefix=row[:row.index('<td>')]
  prefix=re.sub(r'data-status="[^"]*"','data-status="'+state+'"',prefix)
  if r['status']=='UPDATED':
   prefix=re.sub(r'data-risk="[^"]*"','data-risk="unknown"',prefix)
   cells[5]=re.sub(r'<span class="risk-[^"]*">.*?</span>','<span class="risk-unknown">Uavklart etter oppdatering</span>',cells[5],count=1,flags=re.S)
   note='<p>Risiko må vurderes mot nytt image; tidligere kilder og vurdering er beholdt.</p>'
   if note not in cells[5]:cells[5]+=note
  return prefix+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
 return row
s=re.sub(r'<tr\b[^>]*>.*?</tr>',update,s,flags=re.S)
main=re.search(r'<table id="versions">.*?</table>',s,re.S)
if main:
 active=re.findall(r'<tr\b(?=[^>]*data-state="running")[^>]*>.*?</tr>',main[0],re.S)
 for cls,status,label in [('v-new','outdated','aktive med nyere utgave'),('v-current','current','aktive på siste kontrollerte')]:
  count=sum('data-status="'+status+'"' in row for row in active)
  s=re.sub(r'(<b class="'+cls+r'">)\d+(</b>'+label+')',lambda m:m[1]+str(count)+m[2],s)

def update_app_queue(text):
 pat=r'<section id="update-batch-50"[^>]*>.*?</section>';m=re.search(pat,text,re.S)
 if not m:return text
 section=m[0]
 def row_update(match):
  row=match[0]
  if 'data-queue-state=' not in row:return row
  cells=re.findall(r'<td>(.*?)</td>',row,re.S);plain=lambda v:html.unescape(re.sub('<[^>]*>','',v))
  if len(cells)!=6:return row
  for app,p in x['profiles'].items():
   if app not in x['enrolled'] or plain(cells[0])!=p['name'] or plain(cells[1]).strip()!=p['node']+' / '+str(p['ct']):continue
   h=x['history'].get(app,[]);r=h[-1] if h else {}
   if not r.get('ok') or not r.get('version_after'):return row
   state,latest=version_state(r);cells[3]='<span class="'+('v-current' if state=='current' else 'v-new')+'">'+esc(r['version_after'])+'</span>';cells[4]=esc(latest);cells[5]='Oppdatert · n8n '+esc(r['execution_id'])+' · daglig aktiv'
   prefix=re.sub(r'data-queue-state="[^"]*"','data-queue-state="updated"',row[:row.index('<td>')])
   return prefix+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
  return row
 section=re.sub(r'<tr\b[^>]*>.*?</tr>',row_update,section,flags=re.S)
 count=len(re.findall(r'<tr\b[^>]*data-queue-state="updated"',section));section=re.sub(r'\d+ av 50 er oppdatert',str(count)+' av 50 er oppdatert',section,count=1)
 return text[:m.start()]+section+text[m.end():]
s=update_app_queue(s)

file.write_text(s)
sp.run(['/usr/local/sbin/nettkart-publish','Lite kritiske apper: prøver og daglig status n8n '+eid,'--av','codex'],check=True,stdout=sys.stderr)
live=urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html',timeout=15).read().decode();assert 'id="low-app-auto-update" class="notice" data-execution-id="'+eid+'"' in live
for app,p in x['profiles'].items():
 history=x['history'].get(app,[])
 if history:
  last=history[-1];assert '<tr data-profile="'+esc(app)+'" data-run="'+esc(last['execution_id'])+'" data-result="'+esc(last['status'])+'">' in live,'published per-app result does not match'
print('published')
