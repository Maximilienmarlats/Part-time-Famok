# Polices de l'administration (auto-hébergées)

Servies par Famoco lui-même (`/admin/fonts/`) : le navigateur de l'administrateur ne contacte plus Google Fonts
(adresse IP transmise à un tiers à chaque ouverture — RGPD — et code externe chargé dans la page qui détient la clé
d'administration). CSP : `font-src 'self'`.

| Fichier | Police | Source | Licence | SHA-256 |
|---|---|---|---|---|
| `dm-sans-latin-wght-normal.woff2` | DM Sans (variable, 100–1000) | npm `@fontsource-variable/dm-sans@5.3.0` | SIL OFL 1.1 (`OFL-DM-Sans.txt`) | `9fea608a947e67020c33cad9a6fe3d60c54119dfb8cff87768a8117a15ed7543` |
| `manrope-latin-wght-normal.woff2` | Manrope (variable, 200–800) | npm `@fontsource-variable/manrope@5.3.0` | SIL OFL 1.1 (`OFL-Manrope.txt`) | `a30ddcd349703aff7464c34bef3fffdff405ee50c113440d7c8693c02d210972` |

Sous-ensemble « latin » (couvre le français : accents, œ, « », ’, …, €).
