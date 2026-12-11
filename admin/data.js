import {demoData} from './demo.js';

export const isLive = location.pathname.startsWith('/admin');
let memory = structuredClone(demoData);

// Deux services : Famoco (même origine que cette page) et EPITECH (URL fournie par /admin/config.json).
const EPITECH_RESOURCES = new Set(['rooms','students','activities','registrations']);
let epitechUrl = null;
let qrStart = false; // v6 : QR_START_REQUIRED côté serveur (lu dans /admin/config.json)

// epitechUrl vide : pas d'EPITECH fictif exposé (production avec la vraie API) -> la clé admin n'est jamais
// envoyée ailleurs qu'à Famoco, et les données EPITECH sont simplement absentes de l'admin.
async function config() {
  if (epitechUrl === null) {
    const settings = await request('/admin/config.json');
    epitechUrl = (settings.epitechUrl || '').replace(/\/$/, '');
    qrStart = settings.qrStart === true;
  }
  return epitechUrl;
}

async function url(resource) {
  if (!EPITECH_RESOURCES.has(resource)) return `/${resource}`;
  const base = await config();
  if (!base) throw new Error('API EPITECH non exposée à l’administration (EPITECH_PUBLIC_URL vide).');
  return `${base}/${resource}`;
}

// Clé d'administration : gardée pour l'onglet uniquement (sessionStorage, effacée à la fermeture),
// jamais dans l'URL ni dans le code. Envoyée en « Authorization: Bearer » aux deux API.
const KEY_STORAGE = 'famoco-admin-key';
let apiKey = '';
try { apiKey = sessionStorage.getItem(KEY_STORAGE) || ''; } catch { /* stockage indisponible : clé en mémoire */ }

export const hasApiKey = () => apiKey !== '';
export function setApiKey(value) {
  apiKey = value.trim();
  try { sessionStorage.setItem(KEY_STORAGE, apiKey); } catch { /* clé conservée en mémoire seulement */ }
}
export function clearApiKey() {
  apiKey = '';
  try { sessionStorage.removeItem(KEY_STORAGE); } catch { /* rien à effacer */ }
}

export class AuthError extends Error {}

function authHeaders(extra = {}) {
  const headers = {...extra};
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  return headers;
}

async function failure(response) {
  let detail;
  try { detail = (await response.json()).detail; } catch { /* Erreur HTTP sans JSON */ }
  if (Array.isArray(detail)) detail = detail.map(item => `${item.loc.at(-1)} : ${item.msg}`).join(' · ');
  if (response.status === 401) return new AuthError('Clé d’administration absente ou refusée.');
  const rid = response.headers.get('x-request-id');
  return new Error(`${detail || `Le serveur a répondu ${response.status}.`}${rid ? ` (réf. ${rid.slice(0, 8)})` : ''}`);
}

async function request(path, options = {}) {
  const headers = authHeaders({'Content-Type': 'application/json'});
  const response = await fetch(path, {...options, headers, credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw await failure(response);
  return response.status === 204 ? null : response.json();
}

async function readAll(resource) {
  if (EPITECH_RESOURCES.has(resource) && !(await config())) return [];
  const rows = [];
  const base = await url(resource);
  let page;
  do {
    page = await request(`${base}?limit=500&offset=${rows.length}`);
    if (!Array.isArray(page)) throw new Error('Réponse inattendue du serveur.');
    rows.push(...page);
  } while (page.length === 500);
  return rows;
}

export async function readData() {
  if (!isLive) return structuredClone(memory);
  await request('/health'); // vérifie aussi que l'API EPITECH répond
  // clé dans l'interface -> ressource de l'API ; les appels (partie 3) sont servis par Famoco sur /attendance-sessions
  const sources = {famocos:'famocos', rooms:'rooms', students:'students', activities:'activities', registrations:'registrations', sessions:'attendance-sessions'};
  const [values, options, invitations] = await Promise.all([Promise.all(Object.values(sources).map(readAll)),
    request('/activity-options'), request('/start-invitations?limit=500')]);
  await config();
  return {...Object.fromEntries(Object.keys(sources).map((name, index) => [name, values[index]])), options, invitations, qrStart};
}

/** v6 : renvoie le QR-code de démarrage au responsable (nouveau lien, l'ancien cesse de fonctionner). */
export async function resendStartQr(invitationId) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/start-invitations/${invitationId}/resend`, {method:'POST'});
}

export async function saveRecord(resource, data, id) {
  if (isLive) return request(`${await url(resource)}${id ? `/${id}` : ''}`, {method:id ? 'PUT' : 'POST', body:JSON.stringify(data)});
  if (resource === 'students' && memory.students.some(s => s.student_card_id === data.student_card_id)) throw new Error('Cette carte étudiante existe déjà.');
  if (resource === 'rooms' && memory.rooms.some(r => r.nom === data.nom)) throw new Error('Cette salle existe déjà.');
  if (resource === 'registrations' && memory.registrations.some(r => r.student_id === data.student_id && r.activity_id === data.activity_id)) throw new Error('Cet étudiant est déjà inscrit à cette activité.');
  if (data.room_id && !memory.rooms.some(r => r.id === data.room_id)) throw new Error('Salle introuvable.');
  if (resource === 'registrations' && (!memory.students.some(s => s.id === data.student_id) || !memory.activities.some(a => a.id === data.activity_id))) throw new Error('Étudiant ou activité introuvable.');
  if (id) {
    const index = memory[resource].findIndex(row => row.id === id);
    if (index < 0) throw new Error('Ressource introuvable.');
    memory[resource][index] = {...data, id};
    return memory[resource][index];
  }
  const record = {...data,id:Math.max(0,...memory[resource].map(row => row.id))+1};
  memory[resource].push(record);
  return record;
}

export async function readSession(id) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/attendance-sessions/${id}`);
}

/** Corrige un étudiant d'un appel terminé (absence justifiée, présence reconnue, retour à absent). */
export async function correctRecord(sessionId, studentId, status, reason) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/attendance-sessions/${sessionId}/records/${studentId}/corrections`,
    {method:'POST', body:JSON.stringify({status, reason})});
}

export async function issueDeviceToken(id) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/famocos/${id}/device-token`, {method:'POST'});
}

export async function revokeDeviceToken(id) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/famocos/${id}/device-token`, {method:'DELETE'});
}

export async function readMe() {
  if (!isLive) return {role: 'admin', can_write: true};
  return request('/me');
}

export async function readAlerts() {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request('/absence-alerts?limit=200');
}

export async function readAlertPreview(id) {
  return request(`/absence-alerts/${id}/preview`);
}

export async function dispatchAlerts() {
  return request('/absence-alerts/dispatch', {method:'POST'});
}

export async function readAudit() {
  const [events, verification, fleet] = await Promise.all([request('/audit-events?limit=200'),
    request('/audit-events/verify'), request('/fleet/health')]);
  return {events, verification, fleet};
}

/** Récap hebdomadaire du parc (tableau de bord) : liste légère + récap choisi (le plus récent par défaut). */
export async function readFleetReports(id) {
  if (!isLive) throw new Error('Disponible avec l’API lancée.');
  const list = await request('/fleet/reports');
  if (!list.length) return {list, report: null};
  return {list, report: await request(`/fleet/reports/${id || list[0].id}`)};
}

export async function publishFleetReport() {
  return request('/fleet/reports', {method:'POST'});
}

export async function readSupervisors() {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request('/supervisors?include_inactive=true');
}

export async function addSupervisor(nom, card_id) {
  return request('/supervisors', {method:'POST', body:JSON.stringify({nom, card_id})});
}

export async function deactivateSupervisor(id) {
  return request(`/supervisors/${id}`, {method:'DELETE'});
}

export async function setExitScan(activityId, exit_scan) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  return request(`/activity-options/${activityId}`, {method:'PUT', body:JSON.stringify({exit_scan})});
}

/** Télécharge l'export CSV d'un appel (requête authentifiée, puis fichier local via une URL blob). */
export async function downloadSessionCsv(id) {
  if (!isLive) throw new Error('Disponible uniquement avec l’API lancée.');
  const response = await fetch(`/attendance-sessions/${id}/export.csv`, {headers: authHeaders(), credentials: 'omit', cache: 'no-store'});
  if (!response.ok) throw await failure(response);
  const link = Object.assign(document.createElement('a'), {href: URL.createObjectURL(await response.blob()), download: `appel-${id}.csv`});
  document.body.append(link); link.click(); link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

/**
 * Suit un appel en direct (Server-Sent Events). EventSource ne sait pas envoyer d'en-tête d'authentification :
 * on lit le flux avec fetch. onEvent(name, data) ; s'arrête quand signal est annulé ou que l'appel se termine.
 */
export async function streamSession(id, onEvent, signal) {
  const response = await fetch(`/attendance-sessions/${id}/events`, {headers: authHeaders({Accept: 'text/event-stream'}),
    credentials: 'omit', cache: 'no-store', signal});
  if (!response.ok) throw await failure(response);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const {value, done} = await reader.read();
    if (done) return;
    buffer += value;
    let end;
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, end); buffer = buffer.slice(end + 2);
      let name = 'message', data = '';
      for (const line of block.split('\n')) {
        if (line.startsWith('event: ')) name = line.slice(7);
        else if (line.startsWith('data: ')) data += line.slice(6);
      }
      if (data) { try { onEvent(name, JSON.parse(data)); } catch { /* bloc illisible ignoré */ } }
    }
  }
}

export async function removeFamoco(id) {
  if (isLive) return request(`/famocos/${id}`, {method:'DELETE'});
  memory.famocos = memory.famocos.filter(row => row.id !== id);
}
