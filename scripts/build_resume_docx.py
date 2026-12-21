#!/usr/bin/env python3
"""Generate an ATS-friendly single-column .docx resume from data/resume.toml.

Uses only the Python standard library so local builds, tests, and GitHub
Actions need no third-party packages. Output is deterministic so git diffs
stay clean unless data/resume.toml changes.
"""
from __future__ import annotations

import io
import pathlib
import sys
import tomllib
from xml.sax.saxutils import escape
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "resume.toml"
OUT = ROOT / "static" / "resume" / "Ben-Paternostro-Resume.docx"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FONT = "Arial"
INK = "111111"
MUTED = "595956"
SUBTLE = "2B2B29"
RULE = "CCCCCC"

# A4 portrait: 11906 x 16838 twips, 15 mm (850 twips) margins -> 10206 twips content width
PAGE_W = 11906
PAGE_H = 16838
MARGIN = 850
CONTENT_W = PAGE_W - 2 * MARGIN


def strip_scheme(url: str) -> str:
    return url.removeprefix("https://www.").removeprefix("https://").removeprefix("http://").rstrip("/")


def run_xml(
    text: str,
    *,
    bold: bool = False,
    size_pt: float | None = None,
    color: str | None = None,
    underline: bool = False,
    style: str | None = None,
) -> str:
    rpr: list[str] = []
    if style:
        rpr.append(f'<w:rStyle w:val="{escape(style)}"/>')
    if bold:
        rpr.append("<w:b/>")
    if color:
        rpr.append(f'<w:color w:val="{color}"/>')
    if size_pt is not None:
        half_pt = int(round(size_pt * 2))
        rpr.append(f'<w:sz w:val="{half_pt}"/><w:szCs w:val="{half_pt}"/>')
    if underline:
        rpr.append('<w:u w:val="single"/>')
    rpr_xml = f"<w:rPr>{''.join(rpr)}</w:rPr>" if rpr else ""
    safe = escape(text)
    preserve = ' xml:space="preserve"' if text != text.strip() or "  " in text else ""
    return f"<w:r>{rpr_xml}<w:t{preserve}>{safe}</w:t></w:r>"


def p_xml(
    inner: str,
    *,
    style: str | None = None,
    before: int = 0,
    after: int = 80,
    line: int = 276,
    keep_next: bool = False,
    keep_lines: bool = False,
    bottom_border: bool = False,
    bullet: bool = False,
    right_tab: bool = False,
) -> str:
    ppr: list[str] = []
    if style:
        ppr.append(f'<w:pStyle w:val="{escape(style)}"/>')
    if keep_next:
        ppr.append("<w:keepNext/>")
    if keep_lines:
        ppr.append("<w:keepLines/>")
    if bullet:
        ppr.append('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>')
    if bottom_border:
        ppr.append(
            f'<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="{RULE}"/></w:pBdr>'
        )
    if right_tab:
        ppr.append(f'<w:tabs><w:tab w:val="right" w:pos="{CONTENT_W}"/></w:tabs>')
    ppr.append(
        f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="auto"/>'
    )
    return f"<w:p><w:pPr>{''.join(ppr)}</w:pPr>{inner}</w:p>"


def group_experience(experience: list[dict]) -> list[tuple[str | None, list[dict]]]:
    """Group consecutive roles sharing a non-empty timeline_group."""
    groups: list[tuple[str | None, list[dict]]] = []
    for item in experience:
        gid = item.get("timeline_group") or None
        if gid and groups and groups[-1][0] == gid:
            groups[-1][1].append(item)
        else:
            groups.append((gid, [item]))
    return groups


def build_docx_bytes(resume: dict) -> bytes:
    basics = resume["basics"]
    hyperlinks: list[tuple[str, str]] = []

    def add_link(url: str, label: str, *, size_pt: float = 9.5, color: str = INK) -> str:
        rel_id = f"rId{len(hyperlinks) + 3}"
        hyperlinks.append((rel_id, url))
        return (
            f'<w:hyperlink r:id="{rel_id}" w:history="1">'
            f'{run_xml(label, size_pt=size_pt, color=color, underline=True, style="Hyperlink")}'
            f"</w:hyperlink>"
        )

    paragraphs: list[str] = []

    # Name
    paragraphs.append(
        p_xml(
            run_xml(basics["name"], bold=True, size_pt=18, color=INK),
            style="Heading1",
            before=0,
            after=40,
            line=240,
            keep_next=True,
        )
    )

    # Headline
    if basics.get("headline"):
        paragraphs.append(
            p_xml(
                run_xml(basics["headline"], size_pt=11, color=MUTED),
                before=0,
                after=60,
                line=240,
                keep_next=True,
            )
        )

    # Contact line in document body (never Word header/footer)
    contact_parts: list[str] = []
    if basics.get("location"):
        contact_parts.append(run_xml(basics["location"], size_pt=9.5, color=MUTED))
    if basics.get("email"):
        contact_parts.append(add_link(f"mailto:{basics['email']}", basics["email"], size_pt=9.5))
    if basics.get("website"):
        contact_parts.append(add_link(basics["website"], strip_scheme(basics["website"]), size_pt=9.5))
    for link in resume.get("links", []):
        contact_parts.append(add_link(link["url"], strip_scheme(link["url"]), size_pt=9.5))
    if contact_parts:
        sep = run_xml(" | ", size_pt=9.5, color=MUTED)
        paragraphs.append(
            p_xml(sep.join(contact_parts), before=0, after=100, line=260, keep_next=True)
        )

    # Summary
    if basics.get("summary"):
        paragraphs.append(
            p_xml(
                run_xml(basics["summary"], size_pt=10, color=INK),
                before=0,
                after=120,
                line=276,
            )
        )

    def add_section_heading(title: str) -> None:
        paragraphs.append(
            p_xml(
                run_xml(title, bold=True, size_pt=11.5, color=INK),
                style="Heading2",
                before=180,
                after=90,
                line=240,
                keep_next=True,
                bottom_border=True,
            )
        )

    # Work Experience
    if resume.get("experience"):
        add_section_heading("Work Experience")

        def append_role_body(item: dict) -> None:
            if item.get("summary"):
                paragraphs.append(
                    p_xml(
                        run_xml(item["summary"], size_pt=10, color=SUBTLE),
                        before=0,
                        after=50,
                        line=264,
                        keep_next=bool(item.get("highlights")),
                    )
                )
            for bullet_text in item.get("highlights", []):
                paragraphs.append(
                    p_xml(
                        run_xml(bullet_text, size_pt=10, color=INK),
                        style="ListParagraph",
                        before=0,
                        after=40,
                        line=264,
                        bullet=True,
                    )
                )

        for grp_idx, (_gid, roles) in enumerate(group_experience(resume["experience"])):
            if len(roles) > 1:
                company = roles[0]["company"]
                full_span = f"{roles[-1]['start_date']} - {roles[0]['end_date']}"
                company_head = (
                    run_xml(f"{company} ", bold=True, size_pt=11, color=INK)
                    + "<w:r><w:tab/></w:r>"
                    + run_xml(full_span, bold=True, size_pt=9.5, color=MUTED)
                )
                paragraphs.append(
                    p_xml(
                        company_head,
                        before=0 if grp_idx == 0 else 150,
                        after=40,
                        line=260,
                        keep_next=True,
                        right_tab=True,
                    )
                )
                for sub_idx, sub in enumerate(roles):
                    sub_span = f"{sub['start_date']} - {sub['end_date']}"
                    sub_head = (
                        run_xml(f"{sub['role']} ", bold=True, size_pt=10, color=INK)
                        + "<w:r><w:tab/></w:r>"
                        + run_xml(sub_span, size_pt=9.5, color=MUTED)
                    )
                    paragraphs.append(
                        p_xml(
                            sub_head,
                            before=20 if sub_idx == 0 else 90,
                            after=35,
                            line=260,
                            keep_next=True,
                            right_tab=True,
                        )
                    )
                    append_role_body(sub)
            else:
                item = roles[0]
                date_range = f"{item['start_date']} - {item['end_date']}"
                head_inner = (
                    run_xml(item["role"], bold=True, size_pt=10.5, color=INK)
                    + run_xml(f", {item['company']} ", size_pt=10.5, color=MUTED)
                    + "<w:r><w:tab/></w:r>"
                    + run_xml(date_range, size_pt=9.5, color=MUTED)
                )
                paragraphs.append(
                    p_xml(
                        head_inner,
                        before=0 if grp_idx == 0 else 140,
                        after=40,
                        line=260,
                        keep_next=True,
                        right_tab=True,
                    )
                )
                append_role_body(item)

    # Skills
    if resume.get("skills"):
        add_section_heading("Skills")
        for skill in resume["skills"]:
            inner = run_xml(f"{skill['name']}: ", bold=True, size_pt=10, color=INK) + run_xml(
                ", ".join(skill["keywords"]), size_pt=10, color=INK
            )
            paragraphs.append(p_xml(inner, before=0, after=55, line=264))

    # Education
    if resume.get("education"):
        add_section_heading("Education")
        for edu in resume["education"]:
            years = (
                edu["start_date"]
                if edu["start_date"] == edu["end_date"]
                else f"{edu['start_date']} - {edu['end_date']}"
            )
            inner = run_xml(edu["institution"], bold=True, size_pt=10, color=INK) + run_xml(
                f", {edu['study_type']}, {edu['area']} ({years})",
                size_pt=10,
                color=INK,
            )
            paragraphs.append(
                p_xml(
                    inner,
                    style="ListParagraph",
                    before=0,
                    after=50,
                    line=264,
                    bullet=True,
                )
            )

    # Honours & Awards
    if resume.get("awards"):
        add_section_heading("Honours & Awards")
        for award in resume["awards"]:
            paragraphs.append(
                p_xml(
                    run_xml(award["title"], size_pt=10, color=INK),
                    style="ListParagraph",
                    before=0,
                    after=45,
                    line=264,
                    bullet=True,
                )
            )

    # Projects
    if resume.get("projects"):
        add_section_heading("Projects")
        for proj in resume["projects"]:
            inner = run_xml(f"{proj['name']}: ", bold=True, size_pt=10, color=INK) + run_xml(
                proj["summary"], size_pt=10, color=INK
            )
            if proj.get("url"):
                inner += (
                    run_xml(" (", size_pt=10, color=INK)
                    + add_link(proj["url"], strip_scheme(proj["url"]), size_pt=10)
                    + run_xml(")", size_pt=10, color=INK)
                )
            paragraphs.append(
                p_xml(
                    inner,
                    style="ListParagraph",
                    before=0,
                    after=50,
                    line=264,
                    bullet=True,
                )
            )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}">'
        "<w:body>"
        + "".join(paragraphs)
        + "<w:sectPr>"
        f'<w:pgSz w:w="{PAGE_W}" w:h="{PAGE_H}"/>'
        f'<w:pgMar w:top="{MARGIN}" w:right="{MARGIN}" w:bottom="{MARGIN}" w:left="{MARGIN}" '
        'w:header="708" w:footer="708" w:gutter="0"/>'
        '<w:cols w:num="1" w:space="708"/>'
        "</w:sectPr>"
        "</w:body>"
        "</w:document>"
    )

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W_NS}">'
        "<w:docDefaults>"
        "<w:rPrDefault><w:rPr>"
        f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}"/>'
        f'<w:color w:val="{INK}"/>'
        '<w:sz w:val="20"/><w:szCs w:val="20"/>'
        '<w:lang w:val="en-AU"/>'
        "</w:rPr></w:rPrDefault>"
        "<w:pPrDefault><w:pPr>"
        '<w:spacing w:after="80" w:line="264" w:lineRule="auto"/>'
        "</w:pPr></w:pPrDefault>"
        "</w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/><w:qFormat/>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1">'
        '<w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:outlineLvl w:val="0"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="36"/><w:szCs w:val="36"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading2">'
        '<w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:keepNext/><w:outlineLvl w:val="1"/></w:pPr>'
        '<w:rPr><w:b/><w:sz w:val="23"/><w:szCs w:val="23"/></w:rPr>'
        "</w:style>"
        '<w:style w:type="paragraph" w:styleId="ListParagraph">'
        '<w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:qFormat/>'
        '<w:pPr><w:ind w:left="360" w:hanging="180"/></w:pPr>'
        "</w:style>"
        '<w:style w:type="character" w:styleId="Hyperlink">'
        '<w:name w:val="Hyperlink"/>'
        f'<w:rPr><w:color w:val="{INK}"/><w:u w:val="single"/></w:rPr>'
        "</w:style>"
        "</w:styles>"
    )

    numbering_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:numbering xmlns:w="{W_NS}">'
        '<w:abstractNum w:abstractNumId="0">'
        '<w:multiLevelType w:val="singleLevel"/>'
        '<w:lvl w:ilvl="0">'
        '<w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/>'
        '<w:lvlText w:val="\u2022"/>'
        '<w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="360" w:hanging="180"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:hint="default"/></w:rPr>'
        "</w:lvl>"
        "</w:abstractNum>"
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
        "</w:numbering>"
    )

    doc_rels = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>',
    ]
    for rel_id, url in hyperlinks:
        doc_rels.append(
            f'<Relationship Id="{rel_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
            f'Target="{escape(url)}" TargetMode="External"/>'
        )
    doc_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{REL_NS}">{"".join(doc_rels)}</Relationships>'
    )

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="{REL_NS}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )

    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Types xmlns="{CT_NS}">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
        '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>"
    )

    core_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f"<dc:title>{escape(basics['name'])} Resume</dc:title>"
        f"<dc:creator>{escape(basics['name'])}</dc:creator>"
        f"<dc:subject>{escape(basics.get('headline', 'Resume'))}</dc:subject>"
        "</cp:coreProperties>"
    )

    app_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>benpaternostro.com resume generator</Application>"
        "</Properties>"
    )

    parts = [
        ("[Content_Types].xml", content_types_xml),
        ("_rels/.rels", root_rels_xml),
        ("docProps/core.xml", core_xml),
        ("docProps/app.xml", app_xml),
        ("word/_rels/document.xml.rels", doc_rels_xml),
        ("word/styles.xml", styles_xml),
        ("word/numbering.xml", numbering_xml),
        ("word/document.xml", document_xml),
    ]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in parts:
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, content.encode("utf-8"))
    return buf.getvalue()


def main() -> int:
    with SOURCE.open("rb") as fh:
        resume = tomllib.load(fh)
    data = build_docx_bytes(resume)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
