# AeroTrace Visual Identity — Initial Proposal (Kareem Azzam)

**Open for group feedback; palette and design direction can be reconsidered before implementation.**

Target: **Opera GX-level polish with its own aviation identity**, not a copied gaming-browser UI. Dark graphite surfaces, vivid signal cyan, selective violet, layered depth, subtle radar geometry, purposeful motion, smooth keyboard-first search and elegant typography.

## Initial palette
- Deep background: #090E18
- Elevated surface: #151F30
- Main text: #EDF4FF
- Secondary text: #A9BAD0
- Signal cyan: #54E4D5
- Violet accent: #A18AFF
- Dividers: #33435C

## Planned experience
1. Cinematic-but-fast home search page; distinct typography and an oversized search input.
2. Result cards with readable excerpts, matching-term highlights, category, date, aircraft and score; pagination and filters.
3. Incident detail with narrative and source attribution.
4. Add-document page for JSON, TXT and manual input, with real validation messages.
5. Index status view showing only actual numbers and performance.

## Quality criteria
Premium appearance **without sacrificing** <100ms autocomplete, keyboard navigation, color contrast, mobile responsiveness or reduced-motion preferences. No fabricated search results. Avoid expensive motion on typing or result updates.

React + TypeScript + Tailwind CSS is the planned target; starter CSS can be migrated once the team decides on the component design.
