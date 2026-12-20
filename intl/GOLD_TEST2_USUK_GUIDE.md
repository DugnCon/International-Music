# Held-out gold test2_usuk – annotator instructions (6 text relations, US–UK extension pages)

Input: `data/intl/gold/test2_usuk_todo.json` (~250 sentences from the US–UK extension pages, `page_set.bo = ext_usuk`).
NOT BUILT YET: it is created, after the ext_usuk pages are fetched and rebuilt into the loc corpus, by
`python3 intl/make_gold.py --pages-from page_set bo=ext_usuk` (also writes `test2_usuk_pages.json`; pages of every earlier gold
file and the sentences of `step3_batches/lo_60.json` are excluded). Do not start before that file exists.
Output: `data/intl/gold/test2_usuk_gold.json`.

test2_usuk is HELD-OUT: nobody tunes patterns, prompts or filters on it.

## Isolation rules (mandatory)
- Do NOT look at the graph (Neo4j, `data/clean/*`, exported edges) or at any extraction output: `step1` / `step2` outputs,
  `data/intl/*/step3_batches/`, `step3_results*/`, `step3_edges.jsonl`, `candidates.jsonl`, `reports/intl/**`. Do not open the
  other gold files (`dev_*`, `test_*`, `test2_todo.json`, `test2_gold.json`, `overlap_*`).
- No script on the sentences (no regex / keyword shortcuts, no LLM / API calls). Judge every sentence by reading it.
- Use only `text`, `prev` (pronouns) and the `entities` list of the todo file. Do not share sentences or labels with anyone
  working on extraction.

## Format and rules
Same as `intl/GOLD_TEST2_GUIDE.md`, which follows `intl/GOLD_GUIDE.md` (format, endpoints, pronouns, lists) and
`intl/AGENT_PROMPT.md` (definitions). Six relations: `INSPIRED_BY`, `PRODUCED`, `LABEL_DISPUTE`, `LEFT_GROUP_SOLO` (rules of
`GOLD_GUIDE.md`) and:
- `WROTE_FOR` writer → performer: src wrote / co-wrote a song or album that dst (another artist) recorded or released
  ("X wrote the song for Y", "Y's hit 'Z', written by X", "X penned songs for Y"). No edge for: own songs / own band, joint records
  with dst as co-performer, covers (unless the sentence says X wrote it for / with dst), producing only, planned / unfinished /
  unreleased work.
- `FOUNDED_LABEL` founder → label: src founded / co-founded record label or imprint dst ("X founded Y Records", "launched her own
  imprint Y", "Y, the label X started in 1995"); one edge per co-founder. No edge for: signing with, buying, owning shares,
  running without founding, a label founded by someone else, non-record companies (publishing, management, studio, production
  company, clothing), planned / announced labels never launched.

Most keyword-drawn sentences state no edge; label only what the sentence states.
