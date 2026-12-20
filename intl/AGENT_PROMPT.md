# Prompt: relation extraction for the international singers / songwriters network

Input: `data/intl/<loc|raw>/step3_batches/lo_<id>.json` (id = 07, d03, r2_05 …; made by `intl/step3_agents.py prepare`) — list of
sentences from English Wikipedia artist pages:
{sid, page (qid of the page subject), title (page subject name), section, kind (STYLE | LEGACY | CAREER | EARLY | DISPUTE | BUSINESS), text,
context_before, context_after,
pairs: [{a, b, name_a, name_b, type_a, type_b, hint}]}  — type ∈ ARTIST | GROUP | LABEL; `hint` is only the keyword family that selected the pair.
kind = section family: STYLE (musical style / influences), LEGACY (influence on others – direction usually reversed), CAREER (career /
history), EARLY (early life / childhood / background – only INSPIRED_BY pairs: who the subject grew up admiring and modelled on),
DISPUTE (legal issues / lawsuits / controversies – no INSPIRED_BY pairs; read LABEL_DISPUTE and the others).
BUSINESS (business / ventures / record-label sections – only FOUNDED_LABEL and LABEL_DISPUTE pairs; any other relation there → NONE).
Pronouns (he / she / they / the band) and "the singer" usually mean the page subject.
A long list sentence may come as several items with the same sid ('item': "1/3" …): judge every item's pairs on the whole sentence.
hint can also be WROTE_FOR or FOUNDED_LABEL (added 17/12).
Output: `data/intl/<loc|raw>/step3_results/kq_<id>.json` (same id as the batch – `collect` pairs them by id and checks that each
sid has the pair a, b) — JSON list, one object per pair, same order, sid / a / b copied unchanged from the batch:
{sid, a, b, rel, src, dst, detail, year, quote, confidence, note}

rel (src → dst):
- INSPIRED_BY: src was influenced / inspired stylistically by dst — "X cited Y as an influence", "influenced by Y", "drew inspiration from Y",
  "grew up listening to Y and modelled her style on…", "Y was his idol / biggest influence". In LEGACY sections the page subject usually
  influenced others: "artists such as Z have cited X" → src = Z, dst = X. Mere comparison ("compared to Y", "reminiscent of Y"),
  covers, tributes, or touring together are NOT influence.
  Contributor chain (G10, 18/12): "A's work / production / arrangement / remix / solo on B's song inspired X" → X → A (the credited
  contributor), the pair X–B is NONE unless B (or B's music) is itself named as the influence.
- PRODUCED: src (a producer, person or group) produced records / songs / an album for dst (the singer / artist) — "produced by Y",
  "worked with producer Y on the album", "Y produced the single". Co-writing alone, featuring, touring, managing are NOT production.
  The sentence must state RELEASED (or finished, released-later) work produced by src. NONE (same rules as the step-2 PLANNED /
  COLLAB filters) for:
  - recording sessions without a release: "began recording sessions with producers X, Y …", "entered the studio with X";
  - announced / planned / intended work: "would / was to / planned to / was set to / was expected to produce", "announced she was
    working with X", "in talks with X";
  - sessions that were halted, scrapped, shelved, abandoned or never released ("the sessions with X were abandoned");
  - remix / sample / interpolation credits, featuring, duets, collaborations, joint singles: a remix of dst's song by src is NOT
    src producing for dst; a group's production credit may go to a named member only when the sentence names that member.
  - covered songs (G10): "X's cover of B's song, produced by A" → A PRODUCED X; B (the original artist) gets no PRODUCED edge.
  If unsure whether the work was released → NONE (or confidence low).
- LABEL_DISPUTE: src (artist or group) had a legal / contractual / copyright dispute with record label dst — sued / was sued, lawsuit,
  legal battle, contract dispute, breach of contract, fight over masters / royalties / ownership of recordings, settled out of court.
  Simply signing, leaving or being dropped by a label is NOT a dispute.
- LEFT_GROUP_SOLO: src (a person) left / departed group dst (or the group disbanded) and then pursued a solo career —
  "left the band to pursue a solo career", "departed in 1995 and released her debut solo album". Leaving without a solo career
  (joined another band, retired, was fired with no solo work mentioned) → NONE.
- WROTE_FOR: src (a person, or a songwriting group / team) wrote or co-wrote a song or an album that dst (another artist) recorded or
  released — "X wrote the song for Y", "Y's hit 'Z', written by X", "X co-wrote Y's album", "X penned songs for Y". Direction: writer → performer.
  NONE for: writing one's own songs / for one's own band (a member writing for their band), writing with dst as co-performers on a joint
  record (that is collaboration), covers (dst recorded a song X wrote for someone else long before – only when the sentence says X wrote
  it for dst or with dst), producing only, and planned / unfinished work: "planned to write for", "was to write", "demo pitched but not
  recorded", "songs that were never released / were shelved".
- FOUNDED_LABEL: src (a person or group) founded or co-founded record label or imprint dst — "X founded Y Records", "co-founded the
  label Y", "launched / established / set up her own imprint Y", "Y, the label X started in 1995". Direction: founder → label.
  NONE for: signing with, buying, owning shares of, running / being an executive of (without founding), a label founded by someone else,
  a non-record company (publishing house, management firm, studio, clothing line) and planned / announced labels never launched
  ("planned to launch", "announced plans for a label").
- NONE: no such relation stated in the text between these two entities.
detail: short free text (album / song for PRODUCED, what the dispute was about, year range…). year: a 4-digit year if stated, else null.
quote: short verbatim quote proving it (≤ 200 chars), null for NONE. confidence: high | medium | low. note: short English note.
Identity: the linked name must refer to this entity (watch namesakes). Judge yourself by reading (no LLM / API calls).
Write valid JSON (ensure_ascii=False). Touch nothing else.
