---
title: THE EYE Citation Verifier
emoji: "📚"
colorFrom: indigo
colorTo: slate
sdk: gradio
sdk_version: 5.9.1
app_file: app.py
license: mit
short_description: Live Crossref and OpenAlex academic DOI verifier
---

# THE EYE Citation Verifier (Hugging Face Space)

Verify DOIs extracted from academic drafts, BibTeX bibliographies, Markdown notes, or LaTeX manuscripts live against the public **Crossref** and **OpenAlex** scholarly registries.

- **Zero API keys or sign-up required**
- **Catches broken, mistyped, retracted, and hallucinated DOIs**
- **Handles complex publisher DOIs** including balanced parentheses in Elsevier and Lancet identifiers (such as `10.1016/S0140-6736(20)30183-5`)
- **Exports clean Markdown and JSON audit reports**

For full PDF manuscript audits, author/year metadata drift checks, and page-level citation receipts, visit the free [THE EYE Citation Verifier](https://app.anagumai.com/free-tools/citation-verifier).

## Run locally

```bash
pip install -r requirements.txt
python app.py
```

## License

[MIT](./LICENSE)
