# Design notes (benpaternostro.com)

Quiet. Ben asked for something understated and minimal (22 December 2026).

- **Colour:** white `#ffffff`, ink `#111111`, one grey `#595956`. Light only (`color-scheme: only light`). No lines, boxes, buttons or images.
- **Type:** Literata (OFL, one local woff2, preloaded). One text size on every page, with the name 1.4 times that so the page has an anchor. The name, section headings and company names on the résumé are semibold; grey marks titles, years and dates. No italics, no arrows. Tabular figures for years.
- **Homepage:** name, two short sentences, three links, then seven companies with their years, newest first. The second sentence says what he does, in words cut from the résumé summary. There are no job titles in the list: the last title alone would make eight months of site reliability at Rokt look like three years, and all eleven made the page long.
- **Layout:** one column on phones and tablets. From 900 px the years hang in the left margin, against the companies and all starting on one line, and the name lines up with the companies. The résumé uses the same two columns, so the name stays put when you move between the pages.
- **Résumé:** `/resume/`, same header, same type. The print styles make the two-page A4 PDF, which is allowed larger headings.
- **Links:** underlined in ink, thicker on hover, with a visible focus ring and 48 px tap targets.
- **Weight:** no JavaScript, no images, one 52 KB font.
