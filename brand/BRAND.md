# Flywheel — Brand Kit v1

## The mark
Three arcs accelerating around a solid core. The core is the company's
own data; the arcs are the detect → recommend → learn loop gaining
momentum. The taper (heavy leading arc → light trailing arc) is the
"flywheel effect" itself.

## Palette
- Ink        #0E0F12  (primary surface)
- Ink raised #16181D  (cards)
- Hairline   #23262D  (borders)
- Gold       #C9A227  (the mark, accents — scarce by design)
- Text       #E8E6E1  (warm off-white)
- Muted      #8A8F98

## Typography
- UI + wordmark: Inter (600 for wordmark, -0.5px letter-spacing)
- Numerals: tabular-nums always

## Files
- flywheel_mark.svg    — gold mark, transparent. Use on ink surfaces.
- flywheel_tile.svg    — mark on ink rounded tile. Avatars, social.
- flywheel_lockup.svg  — mark + wordmark. App header, README, deck.
- favicon_512/180/32.png — browser tab, apple-touch, GitHub social.

## Usage rules
1. Gold mark on ink, or ink tile on anything else. Never gold on white
   (fails contrast) — if a light surface is unavoidable, use the tile.
2. Never recolour, outline, rotate, or add effects to the mark.
3. Clear space around the mark = the core's diameter on all sides.
4. The mark is the only illustration in the product. No other icons
   share its gold except functional accents already in the app.

## Streamlit integration (hand to Claude Code)
1. Copy brand/ into the repo root.
2. page_icon: st.set_page_config(page_icon="brand/favicon_32.png", ...)
   — replaces the 🌀 emoji.
3. Header: replace the st.title("Flywheel") with the lockup rendered
   inline, e.g. read flywheel_lockup.svg and embed via st.markdown
   with unsafe_allow_html=True inside a div height ~44px; keep the
   "Growth intelligence · Relay" subtitle below it in muted text.
4. Optional: st.logo("brand/flywheel_mark.svg") if a sidebar is ever
   added.
5. README: lockup at the top on a dark banner, tile as the repo's
   social preview image (GitHub Settings → Social preview,
   use favicon_512.png).
