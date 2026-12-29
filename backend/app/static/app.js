const PAGE_INFO={
  assistant:{title:'Copilote IA',group:'Copilote IA',icon:'spark'},
  overview:{title:'Vue de supervision',group:'Supervision',icon:'grid'},
  line:{title:'Ligne d’inspection',group:'Supervision',icon:'equipment'},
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
  {label:'Supervision',pages:['overview','line','inspect','history','equipment','alerts']},
  {label:'Analytique',pages:['analytics']},
  {label:'IA et MLOps',pages:['models','corrections','orchestration']},
  {label:'Performance',pages:['observability']},
  {label:'Connaissances et rapports',pages:['documents','reports']},
  {label:'Ressources',pages:['bi','settings']}
];
const state={page:'assistant',inspectionMode:'live',inspections:[],overview:null,services:null,alerts:[],allAlerts:[],documents:[],reports:[],gallery:[],selectedInspections:new Set(),selectedImageSource:'operateur',commandResult:null,pageNumber:1,sort:{key:'created_at',dir:-1},historyFilters:{},wizardStep:0,toastTimer:null,recorder:null,cameraStream:null,ws:null,liveTimer:null,lastFrame:null,captureCanvas:null,framePending:false,framesDropped:0,paused:false,annotationMode:false,annotationStart:null,annotationGesture:null,correctionBoxes:[],removedDetections:new Set(),selectedDetection:null,currentInspection:null,currentReportId:null,includeNeuDemo:false,analyticsFilters:{since:null,until:null,equipment:null,defect:null},analyticsCharts:[],apiState:'checking',conversation:[],line:{socket:null,session:null,paused:false,frames:0,verdicts:0,defects:0,trainingCount:0,objectId:null,mode:'idle',previousFrame:null}};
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
function refreshWizardGallery(){
  loadGallery().then(()=>{
    if(state.page!=='inspect'||state.inspectionMode!=='new'||!$('#gallery-grid'))return;
    $('#gallery-grid').innerHTML=renderGallery();$('#gallery-count').textContent=num(state.galleryCount)+' images de dataset';
    $('[data-action="gallery-prev"]').disabled=!state.galleryOffset;
    $('[data-action="gallery-next"]').disabled=(state.galleryOffset||0)+state.gallery.length>=(state.galleryCount||0)
  }).catch(error=>{
    const grid=$('#gallery-grid');if(state.page==='inspect'&&state.inspectionMode==='new'&&grid)grid.innerHTML='<div class="notice warning">Galerie de démonstration indisponible : '+esc(error.message)+'</div>'
  })
}
function renderGallery(){
  if(!state.gallery?.length)return'<div class="empty"><h3>Aucune image pour ce filtre</h3><p>Inventaire visible : MVTec AD, NEU-DET ou images YOLO presents dans data.</p></div>';
  return state.gallery.map(item=>{const u=new URLSearchParams({path:item.path});return'<article class="gallery-card"><img loading="lazy" src="/gallery/thumbnail?'+u.toString()+'" alt="Exemple '+esc(item.name)+'"><div><strong>'+esc(item.name)+'</strong><span>'+esc(item.dataset)+' · '+esc(item.category)+' · '+esc(item.image_type)+'</span>'+badge('Dataset demo','warn')+'<button type="button" class="btn secondary" data-action="gallery-use" data-path="'+esc(item.path)+'" data-name="'+esc(item.name)+'">Utiliser pour cette inspection</button></div></article>'}).join('')
}
async function useGalleryImage(path,name){
  const q=new URLSearchParams({path});const response=await fetch('/gallery/image?'+q);if(!response.ok)throw new Error('Cette image de dataset n est plus disponible.');
  const blob=await response.blob(),file=new File([blob],name,{type:blob.type||'image/jpeg'}),transfer=new DataTransfer();transfer.items.add(file);$('#new-image').files=transfer.files;
  state.selectedImageSource='dataset_demo';$('#image-source').value='dataset_demo';$('#history-image-choice').value='';
  const preview=$('#image-preview');preview.innerHTML='<img alt="Apercu dataset" style="display:block;max-width:100%;max-height:230px;margin-top:9px;border-radius:10px"><div class="notice warning" style="margin-top:8px">Image de demonstration issue d un dataset; provenance reelle interdite.</div><span class="muted small">'+esc(name)+' · JPEG reduit de galerie.</span>';preview.querySelector('img').src=URL.createObjectURL(blob)
}
function setWizardImage(file,source,label){
  if(!file)return false;const error=validateMediaFile(file,'image');if(error){$('#new-image').value='';$('#image-source').value='operateur';state.selectedImageSource='operateur';$('#image-preview').innerHTML='<div class="notice warning">'+esc(error)+'</div>';updateWizard();notify(error,true);return false}const transfer=new DataTransfer();transfer.items.add(file);$('#new-image').files=transfer.files;$('#image-source').value=source;state.selectedImageSource=source;
  const preview=$('#image-preview');preview.innerHTML='<img alt="Aperçu de l’image sélectionnée" style="display:block;max-width:100%;max-height:260px;margin-top:9px;border-radius:10px"><div class="muted small" style="margin-top:7px">'+esc(file.name)+' · '+num(file.size)+' octets · '+esc(label)+'</div>';preview.querySelector('img').src=URL.createObjectURL(file);updateWizard()
}
async function resumeInspectionImage(id){
  const response=await fetch('/inspections/'+encodeURIComponent(id)+'/image');if(!response.ok)throw new Error('Image de l’inspection précédente indisponible.');const blob=await response.blob(),file=new File([blob],'inspection-'+id+'.jpg',{type:blob.type||'image/jpeg'});setWizardImage(file,'inspection_history','image reprise de l’inspection #'+id)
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
  state.wizardStep=0;await loadBase();const defectClasses=new Set(['scratches','inclusion','patches','crazing','pitted_surface','rolled-in_scale']);const equipment=[...new Set([...state.inspections.map(i=>i.equipment).filter(x=>x&&!defectClasses.has(x.toLowerCase())), 'Tapis roulant'])];
  return pageHead('Nouvelle inspection','Parcours guide: contexte, image, voix, puis analyse et revue.')+
    '<div class="grid two"><form id="inspection-wizard" class="panel" enctype="multipart/form-data"><div class="wizard-steps">'+['Contexte','Image','Observation','Verification'].map((x,i)=>'<div class="wizard-step '+(i===0?'current':'')+'" data-wizard-indicator="'+i+'"><b>'+(i+1)+'</b>'+x+'</div>').join('')+'</div><div class="progress"><span id="wizard-progress" style="width:25%"></span></div>'+
    '<fieldset class="step-content" data-wizard-step="0"><legend>Contexte industriel</legend><div class="field"><label for="new-equipment">Equipement <span aria-hidden="true">*</span></label><input id="new-equipment" name="equipment_name" list="equipment-options" maxlength="200" placeholder="Pompe P-12"><datalist id="equipment-options">'+equipment.map(x=>'<option value="'+esc(x)+'"></option>').join('')+'</datalist></div><div class="field" style="margin-top:11px"><label for="new-piece">Type de piece inspectee <span aria-hidden="true">*</span></label><select id="new-piece" name="piece_type"><option value="surface_acier">Surface acier · YOLO11</option><option value="metal_nut">Ecrou metallique · PatchCore</option></select></div><div id="equipment-model-note" class="notice warning" style="margin-top:10px" hidden>Le tapis roulant est enregistré comme équipement, mais aucun modèle dédié n’est entraîné pour ses défauts. Choisissez uniquement un type de pièce compatible avec le modèle disponible; le résultat reste à vérifier par un technicien.</div><div class="field" style="margin-top:11px"><label for="new-provenance">Provenance de l image</label><select id="new-provenance" name="provenance"><option value="non_verifiee">Non vérifiée</option><option value="reelle">Inspection réelle déclarée</option><option value="demo">Démonstration</option><option value="test">Test</option></select><span class="muted small">Cette déclaration n’est pas authentifiée par un compte.</span></div><div class="field" style="margin-top:11px"><label for="new-description">Informations complémentaires</label><textarea id="new-description" name="description" maxlength="2000" placeholder="Ligne, lot, observation utile…"></textarea></div></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="1" hidden><legend>Choisir l image</legend><div class="grid three"><label class="panel image-choice"><strong>Prendre une photo</strong><span class="muted small">Ouvre la caméra de cet appareil.</span><input id="new-image-camera" type="file" accept="image/*" capture="environment"></label><label class="panel image-choice"><strong>Choisir une image</strong><span class="muted small">Depuis la bibliothèque de fichiers.</span><input id="new-image-library" type="file" accept="image/png,image/jpeg,image/webp,image/bmp"></label><div class="panel image-choice"><strong>Reprendre une inspection</strong><span class="muted small">Réutilise une image déjà enregistrée.</span><select id="history-image-choice"><option value="">Choisir une inspection récente</option>'+state.inspections.slice(0,30).map(i=>'<option value="'+esc(i.id)+'">#'+esc(i.id)+' · '+esc(i.equipment||'Équipement non renseigné')+' · '+esc(dateFmt(i.created_at))+'</option>').join('')+'</select></div></div><input id="new-image" name="image" type="file" accept="image/png,image/jpeg,image/webp,image/bmp" hidden><input id="image-source" type="hidden" name="image_source" value="operateur"><div id="image-preview" class="panel" style="margin-top:12px"><span class="muted">Aucune image sélectionnée.</span></div><p class="muted small">Les images de dataset sont identifiées comme démonstrations et restent distinctes des inspections réelles.</p><details class="panel" style="margin-top:12px"><summary>Images d’entraînement et de démonstration</summary><p class="muted small">Cette galerie contient des exemples de dataset. Elle ne représente pas l’historique des inspections.</p><div class="toolbar"><input id="gallery-query" placeholder="Rechercher fichier, catégorie ou dataset"><button type="button" class="btn secondary" data-action="gallery-search">Rechercher</button></div><div class="gallery-grid" id="gallery-grid">'+renderGallery()+'</div><div class="toolbar-right" style="margin-top:9px"><span class="muted small" id="gallery-count">'+num(state.galleryCount||0)+' images de dataset</span><button type="button" class="btn secondary" data-action="gallery-prev" '+(!state.galleryOffset?'disabled':'')+'>Précédent</button><button type="button" class="btn secondary" data-action="gallery-next" '+((state.galleryOffset||0)+state.gallery.length>=(state.galleryCount||0)?'disabled':'')+'>Suivant</button></div></details></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="2" hidden><legend>Observation vocale</legend><div class="field"><label for="new-audio">Importer un enregistrement</label><input id="new-audio" name="audio" type="file" accept="audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg,audio/webm,audio/aac"></div><div class="toolbar"><button type="button" class="btn secondary" data-action="record-audio" data-input="new-audio" data-status="new-record-status">Enregistrer</button><button type="button" class="btn secondary" data-action="voice-pause" disabled>Pause</button><button type="button" class="btn secondary" data-action="voice-resume" disabled>Reprendre</button><button type="button" class="btn danger" data-action="voice-delete" data-input="new-audio" disabled>Supprimer l audio</button><span id="new-record-status" class="muted small">Aucun audio envoye</span></div><audio id="new-audio-preview" controls hidden style="width:100%;margin-top:9px"></audio><p class="muted small">La transcription et les commandes seront affichees apres reception reelle du fichier. Exemple de commande :</p><ul><li>« Cherche les rayures sur la partie gauche » — YOLO11, classe compatible, confirmation avant inférence.</li><li>« Cherche la corrosion près de la soudure » — refus: classe non supportee et soudure non localisee.</li></ul></fieldset>'+
    '<div class="panel" style="margin-top:12px"><h3>Tester une commande textuelle</h3><p class="muted small">Test du parseur seulement; aucune inference n est lancee.</p><textarea id="voice-test-phrase" maxlength="500" placeholder="Exemple: Cherche les rayures sur la partie gauche"></textarea><div class="toolbar" style="margin-top:7px"><button type="button" class="btn secondary" data-action="voice-example" data-phrase="Cherche les rayures sur la partie gauche">Charger un exemple</button><button type="button" class="btn secondary" data-action="voice-parse-test">Tester la phrase</button></div><div id="voice-test-result"></div></div></fieldset>'+
    '<fieldset class="step-content" data-wizard-step="3" hidden><legend>Vérification</legend><div id="wizard-summary" class="config-list"></div><div class="notice warning" style="margin-top:10px">'+icon('alert')+'L’analyse prépare un rapport brouillon. Le technicien doit relire et valider le rapport.</div></fieldset>'+
    '<div class="toolbar-right" style="margin-top:17px"><button type="button" class="btn secondary" data-action="wizard-back">Retour</button><span id="wizard-step-label" class="muted small">Etape 1 sur 4</span><button type="button" class="btn" data-action="wizard-next">Continuer '+icon('arrow')+'</button><button type="submit" class="btn accent" id="wizard-submit" hidden>Analyser l inspection</button></div><div id="new-result" style="margin-top:14px"></div></form>'+
    '<aside class="stack"><section class="panel"><div class="panel-head"><div><h3>Services disponibles</h3><p>Etat retourne par l API</p></div></div>'+serviceRows(state.services?.components||{})+'</section><section class="panel"><h3>Validation humaine</h3><p class="muted small">Les scores YOLO et PatchCore ne sont pas des probabilites de gravite. Examinez contradictions, incertitudes et sources avant toute action.</p></section></aside></div>'
}
const MEDIA_RULES={
  image:{extensions:new Set(['.jpg','.jpeg','.png','.webp','.bmp']),maxBytes:20*1024*1024,label:'image'},
  audio:{extensions:new Set(['.wav','.mp3','.m4a','.mp4','.flac','.ogg','.opus','.webm','.aac']),maxBytes:25*1024*1024,label:'audio'}
};
function validateMediaFile(file,kind){
  if(!file)return 'Choisissez un fichier '+MEDIA_RULES[kind].label+'.';
  const rule=MEDIA_RULES[kind],extension='.'+(file.name.split('.').pop()||'').toLowerCase();
  if(!rule.extensions.has(extension))return 'Format '+rule.label+' non pris en charge. Formats acceptés : '+[...rule.extensions].join(', ')+'.';
  if(!file.size)return 'Le fichier '+rule.label+' est vide.';
  if(file.size>rule.maxBytes)return 'Le fichier '+rule.label+' dépasse la limite de '+(rule.maxBytes/1024/1024)+' Mio.';
  return ''
}
function setAudioSelection(inputId){
  const input=$('#'+inputId),file=input?.files?.[0],isLive=inputId==='live-audio',status=$('#'+(isLive?'live-record-status':'new-record-status')),
    nameNode=$('#'+(isLive?'live-audio-file-name':'new-audio-file-name')),preview=$('#'+inputId+'-preview'),transcribe=$('[data-action="transcribe-audio"][data-input="'+inputId+'"]');
  if(!file){if(nameNode)nameNode.textContent='Aucun fichier sélectionné.';if(transcribe)transcribe.disabled=true;return false}
  const error=validateMediaFile(file,'audio');
  if(error){input.value='';if(nameNode)nameNode.textContent=error;if(status)status.textContent=error;if(preview){preview.pause?.();preview.removeAttribute('src');preview.hidden=true}if(transcribe)transcribe.disabled=true;notify(error,true);return false}
  if(nameNode)nameNode.textContent=file.name+' · '+num(file.size)+' octets';
  if(status)status.textContent='Fichier audio prêt · '+file.name;
  if(preview){if(preview.dataset.objectUrl)URL.revokeObjectURL(preview.dataset.objectUrl);preview.dataset.objectUrl=URL.createObjectURL(file);preview.src=preview.dataset.objectUrl;preview.hidden=false}
  if(transcribe)transcribe.disabled=false;
  $$('[data-action="voice-delete"][data-input="'+inputId+'"]').forEach(button=>button.disabled=false);
  return true
}
function mountWizardAudioActions(){
  const input=$('#new-audio');if(!input)return;
  input.hidden=true;input.accept='audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg,audio/webm,audio/aac,audio/opus';
  if(!$('#new-audio-file-name'))input.insertAdjacentHTML('beforebegin','<button type="button" class="btn secondary" data-action="choose-audio-file" data-input="new-audio">Choisir un fichier audio</button><span id="new-audio-file-name" class="muted small">Aucun fichier sélectionné.</span>');
  const toolbar=input.parentElement?.nextElementSibling;
  if(toolbar&&!toolbar.querySelector('[data-action="transcribe-audio"]'))toolbar.insertAdjacentHTML('beforeend','<button type="button" class="btn secondary" data-action="transcribe-audio" data-input="new-audio" data-result="new-audio-transcription" disabled>Transcrire l’audio seul</button>');
  const preview=$('#new-audio-preview');if(preview&&!$('#new-audio-transcription'))preview.insertAdjacentHTML('afterend','<div id="new-audio-transcription" class="media-result" aria-live="polite"></div>')
}
function renderLiveMediaActions(){
  return '<section class="grid two" style="margin-top:14px"><section class="panel"><h3>Analyser une image importée</h3><p class="muted small">Cette action envoie le fichier choisi au modèle. Elle ne remplace ni ne simule le flux caméra en direct.</p><button type="button" class="btn secondary" data-action="choose-live-image">Importer une image</button><input id="live-image" type="file" accept="image/png,image/jpeg,image/webp,image/bmp" hidden><div id="live-image-preview" class="media-preview" aria-live="polite"><span class="muted small">Aucune image sélectionnée.</span></div><button type="button" class="btn accent" data-action="analyze-live-image" disabled>Analyser l’image</button><div id="live-image-result" class="media-result" aria-live="polite"></div></section><section class="panel"><h3>Fichier audio</h3><p class="muted small">Transcrivez un audio seul ou joignez-le à une image importée.</p><button type="button" class="btn secondary" data-action="choose-audio-file" data-input="live-audio">Choisir un fichier audio</button><span id="live-audio-file-name" class="muted small" style="display:block;margin-top:8px">Aucun fichier sélectionné.</span><button type="button" class="btn secondary" style="margin-top:10px" data-action="transcribe-audio" data-input="live-audio" data-result="live-audio-result" disabled>Transcrire l’audio seul</button><div id="live-audio-result" class="media-result" aria-live="polite"></div></section></section>'
}
function setLiveImageSelection(input){
  const file=input.files?.[0],preview=$('#live-image-preview'),analyze=$('[data-action="analyze-live-image"]');
  if(!file){if(preview)preview.innerHTML='<span class="muted small">Aucune image sélectionnée.</span>';if(analyze)analyze.disabled=true;return false}
  const error=validateMediaFile(file,'image');
  if(error){input.value='';preview.innerHTML='<div class="notice warning">'+esc(error)+'</div>';analyze.disabled=true;notify(error,true);return false}
  if(preview.dataset.objectUrl)URL.revokeObjectURL(preview.dataset.objectUrl);
  preview.dataset.objectUrl=URL.createObjectURL(file);
  preview.innerHTML='<img alt="Aperçu de l’image importée" src="'+esc(preview.dataset.objectUrl)+'"><p class="muted small">'+esc(file.name)+' · '+num(file.size)+' octets</p>';
  analyze.disabled=false;$('#live-image-result').replaceChildren();return true
}
async function transcribeAudioInput(inputId,resultId,button){
  const input=$('#'+inputId),file=input?.files?.[0],resultNode=$('#'+resultId),error=validateMediaFile(file,'audio');
  if(error){if(resultNode)resultNode.innerHTML='<div class="notice warning">'+esc(error)+'</div>';notify(error,true);return}
  const original=button.textContent;button.disabled=true;button.textContent='Transcription en cours…';
  resultNode.innerHTML='<p class="muted small" role="status">Envoi au service de transcription…</p>';
  try{
    const payload=new FormData();payload.append('audio',file,file.name);
    const response=await api('/transcriptions',{method:'POST',body:payload});
    resultNode.innerHTML='<section class="notice"><strong>Résultat retourné par le backend</strong><p>'+esc(response.texte||'Le backend a retourné une transcription vide.')+'</p><p class="muted small">Statut : '+esc(response.statut||'non fourni')+(response.commande?.action?' · commande extraite : '+esc(response.commande.action):'')+'</p></section>'
  }catch(err){
    const detail=err.status===400?'Fichier audio invalide.':err.status===413?'Le fichier audio dépasse la limite du backend.':err.status===415?'Format audio refusé par le backend.':err.status===503?'Service de transcription ou modèle local indisponible.':err.status?'Erreur API HTTP '+err.status+'.':'Backend inaccessible.';
    resultNode.innerHTML='<div class="notice warning"><strong>'+esc(detail)+'</strong><br>'+esc(err.message)+'</div>'
  }finally{button.disabled=false;button.textContent=original}
}
function updateWizard(){
  $$('.step-content').forEach(x=>x.hidden=Number(x.dataset.wizardStep)!==state.wizardStep);
  $$('.wizard-step').forEach(x=>{const n=Number(x.dataset.wizardIndicator);x.classList.toggle('current',n===state.wizardStep);x.classList.toggle('done',n<state.wizardStep)});
  $('#wizard-progress').style.width=((state.wizardStep+1)*25)+'%';$('#wizard-step-label').textContent='Etape '+(state.wizardStep+1)+' sur 4';
  $('[data-action="wizard-back"]').disabled=state.wizardStep===0;$('[data-action="wizard-next"]').hidden=state.wizardStep===3;const form=$('#inspection-wizard'),image=form.elements.image.files[0],canAnalyze=Boolean(form.elements.equipment_name.value.trim()&&image&&!validateMediaFile(image,'image'));$('#wizard-submit').hidden=state.wizardStep!==3||!canAnalyze;$('#wizard-submit').disabled=!canAnalyze||$('#wizard-submit').dataset.submitting==='true';
  if(state.wizardStep===3){const items=[['Equipement',form.elements.equipment_name.value||'Non renseigné'],['Pièce inspectée',form.elements.piece_type.selectedOptions[0].textContent],['Image',image?.name||'Absente'],['Audio',form.elements.audio.files[0]?.name||'Aucun'],['Provenance',form.elements.provenance.selectedOptions[0].textContent],['Observation',form.elements.description.value||'Aucune']];$('#wizard-summary').innerHTML=items.map(([k,v])=>'<div class="config-row"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>').join('')}
}
async function submitInspection(form){
  const image=form.elements.image.files[0],audio=form.elements.audio.files[0],imageError=validateMediaFile(image,'image'),audioError=audio?validateMediaFile(audio,'audio'):'';
  if(!form.elements.equipment_name.value.trim()||imageError||audioError){const message=!form.elements.equipment_name.value.trim()?'Renseignez l’équipement.':imageError||audioError;$('#new-result').innerHTML='<div class="notice warning">'+esc(message)+'</div>';updateWizard();notify(message,true);return}
  const b=$('#wizard-submit');b.disabled=true;b.dataset.submitting='true';b.textContent='Analyse en cours…';$('#new-result').innerHTML='<p class="muted small" role="status">Envoi de l’image'+(audio?' et de l’audio':'')+' au backend pour analyse réelle…</p>';
  let inspectionId=null;
  try{const payload=new FormData(form);if(!audio)payload.delete('audio');const r=await api('/inspections',{method:'POST',body:payload});inspectionId=r.id;$('#new-result').innerHTML='<div class="notice">Inspection #'+esc(r.id)+' enregistrée. Chargement du résultat réel retourné par le backend…</div>';await loadBase(true);await showInspection(r.id)}
  catch(err){const detail=err.status===400?'Le fichier fourni est invalide.':err.status===413?'Un fichier dépasse la limite de taille.':err.status===415?'Le format de fichier est refusé.':err.status===422?'Les champs ou formats ont été refusés par le backend.':err.status===503?'Un service requis (modèle ou transcription) est indisponible.':err.status?'Erreur API HTTP '+err.status+'.':'Backend inaccessible.';$('#new-result').innerHTML='<div class="notice warning"><strong>'+esc(inspectionId?'Inspection enregistrée, mais détail impossible à charger.':detail)+'</strong><br>'+esc(err.message||'Erreur inconnue.')+'</div>';notify(err.message,true)}
  finally{delete b.dataset.submitting;b.textContent='Analyser l’inspection';updateWizard()}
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
async function renderLine(){
  await loadBase();
  state.line.trainingCount ??= 0;
  state.line.captures ??= [];
  let objectOptions = "";
  try {
    const result = await api("/patchcore/objects");
    objectOptions = (result.objects || []).map(item =>
      '<option value="' + esc(item.object_id) + '">' + esc(item.name) +
      ' - seuil ' + esc(Number(item.threshold).toFixed(3)) + '</option>'
    ).join("");
  } catch {}
  return pageHead("Ligne d’inspection", "Une station mobile, une image réelle par pièce et un verdict PatchCore traçable.") +
    '<section class="line-stage panel">' +
      '<header class="line-stage-head"><div><span class="eyebrow">VISTARA INDUSTRIA - CONTROLE QUALITE</span><h2 id="line-status">En attente d’une source caméra</h2><p id="line-substatus">Connectez un téléphone pour afficher son flux JPEG réel sur cette station.</p></div>' +
      '<div class="line-stage-actions"><span class="line-state-pill"><i></i><span id="line-pipeline-badge">Mod\u00e8le non sélectionné</span></span><button class="btn" data-action="line-connect-phone">Connecter mon téléphone</button><button class="btn secondary" data-action="line-pause" disabled>Pause</button><button class="btn danger" data-action="line-disconnect-phone" disabled>Arrêter le flux</button></div></header>' +
      '<div class="line-camera-strip"><div class="line-camera-screen"><img id="line-live-preview" alt="Flux caméra réel du téléphone" hidden><img id="line-ghost-frame" alt="Image précédente, cadre fantôme" hidden><span id="line-live-empty">Aperçu en attente du téléphone</span><span class="line-live-label">CAMERA MOBILE · JPEG / 3 FPS</span></div><div class="line-camera-readout"><div class="line-counter-card"><span>Images reçues</span><strong id="line-frame-count">0</strong></div><div class="line-counter-card"><span>Analyses réelles</span><strong id="line-verdict-count">0</strong></div><div class="line-counter-card"><span>Anomalies</span><strong id="line-defect-count">0</strong></div><button class="btn ghost" data-action="line-ghost-toggle" hidden>Cadre fantôme désactivé</button></div></div>' +
      '<div class="line-factory"><div class="line-zone-labels"><span><b>01</b> Alimentation</span><span><b>02</b> Capture optique</span><span><b>03</b> Analyse PatchCore</span><span><b>04</b> Sortie contrôlée</span></div>' +
        '<div class="line-gantry"><span class="line-gantry-top"><i></i> PORTIQUE DE SCAN</span><span class="line-gantry-leg left"></span><span class="line-gantry-leg right"></span><span class="line-scan-beam"></span></div>' +
        '<div class="line-track"><div class="line-track-surface"><div class="line-rollers" aria-hidden="true"></div><div class="line-captured-pieces" id="line-captured-pieces"></div></div><div class="line-rail top"></div><div class="line-rail bottom"></div><div class="line-track-foot foot-left"></div><div class="line-track-foot foot-right"></div></div>' +
        '<div class="line-flow-foot"><span>ENTRÉE - pièce observée</span><span>Controle séquentiel - une inférence - la fois</span><span>SORTIE - conforme / revue requise</span></div></div></section>' +
    '<section class="line-selection-card panel"><div class="line-selection-copy"><span class="eyebrow">PIECE DE LA LIGNE</span><h3>Inspection active</h3><p id="line-model-note">' + (objectOptions ? "Chaque objet utilise sa mémoire PatchCore et son seuil dédiés." : "Aucune mémoire PatchCore dédiée n’est encore disponible.") + '</p></div><label class="field">Mémoire de référence<select id="line-object"><option value="">Choisir une pièce entraînée</option>' + objectOptions + '</select></label><div class="line-selection-actions"><button class="btn accent" data-action="line-inspect" disabled>Demarrer l’inspection</button><button class="btn secondary" data-action="line-capture" disabled>Capturer la pièce</button><button class="btn danger" data-action="line-stop" disabled>Arrêter</button></div></section>' +
    '<div class="line-workbench"><section class="panel"><div class="panel-head"><div><span class="eyebrow">MÉMOIRE D’OBJET</span><h3>Apprentissage progressif</h3></div><span class="badge neutral">1 - 20 photos</span></div><p class="muted small">Une photo nette suffit pour créer une première mémoire. Ajoutez les photos progressivement; la 21e est refusée.</p><label class="field">Nom de la pièce<input id="line-training-name" maxlength="80" placeholder="Clou galvanisé"></label><div class="line-training-preview" id="line-training-preview"><span>Le flux réel du téléphone apparaîtra ici.</span></div><div class="line-training-actions"><button id="line-training-start" class="btn secondary" data-action="line-training-start" disabled>Creer l’échantillon</button><button id="line-training-keep" class="btn secondary" data-action="line-training-keep" disabled>Garder la photo</button><button id="line-training-finish" class="btn accent" data-action="line-training-finish" disabled>Lancer le test</button><button class="btn danger" data-action="line-delete-object" disabled>Supprimer</button><strong id="line-training-count">0 / 20 - 20 restantes</strong></div><p class="muted small" id="line-training-status">En attente du téléphone.</p></section>' +
    '<section class="panel"><div class="panel-head"><div><span class="eyebrow">ANALYSE REELLE</span><h3>Verdict et zone inspectée</h3></div><strong id="line-last-verdict">Aucune analyse</strong></div><div class="line-result"><div class="line-mobile-photo-stage" id="line-mobile-photo-stage" hidden><img id="line-mobile-photo" alt="Photo réellement analysée"><canvas id="line-mobile-photo-boxes"></canvas></div><img id="line-heatmap" alt="Carte de chaleur réelle PatchCore" hidden><div id="line-result-copy" class="muted small">Choisissez une mémoire entraînée, puis démarrez l’inspection.</div></div><div id="line-human-review" hidden style="margin-top:14px"><p class="muted small">La revue humaine est enregistrée - côté du verdict modèle.</p><div class="toolbar"><button class="btn secondary" data-action="line-human-mode">Humain contre IA</button><button class="btn secondary" data-action="line-human-normal" hidden>Humain : normale</button><button class="btn secondary" data-action="line-human-anomaly" hidden>Humain : anomalie</button><button class="btn danger" data-action="line-false-alert" hidden>Fausse alerte</button></div><span id="line-human-status" class="muted small"></span></div></section></div>' +
    '<section class="panel line-capture-log"><div class="panel-head"><div><span class="eyebrow">PIECES CAPTUREES</span><h3>Historique de cette session</h3></div><span class="muted small">Photos et verdicts persistées dans la base de données</span></div><div class="line-capture-list" id="line-capture-list"><p class="muted small">Aucune pièce capturée dans cette session.</p></div></section>';
}
function lineConnectModal(){
  $("#modal-title").textContent = "Connecter mon téléphone";
  $("#modal-body").innerHTML =
    '<section class="panel"><p>Scannez le QR code avec votre téléphone. Cloudflare Quick Tunnel fournit une URL HTTPS publique variable; aucun certificat ne doit etre installé sur le téléphone. En mode LAN, les deux appareils doivent etre sur le même réseau.</p>' +
    '<label class="field">IPv4 du PC <span class="muted small">(mode LAN uniquement)</span><input id="line-phone-host" inputmode="decimal" placeholder="ex. 192.168.137.1" autocomplete="off"></label>' +
    '<label class="field">Nom de la station associée <span class="muted small">(facultatif)</span><input id="line-station-name" maxlength="200" placeholder="ex. Ligne de contrôle qualité"></label>' +
    '<div class="toolbar" style="margin-top:12px"><button class="btn accent" data-action="line-create-session">Creer le QR code - valable 15 min</button></div>' +
    '<div id="line-qr-result" aria-live="polite"></div></section>';
  $("#modal").showModal();
}
function renderLineCaptures(captures = state.line.captures || []){
  state.line.captures = captures;
  const host = $("#line-capture-list"), belt = $("#line-captured-pieces"), empty = $("#line-captured-empty");
  if (!host || !belt) return;
  if (!captures.length) {
    host.innerHTML = '<p class="muted small">Aucune pièce capturée dans cette session.</p>';
    if (empty) empty.hidden = false;
    belt.querySelectorAll(".line-captured-piece").forEach(node => node.remove());
    return;
  }
  host.innerHTML = captures.map(item => {
    const score = item.score == null || !Number.isFinite(Number(item.score)) ? "Score indisponible" :
      (item.detector === "YOLO11" ? "Confiance max " : "Score ") + Number(item.score).toFixed(4);
    const time = item.occurred_at ? new Date(item.occurred_at).toLocaleTimeString("fr-FR", {hour:"2-digit",minute:"2-digit",second:"2-digit"}) : "Heure indisponible";
    return '<article class="line-capture-row"><img src="' + esc(item.image_url) + '" alt="Capture réelle de ' + esc(item.object_name) + '">' +
      '<div><strong>#' + esc(item.inspection_id) + ' - ' + esc(item.object_name) + '</strong><span>' +
      esc(item.detector || "Analyse") + ' · ' + esc(item.verdict === "anomaly" ? "Anomalie" : "Conforme") +
      ' · ' + esc(score) + ' · ' + esc(time) + '</span></div></article>';
  }).join("");
  belt.querySelectorAll(".line-captured-piece").forEach(node => node.remove());
  if (empty) empty.hidden = true;
  captures.slice(-8).forEach((item, index, recent) => {
    const card = document.createElement("article");
    card.className = "line-captured-piece " + (item.verdict === "anomaly" ? "is-anomaly" : "is-normal");
    card.style.setProperty("--piece-position", String(index));
    card.setAttribute("aria-label", item.object_name + " · " + (item.verdict === "anomaly" ? "anomalie" : "conforme"));
    card.innerHTML = '<img src="' + esc(item.image_url) + '" alt="Miniature de pièce contrôlée"><span class="line-piece-result">' + (item.verdict === "anomaly" ? "Défaut" : "Aucun défaut détecté") + '</span>';
    belt.append(card);
    belt.scrollTo({left: belt.scrollWidth, behavior: "smooth"});
  });
}
async function refreshLineCaptures(){
  if (!state.line.session?.token) return;
  try {
    const result = await api("/mobile/sessions/" + encodeURIComponent(state.line.session.token) + "/captures");
    renderLineCaptures(result.captures || []);
  } catch (error) {
    if (error.status !== 410) notify("Historique des captures indisponible : " + error.message, true);
  }
}
function connectLineControl(token){
  const protocol = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(protocol + "://" + location.host + "/ws/mobile/control/" + token);
  state.line.socket = socket;
  socket.binaryType = "blob";
  socket.onopen = () => {
    state.line.mode = "preview";
    $("#line-status").textContent = "Session PC connectée - en attente du téléphone";
    $("#line-substatus").textContent = "Invitation temporaire; flux plafonné - 3 images JPEG/s.";
    refreshLineCaptures();
  };
  socket.onmessage = event => {
    if (event.data instanceof Blob) {
      const image = $("#line-live-preview"), empty = $("#line-live-empty");
      if (!image) return;
      const ghost = $("#line-ghost-frame");
      if (image.dataset.url && ghost) {
        if (ghost.dataset.url) URL.revokeObjectURL(ghost.dataset.url);
        ghost.dataset.url = image.dataset.url;
        ghost.src = image.dataset.url;
        image.dataset.url = "";
      }
      if (image.dataset.url) URL.revokeObjectURL(image.dataset.url);
      const url = URL.createObjectURL(event.data);
      image.src = url; image.dataset.url = url; image.hidden = false;
      if (empty) empty.hidden = true;
      state.line.frames++;
      $("#line-status").textContent = "Caméra téléphone connectée · flux en direct";
      $("#line-substatus").textContent = "Image réelle reçue de la caméra du téléphone.";
      $("#line-frame-count").textContent = num(state.line.frames);
      const preview = $("#line-training-preview");
      if (preview) preview.innerHTML = '<img src="' + url + '" alt="Image actuelle du flux téléphone"><span>Image actuelle - non conservée</span>';
      $("#line-training-start").disabled = false;
      $("#line-training-keep").disabled = state.line.mode !== "training" || state.line.trainingCount >= 20;
      return;
    }
    let message = {};
    try { message = JSON.parse(event.data); } catch { return; }
    if (message.type === "ready") {
      $("#line-status").textContent = "Session PC connectée";
      state.line.frames = message.frames || 0;
      state.line.verdicts = message.verdicts || 0;
      state.line.defects = message.defects || 0;
      $("#line-frame-count").textContent = num(state.line.frames);
      $("#line-verdict-count").textContent = num(state.line.verdicts);
      $("#line-defect-count").textContent = num(state.line.defects);
    }
    if (message.type === "phone_connected") {
      $("#line-status").textContent = "Telephone connecté - caméra en attente";
      $("#line-substatus").textContent = "Connectez la caméra sur le téléphone. Le flux démarre quand l’opérateur lance un apprentissage ou une inspection.";
      $('[data-action="line-pause"]').disabled = false;
      $("#line-training-start").disabled = false;
    }
    if (message.type === "camera_status") {
      $("#line-status").textContent = message.connected ? "Caméra téléphone connectée" : "Caméra téléphone arrêtée";
      $("#line-substatus").textContent = message.connected
        ? "Aperçu envoyé au poste seulement pendant un apprentissage ou une inspection."
        : "Le flux vidéo du téléphone est arrêté.";
    }
    if (message.type === "mobile_inspection_result") {
      const detections = message.detections || {};
      const defects = detections.results?.defauts || [];
      state.line.verdicts = message.verdicts ?? (state.line.verdicts + 1);
      state.line.defects = message.defects ?? (state.line.defects + Number(message.anomaly));
      const verdictCount = $("#line-verdict-count"), defectCount = $("#line-defect-count");
      if (verdictCount) verdictCount.textContent = num(state.line.verdicts);
      if (defectCount) defectCount.textContent = num(state.line.defects);
      const lineStatus = $("#line-status"), lineSubstatus = $("#line-substatus");
      const pipelineBadge = $("#line-pipeline-badge");
      if (pipelineBadge) pipelineBadge.textContent = message.detector || "Pipeline réel";
      const isPatch = message.detector === "PatchCore";
      const anomaly = isPatch ? (detections.prediction === "anomaly" || detections.is_anomaly) : defects.length > 0;
      if (lineStatus) lineStatus.textContent = anomaly ? "Défaut détecté" : "Aucun défaut détecté";
      if (lineSubstatus) lineSubstatus.textContent = (message.detector || "Pipeline réel") + " · inspection #" + message.inspection_id + " · résultat réel.";
      const verdict = $("#line-last-verdict"), copy = $("#line-result-copy");
      if (verdict) { verdict.textContent = anomaly ? "Défaut détecté" : "Aucun défaut détecté"; verdict.className = anomaly ? "line-verdict-alert" : "line-verdict-ok"; }
      const stage = $("#line-mobile-photo-stage"), photo = $("#line-mobile-photo"), canvas = $("#line-mobile-photo-boxes"), heat = $("#line-heatmap");
      if (heat) heat.hidden = true;
      if (stage && photo && canvas && message.image_url) {
        stage.hidden = false; photo.onload = () => { canvas.width = photo.naturalWidth; canvas.height = photo.naturalHeight; drawInspectionBoxes({detections}, canvas); };
        photo.src = message.image_url + "?inspection=" + message.inspection_id;
      }
      if (copy) {
        const lines = isPatch ? ["<strong>Pipeline :</strong> PatchCore", "<strong>Score :</strong> " + esc(Number(detections.image_score).toFixed(4)), "<strong>Seuil :</strong> " + esc(Number(detections.threshold).toFixed(4))] : ["<strong>Pipeline :</strong> " + esc(message.detector || "Analyse réelle"), defects.length ? defects.map(item => esc(item.classe) + " (" + esc((Number(item.confiance) * 100).toFixed(1)) + " %)").join(" · ") : "Aucun défaut détecté"];
        const guidance = detections.mobile_defect_guidance || [];
        const sources = guidance.map(item => "<br><strong>" + esc(item.classe) + " — causes possibles et action :</strong> " + esc(item.guidance?.message || (item.guidance?.sources?.length ? "Sources documentaires disponibles." : "aucune source")) + (item.guidance?.sources?.length ? renderSources(item.guidance.sources) : " <span class=\"muted\">aucune source</span>")).join("");
        copy.innerHTML = lines.join("<br>") + sources;
      }
      loadBase(true).then(() => {
        refreshLineCaptures();
        if (["history", "overview", "analytics"].includes(state.page)) renderPage(state.page);
      }).catch(() => {});
    }
    if (message.type === "phone_disconnected") {
      state.line.capturePending = false;
      $('[data-action="line-capture"]').disabled = true;
      $("#line-status").textContent = "Telephone déconnecté";
      $("#line-substatus").textContent = "Le flux est fermé. Reconnectéz la caméra depuis le téléphone.";
    }
    if (message.type === "paused") {
      state.line.paused = message.paused;
      $("#line-status").textContent = message.paused ? "Ligne en pause" : "Flux actif";
      $(".line-stage")?.classList.toggle("is-paused", message.paused);
    }
    if (message.type === "training_started") {
      state.line.mode = "training"; state.line.trainingCount = 0;
      $("#line-training-count").textContent = "0 / 20 - 20 restantes";
      $("#line-training-status").textContent = "échantillon créé pour " + message.name + ". Gardez une ou plusieurs images nettes.";
      $("#line-training-keep").disabled = false;
      $("#line-training-finish").disabled = true;
    }
    if (message.type === "training_progress") {
      state.line.trainingCount = message.count;
      $("#line-training-count").textContent = message.count + " / 20 - " + (20 - message.count) + " restantes";
      $("#line-training-finish").disabled = message.count < 1;
      $("#line-training-status").textContent = "Photo " + message.count + "/20 acceptée - netteté " +
        message.quality.focus_score + " - luminosité " + message.quality.brightness;
      $("#line-training-keep").disabled = message.count >= 20;
    }
    if (message.type === "photo_rejected") {
      $("#line-training-status").textContent = "Photo refusée : " + message.reason +
        (message.focus_score == null ? "" : " - netteté " + message.focus_score + " - luminosité " + message.brightness);
    }
    if (message.type === "training_complete") {
      state.line.mode = "preview"; state.line.objectId = message.object.object_id;
      $("#line-pipeline-badge").textContent = "PatchCore - " + message.object.name;
      $("#line-training-status").textContent = "Mémoire enregistrée - " + message.object.memory_photos +
        " photo(s) - seuil " + Number(message.object.threshold).toFixed(4) +
        " - " + message.object.threshold_method;
      $("#line-training-finish").disabled = true;
      refreshLineObjects(message.object.object_id);
    }
    if (message.type === "inspection_started") {
      state.line.mode = "inspect"; state.line.objectId = message.object_id;
      $("#line-status").textContent = "Inspection active - verdicts PatchCore réels";
      $("#line-pipeline-badge").textContent = "PatchCore - " + $("#line-object").selectedOptions[0].textContent;
      $('[data-action="line-capture"]').disabled = false;
      $('[data-action="line-stop"]').disabled = false;
    }
    if (message.type === "inspection_result") {
      state.line.verdicts = message.verdicts; state.line.defects = message.defects; state.line.lastResult = message;
      $("#line-verdict-count").textContent = num(message.verdicts);
      $("#line-defect-count").textContent = num(message.defects);
      $("#line-last-verdict").textContent = message.verdict === "anomaly" ? "Anomalie signalée" : "Aspect conforme";
      $("#line-last-verdict").className = message.verdict === "anomaly" ? "line-verdict-alert" : "line-verdict-ok";
      $("#line-result-copy").innerHTML = "<strong>Piece :</strong> " + esc(message.object_name) +
        "<br><strong>Score PatchCore :</strong> " + Number(message.score).toFixed(4) +
        "<br><strong>Seuil initial :</strong> " + Number(message.threshold).toFixed(4) +
        '<br><span class="muted small">Verdict du modèle; une revue humaine reste nécessaire.</span>';
      const heat = $("#line-heatmap");
      heat.src = "data:image/png;base64," + message.heatmap; heat.hidden = false;
      $("#line-human-review").hidden = false;
      $('[data-action="line-false-alert"]').hidden = message.verdict !== "anomaly";
      $("#line-status").textContent = message.verdict === "anomaly" ? "Anomalie - contrôler" : "Piece conforme au seuil appris";
      const ghost = $('[data-action="line-ghost-toggle"]');
      if (ghost) ghost.hidden = false;
    }
    if (message.type === "capture_queued") {
      state.line.capturePending = true;
      $('[data-action="line-capture"]').disabled = true;
      $("#line-status").textContent = message.message;
    }
    if (message.type === "pièce_captured") {
      state.line.capturePending = false;
      $('[data-action="line-capture"]').disabled = false;
      message.image_url = "/mobile/sessions/" + encodeURIComponent(state.line.session.token) +
        "/captures/" + message.inspection_id + "/image";
      renderLineCaptures([...(state.line.captures || []), message]);
      $("#line-status").textContent = "Capture #" + message.inspection_id + " persistée - " +
        (message.verdict === "anomaly" ? "anomalie signalée" : "aspect conforme");
    }
    if (message.type === "capture_rejected") {
      state.line.capturePending = false;
      $('[data-action="line-capture"]').disabled = false;
      $("#line-status").textContent = "Capture refusée : " + message.reason;
    }
    if (message.type === "busy") $("#line-status").textContent = message.message || "Inference PatchCore en cours";
    if (message.type === "stopped") {
      state.line.mode = "preview"; state.line.capturePending = false;
      $('[data-action="line-capture"]').disabled = true;
      $('[data-action="line-stop"]').disabled = true;
      $("#line-status").textContent = "Inspection arrêtée - apercu caméra conserv-";
    }
    if (message.type === "error") {
      state.line.capturePending = false;
      $('[data-action="line-capture"]').disabled = state.line.mode !== "inspect";
      notify(message.message || "Commande de ligne refusée.", true);
    }
  };
  socket.onerror = () => notify("WebSocket de contrôle indisponible. Vérifiez le backend local.", true);
  socket.onclose = (event) => {
      if (state.line.socket === socket) {
      state.line.socket = null;
      if ($("#line-status")) $("#line-status").textContent = (event.code === 4408 || event.code === 4403) ? "Session invalide ou expirée — scannez un nouveau QR code depuis le PC." : "Session de contrôle fermée";
      if ($('[data-action="line-capture"]')) $('[data-action="line-capture"]').disabled = true;
      if ($('[data-action="line-pause"]')) $('[data-action="line-pause"]').disabled = true;
    }
  };
}
async function refreshLineObjects(selectedId=''){
  const result=await api('/patchcore/objects'),select=$('#line-object');if(!select)return;select.innerHTML='<option value="">Choisir une mémoire PatchCore</option>'+(result.objects||[]).map(item=>'<option value="'+esc(item.object_id)+'">'+esc(item.name)+' · seuil '+Number(item.threshold).toFixed(3)+'</option>').join('');if(selectedId)select.value=selectedId;const inspect=$('[data-action="line-inspect"]'),remove=$('[data-action="line-delete-object"]');if(inspect)inspect.disabled=!select.value;if(remove)remove.disabled=!select.value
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
async function submitLiveImage(button){
  const image=$('#live-image').files[0],audio=$('#live-audio').files[0],error=validateMediaFile(image,'image')||(audio?validateMediaFile(audio,'audio'):'');
  if(error){$('#live-image-result').innerHTML='<div class="notice warning">'+esc(error)+'</div>';notify(error,true);return}
  const original=button.textContent;button.disabled=true;button.textContent='Analyse en cours…';$('#live-image-result').innerHTML='<p class="muted small" role="status">Envoi du fichier au backend pour analyse réelle…</p>';
  let inspectionId=null;
  try{const payload=new FormData();payload.append('image',image,image.name);payload.append('piece_type',$('#live-piece').value);payload.append('provenance',$('#live-provenance').value);const equipment=$('#live-equipment').value.trim();if(equipment)payload.append('equipment_name',equipment);if(audio)payload.append('audio',audio,audio.name);const response=await api('/inspections',{method:'POST',body:payload});inspectionId=response.id;$('#live-image-result').innerHTML='<div class="notice">Inspection #'+esc(response.id)+' enregistrée. Chargement du résultat réel…</div>';await loadBase(true);await showInspection(response.id)}
  catch(err){const detail=err.status===400?'Fichier invalide.':err.status===413?'Fichier trop volumineux.':err.status===415?'Format de fichier refusé.':err.status===422?'Champs ou formats refusés par le backend.':err.status===503?'Service requis indisponible.':err.status?'Erreur API HTTP '+err.status+'.':'Backend inaccessible.';$('#live-image-result').innerHTML='<div class="notice warning"><strong>'+esc(inspectionId?'Inspection enregistrée, mais détail impossible à charger.':detail)+'</strong><br>'+esc(err.message)+'</div>'}
  finally{button.textContent=original;button.disabled=!$('#live-image').files[0]}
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
  page=canonicalPage(page);if(state.page==='inspect'&&page!=='inspect')stopCamera();if(state.page==='line'&&page!=='line'&&state.line.socket){const socket=state.line.socket;state.line.socket=null;socket.close()}disposeAnalyticsCharts();state.page=page;
  $$('.nav-link').forEach(n=>{const active=n.dataset.pageLink===page;n.classList.toggle('active',active);if(active)n.setAttribute('aria-current','page');else n.removeAttribute('aria-current')});
  $('#page-title').textContent=PAGE_INFO[page].title;$('#crumb-label').textContent=PAGE_INFO[page].title.toLocaleUpperCase('fr-FR');
  const root=$('#content');root.classList.remove('page-enter');void root.offsetWidth;root.classList.add('page-enter');root.innerHTML=loadingState();
  const renderers={overview:renderOverview,line:renderLine,inspect:renderInspect,history:renderHistory,equipment:renderEquipment,assistant:renderAssistant,models:renderModels,corrections:renderLearning,documents:renderDocuments,analytics:renderAnalytics,alerts:renderAlerts,reports:renderReports,observability:renderObservability,orchestration:renderOrchestration,bi:renderBI,settings:renderSettings};
  try{root.innerHTML=await renderers[page]();if(page==='inspect'&&state.inspectionMode==='live'){const audioInput=$('#live-audio');if(audioInput)audioInput.accept='audio/wav,audio/mpeg,audio/mp4,audio/flac,audio/ogg,audio/webm,audio/aac,audio/opus';root.insertAdjacentHTML('beforeend',renderLiveMediaActions())}if(page==='inspect'&&state.inspectionMode==='new'){mountWizardAudioActions();refreshWizardGallery()}if(page==='analytics'){mountAnalyticsCharts(state.overview);loadRecurrences()}if(page==='overview')mountOverviewCharts();if(page==='inspect'&&state.inspectionMode==='live')listCameras();if(page==='line'&&state.line.session&&!state.line.socket)connectLineControl(state.line.session.token);animateCounters()}catch(err){root.innerHTML='<section class="panel">'+emptyState('Chargement impossible',err.message,'overview','Retour a la vue generale')+'</section>';notify(err.message,true)}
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
  (Array.isArray(requested)?requested:(data.detections?.results||{}).defauts||[]).forEach(d=>{if(!d.boite)return;const b=d.boite;ctx.strokeStyle=d.human?'#367C68':'#A64D3C';ctx.lineWidth=Math.max(3,canvas.width/400);ctx.strokeRect(b[0],b[1],b[2]-b[0],b[3]-b[1]);ctx.fillStyle='#fffaf2';ctx.font='bold '+Math.max(16,canvas.width/45)+'px system-ui';ctx.fillText((d.human?'Correction · ':'')+d.classe+(d.confiance!=null?' '+(Number(d.confiance)*100).toFixed(1)+'%':''),b[0],Math.max(22,b[1]-6))})
}
function renderCorrectionList(){
  const root=$('#correction-list'),rows=state.currentInspection?.detections?.results?.defauts||[];
  if(!root)return;
  root.innerHTML='<h4>Détections automatiques</h4>'+(rows.map((d,i)=>'<div class="toolbar" style="justify-content:space-between;padding:6px;border-bottom:1px solid var(--line)"><span>'+esc(d.classe)+' · score brut '+esc(d.confiance??'indisponible')+'</span><button class="btn secondary" data-action="correction-class" data-index="'+i+'">Corriger classe</button><button class="btn danger" data-action="correction-delete" data-index="'+i+'">Marquer à supprimer</button></div>').join('')||'<p class="muted small">Aucune détection automatique.</p>')+'<h4>Corrections humaines</h4>'+(state.correctionBoxes.map((d,i)=>'<div class="toolbar" style="justify-content:space-between;padding:6px;border-bottom:1px solid var(--line)"><span>'+esc(d.classe)+' · boîte '+esc(JSON.stringify(d.boite))+'</span><button class="btn danger" data-action="remove-human-box" data-index="'+i+'">Retirer</button></div>').join('')||'<p class="muted small">Aucune correction humaine.</p>');
  const canvas=$('#detail-canvas'),visible=rows.filter((_,i)=>!state.removedDetections.has(i));
  if(canvas)drawInspectionBoxes({detections:{results:{defauts:[...visible,...state.correctionBoxes.map(d=>({...d,human:true}))]}}},canvas);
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
  const defects=det.detector==='PatchCore'?(det.anomaly_detected?[{classe:'Anomalie PatchCore',confiance:det.image_score}]:[]):(det.results?.defauts||[]);const outcome=decision.statut||detail.status||'À examiner',recommendation=decision.recommandation?.texte||report?.recommandation?.texte||'Faire vérifier le résultat par un technicien.';
  $('#modal-body').innerHTML='<div class="toolbar">'+summary.map(x=>badge(esc(x[0])+': '+esc(x[1]),x[0]==='Provenance'&&detail.provenance==='reelle'?'ok':'neutral')).join('')+'</div>'+
    '<section class="panel" style="margin-top:12px"><div class="grid two"><div><span class="eyebrow">Résultat d’inspection</span><h3>'+esc(outcome)+'</h3><p>'+esc(defects.length?defects.length+' défaut(s) ou anomalie(s) retourné(s).':'Aucun défaut retourné par le modèle.')+'</p><p><strong>Recommandation :</strong> '+esc(recommendation)+'</p><p class="muted small">Vérification humaine nécessaire : oui. Une sortie du modèle ne confirme pas seule un défaut.</p></div><div><h4>Défauts détectés</h4>'+(defects.length?'<ul>'+defects.map(d=>'<li>'+esc(d.classe||'Anomalie')+' · score brut '+esc(d.confiance??det.image_score??'indisponible')+'</li>').join('')+'</ul>':'<p class="muted small">Aucun défaut détecté.</p>')+'</div></div></section>'+
    '<div class="modal-grid" style="margin-top:14px"><section class="panel"><h3>Image analysée</h3><div class="image-stage" style="margin-top:9px"><img id="detail-image" src="/inspections/'+esc(id)+'/image" alt="Image analysée pour l’inspection"><canvas id="detail-canvas"></canvas></div><div class="toolbar" style="margin-top:8px"><button class="btn secondary" data-action="annotation-toggle">Dessiner une boîte manquante</button><label>Classe<select id="correction-class-choice"><option>scratches</option><option>inclusion</option><option>patches</option><option>crazing</option><option>pitted_surface</option><option>rolled-in_scale</option></select></label><button class="btn" data-action="save-annotation" disabled>Enregistrer correction</button><span class="muted small" id="annotation-count">Aucune correction</span></div><label class="field small" style="margin-top:8px">Technicien<input id="correction-technician" maxlength="100" placeholder="Nom du technicien"></label><div id="correction-list" aria-label="Détections corrigeables"></div><div id="heatmap-block"></div><details style="margin-top:14px"><summary>Voir les détails de la décision</summary><p class="muted small">Résultat technique fourni par '+esc(det.detector||'le détecteur disponible')+'. Les corrections humaines sont enregistrées séparément.</p><pre>'+esc(JSON.stringify(decision,null,2))+'</pre></details></section>'+
    '<aside class="stack"><section class="panel"><h3>Rapport et validation</h3><div>'+(voiceCommand?'<div class="notice warning">Commande vocale: '+esc(voiceCommand.action)+' · '+esc(voiceCommand.classe||'classe non determinée')+' · '+esc(voiceCommand.zone||'zone non precisee')+'. '+esc(voiceCommand.raison||'')+'</div>'+(voiceCommand.supportee&&voiceCommand.action==='detecter'&&voiceCommand.zone!=='pres_de_soudure'&&!detail.detections?.voice_command_result?'<button type="button" class="btn accent" data-action="confirm-voice-command" style="margin:8px 0">Confirmer et lancer YOLO11</button>':''):'')+(report?'<p class="muted small">Rapport #'+esc(report.report_id)+' · '+esc(report.validation?.statut||'draft')+'</p><p>'+esc(report.recommandation?.texte||report.decision?.recommandation?.texte||'')+'</p><p class="muted small">'+esc(report.decision?.limites_confiance||'')+'</p>'+renderSources(report.documents_rag?.sources||report.decision?.recherche_documentaire?.sources||[])+(report.validation?.statut==='validated'?badge('Rapport valide','ok'):'<form id="review-form" style="margin-top:9px"><div class="field"><label for="reviewer-name">Nom du technicien</label><input id="reviewer-name" name="technicien" required maxlength="100"></div><div class="field" style="margin-top:7px"><label for="review-comment">Commentaire</label><textarea id="review-comment" name="commentaire" maxlength="4000"></textarea></div><button class="btn accent" type="submit">Valider le rapport</button></form>'):'<p class="muted small">Aucun rapport disponible.</p>')+'</div></section>'+
    '<section class="panel"><div class="panel-head"><div><h3>Chronologie</h3><p>'+num(events.events?.length||0)+' evenement(s)</p></div></div><div class="event-list">'+(events.events?.length?events.events.map(e=>'<div class="event"><strong>'+esc(e.type)+'</strong><span>'+esc(dateFmt(e.at))+(e.duration_ms!=null?' · '+esc(e.duration_ms)+' ms':'')+'</span></div>').join(''):'<p class="muted small">Aucun evenement.</p>')+'</div></section></aside></div>'+
    '<details class="panel" style="margin-top:13px"><summary>Données techniques complètes</summary><p class="muted small">Sorties brutes pour le diagnostic.</p><pre>'+esc(JSON.stringify({detections:det,transcript:detail.transcript,decision:decision},null,2))+'</pre></details>';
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
    if(a==='line-connect-phone')lineConnectModal();
    if(a==='line-create-session'){
      const host=$('#line-phone-host')?.value.trim(),target=$('#line-qr-result');
      if(!target){notify('Zone du QR code introuvable. Fermez puis rouvrez la fen-tre.',true);return}
      b.disabled=true;target.innerHTML='<div class="notice">Creation de l invitation temporaire-</div>';
      try{
        const session=await api('/mobile/sessions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone_host:host||'',station_name:$('#line-station-name')?.value.trim()||''})});
        if(!session?.token||!session.url||!session.qr_url)throw new Error('Le backend a renvoy- une session incompl-te.');
        state.line.session=session;state.line.captures=[];state.line.capturePending=false;$('[data-action="line-disconnect-phone"]').disabled=false;
        const tlsNote=session.connection_mode==='cloudflare'?'Aucune installation de certificat sur le telephone n est requise.':'Le mode LAN HTTPS peut demander d-accepter le certificat local sur le telephone.';
        const qrHref=new URL(session.qr_url,location.origin).href;
        target.innerHTML='<div class="line-qr-result"><div class="line-qr-frame"><img id="line-qr-image" alt="QR code de connexion telephone"></div><div><h3>Scanner avec le telephone</h3><p class="muted small">Invitation HTTPS active pendant 15 minutes. '+tlsNote+'</p><p><a href="'+esc(session.url)+'" target="_blank" rel="noopener">'+esc(session.url)+'</a></p><p class="muted small" id="line-qr-image-status">Chargement du QR code-</p><button class="btn danger" data-action="line-revoke-session">R-voquer l invitation</button></div></div>';
        const qrImage=$('#line-qr-image');
        qrImage.onload=()=>$('#line-qr-image-status').textContent='QR pr\u00eat - scannez avec l-appareil photo.';
        qrImage.onerror=()=>$('#line-qr-image-status').textContent='Le QR ne s-est pas charg-. R-essayez; l-URL d-invitation reste affich-e ci-dessus.';
        qrImage.src=qrHref;connectLineControl(session.token);
      }catch(error){
        target.innerHTML='<div class="notice warning">Creation du QR impossible : '+esc(error.message)+'</div>';
        notify('Creation du QR impossible : '+error.message,true);
      }finally{b.disabled=false}
    }
    if(a==='line-revoke-session'&&state.line.session){await api('/mobile/sessions/'+state.line.session.token,{method:'DELETE'});state.line.socket?.close();state.line.session=null;$('#line-qr-result').innerHTML='<p class="muted">Invitation révoquée.</p>';$('#line-status').textContent='Session révoquée'}
    if(a==='line-disconnect-phone'){
      if(state.line.session?.token){try{await api('/mobile/sessions/'+state.line.session.token,{method:'DELETE'})}catch(error){notify('R?vocation de session impossible : '+error.message,true)}}
      state.line.socket?.close();state.line.socket=null;state.line.session=null;state.line.capturePending=false;state.line.mode='idle';
      $('[data-action="line-disconnect-phone"]').disabled=true;$('[data-action="line-pause"]').disabled=true;$('[data-action="line-capture"]').disabled=true;$('[data-action="line-stop"]').disabled=true;
      $('#line-status').textContent='Flux t?l?phone arr?t?';$('#line-substatus').textContent='Cr?ez une nouvelle invitation pour reconnecter le t?l?phone.';
    }
    if(a==='line-pause'&&state.line.socket?.readyState===WebSocket.OPEN){state.line.paused=!state.line.paused;state.line.socket.send(JSON.stringify({type:'pause',paused:state.line.paused}));b.textContent=state.line.paused?'Reprendre':'Pause';$('.line-view')?.classList.toggle('is-paused',state.line.paused)}
    if(a==='line-delete-object'){
      const select=$('#line-object'),objectId=select?.value,name=select?.selectedOptions[0]?.textContent;
      if(!objectId||!confirm('Supprimer définitivement la mémoire PatchCore « '+name+' » et ses photos d’apprentissage ? Les inspections enregistrées resteront intactes.'))return;
      await api('/patchcore/objects/'+encodeURIComponent(objectId),{method:'DELETE'});
      if(state.line.objectId===objectId){state.line.objectId=null;state.line.mode='preview'}
      await refreshLineObjects();$('#line-training-status').textContent='Mémoire supprimée; les inspections enregistrées sont conservées.';
    }
    if(a==='line-training-start'&&state.line.socket?.readyState===WebSocket.OPEN){const name=$('#line-training-name').value.trim();if(!name){notify('Indiquez le nom de la pièce à apprendre.',true);$('#line-training-name').focus();return}state.line.socket.send(JSON.stringify({type:'start_training',name}))}
    if(a==='line-training-keep'&&state.line.socket?.readyState===WebSocket.OPEN)state.line.socket.send(JSON.stringify({type:'keep_training_photo'}));
    if(a==='line-training-finish'&&state.line.socket?.readyState===WebSocket.OPEN)state.line.socket.send(JSON.stringify({type:'finish_training'}));
    if(a==='line-inspect'&&state.line.socket?.readyState===WebSocket.OPEN){const objectId=$('#line-object').value;if(!objectId){notify('Choisissez une mémoire PatchCore.',true);return}state.line.socket.send(JSON.stringify({type:'inspect_object',object_id:objectId}))}
    if(a==='line-capture'&&state.line.socket?.readyState===WebSocket.OPEN){if(state.line.mode!=='inspect'){notify('D?marrez l?inspection PatchCore avant de capturer une pi?ce.',true);return}state.line.socket.send(JSON.stringify({type:'capture_piece'}))}
    if(a==='line-capture'&&state.line.socket?.readyState===WebSocket.OPEN){if(state.line.mode!=='inspect'){notify('D?marrez l?inspection PatchCore avant de capturer une pi?ce.',true);return}state.line.socket.send(JSON.stringify({type:'capture_piece'}))}
    if(a==='line-stop'&&state.line.socket?.readyState===WebSocket.OPEN){state.line.socket.send(JSON.stringify({type:'stop'}));state.line.mode='preview';$('#line-status').textContent='Flux téléphone actif · inspection arrêtée'}
    if(a==='line-ghost-toggle'){state.line.ghostEnabled=!state.line.ghostEnabled;$('#line-ghost-frame').hidden=!state.line.ghostEnabled;b.textContent='Cadre fantôme : '+(state.line.ghostEnabled?'activé':'désactivé')}
    if(a==='line-human-mode'){['line-human-normal','line-human-anomaly'].forEach(action=>{const node=$('[data-action="'+action+'"]');if(node)node.hidden=false});$('#line-human-status').textContent='Comparez le verdict IA à votre contrôle visuel.'}
    if(['line-human-normal','line-human-anomaly'].includes(a)){const result=state.line.lastResult;if(!result||!state.line.session)return;const verdict=a==='line-human-normal'?'normal':'anomaly';const saved=await api('/mobile/sessions/'+state.line.session.token+'/human-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({verdict,model_verdict:result.verdict,object_id:result.object_id,score:result.score,threshold:result.threshold})});$('#line-human-status').textContent='Revue enregistrée · humain : '+saved.human_verdict+' · IA : '+saved.model_verdict}
    if(a==='line-false-alert'){const result=state.line.lastResult;if(!result||!state.line.session||!confirm('Confirmer que cette alerte PatchCore est une fausse alerte ? La confirmation sera tracée.'))return;const saved=await api('/mobile/sessions/'+state.line.session.token+'/false-alert',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({object_id:result.object_id,score:result.score,threshold:result.threshold})});$('#line-human-status').textContent=saved.message}
    if(a==='line-local-camera')handleNavigation('inspect');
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
    if(a==='voice-delete'){const input=$('#'+b.dataset.input),preview=$('#'+input.id+'-preview'),transfer=new DataTransfer();input.files=transfer.files;if(preview){preview.pause();preview.removeAttribute('src');preview.hidden=true}const status=$('#'+(b.dataset.status||'new-record-status'));if(status)status.textContent='Audio supprime; aucun envoi effectue';const chooserName=$('#'+input.id+'-file-name');if(chooserName)chooserName.textContent='Aucun fichier sélectionné.';const transcribe=$('[data-action="transcribe-audio"][data-input="'+input.id+'"]');if(transcribe)transcribe.disabled=true;if(transcribe?.dataset.result){const result=$('#'+transcribe.dataset.result);result?.replaceChildren()}$$('[data-action="voice-delete"],[data-action="voice-pause"],[data-action="voice-resume"]').forEach(x=>x.disabled=true)}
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
    if(a==='choose-live-image')$('#live-image')?.click();
    if(a==='choose-audio-file')$('#'+b.dataset.input)?.click();
    if(a==='analyze-live-image')await submitLiveImage(b);
    if(a==='transcribe-audio')await transcribeAudioInput(b.dataset.input,b.dataset.result,b);
    if(a==='camera-pause'){state.paused=!state.paused;b.textContent=state.paused?'Reprendre':'Pause';$('#live-status-text').textContent=state.paused?'En pause':'Analyse en cours'}
    if(a==='camera-capture')await captureLive();if(a==='record-audio')await toggleRecorder(b);
    if(a==='wizard-next'){const form=$('#inspection-wizard'),result=$('#new-result');if(state.wizardStep===0&&!form.elements.equipment_name.value.trim()){const message='Sélectionnez ou saisissez un équipement.';result.innerHTML='<div class="notice warning">'+esc(message)+'</div>';notify(message,true);form.elements.equipment_name.focus();return}if(state.wizardStep===1&&!form.elements.image.files.length){const message='Choisissez, prenez ou reprenez une image avant de continuer.';result.innerHTML='<div class="notice warning">'+esc(message)+'</div>';notify(message,true);return}result.replaceChildren();if(state.wizardStep<3){state.wizardStep++;updateWizard()}}
    if(a==='wizard-back'&&state.wizardStep>0){state.wizardStep--;updateWizard()}
    if(a==='clear-analytics'){state.analyticsFilters={since:null,until:null,equipment:null,defect:null};$('#analytics-filter').reset();await refreshAnalyticsView()}
    if(a==='clear-cross-filters'){state.analyticsFilters={since:null,until:null,equipment:null,defect:null};await refreshAnalyticsView()}
    if(a==='service-detail'){const x=state.services?.components?.[b.dataset.service]||{};$('#modal-title').textContent='Composant IA · '+b.dataset.service;$('#modal-body').innerHTML='<div class="config-list">'+Object.entries(x).map(([k,v])=>'<div class="config-row"><span>'+esc(k)+'</span><strong>'+esc(typeof v==='object'?JSON.stringify(v):v)+'</strong></div>').join('')+'</div><p class="muted small">Aucune mesure non exposee par le backend n est affichee.</p>';$('#modal').showModal()}
    if(a==='annotation-toggle'){state.annotationMode=!state.annotationMode;$('#detail-canvas').style.cursor=state.annotationMode?'crosshair':'default';b.textContent=state.annotationMode?'Terminer le dessin':'Dessiner une correction'}
    if(a==='correction-select'){state.selectedDetection=Number(b.dataset.index);renderCorrectionList()}
    if(a==='correction-delete'){state.removedDetections.add(Number(b.dataset.index));renderCorrectionList()}
    if(a==='correction-class'){const index=Number(b.dataset.index),d=state.currentInspection?.detections?.results?.defauts?.[index],classe=$('#correction-class-choice')?.value;if(!d||!classe)return;state.removedDetections.add(index);state.correctionBoxes.push({classe,boite:d.boite});renderCorrectionList()}
    if(a==='remove-human-box'){state.correctionBoxes.splice(Number(b.dataset.index),1);renderCorrectionList()}
    if(a==='save-annotation'){const who=$('#correction-technician')?.value.trim();if(!who){$('#correction-technician')?.focus();notify('Saisissez le nom du technicien.',true);return}const result=await api('/inspections/'+state.currentInspection.id+'/corrections',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({technicien:who,boites_ajoutees_ou_corrigees:state.correctionBoxes,detections_supprimees:[...state.removedDetections]})});notify(result.corrections_enregistrees+' correction(s) enregistrée(s) dans la file de revue.');$('#modal').close();handleNavigation('learning')}
  }catch(err){notify(err.message,true)}
});
document.addEventListener('submit',handleSubmit);
document.addEventListener('change',event=>{
  if(event.target.id==='assistant-inspection')renderAssistantContext(event.target.value).catch(err=>notify(err.message,true));
  if(event.target.matches('[data-include-neu-det]')){state.includeNeuDemo=event.target.checked;loadBase(true).then(()=>renderPage(state.page)).catch(err=>notify(err.message,true))}
  if(event.target.id==='live-image')setLiveImageSelection(event.target);
  if(['new-audio','live-audio'].includes(event.target.id)){setAudioSelection(event.target.id);const result=$('#'+(event.target.id==='live-audio'?'live-audio-result':'new-audio-transcription'));if(result)result.replaceChildren();return}
  if(event.target.id==='assistant-image')renderCopilotAttachments();
  if(['new-image-camera','new-image-library'].includes(event.target.id)){const f=event.target.files[0];if(f)setWizardImage(f,'operateur',event.target.id==='new-image-camera'?'photo de la caméra':'image de la bibliothèque');$('#history-image-choice').value=''}
  if(event.target.id==='history-image-choice'&&event.target.value){resumeInspectionImage(event.target.value).catch(err=>notify(err.message,true))}
  if(event.target.id==='new-equipment'){$('#equipment-model-note').hidden=event.target.value.trim().toLowerCase()!=='tapis roulant';updateWizard()}
  if(event.target.id==='new-piece'||event.target.id==='new-provenance'||event.target.id==='new-description')updateWizard();
  if(event.target.id==='line-object'){$('[data-action="line-inspect"]').disabled=!event.target.value}
  if(['new-audio','live-audio','assistant-audio'].includes(event.target.id)){const f=event.target.files[0],preview=$('#'+event.target.id+'-preview'),status=$(event.target.id==='new-audio'?'#new-record-status':event.target.id==='live-audio'?'#live-record-status':'#assistant-record-status');if(!f)return;if(preview){preview.src=URL.createObjectURL(f);preview.hidden=false}if(status)status.textContent='Audio pret · '+num(f.size)+' octets · en attente de transcription';$$('[data-action="voice-delete"][data-input="'+event.target.id+'"]').forEach(x=>x.disabled=false);if(event.target.id==='assistant-audio')renderCopilotAttachments()}
  if(event.target.matches('[data-inspection-select]')){const id=Number(event.target.dataset.inspectionSelect);if(event.target.checked)state.selectedInspections.add(id);else state.selectedInspections.delete(id);renderPage('history')}
  if(event.target.matches('[data-action="select-page-checkbox"]')){if(event.target.checked)state.historyVisibleIds?.forEach(id=>state.selectedInspections.add(id));else state.historyVisibleIds?.forEach(id=>state.selectedInspections.delete(id));renderPage('history')}
});
document.addEventListener('input',event=>{if(['new-equipment','new-description'].includes(event.target.id))updateWizard()});
document.addEventListener('pointerdown',event=>{
  const canvas=event.target.closest('#detail-canvas');if(!canvas||!state.annotationMode)return;const r=canvas.getBoundingClientRect(),point={x:(event.clientX-r.left)*canvas.width/r.width,y:(event.clientY-r.top)*canvas.height/r.height};state.annotationStart=point;state.annotationGesture={kind:'draw'};for(let i=state.correctionBoxes.length-1;i>=0;i--){const box=state.correctionBoxes[i].boite;if(point.x>=box[0]&&point.x<=box[2]&&point.y>=box[1]&&point.y<=box[3]){state.annotationGesture={kind:Math.hypot(point.x-box[2],point.y-box[3])<Math.max(14,canvas.width*.025)?'resize':'move',index:i,box:[...box],start:point};break}}canvas.setPointerCapture(event.pointerId)
});
document.addEventListener('pointermove',event=>{const canvas=event.target.closest('#detail-canvas'),g=state.annotationGesture;if(!canvas||!g||g.kind==='draw')return;const r=canvas.getBoundingClientRect(),x=(event.clientX-r.left)*canvas.width/r.width,y=(event.clientY-r.top)*canvas.height/r.height;if(g.kind==='move'){const dx=x-g.start.x,dy=y-g.start.y,w=g.box[2]-g.box[0],h=g.box[3]-g.box[1],left=Math.max(0,Math.min(canvas.width-w,g.box[0]+dx)),top=Math.max(0,Math.min(canvas.height-h,g.box[1]+dy));state.correctionBoxes[g.index].boite=[left,top,left+w,top+h].map(Math.round)}else{const b=state.correctionBoxes[g.index].boite;b[2]=Math.max(b[0]+3,Math.min(canvas.width,x));b[3]=Math.max(b[1]+3,Math.min(canvas.height,y))}renderCorrectionList()});
document.addEventListener('pointerup',event=>{
  const canvas=event.target.closest('#detail-canvas');if(!canvas||!state.annotationStart)return;const r=canvas.getBoundingClientRect(),x=(event.clientX-r.left)*canvas.width/r.width,y=(event.clientY-r.top)*canvas.height/r.height,b=[Math.min(state.annotationStart.x,x),Math.min(state.annotationStart.y,y),Math.max(state.annotationStart.x,x),Math.max(state.annotationStart.y,y)].map(Math.round),gesture=state.annotationGesture;state.annotationStart=null;state.annotationGesture=null;if(gesture?.kind!=='draw'||b[2]-b[0]<3||b[3]-b[1]<3)return;
  const label=$('#correction-class-choice')?.value;if(!label)return;state.correctionBoxes.push({classe:label,boite:b});renderCorrectionList()
});
$('#modal').addEventListener('close',()=>{state.annotationMode=false;state.correctionBoxes=[];state.currentReportId=null});
function updateClock(){const now=new Date();$('#date-now').textContent=new Intl.DateTimeFormat('fr-FR',{dateStyle:'full'}).format(now);$('#time-now').textContent=new Intl.DateTimeFormat('fr-FR',{timeStyle:'medium'}).format(now)}
updateClock();setInterval(updateClock,1000);window.addEventListener('hashchange',()=>renderPage(location.hash.slice(1)||'assistant'));window.addEventListener('keydown',e=>{if(e.key==='Escape'){$('#sidebar').classList.remove('open');$('#mobile-overlay').classList.remove('show')}});window.addEventListener('beforeunload',stopCamera);
window.addEventListener('resize',()=>{layoutInspectionCanvas();state.analyticsCharts.forEach(chart=>{try{chart.resize()}catch{}})});
loadBase(true).then(()=>renderPage(location.hash.slice(1)||'assistant')).catch(()=>renderPage('assistant'));
