# 10 — UI design guidelines

## Direction
A dark, calm, content-first music app. The artwork and the player are the stars; chrome stays quiet. One accent color (rose) marks what is active or playable: the play button, current navigation item, focus ring, and links. Branding is original: the "Sonara" wordmark with a simple disc mark; no third-party logos or lookalike assets.

## Semantic tokens (source of truth: `frontend/src/app/globals.css`)
| Token | Purpose | Value (RGB) |
|---|---|---|
| `--color-canvas` | page background | 18 15 28 |
| `--color-surface` | sidebar, player, panels | 27 23 39 |
| `--color-surface-raised` | cards, inputs, placeholders | 37 31 52 |
| `--color-surface-hover` | hover on raised | 49 41 68 |
| `--color-border` / `-strong` | dividers / interactive borders | 56 47 77 / 86 73 115 |
| `--color-text` / `-muted` / `-faint` | primary / secondary / disabled-ish text | 243 238 251 / 178 169 199 / 125 116 148 |
| `--color-accent` / `-strong` / `on-accent` | brand, hover, text on accent | 255 107 157 / 255 138 178 / 30 8 18 |
| `--color-danger`, `--color-success` | status | 255 120 120 / 110 220 170 |
Tailwind names: `bg-canvas bg-surface bg-raised bg-hover border-line text-content text-muted text-faint bg-accent text-on-accent`. Light theme can be added later by redefining the variables under a `[data-theme]` selector; components need no change.
Contrast: `text-content` on `canvas`/`surface` and `on-accent` on `accent` meet WCAG AA; `text-faint` is for non-essential captions only.

## Type and shape
System font stack (no network fonts, so builds work offline): `Avenir Next`, `Segoe UI Variable`, `system-ui`. Scale: page title 30 px bold, section 20 px semibold, body 14–16 px, captions 12 px. Radii: `rounded-tile` (14 px) for artwork/cards, `rounded-control` (10 px) for buttons and inputs, full for avatars and play. Artist images are circles; album art is a rounded square.

## Layout
```
┌ sidebar 17rem ┬────────────── main (scrolls) ───────────────┐
│ logo          │ page header                                 │
│ Home          │ content sections                            │
│ Search        │                                             │
│ Playlists     │                                             │
│ account links │                                             │
├───────────────┴─────────────────────────────────────────────┤
│ persistent player: now playing │ controls + progress │ quality│  (h = 5.5rem, fixed)
└─────────────────────────────────────────────────────────────┘
```
- The player lives in the `(app)` layout so it is never unmounted during navigation. Auth pages use the separate `(auth)` layout without sidebar or player.
- Below `md` the sidebar hides; a bottom tab bar replaces it (T31). Main content always reserves space for the player.
- Left-aligned content; max line length ≈ 65–75 characters for prose.

## Components (`src/components/ui`)
`Button` (primary/secondary/ghost), `Input` (always labelled), `Cover`, `EmptyState`, `PageHeader`, `Skeleton`, `Toast`, `Dialog`. Add new primitives here before using one-off markup twice. Feature components live in `src/components/<feature>` (`catalogue/TrackRow`, `catalogue/NotFoundState`, `artists/ArtistDetailView`, `albums/AlbumDetailView`, `playlists/PlaylistsIndexView`, `playlists/PlaylistDetailView`, `discovery/HomeFeed`, `search/SearchView`, `studio/ArtistStudio`, `player/PlayerProvider`, `player/QueueDrawer`).

## Interaction and motion
- Motion only to explain a change (menu opening, play state). No decorative entrance animations. `prefers-reduced-motion` is respected globally.
- Visible keyboard focus (accent outline). Buttons are real `<button>`s; the progress bar is an accessible slider once interactive (T36). Media keys and `navigator.mediaSession` supported in T36.
- Hover is a bonus, never the only affordance (touch devices).

T19 adds the playback engine and a development-only `/player-test` harness; it is hidden in production and uses these semantic color tokens. `PlayerBar` (`components/layout/PlayerBar.tsx`) and `QueueDrawer` (`components/player/QueueDrawer.tsx`) are wired in T36 with accessible seek/volume sliders, quality selector, Media Session API, keyboard shortcuts, error retry/dismiss, and playback event emission.

## Content and copy
Plain, specific, sentence case. Name actions by what happens ("Create playlist", "Save changes"); keep names identical through a flow. Errors say what happened and what to do next, without apologising. Empty states say what will appear and how to fill it. Loading uses skeletons shaped like the final content.

## Responsive and performance
Mobile-first grids (`grid-cols-2` → `lg:grid-cols-5`). Images lazy-loaded with fixed aspect ratios (no layout shift). Search and artist discography lists use cursor/offset pagination (`Load more`) to bound initial DOM size; playlists exceeding 100 tracks remain a candidate for list virtualization if needed in production.
