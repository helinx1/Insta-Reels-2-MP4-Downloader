# Design notes

## The deal: three pages, two brand palettes

The landing hub is neutral; each converter wears its own platform's dark palette, taken from that platform's logo.

| Page | Ground | Signal |
| --- | --- | --- |
| `index.html` (hub) | `#0b0d13` | near-white `#e8ecf4`, gradient rule `#e1306c → #ff0000` |
| `instagram.html` | `#150e18` (plum) | `#e1306c` pink, `#c2185b` strong; logo gradient `#feda75 → #f77737 → #e1306c` |
| `youtube.html` | `#0f0f0f` | `#ff0000`, `#cc0000` strong |

Palettes are scoped with `html[data-page="home|instagram|youtube"]` overriding the `:root` tokens, so every component keeps using the same variables. All three grounds are dark (`color-scheme: dark`).

- Radius: sharp 0 throughout (`--r-sm/--r-md/--r-lg` = 0, plus 0 on every component).
- Type: one family, Funnel Sans, for display, body, and mono.
- One type-led moment: liquid-type on the "Link to file" heading (moments kit).
- No WebGL.

Real Instagram and YouTube brand icons (SVGs) are the only other saturated colours on the page.

## Contrast

Buttons fill with `--accent-strong`, not `--accent`, and carry `--accent-ink`:

- Instagram: white on `#c2185b` = 5.87:1.
- YouTube: white on `#cc0000` = 5.89:1.
- Hub: `#0b0d13` on `#e8ecf4` = 16.4:1.

Accent text on the ground clears 4.5:1 on all three pages (`#ff6f9f` 7.2:1, `#ff5a5a` 6.3:1). The primary button does not change background on hover (transform + border provide feedback) to avoid low-contrast pairs.

## Layout

- One section per screen: `.hero`, each `.section`, and the closing footer are `100svh`, with `min-height: fit-content` so content that needs more room grows instead of clipping.
- Section content is centred inside its screen (`justify-content`/`align-content: center`).
- The hero is copy + the real composer form. No mock app-frame preview.
- `≤1024px` the hero stacks and keeps `min-height: 100svh` with `height: auto`.

## Mobile

Settings (cookies dialog) stays reachable on mobile (`.topnav-btn` no longer hidden at 620px). Fineprint shown at compact 12px. On the hub, the nav keeps both converter links; on a converter page, the other platform stays as the logo switch.
