# Social assets

Self-contained Bauhaus HTML sources for the images in `frontend/`. The card uses Be Vietnam Pro from
Google Fonts and needs network during the build; the app itself self-hosts its fonts. The icon source is
self-contained and does not depend on the active OS theme. These sources produce the checked-in Bauhaus
card and stacked-block icons, replacing the old Keycap artwork.

Run from the repository root (Windows, headless Edge):

```powershell
powershell -File tools/social/build.ps1
```

The script resolves source/output paths from its own directory; no machine-specific repository path is needed.

Icons: `icon.html?s=SIZE[&mask=1]`, with `--window-size=SIZE,SIZE`; 192, 180 and 32 are downscaled from the 512 render.
Outputs: `icon-192.png`, `icon-512.png`, `icon-maskable-512.png` (`&mask=1`), `apple-touch-icon.png` (180).
`favicon.ico` is a 32px PNG wrapped in an ICO header (stdlib, done by `build.ps1`).

`set-site-url.py https://your-domain` rewrites the site domain in `index.html`, `robots.txt`, `sitemap.xml`.

Headless Edge can render the window a few px short; `build.ps1` checks the size and crops with System.Drawing if needed.
