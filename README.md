# benpaternostro.com

Ben Paternostro's résumé site, built with Zola and deployed to GitHub Pages.

## Stack

- Zola static site generator
- GitHub Pages hosting
- GitHub Actions deployment (`main` -> `gh-pages`)
- Data-driven resume from `data/resume.toml`

## Project Structure

- `content/` markdown pages
- `templates/` Tera templates (`base.html`, `index.html`, `resume.html`, `404.html`)
- `data/resume.toml` source of truth for resume content
- `static/` static assets, hand-written `styles.css`, self-hosted `fonts/`, `og.png`, and `CNAME`
- `design/og-card.html` source for the link preview image `static/og.png`
- `scripts/` build the Word and PDF copies of the résumé
- `tests/` contract tests that build the site and check the output
- `.github/workflows/deploy.yml` deployment workflow

## Local Development

1. Install Zola: https://www.getzola.org/documentation/getting-started/installation/
2. Run locally:

```bash
zola serve
```

3. Build production output:

```bash
zola build
```

Generated files are output to `public/` (ignored by git).

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests run `zola build` into a temporary folder, so Zola must be on `PATH`.

## Design

- No third-party theme, CSS framework or script library. One hand-written stylesheet at `static/styles.css`, one font, no JavaScript.
- Quiet on purpose: white page, black ink, one grey, one text size and a slightly larger name, no lines or boxes. The homepage is a name, two short sentences, three links and seven companies with their years. `focus` in `data/resume.toml` is the second sentence, cut from `summary`.
- `/resume/` is the full résumé. `/resume/print/`, the old address, redirects there (`templates/internal/alias.html`).
- Roles that share a `timeline_group` sit under one company. `short_company` shortens a company name on the homepage.
- One light look. No dark toggle and nothing saved in the browser.
- Link previews: Open Graph and Twitter tags, `Person` structured data, and `static/og.png` (1200 x 630 from `design/og-card.html`).
- Design decisions are recorded in `DESIGN.md` and `PRODUCT.md`.

## Updating the résumé

1. Edit `data/resume.toml`. The homepage, `/resume/`, the Word file and the PDF all come from it.
2. Rebuild the Word file: `python3 scripts/build_resume_docx.py`.
3. Rebuild the PDF: `python3 scripts/build_resume_pdf.py` (add `--docker` if Chrome is not installed). It stops if the résumé no longer fits two pages.
4. Run the tests and look at `/` and `/resume/` with `zola serve`.
5. Commit the Word file, the PDF and `data/resume-pdf.sha256` with the change, then push to `main`.

A change to `templates/base.html`, `templates/resume.html`, `static/styles.css` or the font needs step 3 too, because the PDF is printed from that page. The deploy stops if the PDF does not match them, and the old site stays up.

## Deployment

- Workflow: `.github/workflows/deploy.yml`
- Trigger: push to `main`
- Action builds and deploys `public/` to `gh-pages`
- Custom domain is preserved via `static/CNAME`

## Domain

- `base_url` in `config.toml` is set to `https://benpaternostro.com`
- `static/CNAME` contains `benpaternostro.com`