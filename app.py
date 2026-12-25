"""THE EYE Citation Verifier - Gradio App for Hugging Face Spaces.

Verifies academic DOIs extracted from raw text, BibTeX, Markdown, or LaTeX
against the public Crossref and OpenAlex REST APIs.

MIT License - Copyright (c) 2026 Lewis Muguna (Anagum AI)
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote

import requests

CROSSREF_API = "https://api.crossref.org/works/"
OPENALEX_API = "https://api.openalex.org/works/https://doi.org/"
FULL_AUDIT_URL = "https://app.anagumai.com/free-tools/citation-verifier"
POLITE_MAILTO = "research@anagumai.com"
USER_AGENT = (
    "the-eye-citation-verifier-space/0.1.0 "
    "(https://github.com/lewis-hue/the-eye-citation-verifier-space; mailto:research@anagumai.com)"
)
DOI_PATTERN = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>\\{}|^`]+", re.IGNORECASE)
MAX_DOIS_PER_RUN = 50

EXAMPLES = [
    [
        "Landmark papers (including balanced-parenthesis Lancet DOI):\n"
        "- LeCun et al. (2015): https://doi.org/10.1038/nature14539\n"
        "- Huang et al. (2020): 10.1016/S0140-6736(20)30183-5\n"
        "- Watson & Crick (1953): doi:10.1038/171737a0"
    ],
    [
        "Mixed real + fabricated LLM citations:\n"
        "1. Ioannidis (2005) PLoS Med: 10.1371/journal.pmed.0020124\n"
        "2. Fabricated Nature citation: 10.1038/s41586-025-99999-z\n"
        "3. Fabricated Science citation: 10.1126/science.zzz9999"
    ],
    [
        "@article{vaswani2017,\n"
        "  author = {Uhlen, Mathias},\n"
        "  title = {Tissue-based map of the human proteome},\n"
        "  journal = {Science},\n"
        "  year = {2015},\n"
        "  doi = {10.1126/science.1260419}\n"
        "}\n"
        "@article{ghost2025,\n"
        "  author = {Doe, Jane},\n"
        "  title = {Non-existent study},\n"
        "  doi = {10.1136/bmj.z99999}\n"
        "}"
    ],
]


def clean_doi(raw: str) -> str:
    """Strip prefixes and trailing punctuation while keeping balanced parentheses."""
    doi = str(raw or "").strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.IGNORECASE)

    changed = True
    while changed and doi:
        changed = False
        last = doi[-1]
        if last in ".,;:!?'\"\\]}>":
            doi = doi[:-1]
            changed = True
        elif last == ")":
            if doi.count(")") > doi.count("("):
                doi = doi[:-1]
                changed = True
    return doi


def extract_dois(text: str) -> list[str]:
    """Extract unique DOIs in order of appearance."""
    seen: set[str] = set()
    results: list[str] = []
    for match in DOI_PATTERN.findall(text or ""):
        cleaned = clean_doi(match)
        if not cleaned or not re.match(r"^10\.\d{4,9}/\S+$", cleaned):
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            results.append(cleaned)
    return results


def _format_crossref_authors(authors: Any) -> str:
    if not isinstance(authors, list) or not authors:
        return "Unknown authors"
    names = []
    for author in authors[:3]:
        if isinstance(author, dict):
            family = author.get("family")
            given = author.get("given")
            if family and given:
                names.append(f"{family}, {given}")
            else:
                names.append(str(family or author.get("name") or "Unknown"))
    suffix = " et al." if len(authors) > 3 else ""
    return "; ".join(names) + suffix


def _extract_crossref_year(msg: dict[str, Any]) -> str:
    for key in ("published", "published-print", "published-online", "issued", "created"):
        field = msg.get(key)
        if isinstance(field, dict):
            parts = field.get("date-parts")
            if isinstance(parts, list) and parts and isinstance(parts[0], list) and parts[0]:
                if parts[0][0]:
                    return str(parts[0][0])
    return "n.d."


def _is_crossref_retracted(msg: dict[str, Any]) -> bool:
    for item in msg.get("update-to") or []:
        if isinstance(item, dict):
            label = f"{item.get('type', '')} {item.get('label', '')}".lower()
            if "retract" in label:
                return True
    relations = msg.get("relation") or {}
    if isinstance(relations, dict) and relations.get("is-retracted-by"):
        return True
    return False


def verify_single_doi(doi: str, session: requests.Session, timeout: float = 10.0) -> dict[str, str]:
    """Query Crossref first, then OpenAlex on non-200 response."""
    encoded = quote(doi, safe="")
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    cr_code = 0
    oa_code = 0

    try:
        cr_resp = session.get(
            f"{CROSSREF_API}{encoded}",
            params={"mailto": POLITE_MAILTO},
            headers=headers,
            timeout=timeout,
        )
        cr_code = cr_resp.status_code
        if cr_code == 200:
            payload = cr_resp.json()
            msg = payload.get("message") or {}
            titles = msg.get("title") or []
            title = re.sub(r"\s+", " ", str(titles[0])).strip() if titles else "Untitled record"
            venues = msg.get("container-title") or []
            venue = str(venues[0]).strip() if venues else str(msg.get("publisher") or "Unknown venue")
            retracted = _is_crossref_retracted(msg)
            return {
                "status": "retracted" if retracted else "verified",
                "doi": doi,
                "title": title,
                "authors": _format_crossref_authors(msg.get("author")),
                "year": _extract_crossref_year(msg),
                "venue": venue,
                "source": "Crossref",
                "url": f"https://doi.org/{quote(doi, safe='/()')}",
            }
    except requests.RequestException:
        cr_code = 0

    try:
        oa_resp = session.get(
            f"{OPENALEX_API}{encoded}",
            params={"mailto": POLITE_MAILTO},
            headers=headers,
            timeout=timeout,
        )
        oa_code = oa_resp.status_code
        if oa_code == 200:
            work = oa_resp.json()
            if work.get("id"):
                authorships = work.get("authorships") or []
                names = [
                    str((item.get("author") or {}).get("display_name") or "Unknown")
                    for item in authorships[:3]
                ]
                authors = (
                    "Unknown authors"
                    if not authorships
                    else ("; ".join(names) + (" et al." if len(authorships) > 3 else ""))
                )
                primary = work.get("primary_location") or {}
                source_obj = primary.get("source") or {}
                venue = str(source_obj.get("display_name") or "Unknown venue")
                retracted = bool(work.get("is_retracted"))
                return {
                    "status": "retracted" if retracted else "verified",
                    "doi": doi,
                    "title": str(work.get("display_name") or work.get("title") or "Untitled record"),
                    "authors": authors,
                    "year": str(work.get("publication_year") or "n.d."),
                    "venue": venue,
                    "source": "OpenAlex",
                    "url": f"https://doi.org/{quote(doi, safe='/()')}",
                }
    except requests.RequestException:
        oa_code = 0

    if cr_code == 404 and oa_code == 404:
        return {
            "status": "not_found",
            "doi": doi,
            "title": "DOI not found in Crossref or OpenAlex",
            "authors": "",
            "year": "",
            "venue": "Check spelling or verify whether this reference was fabricated.",
            "source": "Crossref + OpenAlex",
            "url": f"https://doi.org/{quote(doi, safe='/()')}",
        }

    return {
        "status": "error",
        "doi": doi,
        "title": "Verification request failed",
        "authors": "",
        "year": "",
        "venue": f"HTTP {cr_code}/{oa_code}",
        "source": "Network",
        "url": f"https://doi.org/{quote(doi, safe='/()')}",
    }


def verify_text(input_text: str) -> tuple[str, list[list[str]], str, str]:
    """Verify all unique DOIs in input text and return summary, table, markdown, and JSON."""
    dois = extract_dois(input_text)
    if not dois:
        empty_msg = "No DOIs detected. Paste text, Markdown, LaTeX, BibTeX, or one or more `10.xxxx/...` DOIs."
        return empty_msg, [], "", "[]"

    truncated = len(dois) > MAX_DOIS_PER_RUN
    batch = dois[:MAX_DOIS_PER_RUN]

    results: list[dict[str, str]] = []
    with requests.Session() as session:
        for doi in batch:
            results.append(verify_single_doi(doi, session))

    verified = sum(1 for r in results if r["status"] == "verified")
    not_found = sum(1 for r in results if r["status"] == "not_found")
    retracted = sum(1 for r in results if r["status"] == "retracted")
    errors = sum(1 for r in results if r["status"] == "error")

    summary_lines = [
        f"### Checked {len(results)} unique DOI{'s' if len(results) != 1 else ''}",
        f"- **Verified**: {verified}",
        f"- **Not found (possible hallucination or typo)**: {not_found}",
        f"- **Retracted**: {retracted}",
    ]
    if errors:
        summary_lines.append(f"- **Network errors**: {errors}")
    if truncated:
        summary_lines.append(
            f"- *Note: capped at {MAX_DOIS_PER_RUN} DOIs per run in this public Space.*"
        )
    summary_lines.append(
        f"\nNeed full manuscript author/year drift checks and PDF page-level receipts? "
        f"[Open THE EYE Free Citation Verifier]({FULL_AUDIT_URL})."
    )

    rows = [
        [r["status"].upper(), r["doi"], r["title"], r["authors"], r["year"], r["venue"], r["source"]]
        for r in results
    ]

    md_lines = [
        "| Status | DOI | Title | Authors | Year | Source |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        safe_title = r["title"].replace("|", "/")
        safe_authors = r["authors"].replace("|", "/")
        md_lines.append(
            f"| {r['status']} | [{r['doi']}]({r['url']}) | {safe_title} | {safe_authors} | {r['year']} | {r['source']} |"
        )
    md_lines.append(f"\nFull manuscript audit: {FULL_AUDIT_URL}")

    return "\n".join(summary_lines), rows, "\n".join(md_lines), json.dumps(results, indent=2)


def build_demo():
    import gradio as gr

    with gr.Blocks(title="THE EYE Citation Verifier") as demo:
        gr.Markdown(
            "# THE EYE Citation Verifier\n"
            "Paste a reference list, BibTeX bibliography, Markdown note, or LaTeX excerpt to verify "
            "every DOI live against **Crossref** and **OpenAlex**. Zero API keys, zero tracking.\n\n"
            f"For full PDF manuscript audits and author/year metadata checks, visit "
            f"[THE EYE Free Citation Verifier]({FULL_AUDIT_URL})."
        )

        input_box = gr.Textbox(
            label="Paste text, BibTeX, Markdown, LaTeX, or DOIs",
            placeholder="10.1038/nature14539\n10.1016/S0140-6736(20)30183-5\n10.1038/s41586-025-99999-z",
            lines=8,
        )
        run_btn = gr.Button("Verify DOIs", variant="primary")

        summary_md = gr.Markdown()
        results_table = gr.Dataframe(
            headers=["Status", "DOI", "Title", "Authors", "Year", "Venue", "Source"],
            datatype=["str", "str", "str", "str", "str", "str", "str"],
            interactive=False,
            label="Verification Results",
        )
        with gr.Accordion("Copyable Markdown Report & JSON Export", open=False):
            markdown_out = gr.Code(label="Markdown Table", language="markdown")
            json_out = gr.Code(label="JSON Output", language="json")

        gr.Examples(
            examples=EXAMPLES,
            inputs=[input_box],
            label="Try an example",
        )

        run_btn.click(
            fn=verify_text,
            inputs=[input_box],
            outputs=[summary_md, results_table, markdown_out, json_out],
        )

    return demo


if __name__ == "__main__":
    build_demo().launch()
