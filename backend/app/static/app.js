const PAGE_INFO={
  assistant:{title:'Copilote IA',group:'Copilote IA',icon:'spark'},
  overview:{title:'Vue de supervision',group:'Supervision',icon:'grid'},
  inspect:{title:'Surveillance en direct',group:'Supervision',icon:'camera'},
  history:{title:'Inspections',group:'Supervision',icon:'list'},
  equipment:{title:'Equipements',group:'Supervision',icon:'equipment'},
  analytics:{title:'Analytics',group:'Analytique',icon:'chart'},
  models:{title:'IA et MLOps',group:'IA et MLOps',icon:'pulse'},
  corrections:{title:'Corrections humaines',group:'IA et MLOps',icon:'check'},
  observability:{title:'Performance et observabilite',group:'Performance et observabilite',icon:'pulse'},
  documents:{title:'Documents et connaissances',group:'Documents et connaissances',icon:'doc'},
  reports:{title:'Rapports',group:'Rapports',icon:'briefcase'},
  alerts:{title:'Centre d alertes',group:'Supervision',icon:'bell'},
  orchestration:{title:'Orchestration',group:'IA et MLOps',icon:'clock'},
  bi:{title:'Power BI',group:'Ressources',icon:'chart'},
  settings:{title:'Parametres',group:'Ressources',icon:'settings'}
};
const NAV_GROUPS=[
  {label:'Copilote IA',pages:['assistant']},
  {label:'Supervision',pages:['overview','inspect','history','equipment','alerts']},
  {label:'Analytique',pages:['analytics']},
  {label:'IA et MLOps',pages:['models','corrections','orchestration']},
  {label:'Performance',pages:['observability']},
  {label:'Connaissances et rapports',pages:['documents','reports']},
  {label:'Ressources',pages:['bi','settings']}
];
const state={page:'assistant',inspectionMode:'live',inspections:[],overview:null,services:null,alerts:[],allAlerts:[],documents:[],reports:[],gallery:[],selectedInspections:new Set(),selectedImageSource:'operateur',commandResult:null,pageNumber:1,sort:{key:'created_at',dir:-1},historyFilters:{},wizardStep:0,toastTimer:null,recorder:null,cameraStream:null,ws:null,liveTimer:null,lastFrame:null,captureCanvas:null,framePending:false,framesDropped:0,paused:false,annotationMode:false,annotationStart:null,correctionBoxes:[],removedDetections:new Set(),selectedDetection:null,currentInspection:null,currentReportId:null,includeNeuDemo:false,analyticsFilters:{since:null,until:null,equipment:null,defect:null},analyticsCharts:[],apiState:'checking',conversation:[]};
const $=(selector,root=document)=>root.querySelector(selector);
const $$=(selector,root=document)=>[...root.querySelectorAll(selector)];
const nativeFetch=window.fetch.bind(window);
const icon=(name)=>'<svg aria-hidden="true"><use href="#ic-'+name+'"/></svg>';
const esc=(value)=>String(value??'').replace(/[&<>"']/g,(c)=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=(value)=>Number.isFinite(Number(value))?new Intl.NumberFormat('fr-FR').format(Number(value)):'—';
const pct=(value)=>value==null?'—':new Intl.NumberFormat('fr-FR',{style:'percent',maximumFractionDigits:1}).format(value);
const dateFmt=(value)=>{if(!value)return'—';const d=new Date(value);return Number.isNaN(d.getTime())?'—':new Intl.DateTimeFormat('fr-FR',{dateStyle:'medium',timeStyle:'short'}).format(d)};
const api=async(path,options={})=>{
  const requestOptions={...options,credentials:options.credentials||'same-origin'};
  const response=await fetch(path,requestOptions);
  if(!response.ok){let body={};try{body=await response.json()}catch{};const error=new Error(body.detail||'Erreur API HTTP '+response.status);error.status=response.status;error.path=path;throw error}
  if(response.status===204)return null;
  return (response.headers.get('content-type')||'').includes('json')?response.json():response.text()
};
function notify(message,error=false){
  const node=$('#toast');node.textContent=message;node.classList.toggle('error',error);node.classList.add('show');
  clearTimeout(state.toastTimer);state.toastTimer=setTimeout(()=>node.classList.remove('show'),3600)
}
function badge(label,kind='neutral'){return'<span class="badge '+kind+'">'+esc(label)+'</span>'}
function provenanceBadge(item){
  const source=item?.dataset_source;
  if(source?.dataset==='NEU-DET')return'<span class="badge warn" title="'+esc(source.label||'Dataset public NEU-DET (exécution réelle du pipeline)')+'">NEU-DET · validation</span>';
  return badge(item?.provenance||'non_verifiee',item?.provenance==='reelle'?'ok':'warn')
}
function badgeForStatus(value){
  const v=String(value||'').toLowerCase();
  if(['operationnel','disponible','validated','acknowledged','reelle'].includes(v))return badge(value,'ok');
  if(['pending','draft','non_verifiee','incertain','degrade'].includes(v))return badge(value,'warn');
  if(['indisponible','rejected','contradictoire','open','error'].includes(v))return badge(value,'bad');
  return badge(value||'inconnu','neutral')
}
function pageHead(title,description,action=''){
  return'<div class="page-head"><div><div class="eyebrow">VISTARA INDUSTRIA</div><h2>'+title+'</h2><p class="subhead">'+description+'</p></div><div class="actions">'+action+'</div></div>'
}
function button(label,action,kind='secondary',ico=''){
  return'<button type="button" class="btn '+kind+'" data-action="'+action+'">'+(ico?icon(ico):'')+esc(label)+'</button>'
}
function metric(label,value,foot,ico,target='',tone=''){
  return'<div class="metric '+(target?'clickable':'')+'" '+(target?'data-page="'+target+'" role="link" tabindex="0"':'')+'><div class="metric-top"><span class="metric-icon '+tone+'">'+icon(ico)+'</span><span class="metric-foot">'+esc(foot||'Donnees API')+'</span></div><span class="metric-label">'+esc(label)+'</span><strong class="metric-value" data-counter-value="'+esc(value)+'">'+esc(value)+'</strong><span class="metric-accent"></span></div>'
}
function animateCounters(){
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)return;
  $$('.metric-value[data-counter-value]').forEach(node=>{
    const finalText=node.dataset.counterValue,parsed=Number(finalText.replace(/\s/g,'').replace(',', '.').replace(/[^0-9.-]/g,''));
    if(!Number.isFinite(parsed)||!/^[-+]?\d[\d\s]*(?:[.,]\d+)?%?$/.test(finalText))return;
    if(window.gsap){const counter={value:0};window.gsap.to(counter,{value:parsed,duration:.68,ease:'power2.out',onUpdate:()=>{node.textContent=new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1}).format(counter.value)},onComplete:()=>{node.textContent=finalText}});return}
    const start=performance.now(),duration=650;
    const frame=now=>{const t=Math.min(1,(now-start)/duration),current=parsed*(1-Math.pow(1-t,3));node.textContent=t===1?finalText:new Intl.NumberFormat('fr-FR',{maximumFractionDigits:1}).format(current);if(t<1)requestAnimationFrame(frame)};
    requestAnimationFrame(frame)
  })
}
function emptyState(title,description,action='',label=''){
  return'<div class="empty"><span class="empty-icon">'+icon('doc')+'</span><h3>'+esc(title)+'</h3><p>'+esc(description)+'</p>'+(action?'<button class="btn secondary" data-page="'+action+'">'+esc(label||'Ouvrir')+icon('arrow')+'</button>':'')+'</div>'
}
function loadingState(){return'<div class="grid two"><section class="panel"><div class="skeleton" style="width:42%"></div><div class="skeleton" style="margin-top:18px;width:80%;height:34px"></div><div class="skeleton" style="margin-top:12px;width:64%"></div></section><section class="panel"><div class="skeleton" style="height:150px"></div></section></div>'}
async function loadBase(refresh=false){
  if(!refresh&&state.services)return;
  const results=await Promise.allSettled([
    api('/inspections?limit=500'),api('/system/status'),api('/analytics/overview?provenance=toutes&include_neu_det='+state.includeNeuDemo),
    api('/alerts?status=open&limit=100'),api('/documents'),api('/reports?limit=30')
  ]);
  state.inspections=results[0].status==='fulfilled'?results[0].value.inspections||[]:[];
  state.services=results[1].status==='fulfilled'?results[1].value:null;
  state.overview=results[2].status==='fulfilled'?results[2].value:null;
  state.alerts=results[3].status==='fulfilled'?results[3].value.alerts||[]:[];
  state.documents=results[4].status==='fulfilled'?results[4].value.documents||[]:[];
  state.reports=results[5].status==='fulfilled'?results[5].value.reports||[]:[];
  let backendReachable=false;
  try{const health=await nativeFetch('/health',{cache:'no-store'});backendReachable=health.ok}catch{}
  if(!backendReachable)state.apiState='backend_inaccessible';
  else if(state.services)state.apiState=state.services.status==='operationnel'?'operationnel':'services_degrade';
  else if(results[1].status==='rejected'&&results[1].reason?.status===401)state.apiState='authentification_requise';
  else state.apiState='system_status_indisponible';
  const apiLabels={checking:'Verification API...',operationnel:'API operationnelle',services_degrade:'API joignable · services à vérifier',authentification_requise:'Backend joignable · session requise',backend_inaccessible:'Backend inaccessible',system_status_indisponible:'Backend joignable · statut indisponible'};
  $('#sidebar-status').textContent=apiLabels[state.apiState]||'Etat API inconnu';
  $('.connection .dot').style.background=state.apiState==='operationnel'?'var(--eucalyptus)':state.apiState==='backend_inaccessible'?'var(--critical)':'var(--champagne)';
  renderNav()
}
function renderNav(){
  $('#nav').innerHTML=NAV_GROUPS.map(group=>'<div class="nav-group"><p class="nav-label">'+esc(group.label)+'</p>'+group.pages.map(key=>'<button class="nav-link '+(state.page===key?'active':'')+'" data-page-link="'+key+'" data-page="'+key+'">'+icon(PAGE_INFO[key].icon)+'<span>'+esc(PAGE_INFO[key].title)+'</span>'+(key==='alerts'&&state.alerts.length?'<span class="nav-count">'+num(state.alerts.length)+'</span>':'')+'</button>').join('')+'</div>').join('')
}
function chartBars(entries,color=''){
  const list=Object.entries(entries||{}).filter(([,v])=>Number(v)>0);
  if(!list.length)return'<div class="empty" style="width:100%;padding:24px"><h3>Aucune donnee sur ce filtre</h3><p>Les graphiques apparaissent avec des inspections reelles declarees.</p></div>';
  const max=Math.max(...list.map(([,v])=>Number(v)));
  return'<div class="chart">'+list.map(([label,value])=>'<div class="chart-col"><span class="chart-value">'+esc(num(value))+'</span><div class="chart-bar '+color+'" style="height:'+Math.max(4,Number(value)/max*140)+'px" title="'+esc(label+': '+value)+'"></div><span class="chart-label" title="'+esc(label)+'">'+esc(label)+'</span></div>').join('')+'</div>'
}
function chartHost(id,height=230){return'<div class="echart-chart" id="'+esc(id)+'" style="height:'+height+'px" role="img" aria-label="Graphique interactif; selectionnez une valeur pour filtrer les autres graphiques."></div>'}
function serviceRows(components){
  const entries=Object.entries(components||{});
  if(!entries.length)return emptyState('Etat des services indisponible','Le controle API ne retourne pas de composants.');
  return'<div class="service-list">'+entries.map(([name,data])=>{
    const details=[];if(data.model)details.push(data.model);if(data.device)details.push(data.device);if(data.compute_type)details.push(data.compute_type);if(data.models?.length)details.push(data.models.join(', '));
    return'<div class="service-row"><div class="service-name"><span class="service-mark">'+icon(name==='yolo'||name==='patchcore'?'box':name==='faster_whisper'?'mic':'pulse')+'</span>'+esc(name.replaceAll('_',' '))+'</div><div class="toolbar">'+(details.length?'<span class="service-meta">'+esc(details.join(' · '))+'</span>':'')+badgeForStatus(data.status)+'</div></div>'
  }).join('')+'</div>'
}
function shortcut(page,title,description,ico){
  return'<a class="shortcut" href="#'+page+'"><span class="shortcut-icon">'+icon(ico)+'</span><span><strong>'+esc(title)+'</strong><span>'+esc(description)+'</span></span>'+icon('arrow')+'</a>'
}
function renderAlertList(alerts){
  if(!alerts.length)return emptyState('Aucune alerte ouverte','Les signaux emis par les inspections apparaitront ici.');
  return'<div class="event-list">'+alerts.map(a=>'<div class="event"><strong>'+esc(a.kind)+' · inspection '+esc(a.inspection_id||'—')+'</strong><span>'+esc(dateFmt(a.created_at))+' · '+esc(a.message)+'</span></div>').join('')+'</div>'
}
function recentInspectionTable(rows){
  const recent=rows.slice(0,6);
  return'<div class="table-wrap"><table><thead><tr><th>Inspection</th><th>Date</th><th>Equipement</th><th>Detecteur</th><th>Resultat</th><th>Provenance</th><th></th></tr></thead><tbody>'+
    (recent.length?recent.map(i=>'<tr><td class="row-title">#'+esc(i.id)+'</td><td>'+esc(dateFmt(i.created_at))+'</td><td>'+esc(i.equipment||'Non renseigne')+'</td><td>'+esc(i.detector||'—')+'</td><td>'+esc((i.defects||[]).join(', ')||i.decision||'Aucun signal')+'</td><td>'+provenanceBadge(i)+'</td><td><button class="btn secondary" data-action="open-inspection" data-id="'+esc(i.id)+'">Consulter</button></td></tr>').join(''):'<tr><td colspan="7" class="table-empty">Aucune inspection enregistree.</td></tr>')+'</tbody></table></div>'
}
async function renderOverview(){
  await loadBase();
  const a=state.overview||{},c=state.services?.components||{};
  const available=Object.values(c).filter(x=>['operationnel','disponible'].includes(x.status)).length;
  const equip=Object.keys(a.inspections_by_equipment||{}).filter(x=>x!=='(non renseigné)').length;
  return pageHead('Vue generale','Vue complete des dossiers enregistres, avec provenance et validation distinguees.',button('Nouvelle inspection','navigate-new','accent','plus')+button('Ouvrir la supervision','navigate-models','secondary','pulse'))+
    '<div class="notice warning" style="margin-bottom:14px">Les chiffres incluent les provenances declarees. '+num(a.provenance_counts?.non_verifiee||0)+' dossiers restent non verifies; une provenance declaree ne prouve pas une origine reelle.</div>'+
    '<section class="panel demo-filter"><label><input type="checkbox" data-include-neu-det '+(state.includeNeuDemo?'checked':'')+'> Inclure les inspections NEU-DET de demonstration dans les KPI</label><span class="muted small">'+num(a.excluded_neu_det_count||0)+' inspection(s) NEU-DET exclue(s) actuellement; provenance demo conservee.</span></section>'+
    '<div class="grid four">'+metric('Inspections enregistrees',num(a.total_inspections||0),'Filtres actifs','list','history')+metric('Statut valide',num(a.validated||0),'Statut de revue, provenance separee','shield','history','green')+metric('Signaux d anomalie',num(a.total_defects||0),'Dossiers filtres','alert','history','green')+metric('Provenance declaree reelle',num(a.provenance_counts?.reelle||0),'Non authentifiee','list','history','plum')+metric('Equipements suivis',num(equip),'Contextes enregistres','equipment','equipment','plum')+metric('Alertes ouvertes',num(state.alerts.length),'A traiter','bell','analytics')+metric('Taux avec detection',pct(a.detection_rate),'Pas une precision','chart','analytics','green')+metric('Services IA disponibles',available+' / '+Object.keys(c).length,'Statut de disponibilite','pulse','models','plum')+'</div>'+
    '<div class="split" style="margin-top:15px"><div class="stack"><section class="panel"><div class="panel-head"><div><h3>Activite des inspections</h3><p>Selectionnez une date pour filtrer le tableau de bord.</p></div>'+button('Analytics','navigate-analytics','ghost','chart')+'</div>'+chartHost('overview-day-chart')+'</section><section class="panel"><div class="panel-head"><div><h3>Anomalies par categorie</h3><p>Un clic applique un filtre croise.</p></div>'+button('Historique','navigate-history','ghost','list')+'</div>'+chartHost('overview-defect-chart')+'</section><section class="panel"><div class="panel-head"><div><h3>Dernieres inspections</h3><p>La provenance et le statut sont affiches separement.</p></div>'+button('Tout l historique','navigate-history','ghost','arrow')+'</div>'+recentInspectionTable(state.inspections)+'</section></div>'+
    '<div class="stack"><section class="panel"><div class="panel-head"><div><h3>Sante de la plateforme</h3><p>Etat retourne par le controle API</p></div>'+badgeForStatus(state.services?.status||'indisponible')+'</div>'+serviceRows(c)+'</section><section class="panel"><div class="panel-head"><div><h3>Alertes recentes</h3><p>'+num(state.alerts.length)+' ouvertes</p></div>'+button('Centre d alertes','navigate-alerts','ghost','arrow')+'</div>'+renderAlertList(state.alerts.slice(0,4))+'</section></div></div>'+
    '<section style="margin-top:16px"><div class="panel-head"><div><div class="eyebrow">Acces rapide</div><h3>Modules de la plateforme</h3></div></div><div class="shortcuts">'+shortcut('inspect','Inspection','Camera et import de fichiers','camera')+shortcut('new','Nouvelle inspection','Image et observation vocale','plus')+shortcut('assistant','Assistant intelligent','Questions, rapports et sources','spark')+shortcut('analytics','Analytics et Power BI','Indicateurs natifs et connexion Desktop','chart')+'</div></section>'+
    '<p class="muted small" style="margin-top:13px">Une inspection au statut « validee » peut conserver une provenance historique non verifiee. Les scores bruts ne representent pas une gravite calibree.</p>'
}
function tableRows(rows,columns,empty='Aucune donnee pour ce filtre'){
  if(!rows.length)return'<tr><td colspan="'+columns.length+'" class="table-empty">'+esc(empty)+'</td></tr>';
  return rows.map(row=>'<tr>'+columns.map(col=>'<td>'+(col.render?col.render(row):esc(row[col.key]))+'</td>').join('')+'</tr>').join('')
}
function historyToolbar(){
  return'<form id="history-filter" class="panel"><div class="filters"><div class="field"><label for="history-search">Recherche</label><input id="history-search" name="search" placeholder="ID, equipement, defaut..."></div>'+
    '<div class="field"><label for="history-status">Statut</label><select id="history-status" name="status"><option value="">Tous</option><option value="pending">En attente</option><option value="draft">Brouillon</option><option value="validated">Validee</option><option value="rejected">Rejetee</option></select></div>'+
    '<div class="field"><label for="history-provenance">Provenance</label><select id="history-provenance" name="provenance"><option value="">Toutes</option><option value="reelle">Reelle declaree</option><option value="non_verifiee">Non verifiee</option><option value="demo">Demo</option><option value="test">Test</option></select></div>'+
    '<div class="field"><label for="history-since">Du</label><input id="history-since" name="since" type="date"></div><div class="field"><label for="history-until">Au</label><input id="history-until" name="until" type="date"></div><div class="field"><label for="history-archived">Archives</label><select id="history-archived" name="include_archived"><option value="false">Actives</option><option value="true">Voir archivees</option></select></div><button class="btn" type="submit">'+icon('filter')+'Filtrer</button></div></form>'
}
async function renderHistory(){
  await loadBase();const f=state.historyFilters;
  const base=f.includeArchived?(await api('/inspections?limit=500&include_archived=true')).inspections.filter(i=>i.archived_at):state.inspections;
  const rows=base.filter(i=>{
    if(f.status&&i.status!==f.status)return false;if(f.provenance&&i.provenance!==f.provenance)return false;
    if(f.since&&new Date(i.created_at)<new Date(f.since))return false;if(f.until&&new Date(i.created_at)>new Date(f.until+'T23:59:59'))return false;
    const q=(f.search||'').toLowerCase();return !q||[i.id,i.equipment,(i.defects||[]).join(' '),i.detector,i.decision].join(' ').toLowerCase().includes(q)
  }).sort((a,b)=>{const x=a[state.sort.key]||'',y=b[state.sort.key]||'';return(x>y?1:x<y?-1:0)*state.sort.dir});
  const size=20,pages=Math.max(1,Math.ceil(rows.length/size));state.pageNumber=Math.min(state.pageNumber,pages);const items=rows.slice((state.pageNumber-1)*size,state.pageNumber*size);
  state.historyVisibleIds=items.map(i=>i.id);
  const cols=[
    {label:'Selection',key:'id',render:i=>'<input aria-label="Selectionner inspection '+esc(i.id)+'" type="checkbox" data-inspection-select="'+esc(i.id)+'" '+(state.selectedInspections.has(i.id)?'checked':'')+'>'},
    {label:'Inspection',key:'id',render:i=>'<button class="text-button row-title" data-action="open-inspection" data-id="'+esc(i.id)+'">#'+esc(i.id)+'</button>'},
    {label:'Date',key:'created_at',render:i=>esc(dateFmt(i.created_at))},{label:'Equipement',key:'equipment',render:i=>esc(i.equipment||'Non renseigne')},
    {label:'Detecteur',key:'detector',render:i=>esc(i.detector||'—')},{label:'Anomalies',key:'defects',render:i=>esc((i.defects||[]).join(', ')||'Aucun signal')},
    {label:'Statut',key:'status',render:i=>badgeForStatus(i.status)},{label:'Provenance',key:'provenance',render:i=>provenanceBadge(i)},
    {label:'',key:'id',render:i=>'<button class="btn secondary" data-action="open-inspection" data-id="'+esc(i.id)+'">Consulter</button>'}
  ];
  return pageHead('Historique des inspections','Filtrez les dossiers et archivez une selection de facon reversible.')+
    '<div class="stack">'+historyToolbar()+'<section class="panel"><div class="toolbar-right"><div><h3>'+num(rows.length)+' inspection(s)</h3><p class="muted small">'+num(state.selectedInspections.size)+' selectionnee(s) · aucune ligne n est effacee.</p></div><div class="toolbar"><button class="btn secondary" data-action="archive-selected" data-archive="'+(f.includeArchived?'false':'true')+'" '+(!state.selectedInspections.size?'disabled':'')+'>'+(f.includeArchived?'Restaurer la selection':'Archiver la selection')+'</button><button class="btn secondary" data-action="select-page">Tout selectionner sur cette page</button><button class="btn secondary" data-action="page-prev" '+(state.pageNumber<=1?'disabled':'')+'>Precedent</button><span class="small muted">Page '+state.pageNumber+' / '+pages+'</span><button class="btn secondary" data-action="page-next" '+(state.pageNumber>=pages?'disabled':'')+'>Suivant</button></div></div><div class="table-wrap" style="margin-top:13px"><table><thead><tr>'+cols.map((c,i)=>'<th>'+(i===0?'<input type="checkbox" aria-label="Selectionner toute la page" data-action="select-page-checkbox">':'<button class="table-sort" data-action="sort" data-sort="'+esc(c.key)+'">'+esc(c.label||'Ouvrir')+'</button>')+'</th>').join('')+'</tr></thead><tbody>'+tableRows(items,cols,'Aucune inspection ne correspond aux filtres.')+'</tbody></table></div></section></div>'
}
async function renderEquipment(){
  await loadBase();const groups=new Map();
  state.inspections.forEach(i=>{if(i.equipment){if(!groups.has(i.equipment))groups.set(i.equipment,[]);groups.get(i.equipment).push(i)}});
  const cards=[...groups.entries()].sort((a,b)=>a[0].localeCompare(b[0])).map(([name,items])=>{
    const real=items.filter(i=>i.provenance==='reelle'),anomalies=real.filter(i=>(i.defects||[]).length);
    return'<article class="panel"><div class="toolbar-right"><span class="metric-icon green">'+icon('equipment')+'</span>'+badge(real.length?'Suivi':'A confirmer',real.length?'ok':'warn')+'</div><h3 style="margin-top:12px">'+esc(name)+'</h3><p class="muted small">'+(real.length?'Inspections reelles declarees':'Historique non verifie')+' · '+num(items.length)+' inspection(s)</p><div class="config-list" style="margin-top:10px"><div class="config-row"><span>Derniere inspection</span><strong>'+esc(dateFmt(items[0]?.created_at))+'</strong></div><div class="config-row"><span>Anomalies reelles declarees</span><strong>'+num(anomalies.length)+'</strong></div><div class="config-row"><span>Etat recent</span><strong>'+esc(items[0]?.status||'Inconnu')+'</strong></div></div><button class="btn secondary" data-action="open-equipment" data-equipment="'+esc(name)+'">Voir le dossier '+icon('arrow')+'</button></article>'
  });
  return pageHead('Equipements','Dossiers derives des contextes d inspection. Aucun score de risque n est calcule.', '')+(cards.length?'<div class="grid three">'+cards.join('')+'</div>':emptyState('Aucun equipement renseigne','Ajoutez un equipement lors d une nouvelle inspection.','new','Creer une inspection'))
}
async function renderModels(){
  await loadBase(true);const c=state.services?.components||{};
  const registry=await api('/mlops/registry').catch(()=>({status:'indisponible',experiments:[],runs:[],models:[],note:'Endpoint MLflow indisponible.'}));
  const rows=Object.entries(c).map(([name,x])=>'<section class="panel"><div class="toolbar-right"><h3>'+esc(name.replaceAll('_',' '))+'</h3>'+badgeForStatus(x.status)+'</div><div class="config-list" style="margin-top:12px">'+Object.entries(x).filter(([k])=>k!=='status').map(([k,v])=>'<div class="config-row"><span>'+esc(k.replaceAll('_',' '))+'</span><strong>'+esc(typeof v==='object'?JSON.stringify(v):v)+'</strong></div>').join('')+'<div class="config-row"><span>Controle</span><strong>'+esc(dateFmt(state.services?.checked_at))+'</strong></div></div><button class="btn secondary" data-action="service-detail" data-service="'+esc(name)+'">Voir les details</button></section>');
  return pageHead('Intelligence artificielle & MLOps','Disponibilite des composants exposee par le backend; les integrations de registre ne sont pas presentees comme live sans endpoint de consultation.',button('Actualiser','refresh-models','secondary','refresh'))+
    '<div class="notice warning" style="margin-bottom:14px">'+icon('alert')+'La disponibilite des fichiers ne mesure pas la precision. Aucune promotion ou re-entrainement n est declenche depuis cette interface.</div>'+(rows.length?'<div class="grid three">'+rows.join('')+'</div>':emptyState('Statuts indisponibles','Le backend n expose pas d inventaire de composants.'))+
    '<section class="grid two" style="margin-top:14px"><article class="panel"><div class="panel-head"><div><h3>MLflow Registry</h3><p>Lecture seule des metadonnees SQLite locales.</p></div>'+badge(registry.status||'inconnu',registry.status==='operationnel'?'ok':'warn')+'</div><p class="muted small">'+esc(registry.note||'')+'</p><div class="registry-list">'+(registry.models||[]).map(m=>'<div class="registry-model"><strong>'+esc(m.name)+'</strong>'+m.versions.map(v=>'<span>v'+esc(v.version)+' · '+esc(v.status)+' · '+esc((v.alias||[]).join(', ')||v.current_stage||'sans alias')+'</span>').join('')+'</div>').join('')+'</div>'+(registry.runs?.length?'<details style="margin-top:12px"><summary>'+num(registry.runs.length)+' runs locaux · '+num(registry.experiments?.length||0)+' experiences</summary><div class="table-wrap" style="margin-top:8px"><table><thead><tr><th>Run</th><th>Etat</th><th>Mesures</th></tr></thead><tbody>'+registry.runs.slice(0,12).map(r=>'<tr><td>'+esc(r.name||r.run_uuid)+'</td><td>'+esc(r.status)+'</td><td>'+esc(Object.entries(r.metrics||{}).map(([k,v])=>k+': '+v).join(' · ')||'Aucune mesure')+'</td></tr>').join('')+'</tbody></table></div></details>':'')+'</article><article class="panel"><div class="panel-head"><div><h3>DVC</h3><p>Versionnement declaratif du depot.</p></div>'+badge('CLI non embarquee','warn')+'</div><p class="muted small">Pointeurs, lock et remote local sont versionnes. L etat du cache et la reproduction des stages demandent la CLI DVC et ne sont pas simules depuis l interface.</p><div class="config-list"><div class="config-row"><span>Prefect</span>'+badge('A configurer','warn')+'</div><div class="config-row"><span>MAPIE</span>'+badge('Absent · aucune calibration','neutral')+'</div><div class="config-row"><span>Active learning</span><strong>Revue humaine requise</strong></div></div><button class="btn secondary" data-action="navigate-learning">Ouvrir les corrections humaines</button></article></section>'
}

async function renderDriftPanel(){
  const result=await api('/analytics/drift').catch(()=>null);
  if(!result)return'<section class="panel" style="margin-top:14px"><h3>Qualite et derive des donnees</h3><p class="muted small">Etat Evidently indisponible via API.</p></section>';
  const manifest=result.manifest,metrics=result.metrics||[];
  return'<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Qualite et derive · Evidently</h3><p>'+esc(result.note||'')+'</p></div>'+badge(result.status||'inconnu',result.status==='rapport_historique'?'warn':'neutral')+'</div>'+(manifest?'<div class="config-list"><div class="config-row"><span>Analyse</span><strong>'+esc(manifest.analysis_type)+'</strong></div><div class="config-row"><span>Cohorte de reference / courante</span><strong>'+num(manifest.reference_count)+' / '+num(manifest.current_count)+'</strong></div><div class="config-row"><span>Provenance</span><strong>'+esc(manifest.provenance_filter)+'</strong></div></div>':'')+(metrics.length?'<div class="table-wrap" style="margin-top:9px"><table><thead><tr><th>Mesure</th><th>Valeur calculee</th></tr></thead><tbody>'+metrics.map(m=>'<tr><td>'+esc(m.metric_name)+'</td><td>'+esc(typeof m.value==='object'?JSON.stringify(m.value):m.value)+'</td></tr>').join('')+'</tbody></table></div>':'')+'</section>'
}
function renderAnalyticsDrilldown(){
  const f=state.analyticsFilters;
  const rows=state.inspections.filter(i=>{
    if(!state.includeNeuDemo&&i.dataset_source?.dataset==='NEU-DET')return false;
    if(f.equipment&&i.equipment!==f.equipment)return false;
    if(f.defect&&!(i.defects||[]).includes(f.defect))return false;
    if(f.since&&i.created_at.slice(0,10)<f.since)return false;
    if(f.until&&i.created_at.slice(0,10)>f.until)return false;
    return true
  }).slice(0,12);
  return'<section class="panel drilldown-panel"><div class="panel-head"><div><h3>Inspections correspondantes</h3><p class="muted small">Drill-down vers les dossiers conserves; les lignes restent consultables.</p></div>'+badge(num(rows.length)+' ligne(s)','neutral')+'</div><div class="table-wrap"><table><thead><tr><th>ID</th><th>Date</th><th>Equipement</th><th>Classe</th><th>Source</th><th></th></tr></thead><tbody>'+
    (rows.length?rows.map(i=>'<tr><td>#'+esc(i.id)+'</td><td>'+esc(dateFmt(i.created_at))+'</td><td>'+esc(i.equipment||'Non renseigne')+'</td><td>'+esc((i.defects||[]).join(', ')||'Aucun signal')+'</td><td>'+provenanceBadge(i)+'</td><td><button class="btn secondary" data-action="open-inspection" data-id="'+esc(i.id)+'">Consulter</button></td></tr>').join(''):'<tr><td colspan="6" class="table-empty">Aucune inspection pour cette selection.</td></tr>')+
    '</tbody></table></div></section>'
}
function renderAnalyticsBody(a){
  if(!a)return emptyState('Analytics indisponibles','La route /analytics/overview ne repond pas.');
  const f=state.analyticsFilters,active=Object.entries(f).filter(([,v])=>v);
  return'<section class="panel demo-filter"><label><input type="checkbox" data-include-neu-det '+(state.includeNeuDemo?'checked':'')+'> Inclure les inspections NEU-DET de demonstration dans les KPI</label><span class="muted small">'+num(a.excluded_neu_det_count||0)+' exemple(s) exclus du calcul actuel.</span></section>'+
    '<div class="grid four">'+metric('Inspections conservees',num(a.total_inspections),'Toutes provenances filtres','list')+metric('Provenance reelle declaree',num(a.provenance_counts?.reelle||0),'Declaration operateur','list')+metric('Non verifiees',num(a.provenance_counts?.non_verifiee||0),'A authentifier','shield')+metric('Anomalies detectees',num(a.total_defects),'Comptage backend','alert')+metric('Taux avec detection',pct(a.detection_rate),'Pas une precision','chart')+metric('Validation humaine',pct(a.validation_rate),'Statuts persistes','shield')+'</div>'+
    (active.length?'<div class="toolbar filter-chips"><span>Filtres croises :</span>'+active.map(([k,v])=>badge(k+': '+v,'neutral')).join('')+button('Effacer les filtres','clear-cross-filters','secondary','close')+'</div>':'')+
    '<div class="grid two analytics-grid" style="margin-top:14px"><section class="panel"><h3>Activite par date</h3><p class="muted small">Cliquez sur une date pour filtrer toutes les vues.</p>'+chartHost('analytics-day-chart')+'</section><section class="panel"><h3>Anomalies par classe</h3><p class="muted small">Un clic filtre KPI, tendance et equipements.</p>'+chartHost('analytics-defect-chart')+'</section><section class="panel"><h3>Inspections par equipement</h3><p class="muted small">Selectionnez un equipement pour le drill-down.</p>'+chartHost('analytics-equipment-chart')+'</section><section class="panel"><h3>Heatmap temporelle</h3><p class="muted small">Intensite quotidienne des inspections; survolez pour les details.</p>'+chartHost('analytics-heatmap',240)+'</section><section class="panel"><h3>Recurrences descriptives</h3><div id="recurrence-list"><div class="skeleton" style="height:75px"></div></div></section></div>'+renderAnalyticsDrilldown()+'<p class="muted small" style="margin-top:11px">'+esc(a.note||'')+' · '+num(a.measured_duration_samples||0)+' echantillon(s) de latence.</p>'
}
function disposeAnalyticsCharts(){
  state.analyticsCharts.forEach(chart=>{try{chart.dispose()}catch{}});state.analyticsCharts=[]
}
function makeBarChart(id,entries,filterKey,color){
  const node=document.getElementById(id);if(!node||!window.echarts)return;
  const chart=window.echarts.init(node,null,{renderer:'canvas'});state.analyticsCharts.push(chart);
  const values=Object.entries(entries||{}).filter(([,v])=>Number(v)>=0);
  const labels=values.map(([k])=>k),counts=values.map(([,v])=>Number(v));
  const palette=getComputedStyle(document.documentElement),fill=color||palette.getPropertyValue('--eucalyptus').trim()||'#7C9A8A';
  chart.setOption({animation:!matchMedia('(prefers-reduced-motion: reduce)').matches,animationDuration:700,tooltip:{trigger:'axis',axisPointer:{type:'shadow'},formatter:p=>{const x=p[0];return'<b>'+esc(x.name)+'</b><br>'+esc(x.value)+' inspection(s)<br><span class="muted">Cliquer pour filtrer les autres graphiques</span>'}},grid:{left:38,right:14,top:18,bottom:42},xAxis:{type:'category',data:labels,axisLabel:{rotate:labels.some(x=>String(x).length>12)?24:0,color:'#6B5B6D'},axisLine:{lineStyle:{color:'#D8CCBF'}}},yAxis:{type:'value',minInterval:1,splitLine:{lineStyle:{color:'#EFE8DF'}},axisLabel:{color:'#6B5B6D'}},series:[{type:'bar',data:counts,barMaxWidth:40,itemStyle:{color:fill,borderRadius:[7,7,0,0]},emphasis:{itemStyle:{color:'#A64D3C'}}}]});
  chart.on('click',params=>{const value=params.name;if(filterKey==='date')applyCrossFilter({since:value,until:value});else applyCrossFilter({[filterKey]:value})})
}
function mountOverviewCharts(){
  disposeAnalyticsCharts();const a=state.overview||{};
  makeBarChart('overview-day-chart',a.inspections_by_day,'date');
  makeBarChart('overview-defect-chart',a.defects_by_class,'defect','#CBAF77')
}
function mountAnalyticsCharts(a){
  disposeAnalyticsCharts();
  makeBarChart('analytics-day-chart',a.inspections_by_day,'date');
  makeBarChart('analytics-defect-chart',a.defects_by_class,'defect','#CBAF77');
  makeBarChart('analytics-equipment-chart',a.inspections_by_equipment,'equipment','#8A718D');
  const node=$('#analytics-heatmap');if(!node||!window.echarts)return;
  const entries=Object.entries(a.inspections_by_day||{});
  if(!entries.length){node.innerHTML='<div class="empty">Aucune activite pour ce filtre.</div>';return}
  const dates=entries.map(([d])=>d).sort();const chart=window.echarts.init(node,null,{renderer:'canvas'});state.analyticsCharts.push(chart);
  chart.setOption({animation:!matchMedia('(prefers-reduced-motion: reduce)').matches,tooltip:{formatter:p=>'<b>'+esc(p.data[0])+'</b><br>'+esc(p.data[1])+' inspection(s) conservee(s)'},visualMap:{min:0,max:Math.max(1,...entries.map(([,n])=>Number(n))),orient:'horizontal',left:'center',bottom:0,inRange:{color:['#F8F3EB','#B8C8BE','#3A1F3D']}},calendar:{range:[dates[0],dates.at(-1)],cellSize:['auto',18],left:35,right:15,top:18,bottom:45,dayLabel:{color:'#6B5B6D',firstDay:1},monthLabel:{color:'#3A1F3D'},yearLabel:{show:false},itemStyle:{borderWidth:2,borderColor:'#fffdf8'}},series:[{type:'heatmap',coordinateSystem:'calendar',data:entries.map(([d,n])=>[d,Number(n)])}]});
  chart.on('click',p=>{const day=p.data?.[0];if(day)applyCrossFilter({since:day,until:day})})
}
async function refreshAnalyticsView(){
  const q=new URLSearchParams({provenance:'toutes',include_neu_det:String(state.includeNeuDemo)}),f=state.analyticsFilters;
  if(f.since)q.set('since',f.since+'T00:00:00');if(f.until)q.set('until',f.until+'T23:59:59');if(f.equipment)q.set('equipment',f.equipment);if(f.defect)q.set('defect',f.defect);
  try{state.overview=await api('/analytics/overview?'+q);const root=$('#analytics-data');if(root){root.innerHTML=renderAnalyticsBody(state.overview);mountAnalyticsCharts(state.overview);loadRecurrences()}}
  catch(err){notify('Analytics: '+err.message,true)}
}
async function applyCrossFilter(changes){
  for(const [key,value] of Object.entries(changes))state.analyticsFilters[key]=state.analyticsFilters[key]===value?null:value;
  if(state.page!=='analytics')await handleNavigation('analytics');
  await refreshAnalyticsView()
}
async function renderAnalytics(){
  await loadBase();const f=state.analyticsFilters;
  return pageHead('Analytics industriels','Mesures API interactives; selectionnez une date, une classe ou un equipement pour filtrer toutes les vues.',button('Exporter CSV','download-csv','secondary','download'))+
  '<div class="notice">'+icon('briefcase')+'Source live PostgreSQL; valeurs descriptives. Le filtre NEU-DET reste separe des inspections de production.</div><form id="analytics-filter" class="panel analytics-filters" style="margin-top:12px"><div class="filters"><div class="field"><label for="analytics-since">Depuis</label><input id="analytics-since" type="date" value="'+esc(f.since||'')+'"></div><div class="field"><label for="analytics-until">Jusqu au</label><input id="analytics-until" type="date" value="'+esc(f.until||'')+'"></div><div class="field"><label for="analytics-equipment">Equipement</label><input id="analytics-equipment" value="'+esc(f.equipment||'')+'" placeholder="Tous"></div><div class="field"><label for="analytics-defect">Classe</label><input id="analytics-defect" value="'+esc(f.defect||'')+'" placeholder="Toutes"></div><button class="btn" type="submit">'+icon('filter')+'Appliquer</button><button class="btn secondary" type="button" data-action="clear-analytics">Effacer</button></div></form><div id="analytics-data" style="margin-top:14px">'+renderAnalyticsBody(state.overview)+'</div><section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Alertes ouvertes</h3><p>'+num(state.alerts.length)+' evenement(s) depuis l API</p></div></div>'+(state.alerts.length?'<div class="table-wrap"><table><thead><tr><th>Type</th><th>Inspection</th><th>Date</th><th>Message</th><th>Etat</th><th></th></tr></thead><tbody>'+state.alerts.map(a=>'<tr><td>'+esc(a.kind)+'</td><td><button class="table-sort" data-action="open-inspection" data-id="'+esc(a.inspection_id||'')+'">#'+esc(a.inspection_id||'')+'</button></td><td>'+esc(dateFmt(a.created_at))+'</td><td>'+esc(a.message)+'</td><td>'+badgeForStatus(a.status)+'</td><td><button class="btn secondary" data-action="ack-alert" data-id="'+esc(a.id)+'">Acquitter</button></td></tr>').join('')+'</tbody></table></div>':emptyState('Aucune alerte ouverte','Les alertes persistantes seront visibles ici.'))+'</section>'+await renderDriftPanel()
}
function renderAlertTable(rows){
  if(!rows.length)return'<tr><td colspan="7" class="table-empty">Aucune alerte pour ce filtre.</td></tr>';
  return rows.map(a=>'<tr><td>'+badge(a.kind==='multimodal_conflict'?'A verifier':'Revue',a.kind==='multimodal_conflict'?'warn':'neutral')+'</td><td>'+esc(a.kind)+'</td><td><button class="table-sort" data-action="open-inspection" data-id="'+esc(a.inspection_id||'')+'">#'+esc(a.inspection_id||'—')+'</button></td><td>'+esc(dateFmt(a.created_at))+'</td><td style="max-width:300px;white-space:normal">'+esc(a.message)+'</td><td>'+badgeForStatus(a.status)+'</td><td>'+(a.status==='open'?'<button class="btn secondary" data-action="ack-alert" data-id="'+esc(a.id)+'">Acquitter</button>':'')+'</td></tr>').join('')
}
async function renderAlerts(){
  await loadBase(true);const r=await api('/alerts?status=&limit=500');state.allAlerts=r.alerts||[];
  const open=state.allAlerts.filter(a=>a.status==='open'),acked=state.allAlerts.filter(a=>a.status==='acknowledged');
  return pageHead('Alertes et evenements','Traitement des signaux et acces a la chronologie des inspections.',button('Actualiser','refresh-page','secondary','refresh'))+
    '<div class="grid four">'+metric('Ouvertes',num(open.length),'Action requise','bell')+metric('Acquittees',num(acked.length),'Historique','check','','green')+metric('Inspections liees',num(new Set(state.allAlerts.map(a=>a.inspection_id).filter(Boolean)).size),'Relations sauvegardees','list','history')+metric('Alertes totales',num(state.allAlerts.length),'Route /alerts','alert','','plum')+'</div>'+
    '<section class="panel" style="margin-top:14px"><div class="toolbar"><div class="field"><label for="alert-status">Etat</label><select id="alert-status"><option value="">Tous</option><option value="open">Ouverte</option><option value="acknowledged">Acquittee</option></select></div><div class="field"><label for="alert-search">Recherche</label><input id="alert-search" placeholder="Type, message, inspection"></div><button class="btn secondary" data-action="filter-alerts">'+icon('filter')+'Filtrer</button></div><div class="table-wrap" style="margin-top:13px"><table><thead><tr><th>Signal</th><th>Type</th><th>Inspection</th><th>Date</th><th>Message</th><th>Etat</th><th></th></tr></thead><tbody id="alert-rows">'+renderAlertTable(state.allAlerts)+'</tbody></table></div></section>'
}
async function renderDocuments(){
  await loadBase(true);const docs=state.documents;
  return pageHead('Documents et procedures','Importez des sources reelles; le RAG doit afficher ses references et signaler le corpus vide.')+
    '<div class="grid two"><section class="panel"><div class="panel-head"><div><h3>Importer une source</h3><p>PDF, TXT, Markdown ou DOCX · indexation locale</p></div>'+icon('doc')+'</div><form id="document-upload"><div class="field"><label for="doc-file">Document</label><input id="doc-file" name="file" type="file" accept=".pdf,.txt,.md,.docx" required></div><div class="field" style="margin-top:9px"><label for="doc-version">Version (facultative)</label><input id="doc-version" name="version" maxlength="100" placeholder="Revision ou edition"></div><button class="btn" type="submit">Importer et indexer</button></form><div id="doc-upload-state"></div></section>'+
    '<section class="panel"><div class="panel-head"><div><h3>Rechercher dans les sources</h3><p>Les references retournees sont affichees avec les passages disponibles.</p></div></div><form id="doc-search"><div class="field"><label for="doc-query">Question ou termes</label><textarea id="doc-query" maxlength="4000" required placeholder="Inspection visuelle de la corrosion"></textarea></div><button class="btn secondary" type="submit">'+icon('search')+'Rechercher</button></form><div id="doc-search-result"></div></section></div>'+
    '<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Corpus documentaire actif</h3><p>'+num(docs.length)+' document(s) d apres la base</p></div>'+button('Actualiser','refresh-page','ghost','refresh')+'</div>'+
    (docs.length?'<div class="table-wrap"><table><thead><tr><th>Document</th><th>Format</th><th>Version</th><th>Passages</th><th>Importe le</th><th></th></tr></thead><tbody>'+docs.map(d=>'<tr><td class="row-title">'+esc(d.nom)+'</td><td>'+esc(d.format)+'</td><td>'+esc(d.version||'—')+'</td><td>'+num(d.chunks)+'</td><td>'+esc(dateFmt(d.importe_le))+'</td><td><button class="btn danger" data-action="deactivate-document" data-id="'+esc(d.id)+'">Desactiver</button></td></tr>').join('')+'</tbody></table></div>':emptyState('Corpus vide','Aucun document actif. Le RAG ne peut citer aucune procedure avant import d une source reelle.'))+'</section>'
}
async function loadGallery(offset=0){
  state.galleryOffset=offset;const q=new URLSearchParams({limit:'24',offset:String(offset)}),term=$('#gallery-query')?.value.trim();if(term)q.set('q',term);
  const result=await api('/gallery?'+q);state.gallery=result.items||[];state.galleryCount=result.count||0
}
function renderGallery(){
  if(!state.gallery?.length)return'<div class="empty"><h3>Aucune image pour ce filtre</h3><p>Inventaire visible : MVTec AD, NEU-DET ou images YOLO presents dans data.</p></div>';
  return state.gallery.map(item=>{const u=new URLSearchParams({path:item.path});return'<article class="gallery-card"><img loading="lazy" src="/gallery/thumbnail?'+u.toString()+'" alt="Exemple '+esc(item.name)+'"><div><strong>'+esc(item.name)+'</strong><span>'+esc(item.dataset)+' · '+esc(item.category)+' · '+esc(item.image_type)+'</span>'+badge('Dataset demo','warn')+'<button type="button" class="btn secondary" data-action="gallery-use" data-path="'+esc(item.path)+'" data-name="'+esc(item.name)+'">Utiliser pour cette inspection</button></div></article>'}).join('')
}
async function useGalleryImage(path,name){
  const q=new URLSearchParams({path});const response=await fetch('/gallery/image?'+q);if(!response.ok)throw new Error('Cette image de dataset n est plus disponible.');
  const blob=await response.blob(),file=new File([blob],name,{type:blob.type||'image/jpeg'}),transfer=new DataTransfer();transfer.items.add(file);$('#new-image').files=transfer.files;
  state.selectedImageSource='dataset_demo';$('#image-source').value='dataset_demo';
  const preview=$('#image-preview');preview.innerHTML='<img alt="Apercu dataset" style="display:block;max-width:100%;max-height:230px;margin-top:9px;border-radius:10px"><div class="notice warning" style="margin-top:8px">Image de demonstration issue d un dataset; provenance reelle interdite.</div><span class="muted small">'+esc(name)+' · JPEG reduit de galerie.</span>';preview.querySelector('img').src=URL.createObjectURL(blob)
}
async function renderAssistant(){
  await loadBase();const options=state.inspections.slice(0,100).map(i=>'<option value="'+esc(i.id)+'">#'+esc(i.id)+' ? '+esc(i.equipment||'Equipement non renseigne')+' ? '+esc(i.status||'')+'</option>').join('');
  let apiNotice='';if(state.apiState==='backend_inaccessible')apiNotice='<div class="copilot-inline-state warning">FastAPI ne repond pas a /health.</div>';else if(state.apiState==='services_degrade')apiNotice='<div class="copilot-inline-state warning">API joignable; au moins un service ou modele est indisponible.</div>';
  const welcome=state.conversation.length?'': '<section class="copilot-welcome"><div class="copilot-welcome-mark" aria-hidden="true">V</div><div><h2>Bonjour, que souhaitez-vous inspecter ?</h2><p>Ajoutez une photo pour créer un dossier d’inspection, ou posez une question sur un dossier existant.</p></div></section>';
  return '<section class="copilot-premium"><header class="copilot-topline"><div class="copilot-identity"><span class="copilot-avatar" aria-hidden="true">V</span><div><strong>Vistara AI</strong><span>Copilote d’inspection industrielle</span></div></div><div class="copilot-top-actions"><label class="copilot-context"><span>Contexte</span><select id="assistant-inspection" aria-label="Dossier d’inspection"><option value="">Nouvelle inspection</option>'+options+'</select><span id="assistant-context-summary"></span></label>'+button('Nouvelle conversation','new-conversation','secondary','plus')+'</div></header><div class="copilot-status-slot">'+apiNotice+'</div><div class="copilot-thread" id="assistant-chat" aria-live="polite">'+welcome+state.conversation.map(m=>m.html).join('')+'</div><form id="assistant-composer" class="copilot-composer-dock"><div id="assistant-attachments" class="copilot-attachments" aria-live="polite"></div><textarea id="assistant-question" name="description" maxlength="2000" rows="2" placeholder="Décrivez une observation ou posez une question…" aria-label="Message au copilote"></textarea><input id="assistant-image" name="image" type="file" accept="image/png,image/jpeg,image/webp,image/bmp" hidden><input id="assistant-audio" name="audio" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg,audio/webm,audio/aac" hidden><audio id="assistant-audio-preview" controls hidden></audio><div class="copilot-composer-tools"><div class="copilot-tool-group"><button type="button" class="copilot-tool" data-action="attach-image" aria-label="Ajouter une image"><span class="copilot-tool-icon">'+icon('image')+'</span><span>Photo</span></button><button type="button" class="copilot-tool" data-action="attach-audio" aria-label="Importer un fichier audio"><span class="copilot-tool-icon">'+icon('mic')+'</span><span>Audio</span></button><button type="button" class="copilot-tool copilot-record" data-action="record-audio" data-input="assistant-audio" data-status="assistant-record-status" aria-label="Démarrer l’enregistrement vocal" aria-pressed="false"><span class="copilot-tool-icon">'+icon('mic')+'</span><span data-recorder-label>Parler</span></button><span id="assistant-record-status" class="copilot-record-status" role="status">Micro inactif</span><button type="button" class="copilot-tool" data-page="inspect" aria-label="Ouvrir la caméra">'+icon('camera')+'<span>Caméra</span></button></div><div class="copilot-send-group"><details class="copilot-options"><summary>Contexte</summary><div class="copilot-options-pop"><label for="assistant-equipment">Équipement</label><input id="assistant-equipment" name="equipment_name" maxlength="200" placeholder="Pompe P-12"><label for="assistant-piece">Type de pièce</label><select id="assistant-piece" name="piece_type"><option value="surface_acier">Surface acier · YOLO11</option><option value="metal_nut">Écrou métallique · PatchCore</option></select></div></details><button class="copilot-send" type="submit" aria-label="Envoyer le message ou lancer l’analyse">'+icon('arrow')+'</button></div></div><p class="copilot-footnote">Une image lance une inspection persistée. L’audio seul est transcrit sans créer de dossier. Une inspection reste soumise à la revue humaine.</p><div id="assistant-analysis-state" aria-live="polite"></div></form></section>'
}
async function renderLearning(){
  await loadBase();let r;try{r=await api('/learning/queue?limit=200')}catch(err){r={corrections:[],note:err.message}}
  const q=r.corrections||[],models=Object.entries(state.services?.components||{});
  return pageHead('Modeles et corrections humaines','Inventaire disponible et corrections en attente de revue.',button('Supervision IA','navigate-models','secondary','pulse'))+
    '<div class="notice warning">'+icon('alert')+'Les corrections sont journalisees. Aucun apprentissage automatique n est declenche et aucune donnee n est declaree prete pour entrainement sans revue.</div>'+
    '<div class="grid three" style="margin-top:14px">'+models.map(([name,x])=>'<section class="panel"><div class="toolbar-right"><h3>'+esc(name.replaceAll('_',' '))+'</h3>'+badgeForStatus(x.status)+'</div><p class="muted small">'+esc(x.model||x.device||'Version non exposee par API')+'</p></section>').join('')+'</div>'+
    '<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Corrections humaines</h3><p>'+num(q.length)+' evenement(s) journalise(s)</p></div>'+badge('A revoir','warn')+'</div>'+
    (q.length?'<div class="table-wrap"><table><thead><tr><th>Evenement</th><th>Inspection</th><th>Date</th><th>Technicien declare</th><th>Boites</th><th>Entrainement</th><th></th></tr></thead><tbody>'+q.map(x=>'<tr><td>'+esc(x.event_id)+'</td><td>#'+esc(x.inspection_id)+'</td><td>'+esc(dateFmt(x.occurred_at))+'</td><td>'+esc(x.details?.technicien_declare||'—')+'</td><td>'+num(x.details?.boites_ajoutees_ou_corrigees?.length||0)+'</td><td>'+badge('Non eligible','neutral')+'</td><td><button class="btn secondary" data-action="open-inspection" data-id="'+esc(x.inspection_id)+'">Consulter</button></td></tr>').join('')+'</tbody></table></div>':emptyState('Aucune correction','Dessinez une correction dans le detail d une inspection pour la journaliser.'))+'<p class="muted small">'+esc(r.note||'')+'</p></section>'
}
async function renderBI(){
  return pageHead('Power BI','Acces aux ressources Power BI existantes; cette application ne remplace pas le modele Desktop.')+
    '<section class="panel"><div class="panel-head"><div><div class="eyebrow">RESSOURCE EXTERNE</div><h3>Power BI Desktop</h3><p>La connexion PostgreSQL, les vues bi_* et les mesures DAX restent gerees dans les artefacts Power BI existants.</p></div>'+badge('PBIX non detecte localement','warn')+'</div><div class="config-list"><div class="config-row"><span>Guide de connexion</span><strong>docs/POWER_BI.md</strong></div><div class="config-row"><span>Mesures DAX</span><strong>docs/powerbi/mesures.dax</strong></div><div class="config-row"><span>Etat de connexion live</span><strong>Non verifie dans cette interface</strong></div></div><div class="notice warning" style="margin-top:13px">Aucun faux rapport embarque n est affiche. Les routes analytics, vues PostgreSQL, exports et mesures Power BI ne sont pas modifies par cette interface.</div></section>'
}

async function renderReports(){
  await loadBase(true);const rows=state.reports||[];
  return pageHead('Rapports d inspection','Brouillons et validations issus des dossiers persistants.',button('Nouvelle inspection','navigate-new','accent','plus'))+
    (rows.length?'<section class="panel"><div class="table-wrap"><table><thead><tr><th>Rapport</th><th>Inspection</th><th>Date de revue</th><th>Statut</th><th>Valide par</th><th></th></tr></thead><tbody>'+rows.map(r=>'<tr><td class="row-title">#'+esc(r.report_id)+'</td><td>#'+esc(r.inspection_id)+'</td><td>'+esc(dateFmt(r.validation?.date||r.date))+'</td><td>'+badgeForStatus(r.validation?.statut||'draft')+'</td><td>'+esc(r.validation?.valide_par||'En attente de revue')+'</td><td><button class="btn secondary" data-action="open-inspection" data-id="'+esc(r.inspection_id)+'">Ouvrir le dossier</button></td></tr>').join('')+'</tbody></table></div></section>':emptyState('Aucun rapport enregistre','Les rapports apparaissent apres analyse d une inspection.','new','Creer une inspection'))
}

async function renderObservability(){
  await loadBase(true);const c=state.services?.components||{},checked=state.services?.checked_at;
  const [monitoring,summary]=await Promise.all([api('/monitoring/status').catch(()=>null),api('/monitoring/summary').catch(()=>null)]),mon=monitoring?.components||{},values=summary?.values||{};
  const serviceCard=(name,label,detail='')=>{const item=c[name];return'<article class="service-card"><div><strong>'+esc(label)+'</strong><p class="muted small">'+esc(detail||item?.detail||item?.model||'Etat fourni par le backend')+'</p></div>'+badgeForStatus(item?.status||'non_mesure')+'</article>'};
  return pageHead('Performance & Observabilite','Sante exposee par les integrations disponibles; Prometheus et Grafana ne sont pas marques actifs sans verification de leurs API.',button('Actualiser','refresh-page','secondary','refresh'))+
    '<div class="notice">'+icon('clock')+'Derniere verification du backend : '+esc(dateFmt(checked))+'</div><section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Sante des dependances et composants</h3><p>Resultat de /system/status, et non etat suppose a partir de Compose.</p></div>'+badgeForStatus(state.services?.status||'indisponible')+'</div><div class="service-cards">'+serviceCard('backend','Backend API')+serviceCard('postgresql','PostgreSQL')+serviceCard('redis','Redis')+serviceCard('yolo','YOLO11')+serviceCard('patchcore','PatchCore')+serviceCard('faster_whisper','Faster-Whisper')+serviceCard('rag','Embeddings RAG')+serviceCard('ollama','Ollama','Service de generation locale; optionnel.')+'</div></section>'+
    '<div class="grid two" style="margin-top:14px"><section class="panel"><div class="panel-head"><div><h3>Prometheus</h3><p>Sonde readiness du service et scrape backend authentifie.</p></div>'+badgeForStatus(mon.prometheus?.status||'non_mesure')+'</div><p class="muted small">'+esc(mon.prometheus?.detail||'Le readiness endpoint est teste depuis le backend; les targets et alertes restent dans Prometheus.')+'</p><a class="btn secondary" href="http://127.0.0.1:9090/targets" target="_blank" rel="noopener noreferrer">Ouvrir les targets</a></section><section class="panel"><div class="panel-head"><div><h3>Grafana</h3><p>Health endpoint teste; authentification geree par Grafana.</p></div>'+badgeForStatus(mon.grafana?.status||'non_mesure')+'</div><p class="muted small">'+esc(mon.grafana?.detail||'L iframe est absente car aucun acces anonyme n est configure; aucun identifiant n est transmis au navigateur.')+'</p><a class="btn secondary" href="http://127.0.0.1:3000" target="_blank" rel="noopener noreferrer">Ouvrir Grafana</a></section></div>'+
     '<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Series collectees dans Prometheus</h3><p class="muted small">Requetes fixes en lecture seule; null signifie absence de series ou collecte indisponible.</p></div>'+badge(summary?.status||'indisponible',summary?.status==='operationnel'?'ok':'warn')+'</div><div class="grid three">'+Object.entries({"Backend cible actif":values.backend_target_up,"Requetes HTTP":values.http_requests_total,"Erreurs HTTP 5xx":values.http_5xx_total,"Inférences modèle":values.model_inferences_total,"Recherches RAG":values.rag_searches_total,"YOLO p95 (s)":values.yolo_p95_seconds}).map(([label,value])=>metric(label,value===null||value===undefined?'—':num(value),value===null||value===undefined?'Aucune serie observee':'Valeur Prometheus','activity')).join('')+'</div><p class="muted small">YOLO, detections, PatchCore, Whisper, RAG et durees d etapes sont exposes par le backend; chaque serie apparait apres trafic correspondant. Les percentiles sont calcules par Prometheus.</p></section>'
}

async function renderOrchestration(){
  return pageHead('Orchestration','Etat des integrations de workflows detecte dans le projet.')+
    '<div class="grid three"><section class="panel"><div class="panel-head"><div><h3>Prefect</h3><p>Planification et runs distants.</p></div>'+badge('A configurer','warn')+'</div><p class="muted small">Aucun serveur Prefect ni endpoint de lecture n est expose. Aucun workflow n est invente.</p></section><section class="panel"><div class="panel-head"><div><h3>DVC</h3><p>Stages declaratifs du depot.</p></div>'+badge('CLI requis','warn')+'</div><p class="muted small">Les pipelines sont versionnes dans dvc.yaml et dvc.lock. Leur etat d execution n est pas accessible depuis le navigateur.</p></section><section class="panel"><div class="panel-head"><div><h3>Active learning</h3><p>Revue humaine avant re-entrainement.</p></div><button class="btn secondary" data-action="navigate-learning">Voir les corrections</button></div><p class="muted small">Les corrections restent en revue; aucun entrainement automatique ne demarre.</p></section></div>'
}
async function renderSettings(){
  await loadBase(true);const c=state.services?.components||{};
  return pageHead('Parametres et administration','Configuration observee dans cette version. Les actions absentes ne sont pas simulees.')+
    '<div class="grid two"><section class="panel"><div class="panel-head"><div><h3>Identite Vistara Industria</h3><p>Logo officiel charge depuis le fichier du projet</p></div></div><img src="/brand/logo.png" alt="Logo Vistara Industria" style="display:block;width:min(100%,480px);height:auto;border-radius:12px;background:var(--aubergine)"><p class="muted small">Source conservee dans data/logo.</p></section>'+
    '<section class="panel"><div class="panel-head"><div><h3>Acces local</h3><p>Service lie a l’interface de loopback.</p></div>'+badge('Protection Host / Origin','ok')+'</div><div class="notice">'+icon('shield')+'Aucune clé API ni session navigateur n’est requise. Le backend accepte uniquement les hôtes loopback autorisés et refuse les origines externes. Cette protection locale ne constitue pas une authentification utilisateur.</div><div class="config-list" style="margin-top:10px"><div class="config-row"><span>Port Compose</span><strong class="mono">127.0.0.1:8000</strong></div><div class="config-row"><span>Clé API navigateur</span><strong>Aucune</strong></div></div></section>'+
    '<section class="panel"><h3>Services et composants</h3>'+serviceRows(c)+'</section><section class="panel"><h3>Base et persistence</h3><div class="config-list" style="margin-top:10px"><div class="config-row"><span>PostgreSQL</span>'+badgeForStatus(c.postgresql?.status||'inconnu')+'</div><div class="config-row"><span>Redis</span>'+badgeForStatus(c.redis?.status||'inconnu')+'</div><div class="config-row"><span>Revision Alembic</span><strong>Selon la migration active</strong></div></div></section></div>'
}
async function renderNew(){
  await loadBase();const equipment=[...new Set(state.inspections.map(i=>i.equipment).filter(Boolean))];await loadGallery();
  return pageHead('Nouvelle inspection','Parcours guide: contexte, image, voix, puis analyse et revue.')+
    '<div class="grid two"><form id="inspection-wizard" class="panel" enctype="multipart/form-data"><div class="wizard-steps">'+['Contexte','Image','Observation','Verification'].map((x,i)=>'<div class="wizard-step '+(i===0?'current':'')+'" data-wizard-indicator="'+i+'"><b>'+(i+1)+'</b>'+x+'</div>').join('')+'</div><div class="progress"><span id="wizard-progress" style="width:25%"></span></div>'+
    '<fieldset class="step-content" data-wizard-step="0"><legend>Contexte industriel</legend><div class="field"><label for="new-equipment">Equipement</label><input id="new-equipment" name="equipment_name" list="equipment-options" maxlength="200" placeholder="Pompe P-12"><datalist id="equipment-options">'+equipment.map(x=>'<option value="'+esc(x)+'"></option>').join('')+'</datalist></div><div class="field" style="margin-top:11px"><label for="new-piece">Type de piece</label><select id="new-piece" name="piece_type"><option value="surface_acier">Surface acier · YOLO11</option><option value="metal_nut">Ecrou metallique · PatchCore</option></select></div><div class="field" style="margin-top:11px"><label for="new-provenance">Provenance</label><select id="new-provenance" name="provenance"><option value="non_verifiee">Non verifiee (recommandee)</option><option value="reelle">Reelle declaree par l operateur</option><option value="demo">Demonstration</option><option value="test">Test</option></select><span class="muted small">La declaration n est pas authentifiee par un compte.</span></div></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="1" hidden><legend>Image de la piece</legend><div class="field"><label for="new-image">Importer une image</label><input id="new-image" name="image" type="file" accept="image/png,image/jpeg,image/webp,image/bmp" required><input id="image-source" type="hidden" name="image_source" value="operateur"></div><p class="muted small">Les images galerie sont des exemples de dataset; elles ne seront jamais enregistrees comme provenance reelle.</p><div id="image-preview"></div><section class="panel" style="margin-top:12px"><div class="panel-head"><div><h3>Galerie de test</h3><p>Images existantes du projet · demonstration seulement · aucune copie des datasets</p></div></div><div class="toolbar"><input id="gallery-query" placeholder="Rechercher fichier, categorie ou dataset"><button type="button" class="btn secondary" data-action="gallery-search">Rechercher</button></div><div class="gallery-grid" id="gallery-grid">'+renderGallery()+'</div><div class="toolbar-right" style="margin-top:9px"><span class="muted small" id="gallery-count">'+num(state.galleryCount||0)+' images correspondantes</span><button type="button" class="btn secondary" data-action="gallery-prev" '+(!state.galleryOffset?'disabled':'')+'>Precedent</button><button type="button" class="btn secondary" data-action="gallery-next" '+((state.galleryOffset||0)+state.gallery.length>=(state.galleryCount||0)?'disabled':'')+'>Suivant</button></div></section></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="2" hidden><legend>Observation vocale</legend><div class="field"><label for="new-audio">Importer un enregistrement</label><input id="new-audio" name="audio" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg,audio/webm,audio/aac"></div><div class="toolbar"><button type="button" class="btn secondary" data-action="record-audio" data-input="new-audio" data-status="new-record-status">Enregistrer</button><button type="button" class="btn secondary" data-action="voice-pause" disabled>Pause</button><button type="button" class="btn secondary" data-action="voice-resume" disabled>Reprendre</button><button type="button" class="btn danger" data-action="voice-delete" data-input="new-audio" disabled>Supprimer l audio</button><span id="new-record-status" class="muted small">Aucun audio envoye</span></div><audio id="new-audio-preview" controls hidden style="width:100%;margin-top:9px"></audio><p class="muted small">La transcription et les commandes seront affichees apres reception reelle du fichier. Exemple de commande :</p><ul><li>« Cherche les rayures sur la partie gauche » — YOLO11, classe compatible, confirmation avant inférence.</li><li>« Cherche la corrosion près de la soudure » — refus: classe non supportee et soudure non localisee.</li></ul></fieldset>'+
    '<div class="panel" style="margin-top:12px"><h3>Tester une commande textuelle</h3><p class="muted small">Test du parseur seulement; aucune inference n est lancee.</p><textarea id="voice-test-phrase" maxlength="500" placeholder="Exemple: Cherche les rayures sur la partie gauche"></textarea><div class="toolbar" style="margin-top:7px"><button type="button" class="btn secondary" data-action="voice-example" data-phrase="Cherche les rayures sur la partie gauche">Charger un exemple</button><button type="button" class="btn secondary" data-action="voice-parse-test">Tester la phrase</button></div><div id="voice-test-result"></div></div></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="3" hidden><legend>Verification</legend><div id="wizard-summary" class="config-list"></div><div class="notice warning" style="margin-top:10px">'+icon('alert')+'L analyse prepare un rapport brouillon. Le technicien doit relire et valider le rapport.</div></fieldset>'+
    '<div class="toolbar-right" style="margin-top:17px"><button type="button" class="btn secondary" data-action="wizard-back">Retour</button><span id="wizard-step-label" class="muted small">Etape 1 sur 4</span><button type="button" class="btn" data-action="wizard-next">Continuer '+icon('arrow')+'</button><button type="submit" class="btn accent" id="wizard-submit" hidden>Analyser l inspection</button></div><div id="new-result" style="margin-top:14px"></div></form>'+
    '<aside class="stack"><section class="panel"><div class="panel-head"><div><h3>Services disponibles</h3><p>Etat retourne par l API</p></div></div>'+serviceRows(state.services?.components||{})+'</section><section class="panel"><h3>Validation humaine</h3><p class="muted small">Les scores YOLO et PatchCore ne sont pas des probabilites de gravite. Examinez contradictions, incertitudes et sources avant toute action.</p></section></aside></div>'
}
function updateWizard(){
  $$('.step-content').forEach(x=>x.hidden=Number(x.dataset.wizardStep)!==state.wizardStep);
  $$('.wizard-step').forEach(x=>{const n=Number(x.dataset.wizardIndicator);x.classList.toggle('current',n===state.wizardStep);x.classList.toggle('done',n<state.wizardStep)});
  $('#wizard-progress').style.width=((state.wizardStep+1)*25)+'%';$('#wizard-step-label').textContent='Etape '+(state.wizardStep+1)+' sur 4';
  $('[data-action="wizard-back"]').disabled=state.wizardStep===0;$('[data-action="wizard-next"]').hidden=state.wizardStep===3;$('#wizard-submit').hidden=state.wizardStep!==3;
  if(state.wizardStep===3){const f=$('#inspection-wizard'),items=[['Equipement',f.elements.equipment_name.value||'Non renseigne'],['Piece',f.elements.piece_type.selectedOptions[0].textContent],['Image',f.elements.image.files[0]?.name||'Absente'],['Audio',f.elements.audio.files[0]?.name||'Sans note vocale'],['Provenance',f.elements.provenance.selectedOptions[0].textContent]];$('#wizard-summary').innerHTML=items.map(([k,v])=>'<div class="config-row"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>').join('')}
}
async function submitInspection(form){
  const b=$('#wizard-submit');b.disabled=true;b.textContent='Analyse en cours...';
  try{const payload=new FormData(form);if(!form.elements.audio.files.length)payload.delete('audio');const r=await api('/inspections',{method:'POST',body:payload}),command=r.detections?.fusion?.commande_vocale_executeur;state.commandResult={inspectionId:r.id,transcription:r.transcript,command};$('#new-result').innerHTML='<div class="notice">'+icon('check')+'Inspection #'+esc(r.id)+' enregistree. '+esc(r.image_source==='dataset_demo'?'Image de demonstration conservee comme telle.':'Image operateur recue.')+'</div>'+renderVoiceFeedback(r)+'<button type="button" class="btn secondary" style="margin-top:9px" data-action="open-inspection" data-id="'+esc(r.id)+'">Consulter le rapport brouillon</button>';notify('Inspection enregistree.');await loadBase(true)}
  catch(err){$('#new-result').innerHTML='<div class="notice warning">'+icon('alert')+'Inspection ou traitement vocal impossible : '+esc(err.message||'erreur inconnue')+'. Verifiez le fichier audio, le modele local et les details du service.</div>';notify(err.message,true)}finally{b.disabled=false;b.textContent='Analyser l inspection'}
}
function renderVoiceFeedback(result){
  if(!result.voice)return '<p class="muted small">Aucun audio n a ete envoye; aucune transcription n est disponible.</p>';
  const fusionResult=result.detections?.fusion||{},command=fusionResult.commande_vocale_executeur,question=fusionResult.question_image;
  const intent=command?.action||'inconnue',reason=command?.raison||result.voice.detail||'transcription ou intention indisponible';
  const detected=question?.detections||[];
  const transcription=result.voice.statut==='indisponible'?'Non disponible : '+(result.voice.detail||'raison non fournie'):(result.transcript||'Transcription vide.');
  return '<section class="panel" style="margin-top:9px"><h3>Retour vocal · Faster-Whisper</h3><p><strong>Transcription :</strong> '+esc(transcription)+'</p><p class="muted small">Intention : '+esc(intent)+' · statut '+esc(result.voice.statut||'inconnu')+' · langue '+esc(result.voice.langue||'inconnue')+' · latence '+esc(result.voice.latence_s??'—')+' s</p>'+
    (question?'<div class="notice '+(question.statut==='detections_trouvees'?'':'warning')+'"><strong>Réponse sur l’image :</strong> '+esc(question.reponse)+(question.correspondance_approximative?' Correspondance approximative entre le terme demandé et la classe du modèle.':'')+'</div>'+(detected.length?'<p>Zones surlignées dans le détail : '+detected.map(d=>esc(d.classe)+' · score brut '+esc(d.confiance)+' · boîte '+esc(JSON.stringify(d.boite))).join(' ; ')+'</p>':''):'<div class="notice warning">'+(result.voice.statut==='indisponible'?'Réponse indisponible; intention non extraite. ':'Intention extraite : '+esc(intent)+'. ')+esc(reason)+'</div>')+
    (command?.supportee&&command.action==='detecter'?'<button type="button" class="btn accent" style="margin-top:8px" data-action="confirm-voice-command">Confirmer et lancer YOLO11</button>':'')+'</section>'
}
async function renderLive(){
  await loadBase();const names=[...new Set(state.inspections.map(i=>i.equipment).filter(Boolean))];
  return pageHead('Inspection en direct','Camera navigateur et detection YOLO11 reelles. Aucun flux n est simule.')+
    '<div class="live-layout"><section class="panel"><div class="toolbar-right" style="margin-bottom:11px"><div><h3>Flux camera</h3><p class="muted small">Le flux navigateur reste fluide; la frame traitee est separee.</p></div><span id="live-badge">'+badge('Arretee','neutral')+'</span></div><div class="video-frame"><div class="camera-feed"><span>Flux camera actuel</span><video id="live-video" autoplay muted playsinline></video></div><div class="processed-feed"><span>Derniere frame analysee</span><canvas id="live-canvas"></canvas><small id="live-processed-at">En attente du premier resultat.</small></div><div class="video-placeholder" id="live-placeholder"><span class="empty-icon">'+icon('camera')+'</span><strong>Camera inactive</strong><span class="small">Demarrez la camera pour demander son acces.</span></div></div><div class="grid four" style="margin-top:11px"><div class="live-stat"><span>FPS camera</span><strong id="live-camera-fps">—</strong></div><div class="live-stat"><span>Latence modele</span><strong id="live-latency">—</strong></div><div class="live-stat"><span>P95 mesure</span><strong id="live-p95">—</strong></div><div class="live-stat"><span>Frames traitees</span><strong id="live-frames">0</strong></div></div></section>'+
    '<aside class="stack"><section class="panel"><div class="panel-head"><div><h3>Session</h3><p id="live-status-text">Arretee</p></div>'+badgeForStatus(state.services?.components?.yolo?.status||'inconnu')+'</div><div class="field"><label for="camera-select">Camera disponible</label><select id="camera-select"><option value="">Camera par defaut</option></select></div><div class="field" style="margin-top:9px"><label for="live-fps-select">Frequence max</label><select id="live-fps-select"><option value="1">1 FPS</option><option value="2" selected>2 FPS</option><option value="3">3 FPS</option><option value="5">5 FPS</option></select></div><div class="toolbar"><button class="btn" data-action="camera-start">'+icon('camera')+'Demarrer</button><button class="btn secondary" data-action="camera-pause" disabled>Pause</button><button class="btn danger" data-action="camera-stop" disabled>Arreter</button></div></section>'+
    '<section class="panel"><h3>Capture officielle</h3><p class="muted small">La capture lance le pipeline d inspection et la persistance.</p><div class="field"><label for="live-equipment">Equipement</label><input id="live-equipment" list="live-equipment-options" placeholder="Nom ou identifiant"><datalist id="live-equipment-options">'+names.map(x=>'<option>'+esc(x)+'</option>').join('')+'</datalist></div><div class="field" style="margin-top:8px"><label for="live-piece">Pipeline</label><select id="live-piece"><option value="surface_acier">YOLO11 · surface acier</option><option value="metal_nut">PatchCore · ecrou</option></select></div><div class="field" style="margin-top:8px"><label for="live-provenance">Provenance</label><select id="live-provenance"><option value="non_verifiee">Non verifiee</option><option value="reelle">Reelle declaree</option><option value="demo">Demo</option><option value="test">Test</option></select></div><button class="btn accent" data-action="camera-capture" disabled>Capturer et analyser</button></section>'+
    '<section class="panel"><h3>Observation vocale</h3><p class="muted small">Note transcrite localement lors de la capture.</p><button class="btn secondary" data-action="record-audio" data-input="live-audio" data-status="live-record-status">'+icon('mic')+'Enregistrer</button><span id="live-record-status" class="muted small">Micro inactif</span><input id="live-audio" type="file" accept="audio/webm,audio/wav,audio/ogg,audio/mp4" hidden><audio id="live-audio-preview" controls hidden style="width:100%;margin-top:8px"></audio></section></aside></div>'+
    '<section class="panel" style="margin-top:14px"><div class="panel-head"><div><h3>Dernier resultat</h3><p>Bounding boxes de YOLO11 ONNX lorsqu il est disponible.</p></div></div><div id="live-detections" class="muted small">Aucune frame traitee.</div></section>'
}
async function listCameras(activeId){
  const select=$('#camera-select');try{const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput');select.replaceChildren();devices.forEach((d,i)=>{const o=document.createElement('option');o.value=d.deviceId;o.textContent=d.label||'Camera '+(i+1);o.selected=d.deviceId===activeId;select.append(o)});if(!devices.length)select.innerHTML='<option value="">Aucune camera detectee</option>';select.disabled=devices.length<2}catch{select.innerHTML='<option value="">Enumeration indisponible</option>';select.disabled=true}
}
async function startCamera(){
  const status=$('#live-status-text');if(!navigator.mediaDevices?.getUserMedia){notify('Camera indisponible: ouvrir sur localhost ou HTTPS.',true);return}
  try{
    status.textContent='Demande de permission...';const id=$('#camera-select').value;
    state.cameraStream=await navigator.mediaDevices.getUserMedia({video:id?{deviceId:{exact:id}}:{facingMode:'environment'},audio:false});
    const video=$('#live-video');video.srcObject=state.cameraStream;await video.play();$('#live-placeholder').hidden=true;$('.camera-feed')?.classList.add('live-active');
    await listCameras(state.cameraStream.getVideoTracks()[0]?.getSettings().deviceId);
    const proto=location.protocol==='https:'?'wss':'ws';const socket=new WebSocket(proto+'://'+location.host+'/ws/live?fps='+encodeURIComponent($('#live-fps-select').value));state.ws=socket;socket.binaryType='arraybuffer';
    socket.onopen=()=>{status.textContent='Connectee au moteur YOLO11';$('[data-action="camera-pause"]').disabled=false;$('[data-action="camera-stop"]').disabled=false;state.liveTimer=setInterval(sendLiveFrame,1000/Number($('#live-fps-select').value));startCameraMeasure(video)};
    socket.onmessage=(event)=>{const m=JSON.parse(event.data);if(m.type==='ready')$('#live-badge').innerHTML=badge('Connectee','ok');if(m.type==='result'){state.framePending=false;status.textContent='Analyse en cours';$('#live-latency').textContent=m.inference_ms+' ms';$('#live-p95').textContent=m.latency_p95_ms+' ms';$('#live-frames').textContent=num(m.frames_analysed);state.framesDropped=m.frames_dropped||state.framesDropped;const defs=m.detections?.defauts||[];drawLive(defs);$('#live-detections').innerHTML=defs.length?'<div class="table-wrap"><table><thead><tr><th>Classe</th><th>Score brut</th><th>Boite</th></tr></thead><tbody>'+defs.map(d=>'<tr><td>'+esc(d.classe)+'</td><td>'+esc(d.confiance)+'</td><td>'+esc(JSON.stringify(d.boite))+'</td></tr>').join('')+'</tbody></table></div>':'Aucun defaut dans cette frame.'}if(m.type==='busy'||m.type==='frame_dropped'){state.framePending=false;state.framesDropped++;}if(m.type==='error'){state.framePending=false;status.textContent=m.status;notify(m.detail||m.status,true)}};
    socket.onerror=()=>{status.textContent='Erreur WebSocket';notify('Connexion au traitement live interrompue.',true)};
    socket.onclose=()=>{if(state.liveTimer)clearInterval(state.liveTimer);state.liveTimer=null;state.framePending=false;if(state.ws===socket){state.ws=null;if($('#live-status-text'))$('#live-status-text').textContent='Connexion fermee';if($('#live-badge'))$('#live-badge').innerHTML=badge('Deconnectee','bad')}}
  }catch(err){const reasons={NotAllowedError:'permission refusee',NotFoundError:'aucune camera detectee',NotReadableError:'camera deja utilisee',SecurityError:'contexte securise requis'};status.textContent='Camera indisponible';notify('Camera indisponible: '+(reasons[err.name]||err.message),true);stopCamera()}
}
function startCameraMeasure(video){
  state.cameraFrames=[];if(!video.requestVideoFrameCallback)return;
  const tick=(t)=>{if(state.page!=='inspect'||state.inspectionMode!=='live'||!state.cameraStream)return;state.cameraFrames.push(t);state.cameraFrames=state.cameraFrames.filter(x=>t-x<2000);if(state.cameraFrames.length>1)$('#live-camera-fps').textContent=((state.cameraFrames.length-1)/((state.cameraFrames.at(-1)-state.cameraFrames[0])/1000)).toFixed(1);video.requestVideoFrameCallback(tick)};
  video.requestVideoFrameCallback(tick)
}
function sendLiveFrame(){
  const video=$('#live-video');if(state.framePending||state.paused||!video?.videoWidth||state.ws?.readyState!==WebSocket.OPEN)return;
  const scale=Math.min(1,960/video.videoWidth),canvas=state.captureCanvas||(state.captureCanvas=document.createElement('canvas'));canvas.width=Math.round(video.videoWidth*scale);canvas.height=Math.round(video.videoHeight*scale);canvas.getContext('2d',{alpha:false}).drawImage(video,0,0,canvas.width,canvas.height);state.lastFrame=canvas;
  state.framePending=true;canvas.toBlob(blob=>{if(!blob||state.ws?.readyState!==WebSocket.OPEN){state.framePending=false;return}state.ws.send(blob)},'image/jpeg',.8)
}
function drawLive(defects=[]){
  if(!state.lastFrame)return;const canvas=$('#live-canvas');canvas.width=state.lastFrame.width;canvas.height=state.lastFrame.height;const ctx=canvas.getContext('2d');ctx.drawImage(state.lastFrame,0,0);
  defects.forEach(d=>{if(!d.boite)return;const b=d.boite;ctx.strokeStyle='#A64D3C';ctx.lineWidth=Math.max(3,canvas.width/400);ctx.strokeRect(b[0],b[1],b[2]-b[0],b[3]-b[1]);ctx.fillStyle='#fffaf2';ctx.font='bold '+Math.max(15,canvas.width/55)+'px system-ui';ctx.fillText(d.classe+' '+d.confiance,b[0],Math.max(20,b[1]-5))});
  $('[data-action="camera-capture"]').disabled=false
}
function stopCamera(){
  if(state.liveTimer)clearInterval(state.liveTimer);state.liveTimer=null;if(state.ws&&state.ws.readyState<2)state.ws.close();state.ws=null;
  if(state.cameraStream)state.cameraStream.getTracks().forEach(t=>t.stop());state.cameraStream=null;state.framePending=false;state.paused=false;
  const v=$('#live-video');if(v)v.srcObject=null;$('.camera-feed')?.classList.remove('live-active');const p=$('#live-placeholder');if(p)p.hidden=false;
  if($('#live-status-text'))$('#live-status-text').textContent='Arretee';if($('#live-badge'))$('#live-badge').innerHTML=badge('Arretee','neutral');
  const c=$('#live-canvas');if(c){c.getContext('2d').clearRect(0,0,c.width,c.height);c.width=0;c.height=0}if(state.captureCanvas){state.captureCanvas.width=0;state.captureCanvas.height=0;state.captureCanvas=null}state.lastFrame=null;
  $$('[data-action="camera-stop"],[data-action="camera-pause"]').forEach(b=>b.disabled=true);if($('[data-action="camera-capture"]'))$('[data-action="camera-capture"]').disabled=true;
  if($('#live-camera-fps'))$('#live-camera-fps').textContent='—'
}
async function captureLive(){
  if(!state.lastFrame)return;const b=$('[data-action="camera-capture"]');b.disabled=true;
  state.lastFrame.toBlob(async(blob)=>{try{const f=new FormData();f.append('image',blob,'capture-live.jpg');f.append('piece_type',$('#live-piece').value);f.append('provenance',$('#live-provenance').value);const eq=$('#live-equipment').value.trim();if(eq)f.append('equipment_name',eq);const audio=$('#live-audio').files[0];if(audio)f.append('audio',audio,audio.name);const r=await api('/inspections',{method:'POST',body:f});notify('Capture enregistree: inspection #'+r.id);await showInspection(r.id);await loadBase(true)}catch(err){notify(err.message,true)}finally{b.disabled=false}},'image/jpeg',.92)
}
async function toggleRecorder(button){
  const input=document.getElementById(button.dataset.input),status=document.getElementById(button.dataset.status);
  if(state.recorder?.recorder.state==='recording'){status.textContent='Finalisation de l audio...';state.recorder.recorder.stop();return}
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){notify('Microphone indisponible dans ce navigateur ou contexte.',true);return}
  try{const stream=await navigator.mediaDevices.getUserMedia({audio:true}),mime=MediaRecorder.isTypeSupported('audio/webm;codecs=opus')?'audio/webm;codecs=opus':'audio/webm',rec=new MediaRecorder(stream,{mimeType:mime}),chunks=[];state.recorder={recorder:rec,stream,chunks,button,input,status};rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};rec.onstop=()=>{stream.getTracks().forEach(t=>t.stop());const blob=new Blob(chunks,{type:rec.mimeType||'audio/webm'}),file=new File([blob],'vistara-note-'+Date.now()+'.webm',{type:blob.type}),dt=new DataTransfer();dt.items.add(file);input.files=dt.files;status.textContent='Audio pret · '+Math.ceil(blob.size/1024)+' Ko · en attente de transcription';button.setAttribute('aria-pressed','false');button.classList.remove('is-recording');button.setAttribute('aria-label','Démarrer l’enregistrement vocal');const recorderLabel=button.querySelector('[data-recorder-label]');if(recorderLabel)recorderLabel.textContent='Parler';else button.textContent='Reenregistrer';const preview=document.getElementById(input.id+'-preview');if(preview){preview.src=URL.createObjectURL(blob);preview.hidden=false}if(input.id==='assistant-audio')renderCopilotAttachments();$$('[data-action="voice-pause"],[data-action="voice-resume"],[data-action="voice-delete"]').forEach(x=>x.disabled=false)};rec.start();button.setAttribute('aria-pressed','true');button.classList.add('is-recording');button.setAttribute('aria-label','Arrêter l’enregistrement vocal');const recorderLabel=button.querySelector('[data-recorder-label]');if(recorderLabel)recorderLabel.textContent='Arrêter';else button.textContent='Arreter l enregistrement';status.textContent='Enregistrement en cours'}catch(err){status.textContent='Microphone indisponible';notify('Microphone: '+err.message,true)}
}
function canonicalPage(page){
  if(page==='live'||page==='new'){state.inspectionMode=page;return'inspect'}
  if(page==='learning')return'models';
  return PAGE_INFO[page]?page:'overview'
}
async function renderInspect(){
  const tabs='<div class="inspection-tabs"><button class="btn '+(state.inspectionMode==='live'?'':'secondary')+'" data-action="inspection-mode" data-mode="live">Camera en direct</button><button class="btn '+(state.inspectionMode==='new'?'':'secondary')+'" data-action="inspection-mode" data-mode="new">Importer image et audio</button></div>';
  return tabs+await (state.inspectionMode==='live'?renderLive():renderNew())
}
async function renderPage(page){
  page=canonicalPage(page);if(state.page==='inspect'&&page!=='inspect')stopCamera();disposeAnalyticsCharts();state.page=page;
  $$('.nav-link').forEach(n=>{const active=n.dataset.pageLink===page;n.classList.toggle('active',active);if(active)n.setAttribute('aria-current','page');else n.removeAttribute('aria-current')});
  $('#page-title').textContent=PAGE_INFO[page].title;$('#crumb-label').textContent=PAGE_INFO[page].title.toLocaleUpperCase('fr-FR');
  const root=$('#content');root.classList.remove('page-enter');void root.offsetWidth;root.classList.add('page-enter');root.innerHTML=loadingState();
  const renderers={overview:renderOverview,inspect:renderInspect,history:renderHistory,equipment:renderEquipment,assistant:renderAssistant,models:renderModels,corrections:renderLearning,documents:renderDocuments,analytics:renderAnalytics,alerts:renderAlerts,reports:renderReports,observability:renderObservability,orchestration:renderOrchestration,bi:renderBI,settings:renderSettings};
  try{root.innerHTML=await renderers[page]();if(page==='analytics'){mountAnalyticsCharts(state.overview);loadRecurrences()}if(page==='overview')mountOverviewCharts();if(page==='inspect'&&state.inspectionMode==='live')listCameras();animateCounters()}catch(err){root.innerHTML='<section class="panel">'+emptyState('Chargement impossible',err.message,'overview','Retour a la vue generale')+'</section>';notify(err.message,true)}
  $('#sidebar').classList.remove('open');$('#mobile-overlay').classList.remove('show')
}
async function loadRecurrences(){
  const node=$('#recurrence-list');if(!node)return;
  try{const r=await api('/analytics/recurrence');node.innerHTML=r.recurrences?.length?'<div class="event-list">'+r.recurrences.map(x=>'<div class="event"><strong>'+esc(x.equipment)+' · '+esc(x.defect_class)+'</strong><span>'+num(x.inspection_count)+' inspections · Recurrence descriptive</span></div>').join('')+'</div>':'<div class="empty"><h3>Aucune recurrence declaree</h3><p>'+esc(r.note||'Seuil minimal: deux inspections.')+'</p></div>'}catch(err){node.textContent=err.message}
}
function renderNav(){
  $('#nav').innerHTML=NAV_GROUPS.map(g=>'<div class="nav-group"><p class="nav-label">'+esc(g.label)+'</p>'+g.pages.map(k=>'<button class="nav-link '+(state.page===k?'active':'')+'" data-page-link="'+k+'" data-page="'+k+'">'+icon(PAGE_INFO[k].icon)+'<span>'+esc(PAGE_INFO[k].title)+'</span>'+(k==='alerts'&&state.alerts.length?'<span class="nav-count">'+num(state.alerts.length)+'</span>':'')+'</button>').join('')+'</div>').join('')
}
function renderSources(sources){
  if(!sources?.length)return'<div class="notice warning" style="margin-top:9px">'+icon('alert')+'Aucune source pertinente. Aucune procedure n est inventee.</div>';
  return'<h4 style="margin-top:10px">References retrouvees</h4>'+sources.map(s=>'<button type="button" class="source source-link" data-action="document-source" data-document="'+esc(s.document_id||'')+'" data-chunk="'+esc(s.chunk_id||'')+'"><strong>'+esc(s.document||s.nom||('Document #'+(s.document_id||'?')) )+'</strong><div>'+esc(s.page?'Page '+s.page:'')+' '+esc(s.section||'')+'</div><p>'+esc(s.passage||s.texte||s.content||s.text||'')+'</p><small>Ouvrir la reference</small></button>').join('')
}
function renderSourcePassage(passage){
  return esc(passage||'').replace(/https:\/\/www\.osha\.gov\/laws-regs\/regulations\/standardnumber\/1910\/1910\.(?:212|147)/g,url=>'<a href="'+url+'" target="_blank" rel="noopener noreferrer">'+url+'</a>')
}
function drawInspectionBoxes(data,canvas){
  const ctx=canvas.getContext('2d');ctx.clearRect(0,0,canvas.width,canvas.height);
  const requested=data.detections?.fusion?.question_image?.detections;
  (Array.isArray(requested)?requested:(data.detections?.results||{}).defauts||[]).forEach(d=>{if(!d.boite)return;const b=d.boite;ctx.strokeStyle='#A64D3C';ctx.lineWidth=Math.max(3,canvas.width/400);ctx.strokeRect(b[0],b[1],b[2]-b[0],b[3]-b[1]);ctx.fillStyle='#fffaf2';ctx.font='bold '+Math.max(16,canvas.width/45)+'px system-ui';ctx.fillText(d.classe+' '+(Number(d.confiance)*100).toFixed(1)+'%',b[0],Math.max(22,b[1]-6))})
}
function renderCorrectionList(){
  const root=$('#correction-list'),rows=state.currentInspection?.detections?.results?.defauts||[];
  if(!root)return;
  root.innerHTML=rows.map((d,i)=>'<div class="toolbar" style="justify-content:space-between;padding:6px;border-bottom:1px solid var(--line)"><button class="btn '+(state.selectedDetection===i?'accent':'secondary')+'" data-action="correction-select" data-index="'+i+'">'+esc(d.classe)+' · '+esc(JSON.stringify(d.boite||[]))+'</button><button class="btn secondary" data-action="correction-class" data-index="'+i+'">Changer classe</button><button class="btn danger" data-action="correction-delete" data-index="'+i+'">Supprimer</button></div>').join('')||'<p class="muted small">Aucune detection existante. Dessinez une boite manquante.</p>';
  const canvas=$('#detail-canvas'),visible=rows.filter((_,i)=>!state.removedDetections.has(i));
  if(canvas)drawInspectionBoxes({detections:{results:{defauts:[...visible,...state.correctionBoxes]}}},canvas);
  $('#annotation-count').textContent=state.correctionBoxes.length+' boite(s) ajoutee(s), '+state.removedDetections.size+' suppression(s)';
  const save=$('[data-action="save-annotation"]');if(save)save.disabled=state.correctionBoxes.length===0&&state.removedDetections.size===0;
}
function layoutInspectionCanvas(){
  const img=$('#detail-image'),canvas=$('#detail-canvas');if(!img?.naturalWidth||!canvas)return;
  const stage=img.parentElement,maxWidth=stage.parentElement.clientWidth,scale=Math.min(maxWidth/img.naturalWidth,540/img.naturalHeight,1);
  stage.style.width=Math.round(img.naturalWidth*scale)+'px';stage.style.maxWidth='100%';stage.style.minHeight='0';
  canvas.width=img.naturalWidth;canvas.height=img.naturalHeight;if($('#correction-list'))renderCorrectionList();else drawInspectionBoxes(state.currentInspection,canvas)
}
async function showInspection(id){
  const [detail,events]=await Promise.all([api('/inspections/'+id),api('/inspections/'+id+'/events')]);state.currentInspection=detail;state.currentReportId=detail.report_id||null;let report=null;
  const voiceCommand=detail.detections?.fusion?.commande_vocale_executeur;state.commandResult={inspectionId:detail.id,transcription:detail.transcript,command:voiceCommand};
  if(detail.report_id){try{report=await api('/inspections/'+id+'/report')}catch{}}
  state.correctionBoxes=[];state.removedDetections=new Set();state.selectedDetection=null;$('#modal-title').textContent='Inspection #'+id;
  const det=detail.detections||{},decision=detail.decision||det.decision||{},summary=[['Statut',detail.status],['Provenance',detail.provenance||'non_verifiee'],...(det.dataset_source?[['Source',det.dataset_source.label]]:[]),['Equipement',detail.equipment||'Non renseigne'],['Detecteur',det.detector||'—'],['Decision',decision.statut||'—'],['Anomalie',decision.anomalie_observee===true?'Observee':decision.anomalie_observee===false?'Non observee':'Inconnue']];
  $('#modal-body').innerHTML='<div class="toolbar">'+summary.map(x=>badge(esc(x[0])+': '+esc(x[1]),x[0]==='Provenance'&&detail.provenance==='reelle'?'ok':'neutral')).join('')+'</div>'+
    '<div class="modal-grid" style="margin-top:14px"><section class="panel"><h3>Image et detections</h3><div class="image-stage" style="margin-top:9px"><img id="detail-image" src="/inspections/'+esc(id)+'/image" alt="Image de inspection"><canvas id="detail-canvas"></canvas></div><div class="toolbar" style="margin-top:8px"><button class="btn secondary" data-action="annotation-toggle">Dessiner une boite manquante</button><button class="btn" data-action="save-annotation" disabled>Enregistrer correction</button><span class="muted small" id="annotation-count">Aucune correction</span></div><div id="correction-list" aria-label="Detections corrigeables"></div><div id="heatmap-block"></div><h4 style="margin-top:12px">Decision detaillee</h4><pre>'+esc(JSON.stringify(decision,null,2))+'</pre></section>'+
    '<aside class="stack"><section class="panel"><h3>Rapport et validation</h3><div>'+(voiceCommand?'<div class="notice warning">Commande vocale: '+esc(voiceCommand.action)+' · '+esc(voiceCommand.classe||'classe non determinée')+' · '+esc(voiceCommand.zone||'zone non precisee')+'. '+esc(voiceCommand.raison||'')+'</div>'+(voiceCommand.supportee&&voiceCommand.action==='detecter'&&voiceCommand.zone!=='pres_de_soudure'&&!detail.detections?.voice_command_result?'<button type="button" class="btn accent" data-action="confirm-voice-command" style="margin:8px 0">Confirmer et lancer YOLO11</button>':''):'')+(report?'<p class="muted small">Rapport #'+esc(report.report_id)+' · '+esc(report.validation?.statut||'draft')+'</p><p>'+esc(report.recommandation?.texte||report.decision?.recommandation?.texte||'')+'</p><p class="muted small">'+esc(report.decision?.limites_confiance||'')+'</p>'+renderSources(report.documents_rag?.sources||report.decision?.recherche_documentaire?.sources||[])+(report.validation?.statut==='validated'?badge('Rapport valide','ok'):'<form id="review-form" style="margin-top:9px"><div class="field"><label for="reviewer-name">Nom du technicien</label><input id="reviewer-name" name="technicien" required maxlength="100"></div><div class="field" style="margin-top:7px"><label for="review-comment">Commentaire</label><textarea id="review-comment" name="commentaire" maxlength="4000"></textarea></div><button class="btn accent" type="submit">Valider le rapport</button></form>'):'<p class="muted small">Aucun rapport disponible.</p>')+'</div></section>'+
    '<section class="panel"><div class="panel-head"><div><h3>Chronologie</h3><p>'+num(events.events?.length||0)+' evenement(s)</p></div></div><div class="event-list">'+(events.events?.length?events.events.map(e=>'<div class="event"><strong>'+esc(e.type)+'</strong><span>'+esc(dateFmt(e.at))+(e.duration_ms!=null?' · '+esc(e.duration_ms)+' ms':'')+'</span></div>').join(''):'<p class="muted small">Aucun evenement.</p>')+'</div></section></aside></div>'+
    '<section class="panel" style="margin-top:13px"><h3>Resultats multimodaux</h3><p class="muted small">Scores bruts et decision du backend; aucune probabilite de gravite n est deduite.</p><pre>'+esc(JSON.stringify({detections:det,transcript:detail.transcript,decision:decision},null,2))+'</pre></section>';
  if(det.anomaly_map_path){$('#heatmap-block').innerHTML='<section class="panel" style="margin-top:10px"><div class="toolbar-right"><h4>Heatmap PatchCore</h4>'+badge('Issue du resultat','neutral')+'</div><label class="field small" style="margin-top:7px">Opacite<input id="heat-opacity" type="range" min="10" max="100" value="65"></label><img id="heat-img" src="/inspections/'+esc(id)+'/heatmap" alt="Heatmap PatchCore" style="width:100%;max-height:230px;object-fit:contain;opacity:.65"></section>';$('#heat-opacity').oninput=e=>$('#heat-img').style.opacity=Number(e.target.value)/100}
  const img=$('#detail-image');img.onload=layoutInspectionCanvas;if(img.complete&&img.naturalWidth)layoutInspectionCanvas();renderCorrectionList()
  $('#modal').showModal()
}
function renderEquipmentDetail(name){
  const items=state.inspections.filter(i=>i.equipment===name);$('#modal-title').textContent='Equipement · '+name;
  $('#modal-body').innerHTML='<div class="notice warning">'+icon('alert')+'Le projet n a pas de table Equipement dediee; cette fiche est derivee des contextes d inspection.</div><div class="grid three" style="margin-top:12px">'+metric('Inspections',num(items.length),'Tous statuts','list')+metric('Anomalies declarees',num(items.filter(i=>i.provenance==='reelle'&&(i.defects||[]).length).length),'Provenance declaree','alert')+metric('Derniere inspection',esc(dateFmt(items[0]?.created_at)),'Historique','clock')+'</div><section class="panel" style="margin-top:12px"><h3>Dossiers associes</h3><div class="table-wrap"><table><thead><tr><th>ID</th><th>Date</th><th>Statut</th><th>Provenance</th><th>Anomalies</th><th></th></tr></thead><tbody>'+items.map(i=>'<tr><td>#'+esc(i.id)+'</td><td>'+esc(dateFmt(i.created_at))+'</td><td>'+badgeForStatus(i.status)+'</td><td>'+provenanceBadge(i)+'</td><td>'+esc((i.defects||[]).join(', ')||'—')+'</td><td><button class="btn secondary" data-action="open-inspection" data-id="'+esc(i.id)+'">Consulter</button></td></tr>').join('')+'</tbody></table></div></section>';$('#modal').showModal()
}
async function renderAssistantContext(id){
  if(!id)return;const d=await api('/inspections/'+id),node=$('#assistant-context-summary');
  if(node)node.innerHTML='<span>'+esc(d.equipment||'Inspection #'+id)+'</span> ? '+badge(d.decision?.statut||d.status||'en attente','neutral')+' <button class="copilot-context-open" type="button" data-action="open-inspection" data-id="'+esc(id)+'">Ouvrir le rapport</button>'
}
function renderCopilotAttachments(){
  const root=$('#assistant-attachments');if(!root)return;root.replaceChildren();
  for(const id of ['assistant-image','assistant-audio']){const file=$('#'+id)?.files?.[0];if(!file)continue;const chip=document.createElement('span');chip.className='copilot-file-chip';chip.textContent=(id==='assistant-image'?'Image · ':'Audio · ')+file.name+' · '+num(file.size)+' octets';root.append(chip)}
  if(root.childElementCount){const clear=document.createElement('button');clear.type='button';clear.className='copilot-clear-files';clear.dataset.action='clear-assistant-files';clear.textContent='Retirer';clear.setAttribute('aria-label','Retirer les pièces jointes');root.append(clear)}
}
function copilotInspectionMessage(result,imageName,audioName){
  const defects=result.detections?.results?.defauts||[],patch=result.detections?.detector==='PatchCore';
  const visual=patch?'<p><strong>PatchCore - score brut :</strong> '+esc(result.detections.image_score??'indisponible')+' | seuil '+esc(result.detections.threshold??'indisponible')+'</p>':'<p><strong>YOLO11 detections :</strong> '+(defects.length?defects.map(d=>esc(d.classe)+' | score brut '+esc(d.confiance??'indisponible')+' | boite '+esc(JSON.stringify(d.boite||[]))).join('<br>'):'aucune detection retournee')+'</p>';
  const voice=result.voice?'<p><strong>Transcription :</strong> '+esc(result.voice.statut==='indisponible'?result.voice.detail:(result.transcript||'Transcription vide.'))+'</p>':'<p class="muted small">Aucun audio envoye.</p>';
  return'<article class="copilot-result"><div class="copilot-result-head"><strong>Inspection #'+esc(result.id)+' | '+esc(result.decision?.statut||result.status)+'</strong><span>Rapport brouillon #'+esc(result.report_id||'')+'</span></div><div class="copilot-attachment">'+(imageName?'<span>'+icon('image')+esc(imageName)+'</span>':'')+(audioName?'<span>'+icon('mic')+esc(audioName)+'</span>':'')+'</div>'+visual+voice+'<p>'+esc(result.decision?.recommandation?.texte||'Resultat conserve; revue technicien requise.')+'</p>'+renderSources(result.rag?.sources||[])+'<div class="toolbar" style="margin-top:9px"><button class="btn secondary" data-action="open-inspection" data-id="'+esc(result.id)+'">Voir image, boites et rapport</button><button class="btn secondary" data-action="select-assistant-inspection" data-id="'+esc(result.id)+'">Poser une question</button></div><p class="muted small">'+esc(result.voice?.statut==='indisponible'?'Analyse visuelle terminee; faster-whisper est indisponible.':result.rag?.statut==='erreur'?'La recherche documentaire a echoue; aucune procedure ne doit etre supposee.':'Rapport brouillon persiste; validation humaine requise.')+'</p></article>'
}
async function submitCopilotInspection(form){
  const image=form.elements.image.files[0],audio=form.elements.audio.files[0],description=form.elements.description.value.trim(),node=$('#assistant-analysis-state'),button=form.querySelector('[type=submit]');
  if(!image){notify('Selectionnez une photographie.',true);return}
  const text=[form.elements.equipment_name.value.trim(),description].filter(Boolean).join(' - ')||image.name;
  const userHtml='<div class="chat-msg user"><strong>Nouvelle inspection</strong><br>'+esc(text)+'</div>';
  state.conversation.push({html:userHtml});$('#assistant-chat').insertAdjacentHTML('beforeend',userHtml+'<div class="chat-msg assistant" data-copilot-pending="true">Reception, inference et recherche documentaire en cours...</div>');$('#assistant-chat').scrollTop=$('#assistant-chat').scrollHeight;
  const payload=new FormData(form);if(!audio)payload.delete('audio');button.disabled=true;node.innerHTML='<p class="muted small">Traitement backend en cours.</p>';
  try{
    const result=await api('/inspections',{method:'POST',body:payload});
    const answer='<div class="chat-msg assistant">'+copilotInspectionMessage(result,image.name,audio?.name)+'</div>';
    state.conversation.push({html:answer});$('#assistant-chat [data-copilot-pending]')?.remove();$('#assistant-chat').insertAdjacentHTML('beforeend',answer);
    const select=$('#assistant-inspection');select.insertAdjacentHTML('beforeend','<option value="'+esc(result.id)+'">#'+esc(result.id)+' ? Nouvelle inspection</option>');select.value=String(result.id);await renderAssistantContext(result.id);
    form.reset();$('#assistant-attachments').replaceChildren();$('#assistant-audio-preview').hidden=true;$('#assistant-record-status').textContent='Enregistrer';await loadBase(true)
  }catch(error){
    $('#assistant-chat [data-copilot-pending]')?.remove();state.conversation.pop();
    const category=error.status===401?'Session absente ou expiree; le backend refuse cette requete.':error.status===413?'Le fichier depasse la limite backend.':error.status===422?'Le backend a rejete les champs ou le format du media.':error.status===503?'Un service requis (modele, embeddings ou base) est indisponible.':error.status?'Reponse backend HTTP '+error.status+'.':'Backend inaccessible ou requete interrompue.';
    node.innerHTML='<div class="copilot-inline-state warning"><strong>'+esc(category)+'</strong><br>'+esc(error.message)+'</div>'
  }finally{button.disabled=false;$('#assistant-chat').scrollTop=$('#assistant-chat').scrollHeight}
}
async function submitCopilotTranscription(form){
  const file=form.elements.audio.files[0],log=$('#assistant-chat'),user='<div class="chat-msg user">Transcrire le fichier audio | '+esc(file.name)+'</div>',button=form.querySelector('[type=submit]');
  state.conversation.push({html:user});log.insertAdjacentHTML('beforeend',user+'<div class="chat-msg assistant" data-copilot-pending="true">Transcription locale en cours...</div>');button.disabled=true;
  try{const payload=new FormData();payload.append('audio',file,file.name);const result=await api('/transcriptions',{method:'POST',body:payload});const html='<div class="chat-msg assistant"><strong>Transcription | '+esc(result.statut||'terminee')+'</strong><p>'+esc(result.texte||'Aucune parole transcrite.')+'</p>'+(result.incertitudes?.length?'<p class="muted small">Incertitudes : '+esc(result.incertitudes.join(', '))+'</p>':'')+'<p class="muted small">Cette transcription seule ne cree ni ne modifie une inspection. Joignez une image pour lancer le parcours multimodal persiste.</p></div>';state.conversation.push({html});log.querySelector('[data-copilot-pending]')?.remove();log.insertAdjacentHTML('beforeend',html);form.elements.audio.value='';$('#assistant-attachments').replaceChildren();$('#assistant-audio-preview').hidden=true;$('#assistant-record-status').textContent='Enregistrer'}
  catch(error){log.querySelector('[data-copilot-pending]')?.remove();state.conversation.pop();const message=error.status===503?'faster-whisper ou son modele local est indisponible.':error.status===400?'Le fichier audio est invalide.':error.status===413?'Le fichier depasse la limite de 25 Mio.':error.status===401?'Session absente ou expiree.':'Echec de la transcription.';notify(message+' '+error.message,true)}finally{button.disabled=false;log.scrollTop=log.scrollHeight}
}
async function askAssistant(form){
  const id=$('#assistant-inspection').value,q=$('#assistant-question').value.trim();if(!id){notify('Selectionnez une inspection pour poser une question.',true);return}
  const log=$('#assistant-chat'),questionHtml='<div class="chat-msg user">'+esc(q)+'</div>';state.conversation.push({html:questionHtml});log.insertAdjacentHTML('beforeend',questionHtml+'<div class="chat-msg assistant" data-pending="true">Recherche des faits et sources...</div>');form.querySelector('[type=submit]').disabled=true;log.scrollTop=log.scrollHeight;
  try{const a=await api('/assistant/inspections/'+id+'/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question:q})});log.querySelector('[data-pending]')?.remove();const html='<div class="chat-msg assistant"><strong>'+esc(a.status||'')+'</strong><br>'+esc(a.answer||a.message||'Aucune reponse documentee.')+renderSources(a.sources||[])+'</div>';state.conversation.push({html});log.insertAdjacentHTML('beforeend',html);form.elements.description.value=''}
  catch(err){log.querySelector('[data-pending]')?.remove();state.conversation.pop();const category=err.status===401?'Session requise ou expiree.':err.status===503?'Le service de recherche ou de generation est indisponible.':'Echec de la requete au backend.';notify(category+' '+err.message,true)}finally{form.querySelector('[type=submit]').disabled=false;log.scrollTop=log.scrollHeight}
}
function handleNavigation(page){const canonical=canonicalPage(page);if(location.hash==='#'+canonical)renderPage(canonical);else location.hash=canonical}
async function handleSubmit(event){
  const f=event.target;
  if(f.id==='assistant-composer'){
    event.preventDefault();
    if(f.elements.image.files.length)await submitCopilotInspection(f);
    else if(f.elements.audio.files.length)await submitCopilotTranscription(f);
    else if($('#assistant-inspection').value)await askAssistant(f);
    else notify('Joignez une image, joignez un audio ou selectionnez un dossier pour poser une question.',true)
  }
  if(f.id==='history-filter'){event.preventDefault();const d=new FormData(f);state.historyFilters={search:d.get('search'),status:d.get('status'),provenance:d.get('provenance'),since:d.get('since'),until:d.get('until'),includeArchived:d.get('include_archived')==='true'};state.selectedInspections.clear();state.pageNumber=1;await renderPage('history')}
  if(f.id==='inspection-wizard'){event.preventDefault();if(state.wizardStep!==3){notify('Terminez les etapes avant analyse.',true);return}await submitInspection(f)}
  if(f.id==='analytics-filter'){event.preventDefault();state.analyticsFilters={since:$('#analytics-since').value||null,until:$('#analytics-until').value||null,equipment:$('#analytics-equipment').value.trim()||null,defect:$('#analytics-defect').value.trim()||null};await refreshAnalyticsView()}if(f.id==='doc-search'){event.preventDefault();const target=$('#doc-search-result');target.innerHTML='<div class="skeleton" style="margin-top:10px"></div>';try{const r=await api('/documents/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:$('#doc-query').value,top_k:5})});target.innerHTML=renderSources(r.sources||[])+(r.message?'<p class="muted small">'+esc(r.message)+'</p>':'')}catch(err){target.innerHTML='<div class="notice warning">'+icon('alert')+esc(err.message)+'</div>'}}
  if(f.id==='document-upload'){event.preventDefault();const node=$('#doc-upload-state');node.innerHTML='<p class="muted small">Indexation locale...</p>';try{const r=await api('/documents',{method:'POST',body:new FormData(f)});node.innerHTML='<div class="notice">'+icon('check')+esc(r.nom)+' indexe ('+num(r.chunks)+' passages).</div>';f.reset();await loadBase(true);await renderPage('documents')}catch(err){node.innerHTML='<div class="notice warning">'+icon('alert')+esc(err.message)+'</div>'}}
  if(f.id==='assistant-form'){event.preventDefault();await askAssistant(f)}
  if(f.id==='review-form'){event.preventDefault();const id=state.currentInspection?.id,payload={statut:'validated',technicien:f.elements.technicien.value,commentaire:f.elements.commentaire.value||null};try{await api('/reports/'+state.currentReportId+'/review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});notify('Validation humaine enregistree.');await showInspection(id);await loadBase(true)}catch(err){notify(err.message,true)}}
}
function updateWizard(){
  $$('.step-content').forEach(x=>x.hidden=Number(x.dataset.wizardStep)!==state.wizardStep);
  $$('.wizard-step').forEach(x=>{const n=Number(x.dataset.wizardIndicator);x.classList.toggle('current',n===state.wizardStep);x.classList.toggle('done',n<state.wizardStep)});
  $('#wizard-progress').style.width=((state.wizardStep+1)*25)+'%';$('#wizard-step-label').textContent='Etape '+(state.wizardStep+1)+' sur 4';
  $('[data-action="wizard-back"]').disabled=state.wizardStep===0;$('[data-action="wizard-next"]').hidden=state.wizardStep===3;$('#wizard-submit').hidden=state.wizardStep!==3;
  if(state.wizardStep===3){const f=$('#inspection-wizard'),items=[['Equipement',f.elements.equipment_name.value||'Non renseigne'],['Piece',f.elements.piece_type.selectedOptions[0].textContent],['Image',f.elements.image.files[0]?.name||'Absente'],['Audio',f.elements.audio.files[0]?.name||'Sans note vocale'],['Provenance',f.elements.provenance.selectedOptions[0].textContent]];$('#wizard-summary').innerHTML=items.map(x=>'<div class="config-row"><span>'+esc(x[0])+'</span><strong>'+esc(x[1])+'</strong></div>').join('')}
}
function renderAlertTable(rows){
  if(!rows.length)return'<tr><td colspan="7" class="table-empty">Aucune alerte.</td></tr>';
  return rows.map(a=>'<tr><td>'+badge(a.kind==='multimodal_conflict'?'A verifier':'Revue',a.kind==='multimodal_conflict'?'warn':'neutral')+'</td><td>'+esc(a.kind)+'</td><td><button class="table-sort" data-action="open-inspection" data-id="'+esc(a.inspection_id||'')+'">#'+esc(a.inspection_id||'—')+'</button></td><td>'+esc(dateFmt(a.created_at))+'</td><td style="max-width:300px;white-space:normal">'+esc(a.message)+'</td><td>'+badgeForStatus(a.status)+'</td><td>'+(a.status==='open'?'<button class="btn secondary" data-action="ack-alert" data-id="'+esc(a.id)+'">Acquitter</button>':'')+'</td></tr>').join('')
}
document.addEventListener('click',async(event)=>{
  const suggestion=event.target.closest('.suggestion');if(suggestion){$('#assistant-question').value=suggestion.dataset.question;$('#assistant-question').focus();return}
  const anchor=event.target.closest('a[href^="#"]');if(anchor){const page=anchor.getAttribute('href').slice(1);if(PAGE_INFO[page]){event.preventDefault();handleNavigation(page)}}
  const page=event.target.closest('[data-page]');if(page&&!event.defaultPrevented){event.preventDefault();handleNavigation(page.dataset.page)}
  const b=event.target.closest('[data-action]');if(!b)return;const a=b.dataset.action;
  try{
    if(a==='toggle-menu'){$('#sidebar').classList.toggle('open');$('#mobile-overlay').classList.toggle('show')}
    if(a==='close-menu'){$('#sidebar').classList.remove('open');$('#mobile-overlay').classList.remove('show')}
    if(a==='close-modal')$('#modal').close();
    if(a==='refresh-page'){await loadBase(true);await renderPage(state.page);notify('Donnees actualisees depuis l API.')}
    if(a==='new-conversation'){state.conversation=[];await renderPage('assistant')}
    if(a==='attach-image')$('#assistant-image').click()
    if(a==='attach-audio')$('#assistant-audio').click()
    if(a==='focus-composer'){$('#assistant-question').focus();$('#assistant-question').scrollIntoView({behavior:'smooth',block:'center'})}
    if(a==='clear-assistant-files'){const form=$('#assistant-composer');form.elements.image.value='';form.elements.audio.value='';$('#assistant-attachments').replaceChildren();$('#assistant-audio-preview').hidden=true;$('#assistant-record-status').textContent='Enregistrer'}
    if(a==='select-assistant-inspection'){$('#assistant-inspection').value=b.dataset.id;await renderAssistantContext(b.dataset.id);$('#assistant-question').focus()}
    if(a==='navigate-new')handleNavigation('new');if(a==='navigate-models')handleNavigation('models');if(a==='navigate-analytics')handleNavigation('analytics');if(a==='navigate-history')handleNavigation('history');if(a==='navigate-alerts')handleNavigation('alerts');if(a==='navigate-learning')handleNavigation('corrections');
    if(a==='inspection-mode'){if(state.inspectionMode!==b.dataset.mode)stopCamera();state.inspectionMode=b.dataset.mode;handleNavigation('inspect')}
    if(a==='select-page'){state.historyVisibleIds?.forEach(id=>state.selectedInspections.add(id));await renderPage('history')}
    if(a==='archive-selected'){const ids=[...state.selectedInspections].sort((x,y)=>x-y);if(!ids.length)return;const archive=b.dataset.archive==='true',verb=archive?'archiver':'restaurer';if(!confirm('Confirmer: '+verb+' '+ids.length+' inspection(s) '+ids.join(', ')+' ? Les donnees sources seront conservees.'))return;const result=await api('/inspections/archive',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({inspection_ids:ids,archive})});state.selectedInspections.clear();notify(result.message);await loadBase(true);await renderPage('history')}
    if(a==='gallery-search'){await loadGallery(0);$('#gallery-grid').innerHTML=renderGallery();$('#gallery-count').textContent=num(state.galleryCount)+' image(s) correspondante(s)'}
    if(a==='gallery-use'){await useGalleryImage(b.dataset.path,b.dataset.name);notify('Image de dataset ajoutee comme demonstration.')}
    if(a==='gallery-prev'){await loadGallery(Math.max(0,state.galleryOffset-24));$('#gallery-grid').innerHTML=renderGallery();$('#gallery-count').textContent=num(state.galleryCount)+' image(s) correspondante(s)'}
    if(a==='gallery-next'){await loadGallery(state.galleryOffset+24);$('#gallery-grid').innerHTML=renderGallery();$('#gallery-count').textContent=num(state.galleryCount)+' image(s) correspondante(s)'}
    if(a==='voice-pause'&&state.recorder?.recorder.state==='recording'){state.recorder.recorder.pause();state.recorder.status.textContent='Enregistrement en pause';b.disabled=true;$$('[data-action="voice-resume"]').forEach(x=>x.disabled=false)}
    if(a==='voice-resume'&&state.recorder?.recorder.state==='paused'){state.recorder.recorder.resume();state.recorder.status.textContent='Enregistrement en cours';b.disabled=true;$$('[data-action="voice-pause"]').forEach(x=>x.disabled=false)}
    if(a==='voice-delete'){const input=$('#'+b.dataset.input),preview=$('#'+input.id+'-preview'),transfer=new DataTransfer();input.files=transfer.files;if(preview){preview.pause();preview.removeAttribute('src');preview.hidden=true}const status=$('#'+(b.dataset.status||'new-record-status'));if(status)status.textContent='Audio supprime; aucun envoi effectue';$$('[data-action="voice-delete"],[data-action="voice-pause"],[data-action="voice-resume"]').forEach(x=>x.disabled=true)}
    if(a==='voice-parse-test'){const phrase=$('#voice-test-phrase').value.trim();if(!phrase){notify('Saisissez une phrase a tester.',true);return}const result=await api('/voice/commands/parse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({transcription:phrase})});$('#voice-test-result').innerHTML='<div class="notice '+(result.commande.supportee?'':'warning')+'">'+esc(result.commande.action)+' · '+esc(result.commande.classe||'aucune classe')+' · '+esc(result.commande.zone||'aucune zone')+'<br>'+esc(result.commande.raison)+'<br><small>'+esc(result.note)+'</small></div>'}
    if(a==='voice-example'){$('#voice-test-phrase').value=b.dataset.phrase;$('#voice-test-result').innerHTML=''}
    if(a==='confirm-voice-command'){if(!state.commandResult?.transcription)return;b.disabled=true;const result=await api('/inspections/'+state.commandResult.inspectionId+'/voice-command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({transcription:state.commandResult.transcription,confirmer:true})});notify(result.statut==='execute'||result.statut==='deja_executee'?result.message||'Commande vocale executee par YOLO11.':result.message||result.statut,result.statut!=='execute'&&result.statut!=='deja_executee');await loadBase(true);await showInspection(state.commandResult.inspectionId)}
    if(a==='open-inspection')await showInspection(b.dataset.id);if(a==='open-equipment')renderEquipmentDetail(b.dataset.equipment);
    if(a==='document-source'){const result=await api('/documents/'+b.dataset.document+'/chunks/'+b.dataset.chunk);$('#modal-title').textContent=result.document||'Reference documentaire';$('#modal-body').innerHTML='<section class="panel"><p>'+esc(result.section||'')+'</p><p>'+esc(result.page?'Page '+result.page:'')+'</p><blockquote>'+renderSourcePassage(result.passage)+'</blockquote><p class="muted small">Source exacte conservee dans le corpus local.</p></section>';$('#modal').showModal()}
    if(a==='page-prev'){state.pageNumber=Math.max(1,state.pageNumber-1);await renderPage('history')}if(a==='page-next'){state.pageNumber++;await renderPage('history')}
    if(a==='sort'){const k=b.dataset.sort;state.sort={key:k,dir:state.sort.key===k?-state.sort.dir:1};await renderPage('history')}
    if(a==='download-csv')location.href='/analytics/export.csv';
    if(a==='refresh-models'){await loadBase(true);await renderPage('models');notify('Statuts relus.')}
    if(a==='focus-doc-search'){handleNavigation('documents');setTimeout(()=>$('#doc-query')?.focus(),120)}
    if(a==='deactivate-document'){if(!confirm('Desactiver ce document pour les prochaines recherches ?'))return;await api('/documents/'+b.dataset.id,{method:'DELETE'});notify('Document desactive.');await renderPage('documents')}
    if(a==='filter-alerts'){const s=$('#alert-status').value,q=$('#alert-search').value.toLowerCase(),rows=state.allAlerts.filter(x=>(!s||x.status===s)&&(!q||[x.kind,x.message,x.inspection_id].join(' ').toLowerCase().includes(q)));$('#alert-rows').innerHTML=renderAlertTable(rows)}
    if(a==='ack-alert'){const who=prompt('Nom du technicien qui acquitte cette alerte:');if(!who?.trim())return;const f=new FormData();f.append('technicien',who.trim());await api('/alerts/'+b.dataset.id+'/acknowledge',{method:'POST',body:f});notify('Alerte acquittee.');await loadBase(true);await renderPage('alerts')}
    if(a==='camera-start')await startCamera();if(a==='camera-stop')stopCamera();
    if(a==='camera-pause'){state.paused=!state.paused;b.textContent=state.paused?'Reprendre':'Pause';$('#live-status-text').textContent=state.paused?'En pause':'Analyse en cours'}
    if(a==='camera-capture')await captureLive();if(a==='record-audio')await toggleRecorder(b);
    if(a==='wizard-next'){if(state.wizardStep===1&&!$('#new-image').files.length){notify('Selectionnez une image avant de continuer.',true);return}if(state.wizardStep<3){state.wizardStep++;updateWizard()}}
    if(a==='wizard-back'&&state.wizardStep>0){state.wizardStep--;updateWizard()}
    if(a==='clear-analytics'){state.analyticsFilters={since:null,until:null,equipment:null,defect:null};$('#analytics-filter').reset();await refreshAnalyticsView()}
    if(a==='clear-cross-filters'){state.analyticsFilters={since:null,until:null,equipment:null,defect:null};await refreshAnalyticsView()}
    if(a==='service-detail'){const x=state.services?.components?.[b.dataset.service]||{};$('#modal-title').textContent='Composant IA · '+b.dataset.service;$('#modal-body').innerHTML='<div class="config-list">'+Object.entries(x).map(([k,v])=>'<div class="config-row"><span>'+esc(k)+'</span><strong>'+esc(typeof v==='object'?JSON.stringify(v):v)+'</strong></div>').join('')+'</div><p class="muted small">Aucune mesure non exposee par le backend n est affichee.</p>';$('#modal').showModal()}
    if(a==='annotation-toggle'){state.annotationMode=!state.annotationMode;$('#detail-canvas').style.cursor=state.annotationMode?'crosshair':'default';b.textContent=state.annotationMode?'Terminer le dessin':'Dessiner une correction'}
    if(a==='correction-select'){state.selectedDetection=Number(b.dataset.index);renderCorrectionList()}
    if(a==='correction-delete'){state.removedDetections.add(Number(b.dataset.index));renderCorrectionList()}
    if(a==='correction-class'){const index=Number(b.dataset.index),d=state.currentInspection?.detections?.results?.defauts?.[index];if(!d)return;const classe=prompt('Nouvelle classe:',d.classe);if(!classe?.trim())return;state.removedDetections.add(index);state.correctionBoxes.push({classe:classe.trim(),boite:d.boite});renderCorrectionList()}
    if(a==='save-annotation'){const who=prompt('Nom du technicien qui confirme cette correction:');if(!who?.trim())return;const result=await api('/inspections/'+state.currentInspection.id+'/corrections',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({technicien:who.trim(),boites_ajoutees_ou_corrigees:state.correctionBoxes,detections_supprimees:[...state.removedDetections]})});notify(result.corrections_enregistrees+' correction(s) en file de revue.');$('#modal').close();handleNavigation('learning')}
  }catch(err){notify(err.message,true)}
});
document.addEventListener('submit',handleSubmit);
document.addEventListener('change',event=>{
  if(event.target.id==='assistant-inspection')renderAssistantContext(event.target.value).catch(err=>notify(err.message,true));
  if(event.target.matches('[data-include-neu-det]')){state.includeNeuDemo=event.target.checked;loadBase(true).then(()=>renderPage(state.page)).catch(err=>notify(err.message,true))}
  if(event.target.id==='assistant-image')renderCopilotAttachments();
  if(event.target.id==='new-image'){const f=event.target.files[0],root=$('#image-preview');if(!f||!root)return;state.selectedImageSource='operateur';$('#image-source').value='operateur';root.innerHTML='<img alt="Apercu" style="display:block;max-width:100%;max-height:230px;margin-top:9px;border-radius:10px"><span class="muted small">'+esc(f.name)+' · '+num(f.size)+' octets · fichier operateur</span>';root.querySelector('img').src=URL.createObjectURL(f)}
  if(['new-audio','live-audio','assistant-audio'].includes(event.target.id)){const f=event.target.files[0],preview=$('#'+event.target.id+'-preview'),status=$(event.target.id==='new-audio'?'#new-record-status':event.target.id==='live-audio'?'#live-record-status':'#assistant-record-status');if(!f)return;if(preview){preview.src=URL.createObjectURL(f);preview.hidden=false}if(status)status.textContent='Audio pret · '+num(f.size)+' octets · en attente de transcription';$$('[data-action="voice-delete"][data-input="'+event.target.id+'"]').forEach(x=>x.disabled=false);if(event.target.id==='assistant-audio')renderCopilotAttachments()}
  if(event.target.matches('[data-inspection-select]')){const id=Number(event.target.dataset.inspectionSelect);if(event.target.checked)state.selectedInspections.add(id);else state.selectedInspections.delete(id);renderPage('history')}
  if(event.target.matches('[data-action="select-page-checkbox"]')){if(event.target.checked)state.historyVisibleIds?.forEach(id=>state.selectedInspections.add(id));else state.historyVisibleIds?.forEach(id=>state.selectedInspections.delete(id));renderPage('history')}
});
document.addEventListener('pointerdown',event=>{
  const canvas=event.target.closest('#detail-canvas');if(!canvas||!state.annotationMode)return;const r=canvas.getBoundingClientRect();state.annotationStart={x:(event.clientX-r.left)*canvas.width/r.width,y:(event.clientY-r.top)*canvas.height/r.height};canvas.setPointerCapture(event.pointerId)
});
document.addEventListener('pointerup',event=>{
  const canvas=event.target.closest('#detail-canvas');if(!canvas||!state.annotationStart)return;const r=canvas.getBoundingClientRect(),x=(event.clientX-r.left)*canvas.width/r.width,y=(event.clientY-r.top)*canvas.height/r.height,b=[Math.min(state.annotationStart.x,x),Math.min(state.annotationStart.y,y),Math.max(state.annotationStart.x,x),Math.max(state.annotationStart.y,y)].map(Math.round);state.annotationStart=null;if(b[2]-b[0]<3||b[3]-b[1]<3)return;
  const label=prompt('Classe du defaut corrige:');if(!label?.trim())return;state.correctionBoxes.push({classe:label.trim(),boite:b});renderCorrectionList()
});
$('#modal').addEventListener('close',()=>{state.annotationMode=false;state.correctionBoxes=[];state.currentReportId=null});
function updateClock(){const now=new Date();$('#date-now').textContent=new Intl.DateTimeFormat('fr-FR',{dateStyle:'full'}).format(now);$('#time-now').textContent=new Intl.DateTimeFormat('fr-FR',{timeStyle:'medium'}).format(now)}
updateClock();setInterval(updateClock,1000);window.addEventListener('hashchange',()=>renderPage(location.hash.slice(1)||'assistant'));window.addEventListener('keydown',e=>{if(e.key==='Escape'){$('#sidebar').classList.remove('open');$('#mobile-overlay').classList.remove('show')}});window.addEventListener('beforeunload',stopCamera);
window.addEventListener('resize',()=>{layoutInspectionCanvas();state.analyticsCharts.forEach(chart=>{try{chart.resize()}catch{}})});
loadBase(true).then(()=>renderPage(location.hash.slice(1)||'assistant')).catch(()=>renderPage('assistant'));
