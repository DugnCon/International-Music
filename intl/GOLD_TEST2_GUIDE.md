# Held-out gold test2 – annotator instructions (6 text relations)

Input: `data/intl/gold/test2_todo.json` (348 sentences, 292 core artist pages that are in neither the dev nor the test gold,
no sentence of `step3_batches/lo_60.json`). Built by `python3 intl/make_gold.py --test2`.
Output: `data/intl/gold/test2_gold.json`.

test2 is a HELD-OUT set: nobody tunes patterns, prompts or filters on it. Its purpose is to measure the system honestly.

## Isolation rules (mandatory)
- Do NOT look at the graph (Neo4j, `data/clean/*`, `data/intl/**/graph*`, exported edges) or at any extraction output:
  `step1` / `step2` outputs, `data/intl/*/step3_batches/`, `step3_results*/`, `step3_edges.jsonl`, `candidates.jsonl`,
  `reports/intl/**`. Do not open the other gold files (`dev_*`, `test_*`, `overlap_*`) either.
- Do not run any script on the sentences (no regex / keyword shortcuts, no LLM / API calls). Judge every sentence by reading it.
- Use only the sentence (`text`), its `prev` sentence (to resolve pronouns) and the `entities` list given in the todo file.
- Do not share the sentences or your labels with anyone who works on extraction.

## Format and general rules
Follow `intl/GOLD_GUIDE.md` exactly (input fields, endpoints = `qid` from `entities` or `"name:<Name as in text>"`, pronoun
resolution, one edge per listed name, output = one object per input sentence in the same order:
`{"gid": ..., "edges": [{"src": "...", "rel": "...", "dst": "..."}], "note": "optional short reason"}`, `edges: []` when none).
Relation definitions and counter-examples: `intl/AGENT_PROMPT.md`. test2 uses SIX relations: the four of `GOLD_GUIDE.md`
(`INSPIRED_BY`, `PRODUCED`, `LABEL_DISPUTE`, `LEFT_GROUP_SOLO`, same rules and the same boundary conventions as the first gold:
"admire" alone ≠ influence; "idolized" / "looked up to" (style) = influence; executive-produce = PRODUCED) plus the two below.

## Added relations (rules from `intl/AGENT_PROMPT.md`)
- `WROTE_FOR`  writer → performer: src (a person, or a songwriting group / team) wrote or co-wrote a song or an album that dst
  (another artist) recorded or released — "X wrote the song for Y", "Y's hit 'Z', written by X", "X co-wrote Y's album",
  "X penned songs for Y".
  NO edge for: writing one's own songs / for one's own band (a member writing for their band); writing with dst as co-performers
  on a joint record (that is collaboration); covers (dst recorded a song X wrote for someone else long before – only an edge when
  the sentence says X wrote it for dst or with dst); producing only; planned / unfinished work ("planned to write for",
  "was to write", "demo pitched but not recorded", "songs that were never released / were shelved").
- `FOUNDED_LABEL`  founder → label: src (a person or group) founded or co-founded record label or imprint dst — "X founded
  Y Records", "co-founded the label Y", "launched / established / set up her own imprint Y", "Y, the label X started in 1995".
  NO edge for: signing with, buying, owning shares of, running / being an executive of (without founding), a label founded by
  someone else, a non-record company (publishing house, management firm, studio, production company, clothing line), and planned /
  announced labels never launched ("planned to launch", "announced plans for a label"). "Her own label, Dolly Records" counts as
  founded by her when nothing says otherwise.
- Co-founders: one edge per founder named ("X and Y founded L" → X → L, Y → L).

## Notes
- About 60 % of the sentences were drawn because they contain a keyword of some relation; most of them state NO edge. 20 % are
  random sentences. Do not assume a relation from the keyword – label what the sentence states.
- Keep `note` short (why an edge is / is not there on borderline cases).
