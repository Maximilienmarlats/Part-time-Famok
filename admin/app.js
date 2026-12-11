import {AuthError, addSupervisor, publishFleetReport, readFleetReports, clearApiKey, correctRecord, deactivateSupervisor, dispatchAlerts, readSupervisors, setExitScan, downloadSessionCsv, readAlertPreview, readAlerts, hasApiKey, isLive, issueDeviceToken, readAudit, readData, readMe, readSession, resendStartQr, revokeDeviceToken, saveRecord, removeFamoco, setApiKey, streamSession} from './data.js';

const icons = {
  grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  device:'<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 5h4M11 18h2"/>',
  building:'<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 7h1m4 0h1M9 11h1m4 0h1M10 21v-6h4v6"/>',
  users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/><circle cx="9" cy="7" r="4"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18m-13 4h2m4 0h2"/>',
  check:'<path d="m5 12 4 4L19 6"/>',
  clipboard:'<rect x="5" y="4" width="14" height="17" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/><path d="m9 13 2 2 4-4"/>',
  arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',
  refresh:'<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-2l2 3M4 16l2 3a7 7 0 0 0 12-2"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
  x:'<path d="m6 6 12 12M6 18 18 6"/>',
  edit:'<path d="m15 5 4 4M4 20l4-1L20 7a2.8 2.8 0 0 0-4-4L4 15l-1 6Z"/>',
  trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  badge:'<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="12" cy="10" r="3"/><path d="M8 17c1-2 2.4-3 4-3s3 1 4 3M10 3v2h4V3"/>',
  menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
  chevL:'<path d="m15 6-6 6 6 6"/>',
  chevR:'<path d="m9 6 6 6-6 6"/>',
  scan:'<path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3M7 12h10"/>',
  eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>'
};
const icon = name => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.grid}</svg>`;
const escape = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = selector => document.querySelector(selector);
const nav = [
  ['overview','Vue d’ensemble','grid','Les informations du campus, au même endroit.','Nouvelle inscription'],
  ['planning','Planning','calendar','Le calendrier des activités, par jour, semaine ou mois.','Créer une activité'],
  ['famocos','Famoco','device','Le parc de terminaux et leurs salles d’affectation.','Ajouter un Famoco'],
  ['rooms','Salles','building','Les espaces du campus, leurs terminaux et leurs activités.','Ajouter une salle'],
  ['students','Étudiants','users','Les étudiants et leurs cartes enregistrées.','Ajouter un étudiant'],
  ['activities','Activités','clock','Les séances prévues pour la journée sélectionnée.','Créer une activité'],
  ['registrations','Inscriptions','clipboard','Les inscriptions des étudiants aux activités du campus.','Nouvelle inscription'],
  ['sessions','Appels','scan','Les appels réalisés depuis les terminaux Famoco (partie 3).',''],
  ['supervisors','Encadrants','badge','Badges de la pédagogie : ouvrir et terminer un appel, valider une présence sans carte.',''],
  ['alerts','Alertes','mail','E-mails automatiques aux étudiants qui accumulent les absences non justifiées.',''],
  ['security','Sécurité','shield','Journal d’audit infalsifiable, présence des terminaux et état de leurs jetons.','']
];
const state = {view:'week',calRoom:'',page:'overview',data:null,search:'',room:'',day:'2026-10-05',loading:false,error:'',sync:null,form:null,deleting:null};
const dateFormatter = new Intl.DateTimeFormat('fr-FR',{day:'numeric',month:'long',timeZone:'Indian/Reunion'});
const timeFormatter = new Intl.DateTimeFormat('fr-FR',{hour:'2-digit',minute:'2-digit',timeZone:'Indian/Reunion'});
const time = value => timeFormatter.format(new Date(value));
const fullDate = value => `${dateFormatter.format(new Date(value))} · ${time(value)}`;
function reunionDay(value) { const d=new Date(new Date(value).getTime()+4*3600000); return d.toISOString().slice(0,10); }
function dayBounds() { const start=new Date(`${state.day}T00:00:00+04:00`).getTime();return [start,start+86400000]; }
function dailyActivities() { const [a,b]=dayBounds();return state.data.activities.filter(x=>new Date(x.starts_at)<b&&new Date(x.ends_at)>a).sort((x,y)=>new Date(x.starts_at)-new Date(y.starts_at)); }
const roomById = id => state.data.rooms.find(row=>row.id===id);
const studentById = id => state.data.students.find(row=>row.id===id);
const activityById = id => state.data.activities.find(row=>row.id===id);
const initials = name => name.split(/\s+/).slice(0,2).map(n=>n[0]).join('').toUpperCase();
const shortName = value => value.replace(/ fictif| — fictif/g,'');
const pill = (text,tone='') => `<span class="pill ${tone}">${escape(text)}</span>`;
const empty = (title,message) => `<div class="empty"><strong>${escape(title)}</strong>${escape(message)}</div>`;
const person = (s,id=0) => s ? `<div class="person"><span class="avatar tone${id%4}">${escape(initials(s.nom))}</span><div><button class="record-link" data-detail="students" data-id="${s.id}">${escape(s.nom)}</button><small>${escape(s.student_card_id)}</small></div></div>` : '<span>Étudiant absent</span>';
const detailButton = (type,id) => `<button class="icon-button" data-detail="${type}" data-id="${id}" aria-label="Voir les détails">${icon('arrow')}</button>`;
function hydrateIcons() {document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));}
function renderNavigation() {
  $('#navigation').innerHTML=nav.map(([key,label,name])=>`<a href="#${key}" class="nav-link ${state.page===key?'active':''}" ${state.page===key?'aria-current="page"':''}>${icon(name)}<span>${label}</span>${state.data&&state.data[key]?`<span class="nav-count">${state.data[key].length}</span>`:''}</a>`).join('');
}
function setPage() {
  const page=location.hash.slice(1)||'overview';state.page=nav.some(n=>n[0]===page)?page:'overview';
  if(state.page==='security'&&state.data)loadAudit();
  if(state.page==='alerts'&&state.data)loadAlerts();
  if(state.page==='supervisors'&&state.data)loadSupervisors();
  state.search='';state.room='';$('#sidebar').classList.remove('open');$('#menu-toggle').setAttribute('aria-expanded','false');render();
}
function render() {
  const searchFocused = document.activeElement?.id === 'search';
  const calScroll = $('.cal-scroll')?.scrollTop;
  const current=nav.find(n=>n[0]===state.page);
  $('#page-title').textContent=current[1];$('#breadcrumb-page').textContent=current[1];$('#page-subtitle').textContent=current[3];$('#add-label').textContent=current[4];
  const dateRelevant=['overview','activities','rooms'].includes(state.page);
  $('.toolbar-left').hidden=!dateRelevant;
  $('#add-button').disabled=!state.data || !!state.error;
  $('#add-button').hidden=!current[4];
  renderNavigation();
  if (!state.data) $('#content').innerHTML=state.error?empty('Connexion indisponible','Vérifie que l’API fonctionne, puis clique sur Actualiser.'): '<div class="loading">Chargement des données…</div>';
  else $('#content').innerHTML=state.page==='overview'?overview():state.page==='rooms'?roomsView():state.page==='planning'?calendarView():state.page==='security'?securityView():state.page==='alerts'?alertsView():state.page==='supervisors'?supervisorsView():listView();
  if (calScroll!==undefined && $('.cal-scroll')) $('.cal-scroll').scrollTop=calScroll;
  $('#connection-message').innerHTML=state.error?`<div class="banner error">${escape(state.error)} ${state.data?'Les dernières données chargées restent affichées.':''}</div>`:'';
  $('#sync-label').textContent=isLive?(state.sync?`Dernière lecture · ${new Intl.DateTimeFormat('fr-FR',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'Indian/Reunion'}).format(state.sync)} (UTC+4)`:'Connexion à l’API…'):'Démo interactive · modifications temporaires';
  hydrateIcons();
  if (searchFocused && $('#search')) $('#search').focus();
}
// ---------------------------------------------------------------- Récap hebdomadaire du parc (tableau de bord)
async function loadFleetReport(id){
  if(!isLive){state.fleetReport={error:'Disponible avec l’API lancée.'};return;}
  state.fleetReport={...(state.fleetReport||{}),loading:true};
  try{state.fleetReport=await readFleetReports(id);}catch(error){if(error instanceof AuthError){state.fleetReport=null;return askLogin(error.message);}state.fleetReport={error:error.message};}
  if(state.page==='overview')render();
}
function fleetReportPanel(){
  if(!isLive)return '';
  const f=state.fleetReport;
  if(!f){loadFleetReport();return '';}
  if(f.error)return '';
  const head=(sub,actions='')=>`<div class="panel-heading"><div><h2>Récap hebdomadaire du parc</h2><p class="panel-sub">${sub}</p></div><div class="report-actions">${actions}<button class="button" data-report-publish>${icon('refresh')}Publier maintenant</button></div></div>`;
  if(!f.report)return `<section class="panel fleet-report">${head(f.loading?'Chargement…':'Aucun récap publié pour l’instant : le premier paraîtra lundi à 8 h, ou tout de suite avec « Publier maintenant ».')}</section>`;
  const r=f.report,s=r.data.summary;
  const choose=f.list.length>1?`<select id="report-week" aria-label="Choisir une semaine">${f.list.map(x=>`<option value="${x.id}" ${x.id===r.id?'selected':''}>${escape(x.title.replace('Récap du parc ',''))}${x.trigger==='manual'?' · à la demande':''}</option>`).join('')}</select>`:'';
  const chips=[['Alertes',s.issues,s.issues?'red':'green'],['Appels',s.sessions,''],['Oubliés (fermés auto.)',s.auto_closed,s.auto_closed?'orange':''],['Cartes lues',s.cards,''],['Hors ligne',s.offline,s.offline?'blue':''],['Sans carte',s.manual,s.manual?'purple':''],['Échecs de connexion',s.auth_failures,s.auth_failures?'orange':'']].map(([l,v,t])=>`<div class="report-chip ${t}"><strong>${v}</strong><span>${l}</span></div>`).join('');
  const todo=r.data.to_fix.length?`<div class="report-todo"><h3>À traiter</h3>${r.data.to_fix.map(t=>`<div class="report-todo-row"><strong>${escape(shortName(t.nom))}</strong> <span class="muted">· ${escape(t.salle)}</span><span>${t.problems.map(escape).join(' · ')}</span></div>`).join('')}</div>`:`<p class="report-ok">${icon('check')}Tous les terminaux en service sont en ordre.</p>`;
  return `<section class="panel fleet-report">${head(`${escape(r.title)} · publié le ${escape(fullDate(r.created_at))}${r.trigger==='schedule'?' (automatique)':' (à la demande)'}`,`${choose}<button class="button" data-report-detail="${r.id}">Détail</button>`)}<div class="report-chips">${chips}</div>${todo}</section>`;
}
function openFleetReportDetail(){
  const r=state.fleetReport?.report;if(!r)return;
  const rows=r.data.terminals.map(t=>{const w=t.week,bat=t.battery_percent==null?'—':`${t.battery_percent} %${t.charging?' ⚡':''}`;const iss=t.issues.map(i=>`<div class="fleet-issue ${i.severity}">${escape(i.message)}</div>`).join('');return `<tr><td>${escape(shortName(t.nom))}<div class="cell-meta">${escape(t.salle)} · ${t.last_seen_at?`vu le ${escape(fullDate(t.last_seen_at))}`:'jamais vu'}</div></td><td>${escape(bat)}</td><td>${t.nfc_enabled==null?'—':t.nfc_enabled?'Activé':pill('Désactivé','red')}</td><td class="mono">${escape(t.app_version||'—')}</td><td>${w.sessions}${w.auto_closed?`<div class="cell-meta">${w.auto_closed} oublié(s)</div>`:''}</td><td>${w.cards}</td><td>${w.offline}</td><td>${w.manual}</td><td class="fleet-issues">${iss||'—'}</td></tr>`;}).join('');
  $('#detail-content').innerHTML=`<header class="dialog-heading"><div><div class="eyebrow">RÉCAP DU PARC</div><h2>${escape(r.title)}</h2></div><button class="icon-button" data-close="detail-dialog" aria-label="Fermer">${icon('x')}</button></header><div class="detail-body"><div class="table-wrap"><table><thead><tr><th>Terminal</th><th>Batterie</th><th>NFC</th><th>App</th><th>Appels</th><th>Cartes</th><th>Hors ligne</th><th>Sans carte</th><th>Alertes</th></tr></thead><tbody>${rows}</tbody></table></div><details class="report-text"><summary>Version texte (à copier)</summary><pre class="mail-body">${escape(r.body)}</pre></details></div>`;
  $('#detail-dialog').classList.add('wide');
  if(!$('#detail-dialog').open)$('#detail-dialog').showModal();
}

function stat(label,value,symbol,tag,note,tone='') {return `<article class="stat"><div class="stat-top"><span>${label}</span><span class="stat-icon">${icon(symbol)}</span></div><div class="stat-number">${value.toString().padStart(2,'0')}</div><div class="stat-bottom">${pill(tag,tone)}<span>${note}</span></div><div class="stat-accent"></div></article>`;}
function overview() {
  const d=state.data,activities=dailyActivities(),ids=new Set(activities.map(a=>a.id)),regs=d.registrations.filter(r=>ids.has(r.activity_id));
  const allocated=new Set(d.famocos.map(f=>f.room_id)).size;
  const issues=d.famocos.filter(f=>!roomById(f.room_id)).length+d.registrations.filter(r=>!studentById(r.student_id)||!activityById(r.activity_id)).length;
  return `${fleetReportPanel()}<div class="stats">${stat('Terminaux Famoco',d.famocos.length,'device',`${allocated} salles`,'affectations','teal')}${stat('Étudiants',d.students.length,'users',`${d.students.length} cartes`,'enregistrées','blue')}${stat('Activités du jour',activities.length,'calendar','Planning','journée sélectionnée','purple')}${stat('Inscriptions du jour',regs.length,'clipboard',`${d.registrations.length} au total`,'dans le campus')}</div>
  <div class="dashboard-grid"><div class="stack"><section class="panel"><div class="panel-heading"><div><h2>Le planning des salles</h2><p class="panel-sub">${escape(dateFormatter.format(new Date(`${state.day}T12:00:00+04:00`)))} · heure de La Réunion</p></div><a class="text-button" href="#planning">Ouvrir le planning ${icon('arrow')}</a></div>${schedule(activities)}</section>
  <section class="panel"><div class="panel-heading"><div><h2>Inscriptions du campus</h2><p class="panel-sub">Étudiants et activités associées</p></div><a class="text-button" href="#registrations">Tout voir ${icon('arrow')}</a></div>${registrationTable(d.registrations.slice(0,5))}<div class="table-bottom"><span>${Math.min(5,d.registrations.length)} inscriptions sur ${d.registrations.length}</span><span>Toutes dates</span></div></section></div>
  <div class="stack"><section class="panel"><div class="panel-heading"><h2>Les salles</h2>${pill(`${d.rooms.length} espaces`)}</div><div class="rooms-list">${d.rooms.map(r=>{const n=activities.filter(a=>a.room_id===r.id).length;return `<button class="room-row" data-detail="rooms" data-id="${r.id}"><span class="room-symbol">${icon('building')}</span><span><strong>${escape(r.nom)}</strong><small>${d.famocos.filter(f=>f.room_id===r.id).length} Famoco</small></span>${pill(n?`${n} activité${n>1?'s':''}`:'Sans activité',n?'blue':'')}</button>`;}).join('')||empty('Aucune salle','Ajoute une première salle.')}</div></section>
  <section class="panel integrity"><div class="integrity-title">${icon('shield')} Cohérence des données</div><p>${issues?'Des références sont absentes dans les données chargées.':'Les terminaux et inscriptions sont associés à des références existantes.'}</p><div class="check-row"><span>Références vérifiées</span><strong>${issues?`${issues} à vérifier`:'Aucune anomalie'}</strong></div></section>
  <section class="panel summary-card"><h3>Répartition des terminaux</h3><div class="distribution">${d.rooms.map(r=>`<span style="flex:${d.famocos.filter(f=>f.room_id===r.id).length}" title="${escape(r.nom)}"></span>`).join('')}</div>${d.rooms.map(r=>`<div class="distribution-label"><span>${escape(r.nom)}</span><b>${d.famocos.filter(f=>f.room_id===r.id).length} Famoco</b></div>`).join('')}</section></div></div>`;
}
function schedule(activities) {
  if (!state.data.rooms.length) return empty('Aucun planning','Crée une salle pour commencer.');
  const [start]=dayBounds();
  const min=activities.length?Math.max(0,Math.min(8,...activities.map(a=>Math.floor((new Date(a.starts_at)-start)/3600000)))):8;
  const max=activities.length?Math.min(24,Math.max(18,...activities.map(a=>Math.ceil((new Date(a.ends_at)-start)/3600000)))):18;
  const range=max-min;
  const ticks=Array.from({length:6},(_,i)=>`<span style="left:${i*20}%">${String(Math.round(min+i*range/5)).padStart(2,'0')}:00</span>`).join('');
  return `<div class="schedule"><div class="timeline"><div></div><div class="time-head">${ticks}</div>${state.data.rooms.map(r=>{const rows=activities.filter(a=>a.room_id===r.id);return `<div class="room-label">${escape(r.nom)}<small>${state.data.famocos.filter(f=>f.room_id===r.id).length} terminal${state.data.famocos.filter(f=>f.room_id===r.id).length>1?'s':''}</small></div><div class="time-track">${rows.map((a,i)=>{const from=Math.max(min,(new Date(a.starts_at)-start)/3600000),to=Math.min(max,(new Date(a.ends_at)-start)/3600000);const reg=state.data.registrations.filter(r=>r.activity_id===a.id).length;return `<button class="event ${i%2?'purple':''}" style="left:${(from-min)/range*100}%;width:${(to-from)/range*100}%" data-detail="activities" data-id="${a.id}" title="${escape(a.nom)} · ${time(a.starts_at)}–${time(a.ends_at)} · ${reg} inscription(s)"><strong>${escape(shortName(a.nom))}</strong><small>${time(a.starts_at)}–${time(a.ends_at)} · ${reg} inscrit${reg>1?'s':''}</small></button>`;}).join('')||'<span class="track-empty">Aucune activité prévue</span>'}</div>`;}).join('')}</div><div class="schedule-legend"><span><span class="legend-dot"></span>Activité planifiée</span><span><span class="legend-dot purple"></span>Séance suivante</span><span class="legend-end">Cliquer pour voir les détails</span></div></div>`;
}
// ---------------------------------------------------------------- Appels (partie 3)
const SESSION_STATUS={open:['En cours','orange'],closed:['Terminé','green']};
const RECORD_STATUS={present:['Présent','green'],absent:['Absent','red'],pending:['Non scanné','']};
const CORRECTION_CHOICES={justified:'Absence justifiée',present:'Présent (présence reconnue)',absent:'Absent (non justifié)'};
// Corrections possibles selon l'état effectif (mêmes règles que le serveur : une correction doit changer quelque chose).
const correctionChoices=r=>r.status==='present'?['absent']:r.justified?['present','absent']:['justified','present'];
function recordLine(x,r){
  const [l,t]=r.justified?['Absent justifié','amber']:RECORD_STATUS[r.status];
  const notes=[r.scanned_at&&r.status==='present'?`${r.method==='manual'?'Validé sans carte':'Scanné'} à ${time(r.scanned_at)}`:'',r.late_minutes?`${r.late_minutes} min de retard`:'',r.offline?'lu hors ligne':'',r.left_at?`sortie à ${time(r.left_at)}`:''].filter(Boolean).join(' · ');
  const fix=r.correction?`<small class="correction-note">Corrigé par ${escape(r.correction.author)} le ${escape(fullDate(r.correction.created_at))} : ${escape(r.correction.reason)}</small>`:'';
  const badges=(r.late_minutes?pill('Retard','orange'):'')+(r.offline?pill('Hors ligne','blue'):'')+(r.method==='manual'?pill('Sans carte','purple'):'')+(r.early_leave_minutes?pill(`Parti ${r.early_leave_minutes} min avant`,'red'):'')+pill(l,t);
  const action=x.status==='closed'&&isLive?`<button class="text-button" data-correct="${x.id}:${r.student_id}">Corriger</button>`:'';
  return `<div class="detail-item attendance-row"><span>${escape(r.nom)}${notes?`<small>${escape(notes)}</small>`:''}${fix}</span><span class="attendance-badges">${badges}${action}</span></div>`;
}
let correcting=null;
function openCorrection(sessionId,studentId){
  const x=currentSession,r=x?.records.find(r=>r.student_id===studentId);if(!r)return;
  correcting={sessionId,studentId};
  $('#correct-title').textContent=r.nom;
  $('#correct-status').innerHTML=correctionChoices(r).map(k=>`<option value="${k}">${escape(CORRECTION_CHOICES[k])}</option>`).join('');
  $('#correct-reason').value='';$('#correct-error').textContent='';
  $('#correct-dialog').showModal();$('#correct-reason').focus();
}
let currentSession=null;
const sessionFor=activityId=>state.data.sessions.find(x=>x.activity.id===activityId);
const famocoName=id=>{const f=state.data.famocos.find(f=>f.id===id);return f?shortName(f.nom):'Terminal supprimé';};
function sessionTable(rows){
  if(!rows.length)return empty('Aucun appel','Les appels lancés depuis un terminal Famoco apparaîtront ici.');
  return `<div class="table-wrap"><table><thead><tr><th>Activité · UTC+4</th><th>Terminal</th><th>Statut</th><th>Présents</th><th>Absents</th><th>Non scannés</th><th><span class="sr-only">Détails</span></th></tr></thead><tbody>${rows.map(x=>{const [label,tone]=SESSION_STATUS[x.status],c=x.counts;return `<tr><td><button class="record-link" data-session="${x.id}">${escape(shortName(x.activity.nom))}</button><div class="cell-meta">${escape(fullDate(x.activity.starts_at))} · ${escape(roomById(x.room_id)?.nom||`Salle ${x.room_id}`)}</div></td><td>${escape(famocoName(x.famoco_id))}</td><td>${pill(label,tone)}${x.auto_closed?`<div class="cell-meta">fermé automatiquement</div>`:''}</td><td>${c.present} / ${c.registered}${c.late?`<div class="cell-meta">dont ${c.late} en retard</div>`:''}</td><td>${x.status==='closed'?c.absent:'—'}${c.justified?`<div class="cell-meta">dont ${c.justified} justifiée${c.justified>1?'s':''}</div>`:''}</td><td>${c.pending}</td><td><button class="icon-button" data-session="${x.id}" aria-label="Voir l’appel">${icon('arrow')}</button></td></tr>`;}).join('')}</tbody></table></div><div class="table-bottom">${rows.length} appel(s)</div>`;
}
async function openSession(id){
  let x;
  try{x=await readSession(id);}catch(error){return toast(`Impossible de charger l’appel. ${error.message}`);}
  currentSession=x;
  const [label]=SESSION_STATUS[x.status],c=x.counts;
  const body=row('Salle',x.salle.nom)+row('Terminal',famocoName(x.famoco_id))+row('Activité · UTC+4',`${fullDate(x.activity.starts_at)} → ${time(x.activity.ends_at)}`)+row('Statut',label)+row('Appel lancé',fullDate(x.started_at)+(x.opened_by?` · badge ${x.opened_by.nom}`:'')+(x.qr_confirmed_at?` · QR-code scanné par le responsable à ${time(x.qr_confirmed_at)}`:''))+row('Appel terminé',x.ended_at?fullDate(x.ended_at)+(x.closed_by?` · badge ${x.closed_by.nom}`:'')+(x.auto_closed?' · automatiquement (appel oublié)':''):'—')+(x.exit_scan?row('Sorties pointées',`${c.left||0} dont ${c.early_leave||0} départ(s) anticipé(s)`):'')+row('Résultat',`${c.present} présent(s) dont ${c.late||0} en retard · ${c.absent} absent(s) dont ${c.justified||0} justifiée(s) · ${c.pending} non scanné(s) · ${c.registered} inscrit(s)`)
    +`<div class="detail-section"><h3>Étudiants</h3>${x.status==='closed'&&isLive?'<p class="panel-sub correction-help">Appel terminé : « Corriger » ajoute une absence justifiée ou une présence reconnue. Rien n’est effacé, l’historique reste consultable.</p>':''}${x.records.length?x.records.map(r=>recordLine(x,r)).join(''):'<p class="panel-sub">Aucun inscrit.</p>'}</div>`;
  const live=x.status==='open'&&isLive?`<span class="live-pill" id="live-pill">Connexion au direct…</span>`:'';
  const actions=`<div class="session-actions"><button class="button" data-export="${x.id}">${icon('arrow')}Exporter en CSV</button>${live}</div>`;
  $('#detail-content').innerHTML=`<header class="dialog-heading"><div><div class="eyebrow">APPEL</div><h2>${escape(x.activity.nom)}</h2></div><button class="icon-button" data-close="detail-dialog" aria-label="Fermer">${icon('x')}</button></header><div class="detail-body">${actions}${body}</div>`;
  if(!$('#detail-dialog').open)$('#detail-dialog').showModal();
  if(x.status==='open'&&isLive&&liveSession!==id)followSession(id);
  else if(liveSession===id)setLive(liveState,liveText);  // la fiche est redessinée : on garde le dernier message
}
// Suivi en direct d'un appel ouvert : chaque scan rafraîchit la fiche, sans recharger toute la page.
let liveSession=null,liveAbort=null,liveState='connecting',liveText='';
function setLive(stateName,text=''){liveState=stateName;liveText=text;const el=$('#live-pill');if(!el)return;el.dataset.state=stateName;el.textContent=text||{connecting:'Connexion au direct…',live:'En direct',ended:'Appel terminé',error:'Direct interrompu'}[stateName];}
function stopLive(){liveAbort?.abort();liveAbort=null;liveSession=null;liveState='connecting';liveText='';}
async function followSession(id){
  stopLive();liveSession=id;liveAbort=new AbortController();const signal=liveAbort.signal;
  for(let attempt=0;attempt<20&&!signal.aborted;attempt++){
    try{
      await streamSession(id,(name,data)=>{
        if(name==='snapshot')setLive('live');
        if(name==='scan'){setLive('live',`En direct · ${data.nom} vient de scanner`);openSession(id);}
        if(name==='closed'){setLive('ended');openSession(id);refresh(true);}
      },signal);
      if(liveState==='ended')break;
    }catch(error){if(signal.aborted)return;if(error instanceof AuthError)return askLogin(error.message);setLive('error');}
    await new Promise(r=>setTimeout(r,2000));
  }
  if(liveSession===id&&!signal.aborted&&liveState!=='ended')setLive('error');
}
function presence(f){
  if(!isLive)return '';
  if(!f.device_token_issued_at)return `<span class="presence off" title="Aucun jeton : le terminal est refusé">sans jeton</span>`;
  if(f.online)return `<span class="presence on" title="Dernière requête : ${escape(fullDate(f.last_seen_at))}">en ligne</span>`;
  return `<span class="presence idle" title="${f.last_seen_at?`Vu le ${escape(fullDate(f.last_seen_at))}`:'Jamais vu'}">${f.last_seen_at?`vu ${escape(sinceText(f.last_seen_at))}`:'jamais vu'}</span>`;
}
function sinceText(value){const m=Math.round((Date.now()-new Date(value))/60000);if(m<60)return `il y a ${m} min`;const h=Math.round(m/60);if(h<48)return `il y a ${h} h`;return `le ${dateFormatter.format(new Date(value))}`;}
const AUDIT_LABELS={'auth.failed':['Connexion refusée','red'],'auth.locked':['IP bloquée','red'],'device_token.issued':['Jeton émis','blue'],'device_token.revoked':['Jeton révoqué','orange'],'device.ip_changed':['Terminal : nouvelle IP','orange'],'famoco.created':['Terminal ajouté','green'],'famoco.updated':['Terminal modifié',''],'famoco.deleted':['Terminal supprimé','orange'],'session.started':['Appel démarré','green'],'session.closed':['Appel terminé','green'],'export.csv':['Export CSV','purple'],'attendance.corrected':['Présence corrigée','amber'],'absence_alert.created':['Alerte d’absences','amber'],'absence_alert.sent':['E-mail d’alerte envoyé','green'],'absence_alert.failed':['E-mail d’alerte en échec','red'],'attendance.manual':['Présence sans carte','purple'],'supervisor.added':['Badge encadrant ajouté','blue'],'supervisor.deactivated':['Badge encadrant désactivé','orange'],'supervisor.badge_refused':['Badge encadrant refusé','red'],'activity.options':['Option d’activité',''],'fleet_report.published':['Récap du parc publié','green'],'qr_start.sent':['QR-code de démarrage envoyé','blue'],'qr_start.resent':['QR-code renvoyé','blue'],'qr_start.failed':['QR-code : échec d’envoi','red'],'qr_start.skipped':['QR-code : aucun destinataire','amber'],'qr_start.confirmed':['Appel lancé par QR-code','green'],'qr_start.refused':['Lien QR-code invalide','red']};
async function loadAudit(){
  if(!isLive){state.audit={error:'Disponible avec l’API lancée.'};return render();}
  state.audit={loading:true};render();
  try{state.audit=await readAudit();}catch(error){if(error instanceof AuthError)return askLogin(error.message);state.audit={error:error.message};}
  render();
}
// ---------------------------------------------------------------- Pointage de sortie (option Famoco d'une activité)
const exitEnabled=id=>!!(state.data.options||[]).find(o=>o.activity_id===id&&o.exit_scan);
function exitScanControl(id){
  const on=exitEnabled(id);
  return `<div class="detail-section"><h3>Pointage de sortie</h3><p class="panel-sub">${on?'Activé : les étudiants rebadgent en partant, les départs anticipés sont repérés.':'Désactivé : seule l’entrée est pointée.'}</p>${isLive?`<button class="button" data-exit-toggle="${id}" data-exit-on="${on?1:0}">${on?'Désactiver':'Activer'} le pointage de sortie</button>`:''}</div>`;
}
// ---------------------------------------------------------------- Démarrage par QR-code (v6, QR_START_REQUIRED)
const QR_STATUS={pending:'Pas encore envoyé',sent:'Envoyé',failed:'Échec d’envoi (nouvel essai automatique)',skipped:'Non envoyé : aucun destinataire',confirmed:'Appel lancé par le responsable'};
function qrStartControl(id,activity){
  if(!isLive)return '';
  const inv=(state.data.invitations||[]).find(i=>i.activity_id===id);
  const who=row('Responsable',activity.responsable_email||'Non renseigné (à défaut : PEDAGO_EMAIL)');
  if(!state.data.qrStart)return `<div class="detail-section"><h3>Démarrage par QR-code</h3><div class="qr-rows">${who}</div><p class="panel-sub">Désactivé (QR_START_REQUIRED=false) : le terminal ouvre l’appel seul.</p></div>`;
  if(!inv)return `<div class="detail-section"><h3>Démarrage par QR-code</h3><div class="qr-rows">${who}</div><p class="panel-sub">Le QR-code part au responsable 15 min avant le début ; l’appel s’ouvre quand il l’a scanné.</p></div>`;
  const status=inv.expired?'Expiré : l’appel n’a pas été lancé':QR_STATUS[inv.status];
  const sent=inv.sent_at?row('Envoyé',`${fullDate(inv.sent_at)} à ${inv.recipient_hint||'?'}${inv.attempts>1?` · ${inv.attempts} envois`:''}`):'';
  const done=inv.confirmed_at?row('Lancé',`${fullDate(inv.confirmed_at)}${inv.confirmed_ip?` · IP ${inv.confirmed_ip}`:''}`):'';
  const canResend=inv.status!=='confirmed'&&!inv.expired;
  return `<div class="detail-section"><h3>Démarrage par QR-code</h3><div class="qr-rows">${who}${row('État',status)}${sent}${done}</div>${inv.error?`<p class="cell-meta alert-error">${escape(inv.error)}</p>`:''}${canResend?`<button class="button" data-qr-resend="${inv.id}" data-qr-activity="${id}">Renvoyer le QR-code</button>`:''}</div>`;
}
async function resendQr(invitationId,activityId){
  try{const inv=await resendStartQr(invitationId);state.data.invitations=[...(state.data.invitations||[]).filter(i=>i.id!==inv.id),inv];toast(inv.status==='sent'?'QR-code renvoyé : l’ancien lien ne fonctionne plus.':`QR-code non envoyé. ${inv.error||''}`);openDetail('activities',activityId);}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);toast(`Envoi impossible. ${error.message}`);}
}
async function toggleExit(id,on){
  try{const o=await setExitScan(id,!on);state.data.options=[...(state.data.options||[]).filter(x=>x.activity_id!==id),o];toast(o.exit_scan?'Pointage de sortie activé.':'Pointage de sortie désactivé.');openDetail('activities',id);}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);toast(`Modification impossible. ${error.message}`);}
}

// ---------------------------------------------------------------- Encadrants
async function loadSupervisors(){
  if(!isLive){state.supervisors={error:'Disponible avec l’API lancée.'};return render();}
  state.supervisors={loading:true};render();
  try{state.supervisors={rows:await readSupervisors()};}catch(error){if(error instanceof AuthError)return askLogin(error.message);state.supervisors={error:error.message};}
  render();
}
function supervisorsView(){
  const v=state.supervisors||{};
  if(v.loading)return '<div class="loading">Lecture des encadrants…</div>';
  if(v.error)return empty('Encadrants indisponibles',v.error);
  if(!v.rows)return '<div class="loading">Chargement…</div>';
  const form=`<section class="panel supervisor-add"><form id="supervisor-form" class="supervisor-form"><div><h2>Enregistrer un badge</h2><p class="panel-sub">L’identifiant tel que lu par le terminal (UID NFC). Il n’est jamais stocké en clair : seuls ses 4 derniers caractères restent visibles.</p></div><label>Nom<input name="nom" required maxlength="120" placeholder="Camille Pédago"></label><label>Badge<input name="card_id" required maxlength="80" autocomplete="off" spellcheck="false" placeholder="04A1B2C3D4"></label><button class="button primary" type="submit">${icon('plus')}Enregistrer</button><p id="supervisor-error" class="form-error" role="alert"></p></form></section>`;
  const rows=v.rows.map(s=>`<tr class="${s.active?'':'inactive-row'}"><td>${escape(s.nom)}</td><td class="mono">${escape(s.card_hint)}</td><td>${s.active?pill('Actif','green'):pill('Désactivé')}</td><td>${escape(fullDate(s.created_at))}</td><td>${s.active?`<button class="text-button" data-supervisor-off="${s.id}">Désactiver</button>`:''}</td></tr>`).join('');
  return form+`<section class="panel">${v.rows.length?`<div class="table-wrap"><table><thead><tr><th>Encadrant</th><th>Badge</th><th>État</th><th>Enregistré · UTC+4</th><th><span class="sr-only">Action</span></th></tr></thead><tbody>${rows}</tbody></table></div>`:empty('Aucun encadrant','Enregistrez le badge des membres de la pédagogie. Avec SUPERVISOR_BADGE_REQUIRED=true, ils sont seuls à pouvoir ouvrir et terminer un appel.')}</section>`;
}

// ---------------------------------------------------------------- Alertes d'absences
const ALERT_STATUS={pending:['À envoyer','blue'],sent:['Envoyé','green'],failed:['Échec','red'],skipped:['Non envoyé','amber']};
async function loadAlerts(){
  if(!isLive){state.alerts={error:'Disponible avec l’API lancée.'};return render();}
  state.alerts={loading:true};render();
  try{state.alerts={rows:await readAlerts()};}catch(error){if(error instanceof AuthError)return askLogin(error.message);state.alerts={error:error.message};}
  render();
}
function alertsView(){
  const a=state.alerts||{};
  if(a.loading)return '<div class="loading">Lecture des alertes…</div>';
  if(a.error)return empty('Alertes indisponibles',a.error);
  if(!a.rows)return '<div class="loading">Chargement…</div>';
  const failed=a.rows.filter(r=>r.status==='failed'||r.status==='pending').length;
  const intro=`<section class="panel alert-intro"><div class="panel-heading"><div><h2>Comment ça marche</h2><p class="panel-sub">À la fin de chaque appel, un étudiant qui atteint le seuil d’absences <strong>non justifiées</strong> (3 sur 30 jours par défaut) reçoit un e-mail l’invitant à contacter la pédagogie. Au plus un e-mail par semaine et par étudiant, et seulement s’il y a de nouvelles absences. Une absence justifiée ne compte pas.</p></div><button class="button" data-alert-dispatch ${failed?'':'disabled'}>${icon('refresh')}Relancer les envois${failed?` (${failed})`:''}</button></div></section>`;
  if(!a.rows.length)return intro+`<section class="panel">${empty('Aucune alerte','Aucun étudiant n’a atteint le seuil d’absences non justifiées.')}</section>`;
  const rows=a.rows.map(r=>{const [l,t]=ALERT_STATUS[r.status];return `<tr><td><button class="record-link" data-detail="students" data-id="${r.student_id}">${escape(r.nom)}</button><div class="cell-meta">Déclenchée par ${escape(r.triggered_by)}</div></td><td>${r.absences}</td><td>${pill(l,t)}${r.error?`<div class="cell-meta alert-error">${escape(r.error)}</div>`:''}</td><td>${escape(fullDate(r.created_at))}</td><td>${r.sent_at?escape(fullDate(r.sent_at)):'—'}</td><td><button class="text-button" data-alert-preview="${r.id}">Voir l’e-mail</button></td></tr>`;}).join('');
  return intro+`<section class="panel"><div class="table-wrap"><table><thead><tr><th>Étudiant</th><th>Absences</th><th>État</th><th>Décidée · UTC+4</th><th>Envoyée</th><th><span class="sr-only">E-mail</span></th></tr></thead><tbody>${rows}</tbody></table></div><div class="table-bottom">${a.rows.length} alerte(s)</div></section>`;
}
async function previewAlert(id){
  let p;try{p=await readAlertPreview(id);}catch(error){if(error instanceof AuthError)return askLogin(error.message);return toast(`Aperçu impossible. ${error.message}`);}
  $('#detail-content').innerHTML=`<header class="dialog-heading"><div><div class="eyebrow">E-MAIL D’ALERTE</div><h2>${escape(p.subject)}</h2></div><button class="icon-button" data-close="detail-dialog" aria-label="Fermer">${icon('x')}</button></header><div class="detail-body">${p.reply_to?row('Réponses vers',p.reply_to):''}<pre class="mail-body">${escape(p.body)}</pre></div>`;
  if(!$('#detail-dialog').open)$('#detail-dialog').showModal();
}

function securityView(){
  const a=state.audit||{};
  if(a.loading)return '<div class="loading">Lecture du journal d’audit…</div>';
  if(a.error)return empty('Journal indisponible',a.error);
  if(!a.verification)return '<div class="loading">Chargement…</div>';
  const v=a.verification;
  const chain=`<section class="panel chain ${v.valid?'ok':'broken'}"><div class="chain-status"><span class="chain-mark" aria-hidden="true">${icon(v.valid?'shield':'x')}</span><div><h2>${v.valid?'Journal intact':'Journal altéré'}</h2><p class="panel-sub">${v.valid?`${v.events} événement(s) vérifié(s) un par un${v.keyed?', chaîne signée (HMAC-SHA256)':' — chaîne non signée : définir AUDIT_KEY'}.`:`Premier événement en défaut : n° ${escape(v.first_invalid_id)}. Un événement a été modifié, supprimé ou intercalé.`}</p></div></div>${v.head?`<div class="chain-head"><span>Empreinte de tête</span><code title="${escape(v.head)}">${escape(v.head.slice(0,16))}…</code></div>`:''}<button class="button" id="audit-verify">${icon('refresh')}Revérifier</button></section>`;
  const health=Object.fromEntries((a.fleet?.terminals||[]).map(t=>[t.id,t]));
  const issueCount=a.fleet?.issues||0;
  const battery=t=>t?.battery_percent==null?'—':`${t.battery_percent} %${t.charging?' ⚡':''}`;
  const issues=t=>(t?.issues||[]).map(i=>`<div class="fleet-issue ${i.severity}">${escape(i.message)}</div>`).join('');
  const fleet=`<section class="panel"><div class="panel-heading"><h2>Santé du parc</h2>${issueCount?pill(`${issueCount} alerte${issueCount>1?'s':''}`,'red'):pill('Aucune alerte','green')}</div>${a.fleet&&!a.fleet.epitech_available?'<p class="banner">EPITECH injoignable : les alertes « batterie avant une activité » sont incomplètes.</p>':''}<div class="table-wrap"><table><thead><tr><th>Terminal</th><th>Salle</th><th>Présence</th><th>Batterie</th><th>NFC</th><th>App</th><th>Alertes</th></tr></thead><tbody>${state.data.famocos.map(f=>{const t=health[f.id];return `<tr><td>${escape(shortName(f.nom))}<div class="cell-meta mono">FAM-${String(f.id).padStart(3,'0')} · ${escape(f.last_seen_ip||'—')}</div><div class="cell-meta">${f.device_token_issued_at?`Jeton émis le ${escape(fullDate(f.device_token_issued_at))}`:'Aucun jeton'}</div></td><td>${pill(roomById(f.room_id)?.nom||'—','blue')}</td><td>${presence(f)}</td><td>${escape(battery(t))}</td><td>${t?.nfc_enabled==null?'—':t.nfc_enabled?'Activé':pill('Désactivé','red')}</td><td class="mono">${escape(t?.app_version||'—')}</td><td class="fleet-issues">${issues(t)||'—'}</td></tr>`;}).join('')}</tbody></table></div></section>`;
  const events=`<section class="panel"><div class="panel-heading"><h2>Événements récents</h2>${pill(`${a.events.length} affichés`)}</div>${a.events.length?`<div class="table-wrap"><table><thead><tr><th>Quand · UTC+4</th><th>Événement</th><th>Par</th><th>Cible</th><th>IP</th><th>Réf.</th></tr></thead><tbody>${a.events.map(e=>{const [l,t]=AUDIT_LABELS[e.action]||[e.action,''];return `<tr><td>${escape(fullDate(e.at))}</td><td>${pill(l,t)}${e.details?.reason?`<div class="cell-meta">${escape(e.details.reason)}</div>`:''}</td><td class="mono">${escape(e.actor)}</td><td class="mono">${escape(e.target||'—')}</td><td class="mono">${escape(e.ip||'—')}</td><td class="mono" title="X-Request-ID">${escape((e.request_id||'').slice(0,8))}</td></tr>`;}).join('')}</tbody></table></div>`:empty('Aucun événement','Les connexions refusées, jetons, modifications et appels apparaîtront ici.')}</section>`;
  return `<div class="security-grid">${chain}${fleet}${events}</div>`;
}

// ---------------------------------------------------------------- Calendrier (heure de La Réunion, UTC+4 fixe)
const HOUR=48,MS_H=3600000,MS_D=86400000;
const addDays=(day,n)=>{const d=new Date(`${day}T12:00:00Z`);d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);};
const dayStartMs=day=>Date.parse(`${day}T00:00:00+04:00`);
const weekStart=day=>addDays(day,-((new Date(`${day}T12:00:00Z`).getUTCDay()+6)%7));
const monthStart=day=>`${day.slice(0,7)}-01`;
const fmt=o=>new Intl.DateTimeFormat('fr-FR',{timeZone:'UTC',...o});
const fDay=fmt({weekday:'short',day:'numeric'}),fDayLong=fmt({weekday:'long',day:'numeric',month:'long',year:'numeric'}),fMonth=fmt({month:'long',year:'numeric'}),fDM=fmt({day:'numeric',month:'short'}),fD=fmt({day:'numeric'});
const asDate=day=>new Date(`${day}T12:00:00Z`);
const hhmm=h=>`${String(Math.floor(h)).padStart(2,'0')}:${String(Math.round((h%1)*60)).padStart(2,'0')}`;
const roomTone=id=>Math.max(0,state.data.rooms.findIndex(r=>r.id===id))%6;
function setDay(day){state.day=day;$('#day').value=day;render();}
function shiftDay(n){setDay(addDays(state.day,n));}
function calShift(n){const d=state.day;if(state.view==='day')return setDay(addDays(d,n));if(state.view==='week')return setDay(addDays(d,7*n));const m=new Date(`${monthStart(d)}T12:00:00Z`);m.setUTCMonth(m.getUTCMonth()+n);setDay(m.toISOString().slice(0,10));}
function calActivities(){return state.data.activities.filter(a=>!state.calRoom||a.room_id===Number(state.calRoom));}
function calTitle(){
  if(state.view==='day')return fDayLong.format(asDate(state.day));
  if(state.view==='month')return fMonth.format(asDate(state.day));
  const a=weekStart(state.day),b=addDays(a,6);
  return a.slice(0,7)===b.slice(0,7)?`${fD.format(asDate(a))} – ${fDM.format(asDate(b))} ${b.slice(0,4)}`:`${fDM.format(asDate(a))} – ${fDM.format(asDate(b))} ${b.slice(0,4)}`;
}
function nextActivityDay(){const now=Date.now(),next=calActivities().filter(a=>new Date(a.ends_at)>now).sort((x,y)=>new Date(x.starts_at)-new Date(y.starts_at))[0]||calActivities().sort((x,y)=>new Date(y.starts_at)-new Date(x.starts_at))[0];return next?reunionDay(next.starts_at):null;}
function calendarView(){
  if(!state.data.rooms.length)return `<section class="panel">${empty('Aucune salle','Crée une salle pour commencer le planning.')}</section>`;
  const views=[['day','Jour','J'],['week','Semaine','S'],['month','Mois','M']];
  const toolbar=`<div class="cal-toolbar"><div class="cal-nav"><div class="cal-arrows"><button class="icon-button" data-cal="prev" aria-label="Période précédente" title="Précédent (←)">${icon('chevL')}</button><button class="icon-button" data-cal="next" aria-label="Période suivante" title="Suivant (→)">${icon('chevR')}</button></div><button class="button subtle" data-cal="today" title="Aujourd’hui (T)">Aujourd’hui</button><h2 class="cal-title">${escape(calTitle())}</h2></div><div class="cal-right"><button class="text-button" data-cal="next-event" title="Aller à la prochaine activité">Prochaine activité ${icon('arrow')}</button><select id="cal-room" aria-label="Filtrer par salle"><option value="">Toutes les salles</option>${state.data.rooms.map(r=>`<option value="${r.id}" ${state.calRoom===String(r.id)?'selected':''}>${escape(r.nom)}</option>`).join('')}</select><div class="segmented" role="group" aria-label="Affichage">${views.map(([k,l,key])=>`<button data-view="${k}" class="${state.view===k?'active':''}" aria-pressed="${state.view===k}" title="${l} (${key})">${l}</button>`).join('')}</div></div></div>`;
  const legend=`<div class="cal-legend">${state.data.rooms.filter(r=>!state.calRoom||r.id===Number(state.calRoom)).map(r=>`<span><i class="ev-dot ev-${roomTone(r.id)}"></i>${escape(r.nom)}</span>`).join('')}<span class="legend-end">UTC+4 · ${state.view==='month'?'clic sur un jour pour l’ouvrir':'clic sur un créneau vide pour créer une activité'} · ←/→ pour naviguer</span></div>`;
  return `<section class="panel calendar">${toolbar}${state.view==='month'?monthGrid():timeGrid()}${legend}</section>`;
}
function layout(segments){ // répartit les activités qui se chevauchent sur plusieurs colonnes
  segments.sort((a,b)=>a.from-b.from||b.to-a.to);let cluster=[],end=-1;const out=[];
  const flush=()=>{const lanes=[];cluster.forEach(s=>{let i=lanes.findIndex(e=>e<=s.from);if(i<0){i=lanes.length;lanes.push(0);}lanes[i]=s.to;s.lane=i;});cluster.forEach(s=>s.lanes=lanes.length);out.push(...cluster);cluster=[];};
  segments.forEach(s=>{if(s.from>=end&&cluster.length)flush();cluster.push(s);end=Math.max(end,s.to);});if(cluster.length)flush();return out;
}
function timeGrid(){
  const day=state.day,cols=state.view==='week'?Array.from({length:7},(_,i)=>{const d=addDays(weekStart(day),i);return {day:d,label:fDay.format(asDate(d)),key:d};}):state.data.rooms.filter(r=>!state.calRoom||r.id===Number(state.calRoom)).map(r=>({day,room:r.id,label:r.nom,key:`${day}-${r.id}`}));
  const acts=calActivities(),today=reunionDay(new Date());
  const segs=cols.map(c=>{const s0=dayStartMs(c.day),s1=s0+MS_D;return acts.filter(a=>(c.room===undefined||a.room_id===c.room)&&new Date(a.starts_at)<s1&&new Date(a.ends_at)>s0).map(a=>({a,from:(Math.max(Date.parse(a.starts_at),s0)-s0)/MS_H,to:(Math.min(Date.parse(a.ends_at),s1)-s0)/MS_H}));});
  const all=segs.flat();let h0=Math.min(8,...all.map(s=>Math.floor(s.from))),h1=Math.max(19,...all.map(s=>Math.ceil(s.to)));h0=Math.max(0,h0);h1=Math.min(24,h1);
  const hours=Array.from({length:h1-h0},(_,i)=>h0+i),height=(h1-h0)*HOUR;
  const head=cols.map(c=>`<div class="cal-colhead ${c.day===today&&state.view==='week'?'is-today':''}" ${state.view==='week'?`data-goto-day="${c.day}" title="Voir cette journée"`:''}>${escape(c.label)}</div>`).join('');
  const body=cols.map((c,i)=>{
    const nowH=(Date.now()-dayStartMs(c.day))/MS_H;
    const events=layout(segs[i]).map(s=>{const a=s.a,sess=sessionFor(a.id),reg=sess?sess.counts.registered:state.data.registrations.filter(r=>r.activity_id===a.id).length,pres=sess?sess.counts.present:0,callLabel=sess?`${sess.status==='open'?'Appel en cours':'Appel'} · ${pres}/${reg}`:`${reg} inscrit${reg>1?'s':''}`,h=(s.to-s.from)*HOUR;
      return `<button class="ev ev-${roomTone(a.room_id)} ${h<44?'ev-compact':''}" style="top:${(s.from-h0)*HOUR}px;height:${Math.max(h-2,18)}px;left:calc(${s.lane/s.lanes*100}% + 2px);width:calc(${100/s.lanes}% - 4px)" data-detail="activities" data-id="${a.id}" title="${escape(a.nom)} · ${time(a.starts_at)}–${time(a.ends_at)} · ${escape(roomById(a.room_id)?.nom||'')} · ${callLabel}"><strong>${escape(shortName(a.nom))}</strong><small>${time(a.starts_at)}–${time(a.ends_at)}${state.view==='week'?` · ${escape(roomById(a.room_id)?.nom||'')}`:''}</small><small>${callLabel}</small></button>`;}).join('');
    return `<div class="cal-col ${c.day===today?'is-today':''}" style="height:${height}px" data-slot-day="${c.day}" ${c.room?`data-slot-room="${c.room}"`:''} data-h0="${h0}">${events}${nowH>=h0&&nowH<=h1?`<div class="cal-now" style="top:${(nowH-h0)*HOUR}px"></div>`:''}</div>`;}).join('');
  return `<div class="cal-scroll"><div class="cal-grid" style="--cols:${cols.length}"><div class="cal-corner"></div>${head}<div class="cal-hours" style="height:${height}px">${hours.map(h=>`<span style="top:${(h-h0)*HOUR}px">${hhmm(h)}</span>`).join('')}</div>${body}</div></div>`;
}
function monthGrid(){
  const first=monthStart(state.day),start=weekStart(first),today=reunionDay(new Date()),acts=calActivities();
  const names=Array.from({length:7},(_,i)=>fmt({weekday:'short'}).format(asDate(addDays(start,i))));
  const cells=Array.from({length:42},(_,i)=>{const d=addDays(start,i),s0=dayStartMs(d),list=acts.filter(a=>Date.parse(a.starts_at)<s0+MS_D&&Date.parse(a.ends_at)>s0).sort((x,y)=>new Date(x.starts_at)-new Date(y.starts_at));
    return `<div class="month-cell ${d.slice(0,7)!==first.slice(0,7)?'outside':''} ${d===today?'is-today':''} ${d===state.day?'is-selected':''}" data-goto-day="${d}" role="button" tabindex="0" aria-label="${escape(fDayLong.format(asDate(d)))}, ${list.length} activité(s)"><span class="month-num">${Number(d.slice(8))}</span>${list.slice(0,3).map(a=>`<button class="chip" data-detail="activities" data-id="${a.id}"><i class="ev-dot ev-${roomTone(a.room_id)}"></i>${time(a.starts_at)} ${escape(shortName(a.nom))}</button>`).join('')}${list.length>3?`<span class="chip-more">+${list.length-3} autre${list.length-3>1?'s':''}</span>`:''}</div>`;}).join('');
  return `<div class="month-grid">${names.map(n=>`<div class="month-head">${escape(n)}</div>`).join('')}${cells}</div>`;
}
function calendarClick(event){
  if(state.page!=='planning')return false;
  const nav=event.target.closest('[data-cal]');
  if(nav){const k=nav.dataset.cal;if(k==='prev')calShift(-1);else if(k==='next')calShift(1);else if(k==='today')setDay(reunionDay(new Date()));else{const d=nextActivityDay();d?setDay(d):toast('Aucune activité planifiée.');}return true;}
  const view=event.target.closest('[data-view]');if(view){state.view=view.dataset.view;render();return true;}
  if(event.target.closest('[data-detail]'))return false;
  const go=event.target.closest('[data-goto-day]');if(go){state.view='day';setDay(go.dataset.gotoDay);return true;}
  const col=event.target.closest('.cal-col');
  if(col){const y=event.clientY-col.getBoundingClientRect().top,h=Number(col.dataset.h0)+Math.floor(y/HOUR*2)/2,d=col.dataset.slotDay;
    openForm('activities',undefined,{starts_at:`${d}T${hhmm(h)}`,ends_at:`${d}T${hhmm(Math.min(h+1,23.5))}`,room_id:col.dataset.slotRoom?Number(col.dataset.slotRoom):state.calRoom?Number(state.calRoom):undefined});return true;}
  return false;
}
function calendarKeys(event){
  if(state.page!=='planning'||document.querySelector('dialog[open]')||/INPUT|SELECT|TEXTAREA/.test(event.target.tagName)||event.ctrlKey||event.metaKey||event.altKey)return;
  const k=event.key.toLowerCase();
  if(event.key==='ArrowLeft')calShift(-1);else if(event.key==='ArrowRight')calShift(1);else if(k==='t')setDay(reunionDay(new Date()));
  else if({j:'day',s:'week',m:'month'}[k]){state.view={j:'day',s:'week',m:'month'}[k];render();}else return;
  event.preventDefault();
}
function registrationTable(rows) {
  if (!rows.length) return empty('Aucune inscription','Aucune inscription ne correspond à cette sélection.');
  return `<div class="table-wrap"><table><thead><tr><th>Étudiant</th><th>Activité</th><th>Salle</th><th><span class="sr-only">Détails</span></th></tr></thead><tbody>${rows.map((r,i)=>{const a=activityById(r.activity_id);return `<tr><td>${person(studentById(r.student_id),i)}</td><td><button class="record-link" data-detail="activities" data-id="${r.activity_id}">${escape(a?shortName(a.nom):'Activité absente')}</button><div class="cell-meta">${a?escape(fullDate(a.starts_at)):''}</div></td><td>${pill(roomById(a?.room_id)?.nom||'Absente')}</td><td>${detailButton('registrations',r.id)}</td></tr>`;}).join('')}</tbody></table></div>`;
}
function filterRows(rows) {
  const term=state.search.toLocaleLowerCase('fr');
  return rows.filter(row=>{
    let fields=JSON.stringify(row),roomId=row.room_id;
    if (state.page==='registrations') {const s=studentById(row.student_id),a=activityById(row.activity_id); fields+=JSON.stringify(s)+JSON.stringify(a)+JSON.stringify(roomById(a?.room_id));roomId=a?.room_id;}
    else if (roomId) fields+=JSON.stringify(roomById(roomId));
    return fields.toLocaleLowerCase('fr').includes(term)&&(!state.room||roomId===Number(state.room));
  });
}
function listControls() {return `<div class="list-controls"><label class="search-box">${icon('search')}<input id="search" type="search" placeholder="Rechercher…" aria-label="Rechercher dans cette liste" value="${escape(state.search)}"></label>${['famocos','activities','registrations','sessions'].includes(state.page)?`<select id="room-filter" aria-label="Filtrer par salle"><option value="">Toutes les salles</option>${state.data.rooms.map(r=>`<option value="${r.id}" ${state.room===String(r.id)?'selected':''}>${escape(r.nom)}</option>`).join('')}</select>`:''}<span class="panel-sub">${state.page==='activities'?'Journée sélectionnée':state.page==='sessions'?'Plus récents en premier':'Toutes dates'}</span></div>`;}
function listView() {return `<section class="panel">${listControls()}<div id="list-body">${listBody()}</div></section>`;}
function listBody() {
  const page=state.page,rows=filterRows(page==='activities'?dailyActivities():state.data[page]);
  if (page==='registrations') return registrationTable(rows)+`<div class="table-bottom">${rows.length} inscription(s)</div>`;
  if (page==='sessions') return sessionTable(rows);
  if (!rows.length) return empty('Aucun résultat','Modifie la recherche ou ajoute un nouvel élément.');
  const columns={famocos:['Terminal','Salle','Identifiant','Actions'],students:['Étudiant','Carte étudiante','Inscriptions','Détails'],activities:['Activité','Salle','Horaire · UTC+4','Inscrits','Détails']};
  return `<div class="table-wrap"><table><thead><tr>${columns[page].map(c=>`<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map((r,i)=>{
    if(page==='famocos')return `<tr><td><div class="person"><span class="room-symbol">${icon('device')}</span><button class="record-link" data-detail="famocos" data-id="${r.id}">${escape(shortName(r.nom))}</button>${presence(r)}</div></td><td>${pill(roomById(r.room_id)?.nom||'Salle absente','blue')}</td><td><span class="mono">FAM-${String(r.id).padStart(3,'0')}</span></td><td><div class="actions">${detailButton('famocos',r.id)}<button class="icon-button" data-edit="${r.id}" aria-label="Modifier ${escape(r.nom)}">${icon('edit')}</button><button class="icon-button" data-delete="${r.id}" aria-label="Supprimer ${escape(r.nom)}">${icon('trash')}</button></div></td></tr>`;
    if(page==='students')return `<tr><td>${person(r,i)}</td><td class="mono">${escape(r.student_card_id)}</td><td>${pill(`${state.data.registrations.filter(x=>x.student_id===r.id).length} inscription(s)`,'blue')}</td><td>${detailButton('students',r.id)}</td></tr>`;
    return `<tr><td><button class="record-link" data-detail="activities" data-id="${r.id}">${escape(shortName(r.nom))}</button><div class="cell-meta">${escape(dateFormatter.format(new Date(r.starts_at)))}</div></td><td>${pill(roomById(r.room_id)?.nom||'Absente')}</td><td>${time(r.starts_at)} → ${time(r.ends_at)}</td><td>${state.data.registrations.filter(x=>x.activity_id===r.id).length}</td><td>${detailButton('activities',r.id)}</td></tr>`;
  }).join('')}</tbody></table></div><div class="table-bottom">${rows.length} élément(s)</div>`;
}
function roomsView() {return `<div class="room-grid">${state.data.rooms.map(r=>{const n=dailyActivities().filter(a=>a.room_id===r.id).length,f=state.data.famocos.filter(f=>f.room_id===r.id).length;return `<article class="panel room-card"><div class="room-card-header"><span class="room-symbol">${icon('building')}</span>${pill(n?'Activités prévues':'Sans activité',n?'blue':'')}</div><h2>${escape(r.nom)}</h2><p>Salle du campus</p><div class="card-details"><div>${icon('device')}Terminaux affectés<b>${f}</b></div><div>${icon('calendar')}Activités du jour<b>${n}</b></div></div><button class="button" data-detail="rooms" data-id="${r.id}">Voir la salle ${icon('arrow')}</button></article>`;}).join('')||empty('Aucune salle','Ajoute une première salle pour organiser le campus.')}</div>`;}
function row(label,value) {return `<div class="detail-row"><span>${escape(label)}</span><strong>${escape(value)}</strong></div>`;}
function items(title,values) {return `<div class="detail-section"><h3>${escape(title)}</h3>${values.length?values.map(v=>`<div class="detail-item">${escape(v[0])}<small>${escape(v[1])}</small></div>`).join(''):'<p class="panel-sub">Aucun élément associé.</p>'}</div>`;}
function openDetail(type,id) {
  const data=state.data[type].find(r=>r.id===id);if(!data)return;
  let title=data.nom||`Inscription #${id}`,body='';
  if(type==='famocos')body=row('Identifiant',`FAM-${String(id).padStart(3,'0')}`)+row('Salle',roomById(data.room_id)?.nom||'Absente')+tokenSection(data)+items('Derniers appels',state.data.sessions.filter(x=>x.famoco_id===id).slice(0,5).map(x=>[`${shortName(x.activity.nom)} · ${SESSION_STATUS[x.status][0]}`,`${fullDate(x.activity.starts_at)} · ${x.counts.present}/${x.counts.registered} présents`]));
  if(type==='rooms')body=row('Identifiant',id)+items('Terminaux affectés',state.data.famocos.filter(f=>f.room_id===id).map(f=>[f.nom,`Identifiant ${f.id}`]))+items('Activités · toutes dates',state.data.activities.filter(a=>a.room_id===id).map(a=>[a.nom,`${fullDate(a.starts_at)} → ${fullDate(a.ends_at)}`]));
  if(type==='students')body=row('Carte étudiante',data.student_card_id)+row('E-mail',data.email||'Non renseigné')+row('Identifiant',id)+items('Inscriptions',state.data.registrations.filter(r=>r.student_id===id).map(r=>{const a=activityById(r.activity_id);return [a?.nom||'Activité absente',a?`${fullDate(a.starts_at)} · ${roomById(a.room_id)?.nom||'Salle absente'}`:''];}));
  if(type==='activities')body=row('Salle',roomById(data.room_id)?.nom||'Absente')+row('Début · UTC+4',fullDate(data.starts_at))+row('Fin · UTC+4',fullDate(data.ends_at))+row('Appel',(()=>{const x=sessionFor(id);return x?`${SESSION_STATUS[x.status][0]} · ${x.counts.present} présent(s) / ${x.counts.registered}`:'Pas encore fait';})())+items('Étudiants inscrits',state.data.registrations.filter(r=>r.activity_id===id).map(r=>{const s=studentById(r.student_id);return [s?.nom||'Absent',s?.student_card_id||''];}))+(sessionFor(id)?`<button class="button" data-session="${sessionFor(id).id}">Voir l’appel ${icon('arrow')}</button>`:'')+qrStartControl(id,data)+exitScanControl(id);
  if(type==='registrations'){const a=activityById(data.activity_id),s=studentById(data.student_id);body=row('Étudiant',s?.nom||'Absent')+row('Carte étudiante',s?.student_card_id||'Absente')+row('Activité',a?.nom||'Absente')+row('Salle',roomById(a?.room_id)?.nom||'Absente')+row('Début · UTC+4',a?fullDate(a.starts_at):'—')+row('Fin · UTC+4',a?fullDate(a.ends_at):'—');}
  $('#detail-content').innerHTML=`<header class="dialog-heading"><div><div class="eyebrow">FICHE DÉTAILLÉE</div><h2>${escape(title)}</h2></div><button class="icon-button" data-close="detail-dialog" aria-label="Fermer">${icon('x')}</button></header><div class="detail-body">${body}</div>`;
  $('#detail-dialog').showModal();
}
function tokenSection(f) {
  if(!isLive)return row('Jeton terminal','Disponible avec l’API lancée');
  const issued=f.device_token_issued_at?`Actif depuis le ${fullDate(f.device_token_issued_at)}`:'Aucun : le terminal est refusé';
  return row('Jeton terminal',issued)+`<div class="detail-section token-actions"><button class="button" data-token-issue="${f.id}">${f.device_token_issued_at?'Renouveler le jeton':'Générer un jeton'}</button>${f.device_token_issued_at?`<button class="button danger" data-token-revoke="${f.id}">Révoquer</button>`:''}<div id="token-output"></div></div>`;
}
async function issueToken(id) {
  const f=state.data.famocos.find(r=>r.id===id);
  if(f?.device_token_issued_at&&!confirm('Renouveler le jeton ? L’ancien cesse immédiatement de fonctionner sur le terminal.'))return;
  try {
    const {token}=await issueDeviceToken(id);
    $('#token-output').innerHTML=`<p class="panel-sub"><strong>Copiez ce jeton maintenant</strong> : il ne sera plus jamais affiché. À saisir dans les réglages de l’application du terminal.</p><div class="token-box"><input id="token-value" readonly value="${escape(token)}" aria-label="Jeton du terminal" spellcheck="false"><button class="button" data-copy-token>Copier</button></div>`;
    $('#token-value').select();
    refresh(true);
  } catch(error){if(error instanceof AuthError)return askLogin(error.message);toast(`Impossible de générer le jeton. ${error.message}`);}
}
async function revokeToken(id) {
  if(!confirm('Révoquer le jeton ? Le terminal sera refusé jusqu’à l’émission d’un nouveau jeton.'))return;
  try {await revokeDeviceToken(id);$('#detail-dialog').close();await refresh(true);toast('Jeton révoqué.');}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);toast(`Impossible de révoquer le jeton. ${error.message}`);}
}
function askLogin(message='') {
  clearApiKey();$('#logout-button').hidden=true;
  document.querySelectorAll('dialog[open]').forEach(d=>{if(d.id!=='login-dialog')d.close();});
  $('#login-error').textContent=message;$('#login-key').value='';
  if(!$('#login-dialog').open)$('#login-dialog').showModal();
  $('#login-key').focus();
}
function openForm(resource,id,defaults={}) {
  if (state.error || !state.data) return toast('Actualise les données avant de les modifier.');
  const data=id?state.data[resource].find(r=>r.id===id):{};state.form={resource,id};
  const field=(label,name,type='text',value='',max=120)=>`<label>${label}<input name="${name}" type="${type}" value="${escape(value)}" required ${type==='text'?`maxlength="${max}"`:''}></label>`;
  const select=(label,name,rows,value)=>`<label>${label}<select name="${name}" required><option value="">Choisir…</option>${rows.map(r=>`<option value="${r.id}" ${value===r.id?'selected':''}>${escape(r.label||r.nom)}</option>`).join('')}</select></label>`;
  let fields='';
  if (resource==='famocos')fields=field('Nom du terminal','nom','text',data.nom||'')+select('Salle d’affectation','room_id',state.data.rooms,data.room_id);
  if (resource==='rooms')fields=field('Nom de la salle','nom');
  if (resource==='students')fields=field('Nom de l’étudiant','nom')+field('Identifiant de carte étudiante','student_card_id','text','',80)+`<label>E-mail (facultatif, pour les alertes d’absences)<input name="email" type="email" maxlength="254" placeholder="prenom.nom@exemple.fr"></label>`;
  if (resource==='activities')fields=field('Nom de l’activité','nom')+select('Salle','room_id',state.data.rooms,defaults.room_id)+field('Début · heure de La Réunion (UTC+4)','starts_at','datetime-local',defaults.starts_at||`${state.day}T09:00`)+field('Fin · heure de La Réunion (UTC+4)','ends_at','datetime-local',defaults.ends_at||`${state.day}T11:00`)+`<label>E-mail du responsable (facultatif, reçoit le QR-code de démarrage)<input name="responsable_email" type="email" maxlength="254" placeholder="prenom.nom@exemple.fr"></label>`;
  if (resource==='registrations')fields=select('Étudiant','student_id',state.data.students.map(s=>({...s,label:`${s.nom} · ${s.student_card_id}`})))+select('Activité','activity_id',state.data.activities.map(a=>({...a,label:`${shortName(a.nom)} · ${fullDate(a.starts_at)} · ${roomById(a.room_id)?.nom||'?'}`})));
  $('#form-title').textContent=id?'Modifier le Famoco':nav.find(n=>n[0]===resource)[4];$('#form-fields').innerHTML=fields;$('#form-error').textContent='';$('#save-button').disabled=false;
  $('#form-mode-note').textContent=isLive?'Les modifications sont enregistrées dans les bases du projet.':'Mode démo : les modifications restent dans cette page et disparaissent au rechargement.';
  $('#form-dialog').showModal();
}
let toastTimer;
function toast(message) {clearTimeout(toastTimer);$('#toast').textContent=message;$('#toast').hidden=false;toastTimer=setTimeout(()=>$('#toast').hidden=true,4200);}
async function refresh(silent=false) {
  if(state.loading)return false;
  state.loading=true;$('#refresh-button').disabled=true;
  try {const [data,me]=await Promise.all([readData(),readMe()]);state.data=data;state.me=me;state.error='';state.sync=new Date();$('#logout-button').hidden=!isLive;
    document.body.classList.toggle('read-only',!me.can_write);$('#mode-label').textContent=!isLive?'Démo interactive':me.can_write?'API du projet':'Lecture seule · auditeur';render();
    if(state.page==='security'&&(!silent||!state.audit))loadAudit();if(state.page==='alerts'&&(!silent||!state.alerts))loadAlerts();if(state.page==='supervisors'&&(!silent||!state.supervisors))loadSupervisors();if(!silent)toast(isLive?'Données actualisées.':'Données de démonstration actualisées.');return true;}
  catch(error){if(error instanceof AuthError){state.data=null;state.error='';render();askLogin(hasApiKey()?error.message:'');return false;}state.error=`Impossible d’actualiser les données. ${error.message}`;render();return false;}
  finally{state.loading=false;$('#refresh-button').disabled=false;}
}
$('#record-form').addEventListener('submit',async event=>{
  event.preventDefault();const {resource,id}=state.form;const data=Object.fromEntries(new FormData(event.currentTarget));
  for(const key of Object.keys(data)){if(key.endsWith('_id')&&key!=='student_card_id')data[key]=Number(data[key]);else data[key]=data[key].trim();}
  if(data.email==='')delete data.email;
  if(data.responsable_email==='')delete data.responsable_email;
  if(Object.values(data).some(v=>v==='')){$('#form-error').textContent='Renseigne tous les champs.';return;}
  if(resource==='activities') {data.starts_at=new Date(`${data.starts_at}+04:00`).toISOString();data.ends_at=new Date(`${data.ends_at}+04:00`).toISOString();if(data.ends_at<=data.starts_at){$('#form-error').textContent='La fin doit être après le début.';return;}}
  $('#save-button').disabled=true;$('#form-error').textContent='';
  try {await saveRecord(resource,data,id);$('#form-dialog').close();await refresh(true);toast(isLive?'Enregistrement effectué.':'Enregistrement ajouté à la démo.');}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);$('#form-error').textContent=error.message;}
  finally{$('#save-button').disabled=false;}
});
$('#confirm-delete').addEventListener('click',async()=>{
  $('#confirm-delete').disabled=true;$('#delete-error').textContent='';
  try {await removeFamoco(state.deleting);$('#delete-dialog').close();await refresh(true);toast('Terminal supprimé.');}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);$('#delete-error').textContent=error.message;}
  finally{$('#confirm-delete').disabled=false;}
});
document.addEventListener('click',event=>{
  if(calendarClick(event))return;
  const issue=event.target.closest('[data-token-issue]');if(issue){issueToken(Number(issue.dataset.tokenIssue));return;}
  const revoke=event.target.closest('[data-token-revoke]');if(revoke){revokeToken(Number(revoke.dataset.tokenRevoke));return;}
  if(event.target.closest('[data-copy-token]')){navigator.clipboard?.writeText($('#token-value').value).then(()=>toast('Jeton copié.'),()=>{$('#token-value').select();toast('Copie impossible : sélectionnez le jeton et copiez-le.');});return;}
  const exp=event.target.closest('[data-export]');if(exp){downloadSessionCsv(Number(exp.dataset.export)).then(()=>toast('Export téléchargé.'),error=>error instanceof AuthError?askLogin(error.message):toast(`Export impossible. ${error.message}`));return;}
  if(event.target.closest('#audit-verify')){loadAudit();return;}
  const rd=event.target.closest('[data-report-detail]');if(rd){openFleetReportDetail();return;}
  if(event.target.closest('[data-report-publish]')){publishFleetReport().then(r=>{toast('Récap publié sur le tableau de bord.');loadFleetReport(r.id);},error=>error instanceof AuthError?askLogin(error.message):toast(`Publication impossible. ${error.message}`));return;}
  const ex=event.target.closest('[data-exit-toggle]');if(ex){toggleExit(Number(ex.dataset.exitToggle),ex.dataset.exitOn==='1');return;}
  const qr=event.target.closest('[data-qr-resend]');if(qr){if(confirm('Renvoyer le QR-code au responsable ? L’ancien lien cessera de fonctionner.'))resendQr(Number(qr.dataset.qrResend),Number(qr.dataset.qrActivity));return;}
  const off=event.target.closest('[data-supervisor-off]');if(off){deactivateSupervisor(Number(off.dataset.supervisorOff)).then(()=>{toast('Badge désactivé.');loadSupervisors();},error=>error instanceof AuthError?askLogin(error.message):toast(`Impossible. ${error.message}`));return;}
  const prev=event.target.closest('[data-alert-preview]');if(prev){previewAlert(Number(prev.dataset.alertPreview));return;}
  if(event.target.closest('[data-alert-dispatch]')){dispatchAlerts().then(r=>{toast(`${r.sent} envoyé(s), ${r.failed} échec(s), ${r.skipped} non envoyé(s).`);loadAlerts();},error=>error instanceof AuthError?askLogin(error.message):toast(`Envoi impossible. ${error.message}`));return;}
  const fix=event.target.closest('[data-correct]');if(fix){const [sid,stu]=fix.dataset.correct.split(':').map(Number);openCorrection(sid,stu);return;}
  const sessionLink=event.target.closest('[data-session]');if(sessionLink){openSession(Number(sessionLink.dataset.session));return;}
  const close=event.target.closest('[data-close]');if(close)document.getElementById(close.dataset.close).close();
  const detail=event.target.closest('[data-detail]');if(detail)openDetail(detail.dataset.detail,Number(detail.dataset.id));
  const edit=event.target.closest('[data-edit]');if(edit)openForm('famocos',Number(edit.dataset.edit));
  const del=event.target.closest('[data-delete]');if(del){if(state.error)return toast('Actualise les données avant de les modifier.');state.deleting=Number(del.dataset.delete);$('#delete-error').textContent='';$('#delete-dialog').showModal();}
});
document.addEventListener('input',event=>{if(event.target.id==='search'){state.search=event.target.value;$('#list-body').innerHTML=listBody();}});
document.addEventListener('change',event=>{if(event.target.id==='report-week'){loadFleetReport(Number(event.target.value));return;}if(event.target.id==='cal-room'){state.calRoom=event.target.value;render();return;}if(event.target.id==='room-filter'){state.room=event.target.value;$('#list-body').innerHTML=listBody();}});
$('#add-button').addEventListener('click',()=>openForm(state.page==='overview'?'registrations':state.page==='planning'?'activities':state.page));
$('#prev-day').addEventListener('click',()=>shiftDay(-1));
$('#next-day').addEventListener('click',()=>shiftDay(1));
$('#day').addEventListener('change',event=>{if(!event.target.value){event.target.value=state.day;return;}state.day=event.target.value;render();});
$('#today-button').addEventListener('click',()=>{setDay(reunionDay(new Date()));});
$('#refresh-button').addEventListener('click',()=>{refresh();if(state.page==='security')loadAudit();if(state.page==='alerts')loadAlerts();if(state.page==='supervisors')loadSupervisors();});
$('#detail-dialog').addEventListener('close',()=>{stopLive();currentSession=null;$('#detail-dialog').classList.remove('wide');});
document.addEventListener('submit',async event=>{
  if(event.target.id!=='supervisor-form')return;
  event.preventDefault();const f=new FormData(event.target),nom=String(f.get('nom')).trim(),card=String(f.get('card_id')).trim();
  if(!nom||!card){$('#supervisor-error').textContent='Nom et badge sont obligatoires.';return;}
  try{await addSupervisor(nom,card);toast('Badge enregistré.');loadSupervisors();}
  catch(error){if(error instanceof AuthError)return askLogin(error.message);$('#supervisor-error').textContent=error.message;}
});
$('#correct-form').addEventListener('submit',async event=>{
  event.preventDefault();if(!correcting)return;
  const reason=$('#correct-reason').value.trim();
  if(reason.length<3){$('#correct-error').textContent='Indiquez un motif (3 caractères minimum).';return;}
  const {sessionId,studentId}=correcting;$('#correct-save').disabled=true;
  try{await correctRecord(sessionId,studentId,$('#correct-status').value,reason);$('#correct-dialog').close();toast('Correction enregistrée.');await openSession(sessionId);refresh(true);}
  catch(error){if(error instanceof AuthError){$('#correct-dialog').close();return askLogin(error.message);}$('#correct-error').textContent=error.message;}
  finally{$('#correct-save').disabled=false;}
});
$('#login-form').addEventListener('submit',async event=>{
  event.preventDefault();const key=$('#login-key').value.trim();
  if(key.length<32){$('#login-error').textContent='La clé fait au moins 32 caractères.';return;}
  setApiKey(key);$('#login-button').disabled=true;$('#login-error').textContent='';
  $('#login-dialog').close();
  try{if(await refresh(true))toast('Connecté.');}finally{$('#login-button').disabled=false;$('#login-key').value='';}
});
$('#login-dialog').addEventListener('cancel',event=>event.preventDefault()); // pas de contournement par Échap
$('#logout-button').addEventListener('click',()=>{clearApiKey();state.data=null;render();askLogin();});
$('#menu-toggle').addEventListener('click',()=>{const open=$('#sidebar').classList.toggle('open');$('#menu-toggle').setAttribute('aria-expanded',String(open));});
document.addEventListener('keydown',event=>{if(event.key==='Enter'&&event.target.dataset?.gotoDay){state.view='day';setDay(event.target.dataset.gotoDay);return;}calendarKeys(event);if(event.key==='Escape'){$('#sidebar').classList.remove('open');$('#menu-toggle').setAttribute('aria-expanded','false');}});
window.addEventListener('hashchange',setPage);
$('#mode-label').textContent=isLive?'API du projet':'Démo interactive';$('#mode-label').classList.toggle('live',isLive);$('#demo-note').hidden=isLive;
if(isLive){state.day=reunionDay(new Date());$('#day').value=state.day;}
if(window.innerWidth<760)state.view='day';
setPage();
if(isLive&&!hasApiKey())askLogin();else await refresh(true);
if(isLive)setInterval(()=>{if(hasApiKey()&&!document.hidden&&!document.querySelector('dialog[open]'))refresh(true);},30000);
