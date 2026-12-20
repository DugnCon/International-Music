"""International music network – step 4: candidate sentences for the four relations, split into agent batches.

Pairs are (page subject, linked entity) and, in influence sentences, (linked artist, linked artist). A sentence is a candidate when
it has the keyword family of a relation and entities of the right types:
  INSPIRED_BY   STYLE / LEGACY / CAREER sections, influence words, artist / group mentions
  PRODUCED      production words, artist / group mentions
  LABEL_DISPUTE legal words, a record-label mention
  LEFT_GROUP_SOLO  leaving / solo words, person ↔ group
  WROTE_FOR     writing words (wrote / co-wrote / penned / songwriter / composed), subject ↔ artist / group
  FOUNDED_LABEL founding words (founded / co-founded / established / launched / formed / own label / imprint), artist / group → label
  BUSINESS sections (business / ventures / record labels …): only FOUNDED_LABEL and LABEL_DISPUTE, strict record labels only
  (--business-any-label: any LABEL)
Pair budget (web_check_trich_sot 17/12: the old flat cap list(pairs)[:8] cut 961 subject pairs, because the O(n²) artist–artist pairs
came first in dict order): EVERY subject–entity pair is kept; only artist–artist pairs are capped (--aa-cap; default: they only fill
the free slots of the old 8-pair budget, first named artist → each as in "X's influences include A, B, C" – on 17/12 the 2,165
artist–artist pairs read gave 4 step-3 evidences vs 5,125 from subject pairs, so they get no extra budget). A sentence with more than --split pairs becomes several batch items
(same sid / text, consecutive, 'item' = "k/n") so that a long list is read in pieces. --legacy-cap restores the old flat cap of 8 (and the four original families only).
Optional (default OFF, --page-names): page-level name resolution – a surname / first name that names an entity already linked in full
EARLIER on the same page (unique among the page's entities, not the subject's own surname / first name, not a lower-case word of
the page) counts as a mention; and with --prev-pairs a sentence with a relation keyword and an anaphor (with him / them, the producer …) also pairs the subject with the entities of the previous sentence (marked 'from_prev').
Output: data/intl/{loc|raw}/candidates.jsonl + batches/lo_XX.json (75 items each), read by agents with intl/AGENT_PROMPT.md.
--out PATH writes the candidates elsewhere (no batches unless --batch-dir DIR); --corpus DIR reads another corpus.

Influence cue (17/12, audit E8): in STYLE / EARLY / LEGACY sections "cited / cites X" and "named X as …" also open INSPIRED_BY
(--no-cited-cue = old keywords; --page-names --no-cited-cue reproduces the pn2 candidates byte for byte).
Collab round (17/12, --collab-member, default OFF; cum_vun_core1_b fix B): ONLY the COLLABORATED_WITH / MEMBER_OF keyword families
(KW_CM sub-families, kept per pair as kw_family), subject pairs ARTIST/GROUP – ARTIST/GROUP (MEMBER_OF: person ↔ group only; a
membership sentence about an artist's own band pairs two persons as COLLABORATED_WITH 'sideman'), every section kind but BUSINESS.
--known-edges data/clean/<ver>/edges_<ver>.jsonl drops the hint of pairs whose THANH_VIEN / HOP_TAC edge exists (a stable
--recall-pct 10 % sample is kept, marked recall_check) and the COLLABORATED_WITH hint of a member ↔ own group. Batches:
intl/collab_batches.py; prompt: intl/AGENT_PROMPT_COLLAB.md.
Run: python3 intl/filter_candidates.py [--khong-loc] [--out data/intl/loc/candidates_v2.jsonl] [--corpus DIR] [--aa-cap 8] [--split 8]
                                        [--legacy-cap] [--page-names] [--prev-pairs] [--no-cited-cue]
"""
import argparse
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
KW = {
    'INSPIRED_BY': re.compile(r'(?i)influenc|inspir|idol|\bhero(es)?\b|admir|grew up listening|role model|cited .{0,60}(as|among)|paid homage|'
                              r'modell?ed (his|her|their)|biggest influence|musical hero'),
    'PRODUCED': re.compile(r'(?i)produc(ed|er|ers|tion|ing)\b|co-produc|executive produc'),
    'LABEL_DISPUTE': re.compile(r'(?i)\bsue[ds]?\b|suing|lawsuit|legal (battle|action|dispute)|litigation|court|settle(d|ment)|copyright|'
                                r'\bmasters?\b|royalt|breach of contract|contract(ual)? dispute|dispute|injunction|countersu'),
    'LEFT_GROUP_SOLO': re.compile(r'(?i)\bleft\b|depart|\bquit\b|exit|split|solo|disband|break-?up|broke up|went on hiatus|pursue'),
    # added 17/12 (user: SANG_TAC / LAP_HANG must come from sentences, not Wikidata)
    'WROTE_FOR': re.compile(r'(?i)\b(?:co-?)?wr(?:ote|itten|iting|ites)\b|\bpenn(?:ed|ing)\b|songwrit|\bcompos(?:ed|er|ing)\b|'
                            r'\blyrics? (?:by|for)\b|\bco-?wr|\bpen(?:s)? (?:a |the )?songs?\b'),
    'FOUNDED_LABEL': re.compile(r'(?i)\b(?:co-?)?found(?:ed|ing|er|ers)\b|\bestablish(?:ed|ing)\b|\blaunch(?:ed|ing)\b|\bstart(?:ed|ing)\b|'
                                r'\bform(?:ed|ing)\b|\bimprint\b|(?:own|vanity|boutique) (?:record )?label|\bset up\b'),
}
OLD_RELS = ('INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO')   # the four families of the first run (--legacy-cap)
TYPES = {'INSPIRED_BY': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}), 'PRODUCED': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
         'LABEL_DISPUTE': ({'ARTIST', 'GROUP'}, {'LABEL'}), 'LEFT_GROUP_SOLO': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
         'WROTE_FOR': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}), 'FOUNDED_LABEL': ({'ARTIST', 'GROUP'}, {'LABEL'}),
         'COLLABORATED_WITH': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}), 'MEMBER_OF': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
         'SIGNED_TO': ({'ARTIST', 'GROUP'}, {'LABEL'})}   # SIGNED_TO only with the recall-2 rule kw_signed
ONE_WAY = {'LABEL_DISPUTE', 'FOUNDED_LABEL', 'SIGNED_TO'}
# BUSINESS sections (build_corpus 17/12): only these two families, and the label must be a strict record label (as step 2)
BUSINESS_RELS = {'FOUNDED_LABEL', 'LABEL_DISPUTE'}   # artist → label only (the label side is never the subject's partner of the other way)
# an anaphor that can point to a person of the previous sentence (he / she / they / the band mostly mean the page subject → not used)
ANAPHOR = re.compile(r'(?i)\b(?:with|by|for|alongside|to) (?:him|them)\b|\bthe (?:producer|duo|singer|rapper|musician|pair|songwriter)\b')
LEGACY_CAP = 8


# audit_edges_s123f E8: "Mendler cited Etta James, Elvis Presley …" (Influences section) has no influence word, so it never became a
# candidate. In STYLE / EARLY / LEGACY sections "cited / cites X" and "named X as (one of / his …)" also open the influence family
# (CAREER is left out: "cited for contempt", "named X as the new drummer"). --no-cited-cue turns it off.
CITE_CUE = re.compile(r'(?i)\bcit(?:es|ed|ing)\b|\bnam(?:es|ed|ing)\b[^.;]{0,80}?\bas (?:an? |one of |his |her |their |the |its )')
CITE_KINDS = {'STYLE', 'EARLY', 'LEGACY'}
CITE_ON = True

# --collab-member (17/12, reports/intl/verify/cum_vun_core1_b.md fix B; default OFF = every earlier run unchanged): COLLABORATED_WITH
# (graph HOP_TAC) and MEMBER_OF (graph THANH_VIEN) came only from Infobox / Wikidata; ~2,900 isolated nodes of the collaboration layer
# have an unused collaboration / membership sentence with the page subject. With the flag ON the run produces ONLY these two families
# (a separate reading round, prompt intl/AGENT_PROMPT_COLLAB.md). Each family is a set of named sub-families (kept on every pair as
# 'kw_family' for the stats); a pair gets the hint of a family when one of its sub-families matches the sentence.
KW_CM = {
    'COLLABORATED_WITH': {
        'duet': r'\bduet(?:s|ted|ting)?\b',
        # "featuring" / "feat." / "ft." credits and "featured on / in" a record; NOT the bare verb "the film / album / tour featured X"
        # (17/12 sample: most bare "featured" sentences were casts, compilations, festival bills)
        'featuring': r'\bfeaturing\b|\bfeat\.|\bft\.|\bfeatur(?:ed|es|ing) (?:on|in)\b|'
                     r'\bfeatur(?:ed|es|ing) (?:[\w-]+ ){0,2}(?:vocals|guest|verse|rap|rapper|singer|duet)s?\b|\bfeatured (?:artist|guest|vocalist)s?\b',
        'collaborat': r'\bcollaborat\w*|\bteam(?:ed|s|ing)? up\b|\bjoined forces\b|\bside[- ]project\b|\bsupergroup\b|'
                      r'\bjoint (?:album|single|record|recording|ep|lp|project|concert|performance|release)s?\b',
        'co_write': r'\bco-?wr(?:ote|itten|iting|ites)\b|\bco-?compos\w*|\b(?:wrote|written|writing|composed) (?:[\w\'"-]+ ){0,4}(?:with|alongside)\b',
        'perform_with': r'\b(?:recorded|records?|recording|performed|performs?|performing|sang|sings?|singing|played|plays?|playing|jammed|'
                        r'appeared|appearing|guested)\b (?:[\w\'"-]+ ){0,4}(?:with|alongside)\b|'
                        r'\bguest (?:vocal|appearance|spot|verse|artist|musician|solo)s?\b|\bguest(?:ed|-starred)? on\b',
    },
    'MEMBER_OF': {
        'member': r'\bmembers?(?:hip)?\b|\bbandmates?\b|\bex-member\b',
        'join': r'\b(?:re)?join(?:ed|s|ing)?\b',
        'found_band': r'\b(?:co-?)?found(?:ed|ing|er|ers)\b|\bform(?:ed|ing)\b|\bput together\b|\breunit\w*|\breformed\b',
        'lineup': r'\bline-?ups?\b|\breplac(?:ed|ing|ement)\b|\bfront(?:ed|ing|man|woman|men)\b|\bsidem[ae]n\b|'
                  r'\b(?:lead singer|lead vocalist|lead guitarist|drummer|guitarist|bassist|keyboardist|vocalist|pianist|saxophonist|trumpeter|'
                  r'violinist|organist|percussionist|dj) (?:of|for|in|with)\b|\bplayed (?:[\w-]+ ){0,2}(?:in|for) (?:the )?(?:band|group)\b',
    },
}
KW_CM_RX = {rel: {f: re.compile('(?i)' + p) for f, p in fam.items()} for rel, fam in KW_CM.items()}
CM_RELS = tuple(KW_CM)
# membership words + a band noun with a PERSON partner (no GROUP node): "Rashied Ali joined Coltrane's group", "Mingus formed a quartet
# with Richmond" – a sideman in an artist's own band; MEMBER_OF needs a group node, so the pair is read as COLLABORATED_WITH ('sideman')
# The band must be an artist's own one ("Coltrane's group", "a quartet led by X", "formed a trio with X", sideman) – a plain "band" /
# "the band" next to membership words mostly names a GROUP whose co-members are listed (17/12 sample: Fripp ~ Judy Dyble, Lydon ~
# Steve Jones), which is MEMBER_OF of each person, not a collaboration between two members.
_BN = r'(?:band|group|quartet|trio|quintet|sextet|septet|octet|nonet|orchestra|ensemble|combo|big band|backing band)s?'
BAND_NOUN = re.compile(r"(?i)\b[\w.-]+(?:'s|s') (?:[\w-]+ ){0,2}" + _BN + r'\b|\b' + _BN + r' (?:led|fronted|headed) by\b|'
                       r'\bform(?:ed|ing|s)? (?:a|an|his|her|the) (?:[\w-]+ ){0,2}(?:duo|trio|quartet|quintet|sextet|band|group|combo) with\b|'
                       r'\bsidem[ae]n\b')
CM_ON = False

# ---- recall round 2 (18/12, agent Y; reports/intl/verify/trich_sot_pr2_{gold,blind}.md). Every rule is OFF by default (R2 empty → every
# earlier run byte for byte); each new pair carries 'r2' = the rule(s) that made it, so the round can be gated / counted per rule.
#   kw_produce   PRODUCED: infinitive / present "produce(s)" (KW had only produced / producer / producing). R2 of AGENT_PROMPT kept: a
#                "would / was to / slated to / hired … to produce" hit counts only when the sentence also states a release.
#   kw_inspired2 INSPIRED_BY phrasings outside the family: took cues from, (acknowledged / owe) debts to, informed by, hooked on, drew on /
#                from, modelled on / after, touchstone, introduced him / her to.
#   kw_signed    SIGNED_TO from sentences: signed (a deal / contract) with / to <label>, subject → LABEL pairs (prompt AGENT_PROMPT_SIGNED.md).
#   collab2      five COLLABORATED_WITH sub-families of the blind audit (contrib_on, title_with, features_rec, guest_on, session_with).
#   member_pairs member ↔ X on group pages, subject's group ↔ X on person pages (PRODUCED / WROTE_FOR / INSPIRED_BY / FOUNDED_LABEL /
#                LABEL_DISPUTE), LEFT_GROUP_SOLO only member → own group (step-1 MEMBER_OF edges).
#   role_stubs   unlinked names in an explicit role ("produced / written by A, B", "producer A", "own label L", "launched the L label")
#                → subject ↔ name:<A> / label:<l> stub pairs; film / TV sentences and company words blocked.
R2 = set()
R2_KW = {
    'kw_produce': ('PRODUCED', re.compile(r'(?i)\bproduces?\b')),
    'kw_inspired2': ('INSPIRED_BY', re.compile(
        r"(?i)\btook (?:\w+ )?cues? from\b|\b(?:acknowledg\w*|owe[sd]?|owing|pa(?:id|ys?) (?:a )?)\b[^.;]{0,40}?\bdebts? (?:to|of)\b|"
        r"\bdebts? to\b|\binformed by\b|\bhooked on\b|\bdr(?:ew|aws?|awing) (?:heavily |largely |much |inspiration )?(?:on|from)\b|"
        r"\bmodell?ed (?:\w+ )?(?:on|after)\b|\btouchstones?\b|\bintroduced (?:him|her|them|me) to\b")),
    'kw_signed': ('SIGNED_TO', re.compile(
        r"(?i)\bsign(?:ed|s|ing)\b(?: [\w.&'’-]+){0,5}? (?:with|to|onto)\b|\bsign(?:ed|ing) (?:a |an |the |her |his |their )?(?:[\w-]+ ){0,3}"
        r"(?:deal|contract|agreement)s?\b|\binked (?:a )?(?:[\w-]+ ){0,2}(?:deal|contract)\b")),
}
# R2 of AGENT_PROMPT (planned production): a "produce(s)" hit inside such a phrase is not a candidate unless the sentence states a release
PRODUCE_PLANNED = re.compile(r"(?i)\b(?:would|will|was to|were to|(?:slated|set|scheduled|expected|planned|plans?|planning|hoped|hoping|"
                             r"intended|intends?|going|hired|asked|enlisted|recruited|approached|invited|chosen|tapped|wanted|offered|"
                             r"agreed|signed on)\b(?: [\w.'’-]+){0,4}? to) (?:help |co-?)?produces?\b")
RELEASE = re.compile(r'(?i)\breleas\w*|\bissued\b|\bcharted\b|\bpeaked\b|\bwent on to\b|\bresult(?:ed|ing) in\b')
_Q = r'(?:"[^"]{1,80}"|“[^”]{1,80}”)'   # a quoted title counts as ONE token of the window
KW_CM2 = {
    'contrib_on': r"\b(?:played|plays|playing|sang|sings|singing|contributed|contributes|contributing|provided|provides|providing|added|"
                  r"adds|adding|performed|laid down)\b(?: [\w'’-]+){0,4}? (?:piano|keyboards?|organ|synth(?:esizer)?s?|bass|guitars?|"
                  r"(?:guitar |sax(?:ophone)? )?solos?|drums|percussion|saxophone|sax|trumpet|horns?|strings|violin|cello|harmonica|"
                  r"(?:lead |backing |background |guest |additional )?vocals|harmon(?:y|ies)|(?:rap |guest )?verses?|raps?|ad-libs?)\b"
                  r"(?: [\w'’-]+){0,4}? (?:on|to|for)\b",
    'title_with': r"\b(?:released|releases|releasing|recorded|records|recording|issued|contributed|re-recorded|performed|cut|sang|"
                  r"worked on|put out|dropped)\b(?:\s+(?:" + _Q + r"|[\w'’.-]+,?)){0,8}?\s+(?:with|alongside)\b|"
                  + _Q + r"\s*(?:\([^)]{0,40}\)\s*)?,?\s*(?:(?:a|his|her|their) (?:duet|collaboration) )?(?:with|alongside)\b",
    # gate 1 (16/20): not "featured the <X> song / cover" (a cover), not video / film appearances
    'features_rec': r"\b(?:single|album|song|track|EP|record|LP|mixtape|remix)s?\b[^.;]{0,80}?\b(?:also )?"
                    r"(?:features|featured)\b (?:guest (?:appearances|vocals|spots) (?:from|by) |contributions (?:from|by) |"
                    r"vocals (?:from|by) )?(?!the (?-i:[A-Z])[\w'’. -]{0,40}(?:song|cover|tune|classic)s?\b)(?:the )?(?-i:[A-Z])|"
                    r"\b(?<!video )(?<!film )(?<!cameo )(?:guest )?(?:appearances|contributions) (?:from|by)\b",
    'guest_on': r"\bguest[- ]appear\w* on\b|\bappear(?:ed|s|ing)? on (?:[\w'’.-]+ ){0,4}?[\w.-]+(?:'s|’s|s')(?=\s)|"
                r"\bfeatured (?:along|together) with\b",
    'session_with': r"\bsession (?:musician|player|work|drummer|guitarist|bassist|keyboardist|pianist|singer|vocalist)s?\b[^.;]{0,80}?"
                    r"\b(?:with|for|including)\b|\bworked with (?:\w+ ){0,3}(?:artists|musicians|acts|performers|singers)\b",
}
KW_CM2_RX = {f: re.compile('(?i)' + p) for f, p in KW_CM2.items()}
MP_RELS = ('PRODUCED', 'WROTE_FOR', 'INSPIRED_BY', 'FOUNDED_LABEL', 'LABEL_DISPUTE')
# role stubs: an unlinked 2–4-token capitalised name right after an explicit role; companies / film-TV sentences blocked
_NM = r"(?-i:[A-Z][\w'’.-]*[\w.](?: (?:[A-Z][\w'’.-]*[\w.]|de|van|von|da|del|der|di|la|le|dos|bin)){1,3})"
_NL = _NM + r"(?:(?:, | and | & |, and )" + _NM + r")*"
STUB_PERSON = {
    'PRODUCED': re.compile(r"(?i)\b(?:co-)?produced (?:and [\w-]+ )?by (?:the )?(?:producers? )?(" + _NL + r")|\b(?:co-|executive )?"
                           r"producers? (" + _NL + r")"),
    'WROTE_FOR': re.compile(r"(?i)\b(?:co-)?(?:written|penned) (?:and [\w-]+ )?by (" + _NL + r")|\bsongwriters? (" + _NL + r")"),
}
_LN = r"(?-i:[A-Z][\w'’.!&-]*(?: (?:[A-Z][\w'’.!&-]*|of|the|and|&)){0,3})"
STUB_LABEL = re.compile(r"(?i)\b(?:his|her|their|the band's|the group's|its) own (?:independent )?(?:record )?(?:label|imprint),? "
                        r"(?:called |named |dubbed )?(" + _LN + r")|(" + _LN + r"),? (?:his|her|their|its) own (?:independent )?(?:record )?"
                        r"(?:label|imprint)\b|\b(?:founded|launched|started|established|set up|formed|created) (?:the |his |her |their )?"
                        r"(?:own )?(" + _LN + r") (?:record )?(?:label|imprint)\b")
STUB_BLOCK = re.compile(r'(?i)\b(?:films?|movies?|motion pictures?|documentar\w*|television|tv (?:series|shows?|specials?|films?|movies?)|'
                        r'sitcoms?|episodes?|miniseries|screenplays?|directed by|broadway|stage musical|play\b|video games?|novels?|books?)\b')
STUB_COMPANY = re.compile(r"(?i)\b(?:records|recordings|productions?|studios?|pictures|films|entertainment|media|music group|orchestra|"
                          r"inc|ltd|llc|company|corporation|university|college|school|festival|awards?|magazine|radio|network)\b")
STUB_WORDS = {'The', 'January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November',
              'December', 'Christmas', 'His', 'Her', 'Their', 'It', 'In', 'On', 'At', 'Grammy', 'Billboard', 'American', 'British'}


def r2_kw(rel_rule, text):
    """does the recall-2 keyword rule fire (PRODUCED: not only inside a planned phrase unless a release is stated)"""
    rel, rx = R2_KW[rel_rule]
    if rel_rule != 'kw_produce':
        return bool(rx.search(text))
    hits = [m.start() for m in rx.finditer(text)]
    if not hits:
        return False
    planned = [range(m.start(), m.end()) for m in PRODUCE_PLANNED.finditer(text)]
    free = [h for h in hits if not any(h in r for r in planned)]
    return bool(free) or bool(RELEASE.search(text))


def r2_rels(s, allowed=None):
    """{rel: rule} opened ONLY by a recall-2 keyword rule (the old family does not match), under the same section-kind rules"""
    out = {}
    for rule in sorted(R2 & set(R2_KW)):
        rel = R2_KW[rule][0]
        if allowed is not None and rel not in allowed:
            continue
        if rel in KW and (KW[rel].search(s['text']) or (CITE_ON and rel == 'INSPIRED_BY' and s['kind'] in CITE_KINDS and CITE_CUE.search(s['text']))):
            continue
        if (s['kind'] == 'EARLY' and rel != 'INSPIRED_BY') or (s['kind'] == 'DISPUTE' and rel == 'INSPIRED_BY') or \
                (s['kind'] == 'BUSINESS' and rel not in BUSINESS_RELS):
            continue
        if r2_kw(rule, s['text']):
            out.setdefault(rel, rule)
    return out


def role_stubs(s, ents, names_lc):
    """[(stub_id, name, type, rel)] of unlinked names in an explicit role in sentence s (role_stubs rule)"""
    t = s['text']
    if STUB_BLOCK.search(t) or STUB_BLOCK.search(s.get('section') or ''):
        return []
    out = []
    for rel, rx in STUB_PERSON.items():
        if s['kind'] in ('EARLY', 'BUSINESS'):
            continue
        for m in rx.finditer(t):
            grp = next(g for g in m.groups() if g)
            end = m.start() + m.group(0).find(grp) + len(grp)
            if t[end:end + 2] in ("'s", "’s"):
                continue
            for nm in re.split(r', and |, | and | & ', grp):
                nm = nm.strip().rstrip('.')
                toks = nm.split()
                if not 2 <= len(toks) <= 4 or toks[0] in STUB_WORDS or STUB_COMPANY.search(nm) or nm.lower() in names_lc:
                    continue
                out.append(('name:' + nm, nm, 'ARTIST', rel))
    if s['kind'] not in ('EARLY',):
        for m in STUB_LABEL.finditer(t):
            nm = next(g for g in m.groups() if g).strip().rstrip('.,')
            nm = re.sub(r'^(?:The|the) ', '', nm) if len(nm.split()) > 1 else nm
            if not nm or nm.split()[0] in STUB_WORDS or nm.lower() in names_lc or len(nm) < 3:
                continue
            out.append(('label:' + nm.lower(), nm, 'LABEL', 'FOUNDED_LABEL'))
    return out


def cm_families(text):
    """{rel: [matching sub-families]} of the two --collab-member families (+ the collab2 sub-families when that rule is on)"""
    out = {}
    for rel, fam in KW_CM_RX.items():
        hit = [f for f, rx in fam.items() if rx.search(text)]
        if rel == 'COLLABORATED_WITH' and ('collab2' in R2 or any(x.startswith('collab2:') for x in R2)):
            # --r2 collab2 = all five sub-families; collab2:<family> = only those (recall 3: contrib_on, guest_on passed the output gate)
            only = {x.split(':', 1)[1] for x in R2 if x.startswith('collab2:')}
            hit += [f for f, rx in KW_CM2_RX.items() if (not only or 'collab2' in R2 or f in only) and rx.search(text)]
        if hit:
            out[rel] = hit
    return out


def rels_of(s, allowed=None):
    """relation families whose keywords occur in the sentence and that the section kind allows"""
    out = [rel for rel, rx in KW.items() if (allowed is None or rel in allowed)
           and (rx.search(s['text']) or (CITE_ON and rel == 'INSPIRED_BY' and s['kind'] in CITE_KINDS and CITE_CUE.search(s['text'])))
           and not (s['kind'] == 'EARLY' and rel != 'INSPIRED_BY')
           and not (s['kind'] == 'DISPUTE' and rel == 'INSPIRED_BY')
           and not (s['kind'] == 'BUSINESS' and rel not in BUSINESS_RELS)]
    if R2:
        out += [rel for rel in r2_rels(s, allowed) if rel not in out]
    if CM_ON and s['kind'] != 'BUSINESS':   # EARLY ("formed his first band X with Y") and DISPUTE sections are read for these two
        out += [rel for rel in cm_families(s['text']) if allowed is None or rel in allowed]
    return out


def subject_pairs(subj, ment, rels, ents, pairs):
    for rel in rels:
        ta, tb = TYPES[rel]
        for m in ment:
            t_s, t_m = ents[subj]['type'], ents[m]['type']
            if rel in ('LEFT_GROUP_SOLO', 'MEMBER_OF') and {t_s, t_m} != {'ARTIST', 'GROUP'}:
                continue
            if t_s in ta and t_m in tb or (rel not in ONE_WAY and t_m in ta and t_s in tb):
                pairs.setdefault((subj, m), set()).add(rel)


class PageNames:
    """page-level name resolution (--page-names): surname / first name of an ARTIST entity linked in full earlier on the same page"""

    def __init__(self, ents):
        self.ents = ents

    @staticmethod
    def parts(name):
        nm = re.sub(r'\s*\(.*\)$', '', name).split()
        return nm if len(nm) >= 2 else []

    def start_page(self, subj, page_sents):
        self.subj = subj
        sp = self.parts(self.ents[subj]['name']) if self.ents[subj]['type'] == 'ARTIST' else []
        self.banned = {sp[0], sp[-1]} if sp else set()
        self.low = set(re.findall(r'\b[a-z][a-z-]+\b', ' '.join(s['text'] for s in page_sents)))
        # uniqueness over the WHOLE page: a short name shared by two entities linked anywhere on the page is never resolved
        owners = collections.defaultdict(set)
        for s in page_sents:
            for q in self.linked(s):
                for k in self.short(q):
                    owners[k].add(q)
        self.ambiguous = {k for k, v in owners.items() if len(v) > 1}
        self.keys = {}   # short name → the entity named in full EARLIER on the page

    def linked(self, s):
        return [m for m in s['mentions'] if m in self.ents and m not in (s.get('mentions_text') or [])]

    def short(self, q):
        e = self.ents.get(q)
        p = self.parts(e['name']) if e and e['type'] == 'ARTIST' else []
        return {k for k in ({p[0], p[-1]} if p else ()) if len(k) >= 4 and k[0].isupper()}

    def resolve(self, s):
        """entities of sentence s named by a short form; then register the full names of this sentence for the next ones"""
        linked = self.linked(s)
        out = []
        for k, q in self.keys.items():
            if k in self.banned or k in self.ambiguous or k.lower() in self.low or q in linked or q == self.subj or q in out:
                continue
            full = re.sub(r'\s*\(.*\)$', '', self.ents[q]['name'])
            for m in re.finditer(r'(?<![\w-])' + re.escape(k) + r"(?![\w-])", s['text']):
                # the short name must stand alone: not inside another capitalised name (Ronnie James Dio, Jimmy Brown, The Lion King)
                # unless that name is the entity's own full name
                if full in s['text'][max(0, m.start() - len(full)):m.end() + len(full)]:
                    out.append(q); break
                before, after = s['text'][:m.start()], s['text'][m.end():]
                pc = re.search(r"[A-Z][\w.'-]*\s+$", before)   # a capitalised word just before, other than the sentence's first word
                if not (pc and before[:pc.start()].strip()) and not re.match(r"\s+(?:[A-Z]|[a-z]{1,3}\s+[A-Z])", after):
                    out.append(q); break
        for q in linked:
            for k in self.short(q):
                self.keys.setdefault(k, q)
        return out


class NeighbourNames:
    """--neighbour-names STEP1_EDGES (PR 18/12, default OFF): short names of the page subject's STRUCTURED neighbours (infobox /
    Wikidata step-1 edges: members, producers, writers, labels' artists …) count as mentions even when the page never links them in
    full: a person's surname (≥ 4 letters; first names dropped after QA4 #16), a group's name without a leading "The" ("former Beatles producer Martin" on
    the McCartney page: George Martin is a step-1 producer neighbour, the Beatles a membership neighbour). Guards as PageNames: the key
    must be unique among the subject's neighbours, not a token of the subject's own name, not a lower-case word of the page, and must
    stand alone (not inside another capitalised name)."""

    def __init__(self, ents, step1):
        self.ents = ents
        self.nbr = collections.defaultdict(set)
        for l in open(step1, encoding='utf-8'):
            e = json.loads(l)
            a, b = e['src'], e['dst']
            if a in ents and b in ents and a != b and ents[a]['type'] in ('ARTIST', 'GROUP') and ents[b]['type'] in ('ARTIST', 'GROUP'):
                self.nbr[a].add(b); self.nbr[b].add(a)

    def keys_of(self, q):
        e = self.ents[q]
        nm = re.sub(r'\s*\(.*\)$', '', e['name']).strip()
        if e['type'] == 'ARTIST':
            p = nm.split()
            # QA4 #16: surname only – a first name ("George" on the McCartney page) can mean another George of the page
            return {k for k in ({p[-1]} if len(p) >= 2 else ()) if len(k) >= 4 and k[0].isupper()}
        k = re.sub(r'^The\s+', '', nm)
        return {k} if k != nm and len(k) >= 4 and k[0].isupper() else set()

    def start_page(self, subj, page_sents):
        self.subj = subj
        own = re.sub(r'\s*\(.*\)$', '', self.ents[subj]['name']).split() if subj in self.ents else []
        self.low = set(re.findall(r'\b[a-z][a-z-]+\b', ' '.join(s['text'] for s in page_sents)))
        owners = collections.defaultdict(set)
        for q in self.nbr.get(subj, ()):
            for k in self.keys_of(q):
                owners[k].add(q)
        self.keys = {k: next(iter(v)) for k, v in owners.items() if len(v) == 1 and k not in own and k.lower() not in self.low}

    def resolve(self, s):
        out = []
        for k, q in self.keys.items():
            if q in s['mentions'] or q in out:
                continue
            for m in re.finditer(r'(?<![\w-])' + re.escape(k) + r"(?![\w-])", s['text']):
                before, after = s['text'][:m.start()], s['text'][m.end():]
                pc = re.search(r"[A-Z][\w.'-]*\s+$", before)
                if not (pc and before[:pc.start()].strip() and pc.group(0).strip() != 'The') and not re.match(r"\s+(?:[A-Z]|[a-z]{1,3}\s+[A-Z])", after):
                    out.append(q); break
        return out


AA_NEAR = 60


def name_pos(e, text):
    """start offsets of an entity's name in text: full name without '(…)', a person's surname (≥ 4 letters), a group's name without
    'The'"""
    nm = re.sub(r'\s*\(.*\)$', '', e['name']).strip()
    alts = {nm}
    p = nm.split()
    if e['type'] == 'ARTIST' and len(p) >= 2 and len(p[-1]) >= 4:
        alts.add(p[-1])
    if e['type'] == 'GROUP':
        alts.add(re.sub(r'^The\s+', '', nm))
    return [m.start() for alt in alts if alt for m in re.finditer(r'(?<![\w-])' + re.escape(alt) + r'(?![\w-])', text)]


def load_known(path):
    """{frozenset(qa, qb): {THANH_VIEN, HOP_TAC …}} of the graph (node ids en:Q… → Q…; the corpus qids of merged nodes are mapped
    through step1_alias / step1_merge named by inputs_<ver>.json next to the edges file, as build_graph does)"""
    p = Path(path)
    merge = {}
    for inp in p.parent.glob('inputs_*.json'):
        F = json.load(open(inp, encoding='utf-8')).get('files') or {}
        for k in ('step1_alias', 'step1_merge'):
            f = (F.get(k) or {}).get('path')
            if f and Path(f).exists():
                merge.update(json.load(open(f, encoding='utf-8')) or {})
    q = lambda n: n[3:] if n.startswith('en:') else n
    known = collections.defaultdict(set)
    for l in open(p, encoding='utf-8'):
        e = json.loads(l)
        if e['rel'] in CM_GRAPH.values():
            known[frozenset((q(e['src']), q(e['dst'])))].add(e['rel'])
    known['_merge'] = merge
    return known


CM_GRAPH = {'MEMBER_OF': 'THANH_VIEN', 'COLLABORATED_WITH': 'HOP_TAC'}


def cm_known_filter(pairs, fam_of, known, s, pct, st):
    """drop the hint of a pair whose graph edge already exists (no point re-reading a known fact), except a stable pct-% sample
    (md5 of page + text + pair) kept as a recall check; a COLLABORATED_WITH hint between a member and their own group (THANH_VIEN
    known) is dropped too (playing with one's own band is not a collaboration). Returns {(a, b): [known graph rels]} of the sample."""
    import hashlib
    mg = known.get('_merge') or {}
    recall = {}
    for kk in list(pairs):
        have = known.get(frozenset(mg.get(x, x) for x in kk)) or set()
        if not have:
            continue
        keep_sample = int(hashlib.md5('|'.join((s['page'], s['text'], *sorted(kk))).encode()).hexdigest(), 16) % 100 < pct
        for rel in sorted(pairs[kk]):
            g = CM_GRAPH[rel]
            if g in have:
                if keep_sample:
                    recall.setdefault(kk, []).append(g); st['cm_da_biet_giu_mau:' + rel] += 1
                else:
                    pairs[kk].discard(rel); st['cm_da_biet_bo:' + rel] += 1
            elif rel == 'COLLABORATED_WITH' and 'THANH_VIEN' in have:
                pairs[kk].discard(rel); st['cm_bo_hop_tac_voi_nhom_cua_minh'] += 1
        fam_of[kk] = {f for f in fam_of.get(kk, ()) if f.split(':')[0] in pairs[kk]}
        if not pairs[kk]:
            del pairs[kk]; st['cm_cap_bo_het_goi_y'] += 1
    return recall


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--khong-loc', action='store_true')
    ap.add_argument('--corpus', help='corpus dir (default data/intl/<loc|raw>/corpus)')
    ap.add_argument('--out', help='candidates file (default data/intl/<loc|raw>/candidates.jsonl + batches/)')
    ap.add_argument('--batch-dir', help='with --out: also write lo_XX.json batches here (a new dir; existing lo_*.json are kept)')
    ap.add_argument('--aa-cap', type=int, default=-1, help='max artist–artist pairs per sentence (subject pairs are never capped); '
                    'default -1 = only the free slots of the old 8-pair budget (8 − subject pairs)')
    ap.add_argument('--split', type=int, default=8, help='max pairs per batch item; longer sentences become several items')
    ap.add_argument('--legacy-cap', action='store_true', help='old behaviour: first 8 pairs of the sentence, no split')
    ap.add_argument('--page-names', action='store_true', help='page-level surname / first-name resolution (default OFF)')
    ap.add_argument('--prev-pairs', action='store_true', help='pair the subject with entities of the previous sentence on an anaphor (default OFF)')
    ap.add_argument('--business-any-label', action='store_true', help='BUSINESS sentences: pair any LABEL (default: strict record labels only)')
    ap.add_argument('--neighbour-names', metavar='STEP1_EDGES', help='PR 18/12 (default OFF): short names of the page subject\'s '
                    'step-1 (infobox / Wikidata) neighbours count as mentions (NeighbourNames)')
    ap.add_argument('--aa-all-rels', action='store_true', help='PR 18/12 (default OFF): artist–artist pairs (neither is the page '
                    'subject) also for PRODUCED / WROTE_FOR / LEFT_GROUP_SOLO, every section kind the family allows')
    ap.add_argument('--aa-no-budget', action='store_true', help='PR 18/12 (default OFF): artist–artist pairs are not limited to the free '
                    'slots of the 8-pair budget (long sentences are split into items of --split pairs anyway)')
    ap.add_argument('--no-cited-cue', action='store_true', help='no "cited X" / "named X as" influence cue (old keyword set only)')
    ap.add_argument('--collab-member', action='store_true', help='ONLY the COLLABORATED_WITH / MEMBER_OF families (separate round, '
                    'prompt intl/AGENT_PROMPT_COLLAB.md; default OFF)')
    ap.add_argument('--known-edges', help='with --collab-member: graph edges jsonl (data/clean/<ver>/edges_<ver>.jsonl); a pair whose '
                    'THANH_VIEN / HOP_TAC edge already exists loses that hint, except a --recall-pct sample kept as a recall check')
    ap.add_argument('--recall-pct', type=int, default=10, help='percent of known pairs kept (marked recall_check) (default 10)')
    ap.add_argument('--r2', default='', help='recall round 2 (18/12, default OFF): comma list of kw_produce, kw_inspired2, kw_signed, '
                    'collab2, member_pairs, role_stubs (or "all"); every new pair carries r2 = its rule(s)')
    ap.add_argument('--r2-step1', default=str(D / 'loc' / 'core1b' / 'step1_edges.jsonl'),
                    help='member_pairs: step-1 edges with MEMBER_OF (person → group)')
    ap.add_argument('--r2-only', action='store_true', help='write only the items that carry a recall-2 pair (r2), other pairs dropped')
    a = ap.parse_args()
    global CITE_ON, CM_ON
    CITE_ON = not a.no_cited_cue and not a.legacy_cap
    CM_ON = a.collab_member
    R2.clear()
    R2.update(('kw_produce', 'kw_inspired2', 'kw_signed', 'collab2', 'member_pairs', 'role_stubs') if a.r2 == 'all' else
              {x.strip() for x in a.r2.split(',') if x.strip()})
    members_of, groups_of = collections.defaultdict(set), collections.defaultdict(set)
    if 'member_pairs' in R2:
        for l in open(a.r2_step1, encoding='utf-8'):
            e = json.loads(l)
            if e['rel'] == 'MEMBER_OF':
                members_of[e['dst']].add(e['src']); groups_of[e['src']].add(e['dst'])
    known = load_known(a.known_edges) if a.collab_member and a.known_edges else {}
    B0 = D / ('raw' if a.khong_loc else 'loc')
    C = Path(a.corpus) if a.corpus else B0 / 'corpus'
    ents = {e['qid']: e for e in map(json.loads, open(C / 'entities.jsonl', encoding='utf-8'))}
    sents = [json.loads(l) for l in open(C / 'sentences.jsonl', encoding='utf-8')]
    names_lc = {re.sub(r'\s*\(.*\)$', '', e['name']).strip().lower() for e in ents.values()} if 'role_stubs' in R2 else set()
    LOK = D / 'types' / 'label_ok.json'
    label_ok = json.load(open(LOK, encoding='utf-8')) if LOK.exists() else {}

    def strict_label(q):   # same rule as step2_patterns.strict_label
        e = ents.get(q) or {}
        return bool(e['strict_label']) if 'strict_label' in e else bool((label_ok.get(q) or {}).get('is_label'))
    pn = PageNames(ents) if a.page_names else None
    nn = NeighbourNames(ents, a.neighbour_names) if a.neighbour_names else None
    rows, cnt, st = [], collections.Counter(), collections.Counter()
    for k, s in enumerate(sents):
        subj = s['page']
        if pn and (k == 0 or sents[k - 1]['page'] != subj):
            j = k
            while j < len(sents) and sents[j]['page'] == subj:
                j += 1
            pn.start_page(subj, sents[k:j])
        if nn and (k == 0 or sents[k - 1]['page'] != subj):
            j = k
            while j < len(sents) and sents[j]['page'] == subj:
                j += 1
            nn.start_page(subj, sents[k:j])
        ment = [m for m in s['mentions'] if m in ents]
        if nn:
            extra = [q for q in nn.resolve(s) if q not in ment]
            st['ten_lang_gieng'] += len(extra)
            ment += extra
        if pn:
            extra = [q for q in pn.resolve(s) if q not in ment]
            st['ten_muc_trang'] += len(extra)
            ment += extra
        rels = rels_of(s, OLD_RELS if a.legacy_cap else (CM_RELS if CM_ON else None))
        prev = sents[k - 1] if k and sents[k - 1]['page'] == subj else None
        if not (rels or 'role_stubs' in R2) or not (ment or (a.prev_pairs and prev and ANAPHOR.search(s['text'])) or 'role_stubs' in R2):
            continue
        r2why = collections.defaultdict(set)   # (a, b) → recall-2 rules behind the pair
        r2map = r2_rels(s, OLD_RELS if a.legacy_cap else (CM_RELS if CM_ON else None)) if R2 else {}
        stubs = role_stubs(s, ents, names_lc) if 'role_stubs' in R2 and not CM_ON else []
        if not rels and not stubs:
            continue
        pairs, aa = {}, {}
        subject_pairs(subj, ment, rels, ents, pairs)
        for kk, h in pairs.items():
            for rel in h:
                if rel in r2map:
                    r2why[kk].add(r2map[rel])
        if 'member_pairs' in R2 and not CM_ON:
            # member ↔ X (group page) / subject's group ↔ X (person page); LEFT_GROUP_SOLO only person → own group, both non-subject
            own = members_of.get(subj, set()) | groups_of.get(subj, set()) | {subj}
            anchors = [m for m in ment if m in (members_of.get(subj, set()) if ents[subj]['type'] == 'GROUP' else groups_of.get(subj, set()))]
            mrels = [r for r in rels if r in MP_RELS]
            for x in anchors:
                tmp = {}
                subject_pairs(x, [m for m in ment if m not in own], mrels, ents, tmp)
                for kk, h in tmp.items():
                    if kk not in pairs and kk[::-1] not in pairs:
                        pairs[kk] = set(h); r2why[kk].add('member_pairs')
            if 'LEFT_GROUP_SOLO' in rels:
                for m in ment:
                    for g in ment:
                        if subj not in (m, g) and g in groups_of.get(m, ()) and (m, g) not in pairs and (g, m) not in pairs:
                            pairs[(m, g)] = {'LEFT_GROUP_SOLO'}; r2why[(m, g)].add('member_pairs')
        for sid_, nm, typ, rel in stubs:
            if ents[subj]['type'] not in ('ARTIST', 'GROUP'):
                continue
            ents.setdefault(sid_, {'qid': sid_, 'name': nm, 'type': typ, 'stub': True})
            kk = (subj, sid_)
            pairs.setdefault(kk, set()).add(rel); r2why[kk].add('role_stubs')
        fams = cm_families(s['text']) if CM_ON else {}
        fam_of = {}   # (a, b) → sub-families behind its hints (stats / reader context)
        if CM_ON:
            for kk, h in pairs.items():
                fam_of[kk] = {f'{rel}:{f}' for rel in h for f in fams.get(rel, ())}
            if 'MEMBER_OF' in fams and BAND_NOUN.search(s['text']):   # sideman in an artist's own band → COLLABORATED_WITH
                for m in ment:
                    if m != subj and ents[subj]['type'] == 'ARTIST' and ents[m]['type'] == 'ARTIST':
                        pairs.setdefault((subj, m), set()).add('COLLABORATED_WITH')
                        fam_of.setdefault((subj, m), set()).add('COLLABORATED_WITH:sideman')
            recall = cm_known_filter(pairs, fam_of, known, s, a.recall_pct, st) if known else {}
            if 'collab2' in R2 or any(x.startswith('collab2:') for x in R2):
                for kk, fs in fam_of.items():
                    if kk in pairs and fs and all(f.split(':', 1)[1] in KW_CM2 for f in fs):
                        r2why[kk] |= {'collab2:' + f.split(':', 1)[1] for f in fs}
        if 'INSPIRED_BY' in rels and s['kind'] in ('STYLE', 'LEGACY'):
            arts = [m for m in ment if ents[m]['type'] in ('ARTIST', 'GROUP')]
            for i in range(len(arts)):
                for j in range(i + 1, len(arts)):
                    aa.setdefault((arts[i], arts[j]), set()).add('INSPIRED_BY')
        if a.aa_all_rels:
            # non-subject pairs for the three other families, only when one member is named within AA_NEAR characters of the family's
            # keyword ("producer Sam Hollander (Gym Class Heroes …)", "Jordison … producing 3 Inches of Blood") – a far-apart pair of a
            # long sentence is almost never the relation
            arts = [m for m in ment if m != subj and ents[m]['type'] in ('ARTIST', 'GROUP')]
            for rel in ('PRODUCED', 'WROTE_FOR', 'LEFT_GROUP_SOLO'):
                if rel not in rels:
                    continue
                kw = [m.start() for m in KW[rel].finditer(s['text'])]
                near = {q for q in arts if any(abs(x - y) <= AA_NEAR for x in kw for y in name_pos(ents[q], s['text']))}
                for i in range(len(arts)):
                    for j in range(i + 1, len(arts)):
                        if rel == 'LEFT_GROUP_SOLO' and {ents[arts[i]]['type'], ents[arts[j]]['type']} != {'ARTIST', 'GROUP'}:
                            continue
                        if arts[i] in near or arts[j] in near:
                            aa.setdefault((arts[i], arts[j]), set()).add(rel)
        from_prev = set()
        if a.prev_pairs and prev and ANAPHOR.search(s['text']):
            pm = [m for m in prev['mentions'] if m in ents and m != subj and m not in ment]
            before = set(pairs)
            subject_pairs(subj, pm, rels, ents, pairs)
            from_prev = set(pairs) - before
            st['cap_cau_truoc'] += len(from_prev)
        if s['kind'] == 'BUSINESS' and not a.business_any_label:
            drop = [kk for kk in pairs if any(ents[x]['type'] == 'LABEL' and not strict_label(x) for x in kk)]
            st['business_bo_khong_phai_hang'] += len(drop)
            for kk in drop:
                del pairs[kk]
        if a.legacy_cap:   # old order: per relation the subject pairs then the artist–artist pairs, flat cap 8
            allp = {}
            for rel in rels:
                for kk, h in pairs.items():
                    if rel in h:
                        allp.setdefault(kk, set()).add(rel)
                if rel == 'INSPIRED_BY':
                    for kk, h in aa.items():
                        allp.setdefault(kk, set()).update(h)
            chosen = list(allp.items())[:LEGACY_CAP]
        else:
            cap = a.aa_cap if a.aa_cap >= 0 else LEGACY_CAP - len(pairs)
            rest = [x for x in aa.items() if x[0] not in pairs]
            if a.aa_no_budget:   # pairs of the FIRST named artist ("Lead singer Patrick Stump … influenced by A, B, C") and the
                # --aa-all-rels pairs are never cut; the other artist–artist pairs keep the old budget
                # the first artist named BEFORE the influence keyword is the clause subject; its pairs with artists named AFTER the
                # keyword are kept whole
                pos = {m: min(name_pos(ents[m], s['text']) or [10 ** 6]) for m in ment if m != subj and ents[m]['type'] in ('ARTIST', 'GROUP')}
                kw0 = min([m.start() for m in KW['INSPIRED_BY'].finditer(s['text'])] or [-1])
                first = min((m for m in pos if pos[m] < kw0), key=pos.get, default=None)
                free = [x for x in rest if x[1] - {'INSPIRED_BY'} or
                        (first in x[0] and all(pos.get(q, -1) > kw0 for q in x[0] if q != first))]
                rest = free + [x for x in rest if x not in free][:max(0, cap - len(free))]
                chosen = list(pairs.items()) + rest
            else:
                chosen = list(pairs.items()) + rest[:max(0, cap)]
        if not chosen:
            continue
        st['cap_chu_the'] += sum(1 for (x, _y), _ in chosen if x == subj)
        st['cap_nghe_si_nghe_si'] += sum(1 for (x, _y), _ in chosen if x != subj)
        st['aa_bi_cat'] += max(0, len([x for x in aa if x not in pairs]) - (len(chosen) - len(pairs))) if not a.legacy_cap else 0
        ptxt = sents[k - 1]['text'] if k and sents[k - 1]['page'] == subj else ''
        nxt = sents[k + 1]['text'] if k + 1 < len(sents) and sents[k + 1]['page'] == subj else ''
        pl = [{'a': x, 'b': y, 'name_a': ents[x]['name'], 'name_b': ents[y]['name'], 'type_a': ents[x]['type'], 'type_b': ents[y]['type'],
               'hint': sorted(h), **({'from_prev': True} if (x, y) in from_prev else {}),
               **({'kw_family': sorted(fam_of.get((x, y), ()))} if CM_ON else {}),
               **({'recall_check': recall[(x, y)]} if CM_ON and (x, y) in recall else {}),
               **({'r2': sorted(r2why[(x, y)])} if R2 and r2why.get((x, y)) else {})} for (x, y), h in chosen]
        if a.r2_only:
            pl = [p for p in pl if p.get('r2')]
            if not pl:
                continue
        for p in pl:
            for h in p['hint']:
                cnt[h] += 1
        base = {'sid': k, 'page': subj, 'title': s['title'], 'section': s['section'], 'kind': s['kind'], 'text': s['text'],
                'context_before': ptxt[-300:], 'context_after': nxt[:300]}
        step = len(pl) if a.legacy_cap or a.split <= 0 else a.split
        parts = [pl[i:i + step] for i in range(0, len(pl), step)]
        if len(parts) > 1:
            st['cau_tach'] += 1
        for n, part in enumerate(parts):
            rows.append({**base, **({'item': f'{n + 1}/{len(parts)}'} if len(parts) > 1 else {}), 'pairs': part})
    out = Path(a.out) if a.out else B0 / 'candidates.jsonl'
    with open(out, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    Bd = Path(a.batch_dir) if a.batch_dir else (None if a.out else B0 / 'batches')
    if Bd:
        Bd.mkdir(parents=True, exist_ok=True)
        if not a.out:   # default run replaces its own batches (as before); a --batch-dir run never deletes anything
            for old in Bd.glob('lo_*.json'):
                old.unlink()
        for i in range(0, len(rows), 75):
            (Bd / f'lo_{i // 75 + 1:02d}.json').write_text(json.dumps(rows[i:i + 75], ensure_ascii=False, indent=0), encoding='utf-8')
    print('câu ứng viên', len({r['sid'] for r in rows}), '| mục', len(rows), '| cặp', sum(len(r['pairs']) for r in rows), dict(st),
          '| theo gợi ý', dict(cnt), '→', out)


if __name__ == '__main__':
    main()
