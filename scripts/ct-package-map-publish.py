def update_batch_queue(text,result,enrolled):
 pat=r'<section id="update-batch-50"[^>]*>.*?</section>'
 match=re.search(pat,text,re.S)
 if not match or not result.get('ok') or result.get('profile') not in enrolled or not result.get('version_after'):return text
 section=match[0]
 def row_update(m):
  row=m[0]
  if 'data-queue-state=' not in row:return row
  cells=re.findall(r'<td>(.*?)</td>',row,re.S)
  plain=lambda t:html.unescape(re.sub('<[^>]+>','',t))
  if len(cells)!=6 or plain(cells[0])!='Docker Compose':return row
  if not re.fullmatch(re.escape(result['node'])+r'\s*/\s*'+str(result['ct']),plain(cells[1]).strip()):return row
  cells[3]='<span class="v-current">'+esc(result['version_after'])+'</span>'
  if result.get('package_latest'):cells[4]=esc(result['package_latest'].split('-')[0])
  cells[5]='Oppdatert · n8n '+esc(result['execution_id'])+' · daglig aktiv'
  prefix=re.sub(r'data-queue-state="[^"]*"','data-queue-state="updated"',row[:row.index('<td>')])
  return prefix+''.join('<td>'+v+'</td>' for v in cells)+'</tr>'
 section=re.sub(r'<tr\b[^>]*>.*?</tr>',row_update,section,flags=re.S)
 count=len(re.findall(r'<tr\b[^>]*data-queue-state="updated"',section))
 section=re.sub(r'\d+ av 50 er oppdatert',str(count)+' av 50 er oppdatert',section,count=1)
 return text[:match.start()]+section+text[match.end():]

import json,sys,re,html,subprocess as sp,urllib.request
from pathlib import Path
x=json.load(sys.stdin);eid=x['execution_id'];p=Path('/opt/moved-services/nettkart-repo')
assert not sp.check_output(['git','-C',str(p),'status','--porcelain'],text=True).strip(),'map source dirty'
print((p/'docs/network-map/ENDRINGSLOGG.md').read_text().splitlines()[8:13],file=sys.stderr)
f=p/'docs/network-map/appversjoner.html';s=f.read_text();old=s
esc=lambda v:html.escape(str(v))
rows=[]
for r in x['history']:
 rows.append('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in [r.get('profile'),r.get('node','pc9')+' / '+str(r.get('ct',134)),r['execution_id'],r.get('mode'),r.get('status'),r.get('version_before'),r.get('candidate_version',r.get('package_candidate')),r.get('version_after'),r.get('package_backup_verified',False),r.get('rollback',{}).get('success','ikke brukt'),r.get('others_unchanged',False)])+'</tr>')
daily='aktivert for '+', '.join(sorted(x['enrolled'])) if x['enrolled'] else 'ikke aktivert'
section='<section id="ct-package-auto-update" class="notice" data-execution-id="'+eid+'"><h2>CT-bolker: kontrollert Compose-pakkeoppdatering</h2><p>Kun docker-compose-plugin fra Docker sitt offisielle stabile Debian-lager, innen versjonsfamilie 5. Pakkehash mot signert APT-indeks, original pakke og installerte filhasher kontrolleres. Pakker med vedlikeholdsskript, tjenesteendringer, uventede filer eller nye avhengigheter avvises. Docker Engine og øvrige CT-pakker omfattes ikke. Daglig kl. 07:35 Oslo: '+daily+'.</p><table><thead><tr>'+''.join('<th><button type="button" onclick="sortAutomaticVersions(this)">'+h+'</button></th>' for h in ['Profil','Plassering','n8n','Modus','Resultat','Før','Kandidat','Etter','Pakkebackup','Tilbakeføring','Containere uendret'])+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table><p>Helse: systemd-Periphery, ren dpkg-status, Docker Compose CLI og uendret containerdrift og konfigurerte Docker-helsesjekker, samt lesbare RRD-data for Smokeping. Tilbakeføring verifiserer original pakkeversjon og eksakte opprinnelige filhasher, eiere og rettigheter. Ingen CT- eller containerrestart inngår.</p></section>'
pat=r'<section id="ct-package-auto-update"[^>]*>.*?</section>'
if re.search(pat,s,re.S):s=re.sub(pat,lambda m:section,s,count=1,flags=re.S)
else:
 anchor='<section id="update-rest-queue"';assert s.count(anchor)==1;s=s.replace(anchor,section+anchor,1)
if x['history']:
 r=x['history'][-1]
 def update(m):
  row=m.group(0)
  if 'data-status=' not in row:return row
  cells=re.findall(r'<td>(.*?)</td>',row,re.S)
  if len(cells)<7:return row
  plain=lambda t:html.unescape(re.sub('<[^>]+>','',t))
  if not (r.get('package_latest') or r.get('package_candidate')):return row
  if plain(cells[0]).startswith('Docker Compose') and re.search(re.escape(r.get('node','pc9'))+r'\s*/\s*'+str(r.get('ct',134))+r'(?!\d)',plain(cells[1])) and r.get('version_after'):
   current=r['version_after'].lstrip('v');latest=(r.get('package_latest') or r.get('package_candidate','')).split('-')[0].lstrip('v')
   state='current' if current==latest else 'outdated';cls='v-current' if state=='current' else 'v-new'
   cells[2]='<span class="'+cls+'">'+esc(current)+'</span>'
   cells[3]='<span class="'+cls+'">'+esc(latest)+'</span>'
   cells[4]='Siste kontrollerte pakke' if state=='current' else 'Nyere pakke tilgjengelig'
   cells[6]=re.sub(r'<p>CT-pakkekontroll .*?</p>','',cells[6],flags=re.S)+'<p>CT-pakkekontroll n8n '+eid+': '+esc(r['status'])+'.</p>'
   prefix=row[:row.index('<td>')];prefix=re.sub(r'data-status="[^"]*"','data-status="'+state+'"',prefix)
   return prefix+''.join('<td>'+c+'</td>' for c in cells)+'</tr>'
  return row
 s=re.sub(r'<tr\b[^>]*>.*?</tr>',update,s,flags=re.S)
main=re.search(r'<table id="versions">.*?</table>',s,re.S)
if main:
 active=re.findall(r'<tr\b(?=[^>]*data-state="running")[^>]*>.*?</tr>',main[0],re.S)
 for cls,status,label in [('v-new','outdated','aktive med nyere utgave'),('v-current','current','aktive på siste kontrollerte')]:
  count=sum('data-status="'+status+'"' in row for row in active)
  s=re.sub(r'(<b class="'+cls+r'">)\d+(</b>'+label+')',lambda m:m[1]+str(count)+m[2],s)
if x['history']:s=update_batch_queue(s,x['history'][-1],x['enrolled'])
assert s.count('<details')==old.count('<details')
assert re.findall(r'<div class="ct-method"[^>]*>.*?</div>',s)==re.findall(r'<div class="ct-method"[^>]*>.*?</div>',old)
f.write_text(s)
sp.run(['/usr/local/sbin/nettkart-publish','Kontrollert Compose pakke og bolkstatus n8n '+eid,'--av','codex','--berort','Compose pakkebolker'],cwd=p,check=True,stdout=sys.stderr)
live=urllib.request.urlopen('http://10.0.0.124:3020/appversjoner.html').read().decode();assert section in live
if x['history'] and r.get('version_after'):
 clean=lambda text:html.unescape(re.sub('<[^>]+>','',text))
 matches=[]
 for row in re.findall(r'<tr\b[^>]*>.*?</tr>',live,re.S):
  cells=re.findall(r'<td>(.*?)</td>',row,re.S)
  if 'data-status=' in row and len(cells)>=7 and clean(cells[0]).startswith('Docker Compose') and re.search(re.escape(r.get('node','pc9'))+r'\s*/\s*'+str(r.get('ct',134))+r'(?!\d)',clean(cells[1])):matches.append(cells)
 assert len(matches)==1 and clean(matches[0][2])==r['version_after'].lstrip('v'),'published package version row does not match result'

assert not sp.check_output(['git','-C',str(p),'status','--porcelain'],text=True).strip()
print('published')
