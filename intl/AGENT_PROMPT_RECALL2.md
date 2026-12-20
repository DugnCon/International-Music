# Round notes: recall round 2 (18/12) — read WITH intl/AGENT_PROMPT.md (lo_r2_nNN) or intl/AGENT_PROMPT_COLLAB.md (lo_r2_cNN)

Batches: `data/intl/loc/step3_batches_recall2/lo_r2_{n,c}NN.json` (made by `intl/recall2_batches.py`), results
`data/intl/loc/step3_results_recall2/kq_r2_{n,c}NN.json` (same id; one object per pair, same order, sid / a / b unchanged). The
relations, NONE rules, fields and G-rules are those of the main prompt of the variant; nothing here changes them. What is new:

- Every pair carries `r2` = why it was selected (not evidence): `kw_produce` ("produce(s)"), `kw_inspired2` ("took cues from", "debts
  to", "informed by", "hooked on", "drew on", "modelled on", "introduced him to" …), `collab2:<family>` (contrib_on, title_with,
  features_rec, guest_on, session_with), `member_pairs`, `role_stubs`, `collab_only` (read before only in the collab round, where other
  relations had to be NONE — read it now for the normal relations), `recall_queue`.
- **Non-subject pairs** (`member_pairs`): a member of the page's group ↔ X on a group page, or the subject's group ↔ X on a member's
  page. Judge exactly who did what (G1 of AGENT_PROMPT / REVIEW2_RULES): an influence, production or writing credit of ONE member is
  that member's, not the band's, and vice versa. LEFT_GROUP_SOLO pairs here are always a person ↔ a group they belonged to.
- **Stub endpoints** (`role_stubs`): `b` may be `name:<Name>` (an unlinked person / team named in the text, type ARTIST) or
  `label:<name>` (an unlinked label, type LABEL). Read them like any entity: answer only if the text states the relation with THAT name
  (e.g. "produced by Fred Mollin" → src name:Fred Mollin, PRODUCED, dst the subject). If the stub is not a person / team / label
  (a film, a place, a company that is not a label, a song title, a cut-off name) → NONE with note "bad stub".
- PRODUCED R2 stays: "would / was to / hired … to produce" with no released work in the sentence → NONE.
- COLLAB (`collab2`): a named guest musician / vocalist on a named record of the other artist ("played piano on Saxon's album",
  "sang backing vocals on Sedaka's 'Bad Blood'") → COLLABORATED_WITH; a generic session list without a named joint work ("session
  musician for artists including A, B, C") → NONE, as in AGENT_PROMPT_COLLAB. Live / charity performances: only when the sentence names
  the joint performance (AGENT_PROMPT_COLLAB rule unchanged).
- Items marked `in_gold` are gold sentences: read them like any other (no special treatment).
