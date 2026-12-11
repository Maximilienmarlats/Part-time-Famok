"""Pages affichées sur le téléphone du responsable après le scan du QR-code (/qr/{jeton}). HTML rendu par le
serveur, sans JavaScript ni ressource externe : style intégré autorisé par son empreinte dans la CSP."""
import base64
import hashlib
import html
from datetime import datetime

from famoco_api.qr_start import zone

STYLE = """
:root{color-scheme:light}*{box-sizing:border-box}
body{margin:0;min-height:100vh;background:#f5f7fa;color:#19243a;font:16px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:20px}
main{max-width:460px;margin:24px auto;background:#fff;border:1px solid #e6eaf0;border-radius:14px;padding:26px}
.eyebrow{font-size:11px;font-weight:700;letter-spacing:1.6px;color:#7d899c;margin:0 0 8px}
h1{font-size:24px;margin:0 0 16px;letter-spacing:-.4px}
.card{background:#f3f6fb;border-radius:10px;padding:14px 16px;margin:0 0 18px}
.card strong{display:block;font-size:18px}.card span{color:#526079;font-size:14px}
button{width:100%;border:0;border-radius:10px;background:#101c32;color:#fff;font:inherit;font-size:18px;font-weight:700;padding:16px;cursor:pointer}
button:active{background:#263e5c}
.note{font-size:13px;color:#6d788b;margin:14px 0 0}
.ok{color:#1f7a5c}.warn{color:#9c4550}
.mark{font-size:44px;line-height:1;margin:0 0 10px}
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
CSP = (f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; img-src data:; form-action 'self'; "
       "frame-ancestors 'none'; base-uri 'none'")
HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre",
          "décembre")


def _local(text: str, tz_name: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(zone(tz_name))


def _when(row: dict, tz_name: str) -> str:
    starts, ends = _local(row["activity_starts_at"], tz_name), _local(row["activity_ends_at"], tz_name)
    return f"{DAYS[starts.weekday()]} {starts.day} {MONTHS[starts.month - 1]}, {starts:%H:%M} – {ends:%H:%M}"


def _document(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="fr"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="robots" content="noindex, nofollow"><link rel="icon" href="data:,">'
            f"<title>{html.escape(title)} · Famoco</title><style>{STYLE}</style></head>"
            f'<body><main><p class="eyebrow">FAMOCO · APPEL</p>{body}</main></body></html>')


def _card(row: dict, room_name: str, tz_name: str) -> str:
    return (f'<div class="card"><strong>{html.escape(row["activity_nom"])}</strong>'
            f"<span>Salle {html.escape(room_name)} · {html.escape(_when(row, tz_name))}</span></div>")


def render(state: str, row: dict | None, room_name: str, tz_name: str, opens_at: datetime | None = None) -> tuple[int, str]:
    """(code HTTP, page) pour l'état du lien : ready, started, confirmed, early, expired, invalid, locked."""
    if state == "ready":
        return 200, _document("Lancer l'appel", "<h1>Lancer l'appel</h1>" + _card(row, room_name, tz_name)
                              + '<form method="post"><button type="submit">Démarrer l\'appel maintenant</button></form>'
                              '<p class="note">Les étudiants pourront badger sur le Famoco de la salle dès que vous aurez '
                              "appuyé. Lien personnel : ne le transférez pas.</p>")
    if state in ("started", "confirmed"):
        at = _local(row["confirmed_at"], tz_name).strftime("%H:%M")
        title = "C'est parti" if state == "started" else "Appel déjà lancé"
        return 200, _document(title, f'<p class="mark ok">✓</p><h1>{title}</h1>' + _card(row, room_name, tz_name)
                              + f"<p>Appel lancé à {at}. Le Famoco de la salle l'ouvre dans quelques secondes : "
                              "les étudiants peuvent badger.</p>")
    if state == "early":
        at = opens_at.astimezone(zone(tz_name)).strftime("%H:%M") if opens_at else ""
        return 409, _document("Trop tôt", '<h1>Un peu tôt</h1>' + _card(row, room_name, tz_name)
                              + f"<p>Ce QR-code fonctionne à partir de {at}. Rescannez-le à ce moment-là.</p>")
    if state == "expired":
        return 410, _document("QR-code expiré", '<p class="mark warn">✕</p><h1>QR-code expiré</h1>'
                              + _card(row, room_name, tz_name) + "<p>L'activité est terminée : ce QR-code ne sert plus.</p>")
    if state == "locked":
        return 429, _document("Trop de tentatives", "<h1>Trop de tentatives</h1><p>Réessayez dans quelques minutes.</p>")
    return 404, _document("Lien invalide", '<p class="mark warn">✕</p><h1>Lien invalide</h1>'
                          "<p>Ce lien n'est pas (ou plus) valable. Si vous avez reçu plusieurs e-mails pour cette activité, "
                          "utilisez le plus récent.</p>")
