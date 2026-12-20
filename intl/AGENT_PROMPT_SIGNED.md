# Prompt: SIGNED_TO from sentences (international musicians network, recall round 2, 18/12)

Why: SIGNED_TO (graph TRUC_THUOC) came only from Infobox `label` / Wikidata P264. The blind audit (`reports/intl/verify/trich_sot_pr2_blind.md`
5.7) found label contracts stated only in the text ("signed with Pye Records", "Kiki Dee signed to Rocket"). This round reads those
sentences for SIGNED_TO ONLY. Pairs whose TRUC_THUOC edge already exists were left out.

Input: `data/intl/loc/step3_batches_recall2/lo_r2_sNN.json` (made by `intl/recall2_batches.py`). Same layout as every round:
{sid, page (qid of the page subject), title, section, kind, text, context_before, context_after, prompt_rels: ["SIGNED_TO"],
pairs: [{a, b, name_a, name_b, type_a, type_b, hint, r2}]} — type_a ∈ ARTIST | GROUP, type_b = LABEL; `hint` / `r2` only say which keyword
rule selected the pair (not evidence).

Output: `data/intl/loc/step3_results_recall2/kq_r2_sNN.json` (same id as the batch). JSON list, ONE object per pair, same order,
sid / a / b copied unchanged: {sid, a, b, rel, src, dst, detail, year, quote, confidence, note}; rel ∈ SIGNED_TO | NONE.

## SIGNED_TO (artist / group → record label)
src = the artist or group (a), dst = the label (b). The sentence states that src signed a recording contract with dst, was signed to /
by dst, or released records under contract on dst:
- "signed with / to Pye Records", "signed a record deal with Atlantic", "was signed by Motown in 1961", "inked a deal with Def Jam",
  "the band signed to Sub Pop and released Bleach";
- a contract that later ended still counts ("signed to EMI in 1962, left in 1970"); year = the signing year if stated.
NONE:
- the label signed / was signed by SOMEONE ELSE in the sentence ("Geffen, who had signed Nirvana …" on another band's page; "the band X,
  which was signed to Y" when X is not src);
- planned / rumoured / offered / declined / failed deals ("was offered a contract", "turned down a deal with", "negotiations with Y
  collapsed", "courted by labels including Y");
- a publishing / management / distribution / sponsorship / endorsement deal, a film studio, a TV network, a sports team, a radio station;
- src FOUNDED or OWNS the label (that is FOUNDED_LABEL, another round) unless the sentence also says src signed to it as an artist;
- a label only buying / reissuing / distributing a record, without a contract with src;
- a namesake: the linked label name must be the record label meant by the text.
Fields: detail (short: "record deal 1962", "signed after the showcase"), year (4-digit or null), quote (≤ 200 chars verbatim, null for
NONE), confidence high | medium | low (low is dropped at collect), note (short English).
Judge yourself by reading (no LLM / API calls, no regex shortcuts). Write valid JSON (ensure_ascii=False). Touch nothing else.

## Examples
- "In 1964 the Kinks signed with Pye Records." (pair The Kinks – Pye Records) → SIGNED_TO, year 1964, high.
- "Dee became the first artist signed to Elton John's Rocket Records." (Kiki Dee page, pair Kiki Dee – Rocket Records) → SIGNED_TO, high.
- "After the label folded, she was courted by Columbia and Epic but stayed independent." (pair – Columbia) → NONE (courted, not signed).
- "Ertegun, who signed Ray Charles to Atlantic, …" on the Bobby Darin page (pair Bobby Darin – Atlantic) → NONE (Charles, not Darin).
