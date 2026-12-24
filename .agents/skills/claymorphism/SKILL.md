---
name: claymorphism
description: Tactile, puffy Claymorphism UI design system adapted from moji2002/1st-pouf (MIT), codeAdrian/clay.css (MIT), iTuer/soft-clay-icons, and microsoft/fluentui-emoji 3D clay assets (MIT). Use when building or redesigning interfaces in soft 3D claymorphism with accessible Light and Dark modes.
---

# Claymorphism Design System (1st-Pouf + Soft Clay 3D)

## Core Physical Recipe (3-Layer Cushion Shadow)
Every clay surface makes one consistent physical claim about light:
1. **Top inner highlight** (`inset 0 6px 0 ...`): soft overhead light hitting the upper rounded rim.
2. **Bottom inner thickness lip** (`inset 0 -10px 0 ...`): the clay slab's own puffy underside.
3. **Soft outer cast shadow** (`0 20px 40px ...`): gentle elevation onto the canvas below.

> **Optical balance rule:** Because the inner bottom lip paints inside the box, bias vertical padding slightly upward or reserve bottom space so content stays optically centered.

## Active Su Studio Palette — Porcelain Sand & Cobalt
- **Light Mode:** Canvas `#f3f1ec`, Surface `#ffffff`, Ink `#1e293b`, Muted `#5a6678`, Primary Cobalt Clay `#60a5fa` (with dark ink `--on-accent: #0f2342`), KPI Clay Pastels `#7dd3fc` / `#fde08d` / `#fda4af` / `#fdba74`.
- **Dark Mode:** Canvas `#13161c`, Surface `#1f242e`, Ink `#f1f5f9`, Muted `#9aa6b8`, Primary Ice Cobalt `#7dd3fc` (with dark ink `--on-accent: #0e2236`).

## Light Mode Reference (1st-Pouf Original)
- **Canvas (`--bg`):** `#f0e9ff` (never sterile gray or pure white)
- **Clay Surface (`--panel`):** `#ffffff`
- **Primary Ink (`--text`):** `#3a2e5c` (plum-indigo, >11:1 on white)
- **Muted Ink (`--muted`):** `#675791` (>5.5:1 on white)
- **Tactile Pastel Accents** (ALWAYS pair with dark `--on-accent: #2f244f` ink — NEVER white text on pastel, which fails WCAG AA):
  - Sky Clay (`--blue`): `#9ec8ff` (text variant `#24579b`)
  - Lilac Clay (`--purple`): `#c9a8ff` (text variant `#5b389c`)
  - Rose Clay (`--pink`): `#ffb3d1` (text variant `#9e2f5b`)
  - Peach Clay (`--orange`): `#ffb38a` (text variant `#9c4618`)
  - Butter Clay (`--yellow`): `#ffe58a` (text variant `#7d5608`)
  - Mint Clay (`--mint`): `#a8f0d0` (text variant `#14664a`)

## Dark Mode Palette (Plum-Black Midnight + Vibrant Pastel Controls)
Dark claymorphism fails when you naively invert light shadows:
- **Cards/Rows/Fields** flip to dark plum (`--bg: #12111a`, `--panel: #211f2b`, `--text: #f7f3ff`, `--muted: #b8afcb`). Drop top inner white rim to `rgba(255, 255, 255, 0.07)` so it never looks like harsh chrome; let the soft purple inner bottom lip (`rgba(156, 124, 220, 0.16)`) and deep cast shadow (`0 20px 40px rgba(0, 0, 0, 0.38)`) carry depth.
- **Pastel Clay Buttons & Blobs** stay pastel in BOTH themes with pinned dark ink `--on-accent: #2a2145`; only deepen their outer drop shadow.

## Radii & Motion
- **Cards / Panels:** `28px–32px`
- **Controls / Buttons / Inputs:** `16px–20px`
- **Clay Icon Blobs:** `18px–22px`
- **Pills / Badges / Switches:** `999px`
- **Tactile Press:** `transform: translateY(2px) scale(0.985)` + compressed bottom lip (`--clay-control-active`), snappy spring `cubic-bezier(0.34, 1.56, 0.64, 1)`, disabled under `prefers-reduced-motion: reduce`.

## Typography & 3D Clay Assets
- Rounded geometric font: `Nunito` (full Vietnamese support) for warm, friendly geometry paired with `tabular-nums` for analytics data.
- 3D Clay Icons (`frontend/public/clay/*.png`, MIT from `microsoft/fluentui-emoji` 3D set): nest inside puffy pastel `.clay-blob` sockets for KPI cards and leaderboard badges.
