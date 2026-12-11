"""Documentation interactive (Swagger UI) auto-hébergée et thémée, commune aux deux services.

- Aucune ressource externe (pas de CDN, pas de police distante) : CSP stricte `script-src 'self'`, rien ne fuit
  vers un tiers, et la page fonctionne hors ligne / sur un réseau de campus fermé.
- Aucun script en ligne : la configuration passe par des attributs `data-*`, lus par `docs.js`.
- Les secrets saisis dans « Authorize » sont gardés pour l'onglet seulement (sessionStorage), jamais en localStorage.
"""
from html import escape
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

STATIC = Path(__file__).resolve().parent / "docs_static"

DOCS_CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
            "frame-ancestors 'none'")


def install_docs(application: FastAPI, *, service: str, title: str, tagline: str, version: str,
                 links: list[tuple[str, str]], identity_url: str = "", check_url: str = "", steps: list[str] = ()):
    assets = "/docs/assets"
    application.mount(assets, StaticFiles(directory=STATIC), name="docs-assets")

    nav = "".join(f'<a href="{escape(href)}">{escape(label)}</a>' for label, href in links)
    steps_html = "".join(f"<li>{step}</li>" for step in steps)  # contenu fixe, écrit dans le code
    page = f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>{escape(title)} · API</title>
<link rel="icon" href="{assets}/logo.svg" type="image/svg+xml">
<link rel="stylesheet" href="{assets}/swagger-ui/swagger-ui.css">
<link rel="stylesheet" href="{assets}/theme.css">
<script src="{assets}/swagger-ui/swagger-ui-bundle.js" defer></script>
<script src="{assets}/docs.js" defer></script>
</head>
<body data-openapi="{escape(application.openapi_url or '')}" data-me="{escape(identity_url)}"
      data-check="{escape(check_url)}" data-service="{escape(service)}">
<a class="fx-skip" href="#swagger-ui">Aller à la référence</a>
<header class="fx-bar">
  <div class="fx-bar-inner">
    <a class="fx-brand" href="/docs" aria-label="{escape(title)}, documentation de l'API">
      <span class="fx-mark" aria-hidden="true">f<span>.</span></span>
      <span class="fx-name">{escape(title)}<small>API {escape(version)}</small></span>
    </a>
    <nav class="fx-links" aria-label="Liens utiles">{nav}</nav>
    <div class="fx-tools">
      <button id="fx-identity" class="fx-identity" type="button" data-state="anon" aria-live="polite"
              title="Identité vue par l'API pour le secret saisi dans Authorize">
        <span class="fx-dot" aria-hidden="true"></span><span class="fx-identity-text">Non connecté</span>
      </button>
      <button id="fx-theme" class="fx-theme" type="button" aria-label="Changer de thème">Auto</button>
    </div>
  </div>
</header>
<section class="fx-intro" aria-labelledby="fx-intro-title">
  <div class="fx-intro-inner">
    <div>
      <h1 id="fx-intro-title">{escape(title)}</h1>
      <p>{escape(tagline)}</p>
    </div>
    <ol class="fx-steps">{steps_html}</ol>
  </div>
</section>
<main id="swagger-ui" tabindex="-1"></main>
<noscript><p class="fx-noscript">La référence interactive demande JavaScript. Le schéma brut reste disponible :
<a href="{escape(application.openapi_url or '')}">openapi.json</a>.</p></noscript>
</body>
</html>"""

    @application.get("/docs", include_in_schema=False)
    def docs_page():
        return HTMLResponse(page)

    @application.get("/docs/", include_in_schema=False)
    def docs_slash():
        return RedirectResponse("/docs")
