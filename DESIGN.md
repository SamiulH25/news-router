# DESIGN.md - News Router v2

Tokens live in `web/src/app.css`. This file wins if they differ.

## Context

- Artifact type: news front page and story page, closer to a tool than a magazine
- Audience: people who want to see how the same event was reported | Primary action: open a story
- Adjectives: factual, comparative, unhurried, exact
- Essence: headlines on a timeline
- Mode: light and dark, following the system | Density: balanced
- Avoid: card grids, picture-led news layouts, cream paper with italic serifs, breaking-news red

## Aesthetic

- Defining trait: the front page is one chart. Every story is a row on a shared time axis, and hour
  lines run unbroken down the page.
- Signature move: the coverage track. One mark per article, a ring for the first.
- **Yellow means one thing: words no other outlet used.** Nothing else on the site has a colour, so
  never use the marker for buttons, links or decoration.
- Headline size follows the number of outlets: 8 or more, 4 or more, fewer.

## Typography

- Display and interface: Schibsted Grotesk (OFL), drawn for a news publisher
- Reading text: Source Serif 4 (OFL). Both are served from our own site.
- Ratio 1.25 from 16px: small 14, body 16, h3 20, h2 25, lead 25 to 32, h1 28 to 44
- Measure at most 62ch. Counts and times use tabular figures.

## Colour (OKLCH, light | dark)

| Role | Light | Dark |
|---|---|---|
| bg | 0.965 0.006 215 | 0.2 0.014 230 |
| surface (inputs, buttons) | 0.995 0.002 215 | 0.25 0.016 230 |
| fg | 0.23 0.02 235 | 0.93 0.008 215 |
| muted | 0.47 0.02 230 | 0.72 0.015 220 |
| border (rules, hour lines) | 0.85 0.01 220 | 0.36 0.016 230 |
| control (input edges) | 0.58 0.02 225 | 0.58 0.018 225 |
| marker | 0.91 0.17 104 | 0.46 0.095 104 |

Errors are explained in words, not colour. The one filled button (new coverage) is fg on bg.

## Layout, components, motion

- Front page: count, headline, track. Story page: time, outlet, headline. Under 52rem the track
  goes below the headline.
- Radius 3px. Defined edges, no shadows, no cards, no icons.
- Controls are 44px high. Focus is a 3px ring in fg.
- Motion: a 140ms press, and a fade while a page loads. New stories never move the page by
  themselves; a button offers them.
- Pictures: one on the story page, only if the outlet supplied one.

- Account pages: description on the left, controls on the right, sections divided by a 2px rule. One
  filled button per form. Results appear in an outlined notice beside the form they belong to.

## Accessibility

- The track is hidden from screen readers; the line beside it gives first and latest in words.
- Marked words use `<mark>` and are underlined in forced-colours mode.
- Pages work without JavaScript and at 390px wide.

## Changelog

- 2026-12-21: account pages, your page and digests.
- 2026-12-21: first version. Checked against rendered pages in light, dark and at phone width.
