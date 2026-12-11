/* Documentation Famoco : Swagger UI + thème + identité en direct. Aucun script en ligne (CSP script-src 'self'). */
(() => {
  'use strict';
  const body = document.body;
  const cfg = {openapi: body.dataset.openapi, me: body.dataset.me, check: body.dataset.check, service: body.dataset.service};
  const AUTH_KEY = `fx-docs-auth:${cfg.service}`;   // sessionStorage : effacé à la fermeture de l'onglet
  const THEME_KEY = 'fx-docs-theme';                // localStorage : simple préférence d'affichage

  const store = {
    get(area, key) { try { return window[area].getItem(key); } catch { return null; } },
    set(area, key, value) { try { window[area].setItem(key, value); } catch { /* stockage indisponible */ } },
    del(area, key) { try { window[area].removeItem(key); } catch { /* rien */ } },
  };

  /* ---------------------------------------------------------------- thème */
  const themes = ['auto', 'light', 'dark'];
  const themeLabels = {auto: 'Auto', light: 'Clair', dark: 'Sombre'};
  const themeButton = document.getElementById('fx-theme');
  function applyTheme(name) {
    if (name === 'auto') delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = name;
    themeButton.textContent = themeLabels[name];
    themeButton.setAttribute('aria-label', `Thème : ${themeLabels[name]}. Changer de thème`);
  }
  let theme = themes.includes(store.get('localStorage', THEME_KEY)) ? store.get('localStorage', THEME_KEY) : 'auto';
  applyTheme(theme);
  themeButton.addEventListener('click', () => {
    theme = themes[(themes.indexOf(theme) + 1) % themes.length];
    store.set('localStorage', THEME_KEY, theme);
    applyTheme(theme);
  });

  /* ---------------------------------------------------------------- identité */
  const badge = document.getElementById('fx-identity');
  const badgeText = badge.querySelector('.fx-identity-text');
  function setBadge(state, text) { badge.dataset.state = state; badgeText.textContent = text; }

  // Mêmes règles que le serveur : X-Device-Token l'emporte sur Authorization.
  function headersFrom(auths) {
    const headers = {};
    if (auths.DeviceToken?.value) headers['X-Device-Token'] = auths.DeviceToken.value;
    else if (auths.Bearer?.value) headers.Authorization = `Bearer ${auths.Bearer.value}`;
    return headers;
  }

  let identitySeq = 0;
  async function refreshIdentity(auths) {
    const seq = ++identitySeq;
    const headers = headersFrom(auths);
    if (!Object.keys(headers).length) return setBadge('anon', 'Non connecté');
    setBadge('pending', 'Vérification…');
    const url = cfg.me || cfg.check;
    if (!url) return setBadge('ok', 'Secret saisi');
    try {
      const response = await fetch(url, {headers, credentials: 'omit', cache: 'no-store'});
      if (seq !== identitySeq) return;
      if (response.status === 401) return setBadge('error', 'Secret refusé');
      if (response.status === 429) return setBadge('error', 'Trop d’essais, patientez');
      if (!response.ok) return setBadge('error', `Erreur ${response.status}`);
      if (!cfg.me) return setBadge('ok', 'Clé acceptée');
      const me = await response.json();
      if (me.role === 'admin') setBadge('admin', 'Admin · lecture et écriture');
      else if (me.role === 'auditor') setBadge('auditor', 'Auditeur · lecture seule');
      else setBadge('device', `Terminal FAM-${String(me.famoco_id).padStart(3, '0')}${me.salle ? ` · ${me.salle.nom}` : ''}`);
    } catch {
      if (seq === identitySeq) setBadge('error', 'Serveur injoignable');
    }
  }
  badge.addEventListener('click', () => document.querySelector('.swagger-ui .auth-wrapper .authorize')?.click());

  /* ---------------------------------------------------------------- Swagger UI */
  function start() {
    if (!window.SwaggerUIBundle) { setTimeout(start, 30); return; }
    const ui = window.SwaggerUIBundle({
      url: cfg.openapi,
      dom_id: '#swagger-ui',
      deepLinking: true,
      filter: true,
      tryItOutEnabled: true,
      displayRequestDuration: true,
      requestSnippetsEnabled: true,
      persistAuthorization: false,          // jamais en localStorage : voir sessionStorage ci-dessous
      validatorUrl: null,                   // pas d'appel à validator.swagger.io
      docExpansion: 'list',
      defaultModelsExpandDepth: 0,
      defaultModelExpandDepth: 2,
      showExtensions: false,
      syntaxHighlight: {activated: true, theme: 'nord'},
      layout: 'BaseLayout',
      requestInterceptor: (request) => { request.credentials = 'omit'; return request; },
      onComplete: () => {
        const saved = store.get('sessionStorage', AUTH_KEY);
        if (saved) {
          try {
            for (const [name, value] of Object.entries(JSON.parse(saved))) ui.preauthorizeApiKey(name, value);
          } catch { store.del('sessionStorage', AUTH_KEY); }
        }
        let last = '';
        ui.getStore().subscribe(() => {
          const auths = ui.authSelectors.authorized().toJS();
          const values = Object.fromEntries(Object.entries(auths).map(([name, a]) => [name, a.value]).filter(([, v]) => v));
          const serialized = JSON.stringify(values);
          if (serialized === last) return;
          last = serialized;
          if (Object.keys(values).length) store.set('sessionStorage', AUTH_KEY, serialized);
          else store.del('sessionStorage', AUTH_KEY);
          refreshIdentity(auths);
        });
        refreshIdentity(ui.authSelectors.authorized().toJS());
        // Champ de filtre en français (Swagger ne le traduit pas).
        const translate = () => {
          const input = document.querySelector('.swagger-ui .operation-filter-input');
          if (input && input.placeholder !== 'Filtrer par groupe (ex. Appel)') {
            input.placeholder = 'Filtrer par groupe (ex. Appel)';
            input.setAttribute('aria-label', 'Filtrer les groupes de routes');
          }
        };
        translate();
        new MutationObserver(translate).observe(document.getElementById('swagger-ui'), {childList: true, subtree: true});
      },
    });
    window.ui = ui;
  }
  start();
})();
