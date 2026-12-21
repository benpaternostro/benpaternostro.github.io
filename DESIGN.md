# Design notes (benpaternostro.com)

Pure Ink, All Serif.

- **Palette:** pure white `#ffffff`, black ink `#111111`, muted grey `#595956`, hairlines `#e8e8e4`. Monochrome light only (`color-scheme: only light`), with no images on the homepage.
- **Type:** upright variable `Literata` (OFL, local woff2, preloaded) across the entire homepage. No italics, no diagonal link arrows. Tabular lining figures for career years.
- **Structure:** single centered 580 px column. Top hero with name, one-line bio and three plain underlined links (`Résumé`, `Email`, `LinkedIn`). Below a single hairline rule, the 7-company career list (company and years only, newest first). Full work history and highlights stay on `/resume/print/`.
- **Performance:** zero JavaScript on the homepage, one preloaded woff2 font (52 KB) and zero homepage images.
