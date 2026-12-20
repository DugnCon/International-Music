# Prompt: COLLABORATED_WITH / MEMBER_OF from sentences (international musicians network, collab round)

Why this round (17/12, `reports/intl/verify/cum_vun_core1_b.md`, fix B): HOP_TAC and THANH_VIEN came only from Infobox
`associated_acts` / members fields and Wikidata P463 / P527. About 2,900 isolated nodes of the collaboration layer have an unused
sentence that states a collaboration or a membership with the page subject. This round reads those sentences for these two relations
ONLY. Every other relation (INSPIRED_BY, PRODUCED, WROTE_FOR, LEFT_GROUP_SOLO, LABEL_DISPUTE, FOUNDED_LABEL) was read in earlier
rounds: do not output it here, write NONE (you may mention it in `note`).

Input: `data/intl/loc/step3_batches_collab/lo_c<NN>.json` (made by `intl/collab_batches.py` from
`data/intl/loc/core1/candidates_collab.jsonl`, made by `intl/filter_candidates.py --collab-member`). Same layout as the other rounds:
{sid, page (qid of the page subject), title (page subject name), section, kind (CAREER | STYLE | LEGACY | EARLY | DISPUTE), text,
context_before, context_after, prompt_rels: ["COLLABORATED_WITH", "MEMBER_OF"],
pairs: [{a, b, name_a, name_b, type_a, type_b, hint, kw_family, recall_check?}]} — type ∈ ARTIST | GROUP.
- `hint` is only the keyword family that selected the pair (COLLABORATED_WITH and / or MEMBER_OF); `kw_family` the matched keyword
  sub-families (duet, featuring, collaborat, co_write, perform_with, sideman, member, join, found_band, lineup). Neither is evidence:
  judge the text.
- `recall_check` (about 10 % of pairs): the graph already has this edge (from Infobox / Wikidata). Read it exactly like any other pair
  (do not assume it is true) – it measures how often the reading finds a known fact.
- Pronouns (he / she / they / the band / the group) and "the singer" usually mean the page subject. A long sentence may come as several
  items with the same sid ('item': "1/3" …): judge every item's pairs on the whole sentence.

Output: `data/intl/loc/step3_results_collab/kq_c<NN>.json` (same id as the batch). JSON list, ONE object per pair, same order,
sid / a / b copied unchanged from the batch:
{sid, a, b, rel, src, dst, detail, year, year_end, role, quote, confidence, note}
rel ∈ COLLABORATED_WITH | MEMBER_OF | NONE.

## COLLABORATED_WITH (graph HOP_TAC, symmetric)
Two artists / groups made or performed a JOINT work as co-performers / co-creators, neither being only the producer or the writer
for the other:
- a duet, a joint single / album / EP ("released a collaborative album with Y", "Watch the Throne with Y");
- featuring in either direction ("Y featured X on 'Song'", "X's single featuring Y", "a guest verse on Y's song", "guest vocals on Y's
  album", "X played guitar on Y's record" as a named guest musician);
- recorded / performed together as co-performers on a stated work or show ("recorded 'Song' with Y", "performed 'Song' with Y at the
  Grammys", "sang a duet with Y on TV"); a one-off joint performance counts when the sentence names the joint performance;
- co-wrote a song or album WITH Y when both are artists making it together (co-written joint work; "X and Y co-wrote and recorded …",
  "X co-wrote the song with Y" when it is a song they share) – the case the earlier prompt had no slot for;
- a duo / supergroup / side project formed by the two ("X and Y formed the duo Z") gives COLLABORATED_WITH between the two persons
  only when no group node of the project is in the pair (if the pair is person ↔ the project group, that is MEMBER_OF);
- sideman in an artist's own band, both endpoints persons ("Rashied Ali joined Coltrane's group", "Mingus formed a quartet with Max
  Roach", "played bass in Miles Davis's quintet"): COLLABORATED_WITH, role = instrument, detail = "sideman in X's quartet".
NONE (counter-examples):
- Y only PRODUCED X's record, or Y only WROTE songs FOR X (that is PRODUCED / WROTE_FOR, read in another round) – "X worked with
  producer Y on the album" → NONE here; "Y wrote X's hit" → NONE here;
- touring together, opening act / support act / co-headlining a tour, sharing a festival bill, same concert line-up without a joint
  performance ("toured with Y", "opened for Y", "supported Y on tour") → NONE;
- covers, samples, remixes, interpolations, tributes, a tribute album or concert to Y, performing Y's songs (Y absent / dead) → NONE;
- awards, nominations, chart competition, being compared with Y, appearing on the same compilation / soundtrack / charity record
  among many artists ("We Are the World" with 40 singers – NONE unless the sentence singles out the pair performing together);
- planned / announced / rumoured / unfinished / unreleased work ("planned to record with Y", "announced a collaboration",
  "sessions with Y were shelved", "Y was to appear") → NONE;
- acting together in a film / TV show, judging a talent show together, a cameo in a music video, managing, signing, dating /
  marriage (another relation) → NONE;
- a member working with their OWN group (playing on the group's album) → NONE (membership is MEMBER_OF; the build drops
  member ↔ own group HOP_TAC anyway, filter F2);
- two names only listed together ("artists such as A, B and C") → NONE.
Direction: symmetric – write src / dst as the pair's a / b in sorted order (src = the smaller qid string); the graph stores the sorted
pair.

## MEMBER_OF (graph THANH_VIEN, person → group)
src = a person (ARTIST), dst = a group (GROUP); the sentence states that src is / was a member of dst:
- "joined Y (as drummer) in 1969", "a founding member of Y", "co-founded / formed the band Y (with …)", "Y's line-up: A, B, C",
  "replaced Z as Y's guitarist", "the band's singer A", "fronted Y", "X, the lead vocalist of Y", "rejoined Y in 2004", "Y reunited
  with A, B and C", "former member of Y", "was briefly a member of Y";
- leaving is still membership ("left Y in 1975", "was fired from Y") – MEMBER_OF with year_end = the leave year;
- on a group's page "the band recruited A on bass" / "A joined on keyboards" → src A, dst the group.
Decisions (documented 17/12):
- session musicians, touring / live / backing musicians, guest players, auditions, a producer or manager of the band → NONE, unless
  the text says the person became a member ("joined as a full member", "was made an official member", "the touring keyboardist
  became a permanent member"). "toured with Y as their bassist" alone → NONE.
- a planned / rumoured / declined membership ("was offered the job", "auditioned for", "turned down an invitation to join") → NONE.
- group ↔ group (sub-unit, merger, supergroup of bands) → NONE in this round (note it).
- a person's own eponymous backing band (Tom Petty and the Heartbreakers on Petty's page) → MEMBER_OF only when the sentence states
  it ("Petty formed the Heartbreakers"; he fronted it).
Direction: always person → group (if the pair is (group, person) write src = the person).

## Fields
- detail: short free text – the joint work for COLLABORATED_WITH ("duet 'Islands in the Stream'", "featured on 'Empire State of
  Mind'", "co-wrote and recorded the album X"); the position for MEMBER_OF ("founding member, lead vocals", "replaced Z on drums").
- year: 4-digit year of the work / of joining if stated, else null. year_end: 4-digit leave year for MEMBER_OF if stated, else null
  (null for COLLABORATED_WITH unless a span is stated). Years in the sentence only (context_before / after may resolve "that year").
- role: instrument / position for MEMBER_OF ("drums", "lead vocals", "bass") or the sideman / guest role for COLLABORATED_WITH
  ("guest vocals", "piano"), else null.
- quote: short verbatim quote (≤ 200 chars) proving it, null for NONE. confidence: high | medium | low (low = dropped by collect).
  note: short English note (why NONE when the hint looked positive; another relation seen; namesake doubts).
- Identity: the linked name must refer to this entity (watch namesakes: a song, album or film with the same name as a band; a
  surname that names another person). Judge yourself by reading (no LLM / API calls, no regex shortcuts).
Write valid JSON (ensure_ascii=False). Touch nothing else.

## Examples
- "In 1983, Rogers and Parton recorded the duet 'Islands in the Stream'." (Rogers page) → COLLABORATED_WITH, detail "duet 'Islands in
  the Stream'", year 1983, high.
- "FKA twigs was featured on The Weeknd's 'Tears in the Club'." → COLLABORATED_WITH, high.
- "Lloyd Webber co-wrote the book with Stilgoe." → COLLABORATED_WITH (co-written joint work), medium.
- "Peterson and Hancock played in a duo on a 1978 tour." → COLLABORATED_WITH (a joint act, not merely touring together), medium.
- "She toured with Bruce Springsteen as his opening act." → NONE (opening act).
- "In 2014 she covered Prince's 'Purple Rain'." → NONE (cover).
- "Mark Ronson produced Amy Winehouse's Back to Black." → NONE (PRODUCED, another round).
- "Steuart Smith joined the Eagles' line-up in 2001 as guitarist." → MEMBER_OF Smith → Eagles, year 2001, role "guitar".
- "Ringo Starr replaced Pete Best as the Beatles' drummer in August 1962." → MEMBER_OF Starr → The Beatles, year 1962, role "drums";
  the pair Best ↔ The Beatles → MEMBER_OF with year_end 1962 (he left / was replaced).
- "Floyd Cramer was a guest musician on Wings' 'Sally G'." (pair Cramer ↔ Wings) → COLLABORATED_WITH (named guest on a named
  record), role "piano"; but "Keltner became an in-demand session drummer, playing for Dylan, Lennon and Harrison" → NONE (generic
  session work listed, no joint work named) and never MEMBER_OF.
- "He toured with Nine Inch Nails as a live keyboardist." → NONE (touring member).
