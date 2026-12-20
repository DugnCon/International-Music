"""International network – build the final graph (PROGRESS step 8) from step edges, mapped to the app codes (PROGRESS section 6).

Input  (each optional): data/intl/{loc|raw}/step1_edges.jsonl, step2_edges.jsonl, step3_edges.jsonl
       (layout: src, rel, dst, directed, methods, attrs, provenance) + step{1,2,3}_nodes.json (qid, name, type ARTIST|GROUP|LABEL|GENRE)
       + step1_merge.json / step1_alias.json (id merges applied to every step)
       + data/intl/external/edges.jsonl + new_nodes.json + extra_nodes.json (intl/fetch_external.py; methods ['external'], url + quote
       kept in attrs / provenance, attrs.buoc 4). Endpoints missing from step*_nodes.json are created (name / type from external
       new_nodes, corpus entities, expand extra_entities, Wikidata labels + relation slot) instead of dropping the edge.
       data/intl/{loc|raw}/corpus/artists.json (titles, occupations → subtypes), sqlite vi_labels(qid,label_vi) if present,
       overridden by data/intl/vi_label_overrides.json.
Output data/clean/intl_<loc|raw>_v1/nodes_<ver>.csv + edges_<ver>.jsonl + thuoc_tinh_<ver>.json (same format as data/clean/v38,
       loadable by src/load_neo4j.py – use intl/load_intl.py to load into the international Neo4j on bolt 7690).

Data filters (approved 17/12; each ON by default, reversible with its flag; general rules, no per-artist patch; counts + examples in
<out>/filters_<ver>.json):
  F1 --keep-structured-only  : (off) Wikidata P737 (influenced by), P162 (producer) and the wrote_for source (P86/P676) are not text
       sections or Infobox → an edge whose only source is one of them is dropped; an edge that also has text (step 2/3/external) or
       Infobox evidence stays with that provenance only (the structured provenance / n_works / works are stripped).
  F2 --keep-member-group     : (off) HOP_TAC / SAN_XUAT_CHO between a member and their own group (THANH_VIEN, either direction) dropped.
  F3 --keep-founded-no-sentence: (off) LAP_HANG needs a supporting sentence (step 2/3); structured-only LAP_HANG dropped.
  F4 --no-weak-p264          : (off) TRUC_THUOC whose only evidence is Wikidata P264 gets attrs.yeu = true (kept, marked weak).
  F5 --no-relink-bound-label : (off) a label edge (SIGNED_TO / FOUNDED_LABEL / LABEL_DISPUTE) whose label is a country-bound division
       (Wikidata description: country adjective + division / imprint / subsidiary …, e.g. EMI Records Japan) of another country than
       the artist's P27 / P495 is relinked with intl/fetch_external.LabelResolver when the Infobox / sentence link title names
       ANOTHER same-name label (Infobox 'EMI Records' → Q3629023); no relink without such a link; attrs.doi_hang_tu = old label.
  F6 = F2, run here after every step is merged (step1's own filter needs a step-1 re-run; s123c had 251 such edges).
  F7 --keep-remix-produced   : (off) SAN_XUAT_CHO dropped when every evidence sentence credits a remix / sample / interpolation
       (clause with "produc" + remix|sampl|interpolat); P162 works all remixes; step-2 prod_with_producer only kept when the main
       verb is produce / record / work (a performing / playing / touring / releasing verb alone, as in "performed with … record
       producer X", does not count).
  F8 --keep-unfinished-produced: (off) SAN_XUAT_CHO dropped when every sentence is about planned / unfinished work (PLANNED of step 2 +
       tentatively, scrapped, shelved, unreleased, abandoned, never finished / released, rejected, cancelled).
  F9 --keep-loose-dispute    : (off) TRANH_CHAP_HANG: the target must be a record label (label_ok / label-shaped name); a step-2/3
       sentence supports it only with a legal / contract keyword, not only naming the parent company (Walt Disney Company /
       Pictures) and not in a film context without any music word; edges with an external (judged) source keep that source's verdict.
  F10 --keep-loose-solo      : (off) TACH_NHOM_SOLO: a break-up followed by a solo career counts (user, 17/12). Dropped only when
       (a) every sentence is a break-up without an individual departure AND the person founded / leads the group alone or the group
       carries their name (Coverdale → Whitesnake), or (b) every sentence shows the solo career started before leaving ("continued
       his solo career", "having already released", solo year < departure year; years from "in / at the end of / in late … 1997").
  F11 --no-label-alias       : (off) duplicate label QIDs (same name after dropping legal suffixes / (Music) Entertainment, same
       country binding per LabelResolver.bound, not both with an own enwiki article) merged into the one with the article / most edges;
       old names kept as aliases.
  F11b --no-label-alias-ext  : (off) F11 compares the countries of the description demonyms ("US" = "American") instead of the strings,
       and also merges: "Records" optional (RCA / RCA Records), Wikidata lineage cached in the label description of a QID without an
       article ("imprint of / established by / rebranding of X"), redirect titles of label_title_qid (Warner Bros. Records → Warner
       Records Inc.), stubs named by a label title. Guards: never two own articles, country sets must agree (a country-bound division
       never folds into a multinational label), active years must overlap (CBS 1962–1990 ≠ CBS Records 2006), target must be a LABEL node.
  F12 --no-genre-merge       : (off) genre spelling variants (honky tonk / honky-tonk, avant-garde / avant-garde music) and enwiki
       redirects (redirects table + expand cache t2q, read-only: traditional heavy metal → heavy metal music) merged; a music genre wins.
  F13 --no-cross-type        : (off) a QID that is both a LABEL and a GENRE node gets one type (P31 / genre_ok / label_ok, else usage);
       edges of the losing type's slot (SIGNED_TO → a genre) are dropped.
  F14 --no-label-slot-check  : (off) an endpoint is typed LABEL from its relation slot only when the QID is a record label (label_ok /
       P31 Q18127) or a stub passes the strict label-name test; otherwise no node and the edge is dropped (counted F14_bo).
  F15 --no-parent-relink     : (off) LABEL_DISPUTE / SIGNED_TO with a parent group (WMG, UMG, Sony Music …) whose evidence sentence names
       one specific label node of that group (and not the parent) is relinked to that label (Avenged Sevenfold "sued by Warner Bros.").
  F16 --no-recall-queue      : (off) F1 / F3 drops with a co-mention sentence on one endpoint's page (relation keyword family + section,
       filter_candidates.rels_of) never read for that relation (step3_agents.read_pairs_rel) → <out>/recall_queue_<ver>.jsonl
       (candidates format, for step3_agents prepare --candidates … --reread-new-rels --delta). The edge stays dropped.
  --step3-file FILE reads another step-3 edge file (e.g. a collect --out with the performer guard).
  Nodes left isolated by these filters (labels, genres, expanded nodes – not core artists) are removed.
  Final fixes 17/12 (each ON, reversible):
  F21b --no-f21-vp-split     : F21 judges "about the band" on the coordinated predicate that names dst, not the whole clause.
  F11c --no-label-stub-merge : a label QID without article / a stub folds into the one same-key label node (country / year / parent
       / "division of" guards).
  F24 --no-member-years      : THANH_VIEN status + tu_nam / den_nam from all sources (P580 / P582, infobox current / past lists,
       TACH_NHOM_SOLO year); TACH_NHOM_SOLO year → nam_roi / den_nam (no generic year).
  F25 --keep-isolated-expansion : enrichment nodes of degree 0 are removed (core artists stay); F25b: non-core list pages /
       generic lower-case concepts typed GROUP / ARTIST ("girl group") are removed with their edges.
  F26 --no-demonym-guard     : "Egyptian music / composer" is not evidence for the band "Egyptian".
  F24e --f24e-wd-years (OPT-IN): THANH_VIEN tu_nam / den_nam still missing after F24 / F24b are filled from external/wd_members.json
       (Wikidata P580 / P582 aggregated over all P463 / P527 statements); guards: formation year, birth, start ≤ end / known leave,
       "joined … <year>" sentences. The same guards drop a membership.jsonl start that fails them (Stevie Nicks → Fleetwood Mac 1967).
  F27 --contributor-chain-guard (OPT-IN, default OFF – 20-sample gate not reachable: 1 + 2 edges in pr2, all wrong; G10 of
       REVIEW2_RULES_core1.md): INSPIRED_BY evidence where every mention of dst is the owner slot of "A's work / production / solo …
       on|of|for dst's <song>" is dropped (the influence is A's contribution); F27b: PRODUCED evidence where every mention of dst is
       "cover / version / rendition of dst's <song>" is dropped (dst = original artist of a covered song). Edge without evidence goes.

  F23fix --old-f23-legacy (default ON 19/12, logic bug): F23 drops a whole "legacy note" edge only when no provenance item has a
       reader batch (lo) / reader quote; step3_postprocess pass (a) leaves the method agent:step3:note on edges whose note evidence was
       deduplicated into a real reader item (85 edges, 73 absent from pr2). The stale method is removed from the kept edge.
  F22b --f22b-verb-list REL,… | all (OPT-IN): list_hub evidence is kept when a verb of the edge's relation, with the page subject as
       agent, governs the list (f22b_select / f22b_verb_list; hedge "sometimes produced" and "played with and produced" excluded).

Run: python3 intl/build_graph.py [--khong-loc] [--src-dir DIR] [--out-dir DIR] [--version VER] [--external-dir DIR | --no-external]
       [--keep-structured-only] [--keep-member-group] [--keep-founded-no-sentence] [--no-weak-p264] [--no-relink-bound-label]
       [--keep-remix-produced] [--keep-unfinished-produced] [--keep-loose-dispute] [--keep-loose-solo] [--no-label-alias]
       [--no-label-alias-ext] [--no-genre-merge] [--no-cross-type] [--no-label-slot-check] [--no-parent-relink] [--no-recall-queue]
       [--step2-suffix _v2] [--step3-file FILE]
     With all of --no-label-alias-ext … --no-recall-queue the output is byte-identical to the build before these flags (checked on s123g).
"""
import argparse
import collections
import csv
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
SYM = {'COLLABORATED_WITH', 'SPOUSE_OF', 'RELATIVE_OF'}
NODE_TYPE = {'ARTIST': 'NGUOI', 'GROUP': 'NHOM_NHAC', 'LABEL': 'CONG_TY', 'GENRE': 'DONG_NHAC'}
NODE_GROUP = {'NGUOI': 'loi', 'NHOM_NHAC': 'loi', 'CONG_TY': 'phu', 'DONG_NHAC': 'phu'}
REL = {'INSPIRED_BY': 'TRUYEN_CAM_HUNG', 'PRODUCED': 'SAN_XUAT_CHO', 'LABEL_DISPUTE': 'TRANH_CHAP_HANG',
       'LEFT_GROUP_SOLO': 'TACH_NHOM_SOLO', 'MEMBER_OF': 'THANH_VIEN', 'SIGNED_TO': 'TRUC_THUOC', 'COLLABORATED_WITH': 'HOP_TAC',
       'HAS_GENRE': 'THUOC_DONG_NHAC', 'WROTE_FOR': 'SANG_TAC', 'FOUNDED_LABEL': 'LAP_HANG', 'SPOUSE_OF': 'NGUOI_THAN',
       'RELATIVE_OF': 'NGUOI_THAN'}
NHOM = {'TRUYEN_CAM_HUNG': 'Truyền cảm hứng', 'SAN_XUAT_CHO': 'Hợp tác sản xuất', 'TRANH_CHAP_HANG': 'Tranh chấp với hãng',
        'TACH_NHOM_SOLO': 'Tách nhóm solo', 'THANH_VIEN': 'Nhóm nhạc', 'TRUC_THUOC': 'Hãng đĩa', 'HOP_TAC': 'Hợp tác',
        'THUOC_DONG_NHAC': 'Bối cảnh', 'SANG_TAC': 'Sáng tác', 'LAP_HANG': 'Hãng đĩa', 'NGUOI_THAN': 'Gia đình'}
UNDIRECTED_APP = {'HOP_TAC', 'NGUOI_THAN'}
SUBTYPE = [('CA_SI', {'singer', 'singer-songwriter', 'vocalist'}), ('NHAC_SI', {'songwriter', 'composer', 'singer-songwriter', 'lyricist'}),
           ('RAPPER', {'rapper'}), ('NHA_SAN_XUAT', {'record producer', 'music producer'})]
STRUCT_PREFIX = ('wikidata', 'infobox')
EXT_STEP = 4   # attrs.buoc value of the external supplement (data/intl/external)
AUDIT_STEP = 5   # attrs.buoc of the audit-verified additions (reports/intl/verify/bo_sung_accepted.jsonl, methods agent:audit)
TEXT_STEPS = {2, 3, EXT_STEP, AUDIT_STEP}   # steps whose edges come from a sentence
SENT_STEPS = {2, 3, AUDIT_STEP}             # F3: supporting sentence for LAP_HANG
APP_TO_REL = {'TRUYEN_CAM_HUNG': 'INSPIRED_BY', 'SAN_XUAT_CHO': 'PRODUCED', 'TRANH_CHAP_HANG': 'LABEL_DISPUTE', 'TACH_NHOM_SOLO': 'LEFT_GROUP_SOLO',
              'THANH_VIEN': 'MEMBER_OF', 'TRUC_THUOC': 'SIGNED_TO', 'HOP_TAC': 'COLLABORATED_WITH', 'THUOC_DONG_NHAC': 'HAS_GENRE',
              'SANG_TAC': 'WROTE_FOR', 'LAP_HANG': 'FOUNDED_LABEL'}   # NGUOI_THAN → SPOUSE_OF / RELATIVE_OF by attrs.quan_he
STRUCT_DROP = {'wikidata:P737', 'wikidata:P162', 'wikidata:P86/P676'}   # F1: structured sources outside the topic (text + Infobox)
STRUCT_DROP_ATTRS = ('n_works', 'works')                                 # attributes that only these sources carry
TO_LABEL = {'SIGNED_TO', 'FOUNDED_LABEL', 'LABEL_DISPUTE'}               # F5
N_EX = 10
import re  # noqa: E402
REMIX = re.compile(r'(?i)\b(?:remix\w*|sampl(?:e|es|ed|ing)\b|interpolat\w*)')
PRODUC = re.compile(r'(?i)\bproduc')
CLAUSE_SPLIT = re.compile(r'[;:]|\s[\u2013\u2014-]\s|,\s(?:and|but|while|whereas)\s|\s+and\s+(?=[^,;]*\b(?:was|were|is|are|became|been)\b)')
# F27 / G10 (18/12, contributor chain): "A's work / production / arrangement / remix / solo … on|of|for B's <song / album>" credits
# the contribution to A; B is only the performer / owner of the record. An INSPIRED_BY evidence sentence (influence word present) where
# EVERY mention of dst is the B slot of such a chain does not support src → dst (Adele: "Max Martin's work on Taylor Swift's
# 'I Knew You Were Trouble' was the inspiration behind her song" → Adele → Max Martin, not → Taylor Swift).
F27_POSS = r"[’']s"
F27_CHAIN = re.compile(r"(?<![\w.])([A-Z][\w.&\-]*(?:\s+(?:[A-Z][\w.&\-]*|of|the|and|de|van|von)){0,4})" + F27_POSS +
                       r"\s+(?:[\w\-]+\s+){0,3}?(?:work|works|production|productions|producing|co-production|arrangements?|"
                       r"orchestrations?|engineering|mixing|mix|remix(?:es)?|songwriting|writing|co-writing|lyrics|guitar\s+work|"
                       r"guitar\s+parts?|solos?|playing|drumming|beats?)\s+(?:on|of|for|in)\s+(?:the\s+)?")
F27_INF = re.compile(r'(?i)inspir|influen')


def f27_chain_only(text, dst_forms):
    """True when the sentence has an influence word and every mention of dst (any of dst_forms, whole word) stands right after a
    contributor chain "A's <contribution> on|of|for (the) " and is followed by a possessive – i.e. dst only owns the record that A worked
    on. A = dst itself (her own production of her album) does not count."""
    if not text or not F27_INF.search(text):
        return False
    occ = []
    for f_ in dst_forms:
        occ += [m for m in re.finditer(r'(?<![\w])' + re.escape(f_) + r'(?!\w)', text)]
    # a short form inside a longer one ("Swift" in "Taylor Swift") is the same mention
    occ = [m for m in occ if not any(o is not m and o.start() <= m.start() and m.end() <= o.end() and
                                     (o.end() - o.start()) > (m.end() - m.start()) for o in occ)]
    if not occ:
        return False
    for m in occ:
        ok = False
        for c in F27_CHAIN.finditer(text[:m.start()]):
            if c.end() == m.start() and re.match(F27_POSS, text[m.end():]) and \
                    not any(c.group(1) == f_ or c.group(1).endswith(' ' + f_) for f_ in dst_forms):
                ok = True
        if not ok:
            return False
    return True


F27_COVER = re.compile(r"(?i)\b(?:cover(?:\s+version)?s?|versions?|renditions?|remakes?|re-recordings?|interpolat\w+|sampl\w+|"
                       r"remix(?:es)?)\s+(?:of\s+)?(?:the\s+)?$")


def f27_cover_only(text, dst_forms):
    """F27b (PRODUCED): every mention of dst is "cover / version / rendition / remake / interpolation of dst's <song>" – dst is the
    original artist of the covered song, the producer worked on someone else's recording (Tina Turner's cover of Al Green's
    "Let's Stay Together", co-produced by Martyn Ware ≠ Ware → Al Green). Not used for WROTE_FOR (the writer did write dst's original)."""
    if not text:
        return False
    occ = []
    for f_ in dst_forms:
        occ += [m for m in re.finditer(r'(?<![\w])' + re.escape(f_) + r'(?!\w)', text)]
    occ = [m for m in occ if not any(o is not m and o.start() <= m.start() and m.end() <= o.end() and
                                     (o.end() - o.start()) > (m.end() - m.start()) for o in occ)]
    return bool(occ) and all(F27_COVER.search(text[:m.start()]) and re.match(F27_POSS, text[m.end():]) for m in occ)


def f27_forms(name, aliases=()):
    """dst name forms: name, aliases, without a trailing "(…)", without a leading "The", the last word of a multi-word person name."""
    out = set()
    for n in [name, *aliases]:
        n = re.sub(r'\s*\(.*?\)\s*$', '', n or '').strip()
        if not n:
            continue
        out.add(n)
        if n.lower().startswith('the '):
            out.add(n[4:])
        elif ' ' in n and n.split()[-1][:1].isupper() and len(n.split()[-1]) > 2:
            out.add(n.split()[-1])
    return out


# F22b (19/12, --f22b-verb-list REL,…; trich_sot_pr2_blind §5.2): a list_hub evidence sentence is kept when a relation verb of the
# edge's own relation, with the page subject as one endpoint, directly governs the list that holds the other endpoint
# ("Jones collaborated with artists including …", "has written and produced songs for … including …", "worked on albums by bands
# including …"). Still dropped: lists headed by another verb (featured / joined on stage / toured / included / formed), planned work,
# passive "produced by / written by" (the item is the agent, not the recipient), and lists whose item is not reached from the verb
# without a new clause verb in between.
F23FIX_DEFAULT_ON = True    # F23fix default ON since 19/12 (logic bug; 20-sample gate 20/20, reports/intl/verify/gate_f23_f22b.json)
F22B_VERB = {
    'COLLABORATED_WITH': re.compile(r"(?i)\b(?:collaborat(?:ed|es|e|ing|ions?)|(?:co-?)?(?:recorded|recording|records|record|wrote|written|"
                                    r"writing|co-wrote|released|duets?|duetted|partnerships?|teamed\s+up|worked|working|sang|jammed)\b)"
                                    r"[^.;:()]{0,40}?\bwith\b"),
    'PRODUCED': re.compile(r'(?i)\b(?:co-?)?produc(?:ed|es|e|ing|tions?)\b(?!\s+by\b)'),
    'WROTE_FOR': re.compile(r'(?i)\b(?:(?:co-?)?wr(?:ote|itten|ites|ite|iting)|penned|songwriting|compos(?:ed|ing))\b(?!\s+by\b)'),
}
F22B_INTRO_RX = re.compile(r'(?i)\b(?:for|by|such\s+as|including|like|the\s+likes\s+of)\b|:|\bwith\s+(?:[\w-]+\s+){0,3}?'
                          r'(?:artists|acts|singers|bands|musicians|performers|rappers|groups)\b')
F22B_INTRO = {'PRODUCED': F22B_INTRO_RX, 'WROTE_FOR': F22B_INTRO_RX}   # the list is the verb's recipient (not "produced with X" = co-producer)
# a new clause / another list head between the verb and the item ("featured", "included", "has released", "joined … on stage")
F22B_GAP_BLOCK = re.compile(r'(?i)\b(?:has|have|had|was|were|is|are|been|became|joined|left|formed|founded|signed|featur\w*|appear\w*|'
                            r'includ(?:e|ed|es)|tour\w*|perform\w*|support(?:ed|ing|s)?|opened|opening|on[\s-]+stage|onstage|(?-i:bill)|festivals?|concerts?|'
                            r'would|planned|plans|announced|upcoming|hoped|wanted)\b')
F22B_PLANNED = re.compile(r'(?i)\b(?:would|was to|were to|planned|plans|planning|set to|scheduled to|intended|expected to|going to|'
                          r'in talks|hoped|announced|upcoming)\b')
F22B_NEG = re.compile(r"(?i)\b(?:not|never|no|without)\b|n't\b")
# the list is not every item's recipient: a hedge on the verb ("has written, and sometimes produced, hits for …") or the verb
# coordinated with a performing verb that takes the same list ("have played with and produced artists such as …")
F22B_HEDGE = re.compile(r'(?i)\b(?:sometimes|occasionally|at times|in some cases)\W+$|'
                        r'\b(?:played|performed|toured|sang|appeared)(?:\s+\w+){0,2}\s+(?:and|or|and/or)\s+(?:\w+\s+)?$')


def f22b_pos(text, name):
    """F22b: start of the first mention of name in text (full forms first, then the surname form of f27_forms); None if absent."""
    n = re.sub(r'\s*\(.*?\)\s*$', '', name or '').strip()
    forms = f27_forms(n)
    short = {n.split()[-1]} if ' ' in n else set()
    for group in (forms - short, forms & short):
        ps = [m.start() for f in group for m in [re.search(r'(?<!\w)' + re.escape(f) + r'(?!\w)', text, re.I)] if m]
        if ps:
            return min(ps)
    return None


def f22b_select(edges, name_of, rels):
    """F22b: {(src, rel, dst, page, sid)} of list_hub evidence kept by the verb-governs-list rule, for rel in rels.
    The page subject must be the edge's agent (src for WROTE_FOR / PRODUCED, either end for COLLABORATED_WITH). An item whose name
    form is not in the sentence (Brandy Norwood ↔ "Brandy", Sean Combs ↔ "Diddy") is kept only when every found item of the same
    (page, sentence, relation) list passes – the verdict of the whole list."""
    found, unfound = collections.defaultdict(list), collections.defaultdict(list)
    for e in edges:
        r = e.get('rel')
        if r not in rels:
            continue
        for p in e.get('provenance') or []:
            if not p.get('list_hub'):
                continue
            page, t = p.get('page'), p.get('text') or ''
            other = e['dst'] if page == e['src'] else (e['src'] if page == e['dst'] and r == 'COLLABORATED_WITH' else None)
            if other is None:
                continue
            k = (e['src'], r, e['dst'], page, p.get('sid'))
            pos = f22b_pos(t, name_of(other))
            if pos is None:
                unfound[(page, p.get('sid'), r)].append(k)
            else:
                v = F22B_VERB[r].search(t)   # items before the first verb of rel are not part of the governed list
                found[(page, p.get('sid'), r)].append((k, f22b_verb_list(t, pos, r), bool(v) and pos > v.start()))
    keep = {k for xs in found.values() for k, ok, _ in xs if ok}
    for s, ks in unfound.items():
        lst = [ok for _, ok, after in found.get(s, ()) if after]
        if lst and all(lst):
            keep |= set(ks)
    return keep


def f22b_verb_list(text, pos, rel):
    """F22b: True when, in text, a verb of rel governs the list item that starts at character pos (see F22B_* above)."""
    rx = F22B_VERB.get(rel)
    if rx is None or pos is None or pos < 0:
        return False
    pre = text[:pos]
    while re.search(r'\([^()]*\)', pre):           # closed parentheses inside the list do not end the list segment
        pre = re.sub(r'\([^()]*\)', ' ', pre)
    pre = pre.rsplit('(', 1)[-1]
    seg = pre.split(';')[-1]                        # ';' ends the clause (no walking back: the verb must be in the item's clause)
    ms = list(rx.finditer(seg))
    if not ms:
        return False
    m = ms[-1]                                      # the nearest verb of rel before the item
    gap = seg[m.end():]
    if F22B_GAP_BLOCK.search(gap):
        return False
    if rel in F22B_INTRO and not F22B_INTRO[rel].search(gap):
        return False
    if F22B_PLANNED.search(seg[:m.start()][-90:]) or F22B_NEG.search(seg[:m.start()][-25:]):
        return False
    if rel != 'COLLABORATED_WITH' and F22B_HEDGE.search(seg[:m.start()][-60:]):
        return False
    return True


APPOS_PROD = re.compile(r'(?i)\b(?:(?:record|music|hip[- ]hop|dance|electronic|executive|dj|songwriter|singer|rapper)(?:\s+and)?\s+)*(?:co-?)?producers?\b')
VERB_OK = re.compile(r'(?i)\b(?:co-?)?produc(?:ed|es|ing|tion)\b|\b(?:re-?)?record(?:ed|s|ing)?\b(?!\s+(?:label|company|deal|contract|producer|artist))'
                     r'|\bwork(?:ed|ing|s)?\b|\bhelm(?:ed|ing)\b|\bwith the help of\b')
BAD_VERB = re.compile(r'(?i)\b(?:perform\w*|play(?:ed|ing|s)?|tour\w*|appear\w*|sang|sing(?:s|ing)?|duet\w*|released|featur\w*|guest\w*|'
                      r'danc\w*|toured|shar(?:ed|ing) the stage)\b')
FILM_CTX = re.compile(r'(?i)\b(?:film|films|movie|screen actors|billing|studio|theme park|animated|television|tv)\b')
MUSIC_CTX = re.compile(r'(?i)\b(?:records?|recordings?|label|album|song|single|music|royalt\w*|masters?)\b')
PLANNED = re.compile(r'(?i)\b(?:would|was to|were to|planned|plans|planning|set to|scheduled to|intended|expected to|going to|in talks|hoped)\b[^.;]{0,90}\bproduc')
UNFINISHED = re.compile(r'(?i)\b(?:tentative(?:ly)?|scrapped|shelved|unreleased|abandon(?:ed|ing)?|unfinished|cancel+ed|fell through|'
                        r'never (?:been |was |were )?(?:finished|completed|released|issued|materiali[sz]ed|came to fruition)|'
                        r'(?:did|does) not materiali[sz]e|(?:was|were) rejected|rejected (?:the|his|her|their) (?:sessions?|recordings?|tapes|album))\b')
LEGAL = re.compile(r'(?i)\b(?:su(?:e|ed|es|ing)|lawsuits?|legal|court|contract\w*|royalt\w*|rights|breach\w*|litigat\w*|settle\w*|copyright\w*|'
                   r'injunction|arbitrat\w*|countersu\w*|lawyers?|attorneys?|judge|trial|owed|unpaid|payments?|damages|masters?|ownership|'
                   r'bankrupt\w*|accounting|audit\w*|fraud\w*|claim\w*|plagiari\w*|infring\w*|dispute over (?:money|pay|earnings))\b')
CORP_AFTER = re.compile(r'(?i)^\s*(?:company|corporation|corp\.?|pictures|studios?|films?|productions|television|tv|co\.|inc\.?|parks?|channel)\b')
DISBAND = re.compile(r'(?i)\b(?:disband\w*|split up|splitting up|broke up|break-?up|breaking up|went on (?:an? )?(?:indefinite |extended )?hiatus|'
                     r'folded|dissolv\w*|disbandment|ceased to exist|called it quits)\b')
DEPART = re.compile(r'(?i)\b(?:left|leav(?:e|es|ing)|quit(?:s|ting)?|depart\w*|exit\w*|fired|dismissed|sacked|kicked out|ousted|resign\w*|'
                    r'was replaced|end(?= \d{4}))\b')
SOLO = re.compile(r'(?i)\bsolo\b')
# year right after a cue: "in 1997", "(1997", "since 1997", "at the end of 1997", "in late 1997", "in mid-1997", "by the summer of 1997"
YEAR_CUE = re.compile(r'(?:\b(?:in|by|since|of|during|until|around|at|from)\s+(?:(?:the\s+)?(?:late|early|mid|end|summer|spring|autumn|fall|'
                      r'winter|beginning|start|middle|close)(?:\s+of)?[\s-]+)?|\(|^\s*)(19\d\d|20\d\d)\b')
SOLO_BEFORE = re.compile(r'(?i)\b(?:(?:continued|resumed|returned to|went back to|back to|revived|restarted)\s+(?:his|her|their)\s+(?:own\s+)?solo\s+career|'
                         r'having already (?:released|launched|begun|started|recorded)|already (?:had|enjoyed|pursued|begun) a solo career|'
                         r'alongside (?:his|her) (?:ongoing )?solo career|(?:had|has) (?:already )?(?:started|begun|launched) (?:his|her) solo career)')
SOLO_BEFORE_EXT = re.compile(r'(?i)\bcontinu(?:e|es|ed|ing) (?:with )?(?:his|her|their) (?:own )?solo career|\bhad been (?:releasing|recording|issuing) '
                             r'solo (?:albums?|records?|singles?|material)|\b(?:had )?already (?:released|recorded|issued) (?:a |his |her |two |three |several )?solo\b')
TEMP_LEAVE = re.compile(r'(?i)\bfor (?:a few|several|two|three|four|five|six|\d+) (?:weeks|months)\b|\btemporar(?:y|ily)\b|\bbriefly\b|'
                        r'\b(?:later |soon )?(?:returned|rejoined|came back)\b')
NEW_GROUP = re.compile(r'(?i)\b(?:form(?:ed|ing)?|found(?:ed|ing)|join(?:ed|ing)?|start(?:ed|ing)) (?:up )?(?:his |her |their |a |the )?(?:own |new |another )?(?:group|band)\b')
YEAR_AFTER = lambda rx, t: next((int(m.group(1)) for m in (YEAR_CUE.search(t[x.end():x.end() + 70])
                                                         for x in rx.finditer(t)) if m), None)
LEGAL_SUFFIX = re.compile(r'(?i)[,\s]+(?:inc|ltd|llc|corp|corporation|co|gmbh|s\.?l|s\.?a|s\.?r\.?o|ag|plc|limited)\.?$')
PG, AR, GR, LB, GE = {'ARTIST', 'GROUP'}, {'ARTIST'}, {'GROUP'}, {'LABEL'}, {'GENRE'}
SLOT = {'INSPIRED_BY': (PG, PG), 'PRODUCED': (PG, PG), 'LABEL_DISPUTE': (PG, LB), 'LEFT_GROUP_SOLO': (AR, GR), 'MEMBER_OF': (AR, GR),
        'SIGNED_TO': (PG, LB), 'FOUNDED_LABEL': (PG, LB), 'COLLABORATED_WITH': (PG, PG), 'HAS_GENRE': (PG, GE), 'WROTE_FOR': (PG, PG),
        'SPOUSE_OF': (AR, AR), 'RELATIVE_OF': (AR, AR)}   # node types allowed at (src, dst) – used to type nodes created for endpoints


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if p.exists() else []


def node_id(q, t):
    if q.startswith('genre:') or q.startswith('stub:') or q.startswith('en:'):
        return q
    if q.startswith('label:'):
        return 'stub:CONG_TY:' + q[len('label:'):]
    if q[:1] == 'Q' and q[1:].isdigit():
        return 'en:' + q
    return f'stub:{NODE_TYPE.get(t, "KHAC")}:{q}'


def evidence_of(e):
    for k in ('trich', 'evidence', 'sentence', 'cau'):
        if isinstance(e['attrs'].get(k), str) and e['attrs'][k]:
            return e['attrs'][k]
    for p in e['provenance']:
        for k in ('evidence', 'trich', 'sentence', 'cau', 'text'):
            if isinstance(p.get(k), str) and p[k]:
                return p[k]
    return None


def merge_attrs(dst, src):
    for k, v in src.items():
        if k == 'trang_thai' and 'da_roi' in (v, dst.get(k)):
            dst[k] = 'da_roi'
        elif dst.get(k) is None and v is not None:
            dst[k] = v
        elif k not in dst:
            dst[k] = v


def texts_of(e, i):
    """evidence sentences of one source edge: [(step, text, methods)] (attrs.quote / provenance text / quote)"""
    out = []
    for t in [(e.get('attrs') or {}).get('quote')] + [pv.get(k) for pv in e.get('provenance') or [] for k in ('text', 'quote', 'evidence')]:
        if isinstance(t, str) and t and all(t != o[1] for o in out):
            out.append((i, t, frozenset(e.get('methods') or [])))
    return out


def clause_has(t, rx_a, rx_b):
    """some clause of t has both rx_a and rx_b; with no rx_a clause at all, the sentence as a whole is judged by rx_b"""
    cl = CLAUSE_SPLIT.split(t)
    hit = [c for c in cl if rx_a.search(c)]
    return any(rx_b.search(c) for c in hit) if hit else bool(rx_b.search(t))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--khong-loc', action='store_true', help='use data/intl/raw instead of data/intl/loc')
    ap.add_argument('--src-dir', help='override the step-file directory')
    ap.add_argument('--out-dir', help='override output root (default data/clean)')
    ap.add_argument('--version', help='default intl_loc_v1 / intl_raw_v1')
    ap.add_argument('--sqlite', default=str(D / 'enwiki_intl.sqlite'))
    ap.add_argument('--external-dir', help='external supplement directory (default data/intl/external: edges.jsonl, new_nodes.json, extra_nodes.json)')
    ap.add_argument('--no-external', action='store_true', help='leave the external supplement out')
    ap.add_argument('--step2-suffix', default='', help='read step2_edges<suffix>.jsonl (e.g. _v2 with FOUNDED_LABEL / WROTE_FOR patterns)')
    ap.add_argument('--keep-structured-only', action='store_true', help='F1 off: keep edges sourced only by P737 / P162 / wrote_for')
    ap.add_argument('--keep-member-group', action='store_true', help='F2 off: keep HOP_TAC / SAN_XUAT_CHO member <-> own group')
    ap.add_argument('--keep-founded-no-sentence', action='store_true', help='F3 off: keep LAP_HANG without a step 2/3 sentence')
    ap.add_argument('--no-weak-p264', action='store_true', help='F4 off: do not mark P264-only TRUC_THUOC as yeu')
    ap.add_argument('--no-relink-bound-label', action='store_true', help='F5 off: keep country-bound label QIDs as linked')
    ap.add_argument('--keep-remix-produced', action='store_true', help='F7 off')
    ap.add_argument('--keep-unfinished-produced', action='store_true', help='F8 off')
    ap.add_argument('--keep-loose-dispute', action='store_true', help='F9 off')
    ap.add_argument('--keep-loose-solo', action='store_true', help='F10 off')
    ap.add_argument('--no-label-alias', action='store_true', help='F11 off')
    ap.add_argument('--no-label-alias-ext', action='store_true', help='F11b off (country sets, "Records" optional, Wikidata lineage, redirect titles, stubs)')
    ap.add_argument('--no-genre-merge', action='store_true', help='F12 off (genre spelling variants)')
    ap.add_argument('--genre-redirect-merge', action='store_true', help='F12 also merges a genre whose enwiki title redirects to another '
                    'genre node (OFF: subgenres such as jazz pop → jazz fusion are not duplicates)')
    ap.add_argument('--no-cross-type', action='store_true', help='F13 off (a QID that is both LABEL and GENRE keeps both nodes)')
    ap.add_argument('--no-label-slot-check', action='store_true', help='F14 off (endpoint typed LABEL from the relation slot alone)')
    ap.add_argument('--no-parent-relink', action='store_true', help='F15 off (dispute / signing with a parent group stays on the parent)')
    ap.add_argument('--no-recall-queue', action='store_true', help='F16 off (no step-3 queue for dropped structured-only edges)')
    ap.add_argument('--entity-merge', action='store_true', help='F17 ON (default OFF since 17/12: per-entity lists are not allowed): '
                    'apply data/intl/merge_entities.json + edge_reattach.json')
    ap.add_argument('--no-entity-merge', action='store_true', help='kept for old command lines (F17 is off by default)')
    ap.add_argument('--keep-step1-group-merge', action='store_true', help='F20 off: follow step1_merge entries that fold a group into '
                    'a person')
    ap.add_argument('--no-member-subject', action='store_true', help='F21 off: no re-attachment of group-page sentences by subject')
    ap.add_argument('--no-solo-before-ext', action='store_true', help='F10b off: only the old F10 solo-before-leaving cues')
    ap.add_argument('--solo-album-dates', action='store_true', help='F10b rule (b) ON (default OFF): Wikidata solo-album dates before '
                    'the departure year. Off because those dates include side releases made while still in the group (soundtracks, '
                    'one-off singles, side projects): it removed Harrison → Beatles, Beyoncé → Destiny\'s Child, Collins → Genesis …')
    ap.add_argument('--no-solo-album-dates', action='store_true', help='kept for old command lines (rule (b) is off by default)')
    ap.add_argument('--no-member-relink', action='store_true', help='F18 off: no infobox member re-link on the final nodes, no '
                    'THANH_VIEN implied by TACH_NHOM_SOLO')
    ap.add_argument('--no-audit-additions', action='store_true', help='F19 off: reports/intl/verify/bo_sung_accepted.jsonl not read')
    ap.add_argument('--audit-file', default=str(ROOT / 'reports' / 'intl' / 'verify' / 'bo_sung_accepted.jsonl'))
    ap.add_argument('--include-list-hub', action='store_true', help='F22 off: keep step-3 evidence / edges from hub list sentences '
                    '(provenance list_hub, attrs.list_hub; step3_postprocess pass e). Default: excluded until they pass a 20-sample gate')
    ap.add_argument('--include-note-edges', action='store_true', help='F23 off: keep note-derived step-3 evidence / edges (provenance '
                    'tu_ghi_chu, methods agent:step3:note; step3_postprocess pass a). Default: excluded until they pass a 20-sample gate')
    ap.add_argument('--no-f21-vp-split', action='store_true', help='F21b off: F21 judges "about the band" on the whole clause, not on '
                    'the coordinated predicate that names dst ("Quorthon described Bathory\'s sound as …, and was also influenced by X")')
    ap.add_argument('--no-label-stub-merge', action='store_true', help='F11c off: no fold of a label without own article / a stub into '
                    'the one same-key label node (F11b (2) only folds two QIDs that BOTH lack an article)')
    ap.add_argument('--no-member-years', action='store_true', help='F24 off: THANH_VIEN keeps the first-source trang_thai / tu / den; '
                    'TACH_NHOM_SOLO keeps the generic year')
    ap.add_argument('--old-f21b-list-guard', action='store_true', help='QA4 #7 off: the old F21b "listed subject" test (any comma '
                    'list + "and Name", also on appositives)')
    ap.add_argument('--old-p463-status', action='store_true', help='F24d off (audit B): P463 without end keeps "dang"; the solo edge '
                    'year stays a leave year next to a sentence leave year')
    ap.add_argument('--old-f26-names', action='store_true', help='QA4 #9 off: F26 treats any -ian/-ese/-ish/-ic/-i name as a demonym')
    ap.add_argument('--old-f24-status', action='store_true', help='QA4 #8 off: F24 old order (start after the last leave → dang even '
                    'with a past-members infobox only), leave source always "roi_theo_wikidata" unless solo, sentence leave years not '
                    'filtered')
    ap.add_argument('--no-member-years-sentence', action='store_true', help='F24b off (PR 18/12): F24 ignores the tu_nam / den_nam '
                    'read from sentences by step 3 (MEMBER_OF of the collab round); on: start = Wikidata else earliest sentence start, '
                    'sentence leave years join the leave list, nguon_trang_thai marks "cau"')
    ap.add_argument('--label-qid-merge', action='store_true', help='F11c (opt-in, default OFF): also fold a QID label WITHOUT article '
                    'into the one same-key label WITH article, and "division of X" lineage (EMI Music → EMI); off because parent / '
                    'child labels are linked, not merged (V10)')
    ap.add_argument('--no-demonym-guard', action='store_true', help='F26 off: keep evidence where a nationality adjective ("Egyptian '
                    'music") was resolved to a same-name group / artist')
    ap.add_argument('--keep-isolated-expansion', action='store_true', help='F25 off: keep enrichment (mo_rong) nodes of degree 0')
    ap.add_argument('--f24e-wd-years', action='store_true', help='F24e ON (opt-in): THANH_VIEN years missing after F24 / F24b are '
                    'filled from external/wd_members.json (Wikidata P463 / P527 with P580 / P582, all statements aggregated; the end only '
                    'when no statement is open); never replaces a membership.jsonl / sentence / solo year; sanity guards drop a Wikidata '
                    'start before the group formation (P571 / infobox years_active), before birth + 6, after the end or the known leave, '
                    'or earlier than a "joined … <year>" sentence of the person / group page')
    ap.add_argument('--f23-fix', action='store_true', help='F23fix ON (default ON since 19/12; kept for old command lines): the F23 "legacy note" rule drops a whole '
                    'edge only when methods has agent:step3:note AND no provenance item carries a reader batch (lo) or reader quote')
    ap.add_argument('--old-f23-legacy', action='store_true', help='F23fix off: the old F23 legacy rule (any edge with method '
                    'agent:step3:note and no tu_ghi_chu item is dropped whole, also when its evidence is a real reader verdict)')
    ap.add_argument('--f22b-verb-list', default='', help='F22b (opt-in): comma list of relations (COLLABORATED_WITH, PRODUCED, '
                    'WROTE_FOR or "all") whose list_hub evidence is kept when a verb of that relation, with the page subject as agent, '
                    'governs the list (f22b_verb_list)')
    ap.add_argument('--contributor-chain-guard', action='store_true', help='F27 ON (opt-in, default OFF: 20-sample gate not reached, '
                    '1 INSPIRED_BY + 2 PRODUCED edges in pr2): INSPIRED_BY evidence where dst is only the owner in "A\'s work / '
                    'production … on dst\'s song", PRODUCED evidence where dst is only the original artist in "cover of dst\'s song" '
                    'is dropped (G10)')
    ap.add_argument('--freeze', help='MANIFEST.json of a frozen input snapshot (data/intl/freeze_core_v1/MANIFEST.json): every listed '
                    'file is md5-checked before the build and the build stops on a mismatch')
    ap.add_argument('--step3-file', help='read this file instead of <src>/step3_edges.jsonl (e.g. a collect --out with new guards)')
    a = ap.parse_args()
    F = {'F1': not a.keep_structured_only, 'F2': not a.keep_member_group, 'F3': not a.keep_founded_no_sentence,
         'F4': not a.no_weak_p264, 'F5': not a.no_relink_bound_label, 'F7': not a.keep_remix_produced,
         'F8': not a.keep_unfinished_produced, 'F9': not a.keep_loose_dispute, 'F10': not a.keep_loose_solo, 'F11': not a.no_label_alias,
         'F11b': not a.no_label_alias and not a.no_label_alias_ext, 'F12': not a.no_genre_merge, 'F13': not a.no_cross_type,
         'F14': not a.no_label_slot_check, 'F15': not a.no_parent_relink, 'F16': not a.no_recall_queue,
         'F17': a.entity_merge and not a.no_entity_merge, 'F20': not a.keep_step1_group_merge, 'F21': not a.no_member_subject, 'F10b': not a.keep_loose_solo and not a.no_solo_before_ext, 'F18': not a.no_member_relink,
         'F19': not a.no_audit_additions, 'F22': not a.include_list_hub, 'F23': not a.include_note_edges,
         'F21b': not a.no_member_subject and not a.no_f21_vp_split, 'F11c': not a.no_label_alias and not a.no_label_stub_merge,
         'F24': not a.no_member_years, 'F25': not a.keep_isolated_expansion,
         'F24d': not a.no_member_years and not a.old_p463_status,
         'F21b_list2': not a.old_f21b_list_guard, 'F26b': not a.no_demonym_guard and not a.old_f26_names, 'F24c': not a.old_f24_status,
         'F26': not a.no_demonym_guard, 'F24b': not a.no_member_years and not a.no_member_years_sentence,
         'F11c_qid': a.label_qid_merge and not a.no_label_alias and not a.no_label_stub_merge,
         'F27': a.contributor_chain_guard, 'F24e': a.f24e_wd_years and not a.no_member_years,
         'F23fix': F23FIX_DEFAULT_ON and not a.old_f23_legacy or a.f23_fix and not a.old_f23_legacy,
         'F22b': sorted(({'COLLABORATED_WITH', 'PRODUCED', 'WROTE_FOR'} if a.f22b_verb_list.strip().lower() == 'all' else
                         {x.strip() for x in a.f22b_verb_list.split(',') if x.strip()}) if not a.include_list_hub else set())}
    if set(F['F22b']) - set(F22B_VERB):
        sys.exit('build_graph: --f22b-verb-list: unknown relation ' + ', '.join(sorted(set(F['F22b']) - set(F22B_VERB))))
    tag = 'raw' if a.khong_loc else 'loc'
    B = Path(a.src_dir) if a.src_dir else D / tag
    ver = a.version or f'intl_{tag}_v1'
    out = Path(a.out_dir or ROOT / 'data' / 'clean') / ver
    if a.freeze:   # release core_v1: md5 of every frozen input before the build
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import freeze_inputs as FI
        bad = FI.verify(a.freeze)
        if bad:
            sys.exit('build_graph: frozen inputs changed: ' + '; '.join(bad[:10]))
        if Path(a.freeze).resolve().parent != D.resolve():
            print('  CẢNH BÁO: --freeze', a.freeze, 'but INTL_DATA_DIR =', D, '(the build reads D)')

    # --- nodes
    raw_nodes = {}
    for i in (1, 2, 3):
        p = B / f'step{i}_nodes.json'
        if p.exists():
            for n in json.load(open(p, encoding='utf-8')):
                raw_nodes.setdefault(n['qid'], n)
    if not raw_nodes:
        sys.exit(f'no step*_nodes.json in {B}')
    arts = {x['qid']: x for x in (json.load(open(B / 'corpus' / 'artists.json', encoding='utf-8'))
                                   if (B / 'corpus' / 'artists.json').exists() else [])}
    vi, sq_label, sq_p31 = {}, {}, {}
    if Path(a.sqlite).exists():
        db = sqlite3.connect(a.sqlite, timeout=120)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vi_labels'").fetchone():
            vi = {q: l for q, l in db.execute('SELECT qid, label_vi FROM vi_labels') if l}
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='labels'").fetchone():
            sq_label = {q: l for q, l in db.execute('SELECT qid, label FROM labels') if l}
            sq_p31 = {q: set(json.loads(p)) for q, p in db.execute('SELECT qid, p31 FROM labels') if p}
    ov = D / 'vi_label_overrides.json'   # hand-reviewed display labels (guitarist → nghệ sĩ guitar, United Kingdom → Anh, lowercase genres …)
    if ov.exists():
        vi.update({q: x['vi'] for q, x in json.load(open(ov, encoding='utf-8')).items() if x.get('vi')})

    # --- edge sources: steps 1–3 + external supplement (intl/fetch_external.py: LABEL_DISPUTE / LEFT_GROUP_SOLO from pages outside
    # the artist pages, each edge with url + quote). Step number 4 = external in attrs.buoc.
    mp = B / 'step1_merge.json'   # entities merged in step 1 (eponymous group → person) apply to every step
    merge = json.load(open(mp, encoding='utf-8')) if mp.exists() else {}
    ap_ = B / 'step1_alias.json'  # label stub → label QID with the same normalized name (step 1) – same id scheme for every step
    if ap_.exists():
        merge = {**json.load(open(ap_, encoding='utf-8')), **merge}
    if F['F20']:
        # F20 – user decision 17/12 (entity_merge.md §5, §9.3): a person and a same-name group are NEVER merged (Marilyn Manson);
        # step-1 merges group → person are ignored; misattached sentence edges are moved by F21 (sentence subject), not merged
        for k, v in list(merge.items()):
            if (raw_nodes.get(k) or {}).get('type') == 'GROUP' and (raw_nodes.get(v) or {}).get('type') == 'ARTIST':
                del merge[k]
                print('  F20: bỏ gộp nhóm → người của step1_merge:', k, '->', v)
    fstat0, fex0 = collections.Counter(), collections.defaultdict(list)
    sources = [(i, jl(B / f'step{i}_edges{a.step2_suffix}.jsonl' if i == 2 else
                      Path(a.step3_file) if i == 3 and a.step3_file else B / f'step{i}_edges.jsonl')) for i in (1, 2, 3)]
    # F22 / F23 (QA Review 2 – 4.1): hub-list and note-derived step-3 evidence has no 20-sample gate yet → excluded by default. Evidence
    # level: a provenance item marked list_hub / tu_ghi_chu is removed; an edge left without evidence is dropped. A legacy note edge
    # (methods agent:step3:note with no marked item, the hand-made v3b notes) is dropped whole under F23.
    # F23fix (19/12): step3_postprocess.add() appends the method agent:step3:note to an edge that ALREADY has reader evidence on the
    # same (page, sid) – the note provenance is deduplicated away but the method stays – so the old legacy test dropped 85 edges whose
    # only evidence is a real reader verdict (lo d103–d214 + quote). Legacy = no provenance item with a reader batch / quote.
    # F22b (19/12): list_hub evidence of the relations in --f22b-verb-list whose verb governs the list is kept (f22b_select).
    if F['F22'] or F['F23']:
        s3 = []
        f22b_keep = set()
        if F['F22'] and F['F22b']:
            nm = {q: (n.get('name') or sq_label.get(q) or '') for q, n in raw_nodes.items()}
            f22b_keep = f22b_select(dict(sources)[3], lambda q: nm.get(q) or '', set(F['F22b']))

        def hub(e, p):
            return p.get('list_hub') and (e['src'], e['rel'], e['dst'], p.get('page'), p.get('sid')) not in f22b_keep
        for e in dict(sources)[3]:
            pv = e.get('provenance') or []
            keep = [p for p in pv if not (F['F22'] and hub(e, p)) and not (F['F23'] and p.get('tu_ghi_chu'))]
            meth = e.get('methods') or []
            reader = any((p.get('lo') or p.get('quote')) and not p.get('tu_ghi_chu') for p in pv)
            note_stale = F['F23'] and F['F23fix'] and 'agent:step3:note' in meth and not any(p.get('tu_ghi_chu') for p in pv) and reader
            if F['F23'] and 'agent:step3:note' in meth and not any(p.get('tu_ghi_chu') for p in pv) and not note_stale:
                keep = []
            if F['F22'] and (e.get('attrs') or {}).get('list_hub') and not any(not hub(e, p) for p in keep):
                keep = []
            b22 = [p for p in keep if p.get('list_hub')] if f22b_keep else []
            if len(keep) == len(pv) and not note_stale and not b22:
                s3.append(e); continue
            if note_stale:
                fstat0['F23fix_giu_canh_doc_that:' + e['rel']] += 1
            if b22:
                fstat0['F22b_giu_bang_chung:' + e['rel']] += len(b22)
                if not any(not p.get('list_hub') for p in keep):
                    fstat0['F22b_giu_canh:' + e['rel']] += 1
                keep = [{**p, 'f22b': True} if p.get('list_hub') else p for p in keep]
            why = 'F22_list_hub' if any(p.get('list_hub') for p in pv) else 'F23_ghi_chu'
            if not keep:
                fstat0[why + '_bo_canh:' + e['rel']] += 1
                if len(fex0[why]) < 10:
                    fex0[why].append({'src': e['src'], 'rel': e['rel'], 'dst': e['dst'], 'text': (pv[0].get('text') or '')[:200] if pv else None})
                continue
            if len(pv) - len(keep):
                fstat0[why + '_bo_bang_chung'] += len(pv) - len(keep)
            e = {**e, 'provenance': keep, 'methods': [m for m in meth if not (F['F22'] and m == 'agent:step3:list_hub' and not b22)
                                                        and not (F['F23'] and m == 'agent:step3:note')] or ['agent:step3']}
            if (e.get('attrs') or {}).get('list_hub'):
                e['attrs'] = {k: v for k, v in e['attrs'].items() if k != 'list_hub'}
            if b22:
                e['attrs'] = {**e['attrs'], 'f22b': True}
            s3.append(e)
        sources = [(i, s3 if i == 3 else xs) for i, xs in sources]
    X = Path(a.external_dir) if a.external_dir else D / 'external'
    ext_nodes = {}
    if not a.no_external:
        ext = jl(X / 'edges.jsonl')
        for e in ext:
            e['methods'] = ['external']   # detailed source (external:enwiki_member_page …) stays in provenance[].source
            if (e.get('attrs') or {}).get('quote'):
                e['attrs'].setdefault('trich', e['attrs']['quote'][:1000])   # url stays in attrs.url
            for pv in e.get('provenance') or []:
                pv.setdefault('text', pv.get('quote'))
        sources.append((EXT_STEP, ext))
        # QA Review 2 (2.1): this load belongs to the external supplement. When F19 was added it ended up inside the F19 block, so
        # --no-audit-additions also dropped the external person endpoints (Florence Ballard → Motown, Chen → SM Entertainment).
        if (X / 'new_nodes.json').exists():
            ext_nodes = {n['qid']: n for n in json.load(open(X / 'new_nodes.json', encoding='utf-8')) if n.get('name')}
    if F['F19'] and Path(a.audit_file).exists():
        aud = []
        for e in jl(Path(a.audit_file)):
            r = e['rel']
            if r == 'NGUOI_THAN':
                r = 'SPOUSE_OF' if (e.get('attrs') or {}).get('quan_he') == 'vo_chong' else 'RELATIVE_OF'
            e['rel'] = APP_TO_REL.get(r, r)
            e['methods'] = e.get('methods') or ['agent:audit']
            aud.append(e)
        sources.append((AUDIT_STEP, aud))
        if (X / 'new_nodes.json').exists():
            ext_nodes = {n['qid']: n for n in json.load(open(X / 'new_nodes.json', encoding='utf-8')) if n.get('name')}

    fstat, fex = collections.Counter(fstat0), collections.defaultdict(list, fex0)   # filter counts / examples (filters_<ver>.json)
    touched = set()   # raw ids of endpoints of dropped / relinked edges – removed later if they end up isolated (non-core only)

    # F5: country-bound label division linked to an artist of another country → same-name label chosen by LabelResolver
    LR = None
    if F['F5'] or F['F11'] or F['F9'] or F['F14'] or F['F15']:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import fetch_external as FX   # offline parts only (local sqlite / json caches), no API call
        from step1_infobox_structured import label_key as step1_label_key, LABEL_NAME
        _, _, _, _, l2q, lname, _, _ = FX.entity_maps()
        LR = FX.LabelResolver(lname, l2q, step1_label_key, json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8')))
        label_ok = json.load(open(D / 'types' / 'label_ok.json', encoding='utf-8'))
    if F['F5']:
        ib_label = {r['qid']: r.get('label') or {} for r in jl(B / 'corpus' / 'infobox.jsonl')}
        for i, es in sources:
            for e in es:
                if e['rel'] not in TO_LABEL:
                    continue
                s0, q = merge.get(e['src'], e['src']), merge.get(e['dst'], e['dst'])
                bd, ac = LR.bound(q), LR.artist_countries(s0)
                if not bd or not ac or bd & ac:
                    continue
                fstat['F5_xet'] += 1
                srcs = {str(pv.get('source')) for pv in e.get('provenance') or []} | set(e.get('methods') or [])
                link_qs, text = set(), evidence_of(e) or ''
                if 'infobox:label' in srcs:   # the Infobox link title (EMI Records) → its label QID, not the corpus' same-name pick
                    ib = ib_label.get(e['src']) or ib_label.get(s0) or {}
                    link_qs = {l2q[t] for t in ib.get('targets') or [] if t in l2q}
                    text = text or ib.get('text') or ''
                d2, how = LR.resolve(s0, q, text, link_qs)
                if not d2 or d2 == q or q in link_qs or not str(how).startswith('link'):
                    # relink only on a link to ANOTHER same-name label (Infobox 'EMI Records' → Q3629023, 'King Records (USA)');
                    # a link to this very label (Big Beat Records (American record label) for a French act) or a guess by
                    # SIGNED_TO count (P264-only Girls' Generation → EMI Records Japan is right) keeps the edge as it is
                    fstat['F5_giu_' + ('link_chinh_no' if q in link_qs else str(how) if d2 in (None, q) else 'khong_co_link:' + str(how))] += 1
                    continue
                fstat['F5_doi'] += 1
                fstat[f'F5_doi_{how}'] += 1
                fstat[f'F5_doi:{lname.get(q) or q}({q})->{lname.get(d2) or d2}({d2})'] += 1
                if len(fex['F5']) < N_EX:
                    fex['F5'].append({'src': s0, 'rel': e['rel'], 'tu': q, 'tu_ten': lname.get(q), 'sang': d2, 'sang_ten': lname.get(d2),
                                      'cach': how, 'buoc': i, 'methods': e.get('methods')})
                touched.add(q)
                e['dst'] = d2
                e['attrs'] = dict(e.get('attrs') or {}, doi_hang_tu=q)

    # F1: P737 / P162 / wrote_for are not text sections or Infobox → edges sourced only by them dropped; mixed edges stripped of them
    f1_dropped = []
    if F['F1']:
        for n_s, (i, es) in enumerate(sources):
            keep = []
            for e in es:
                ms = set(e.get('methods') or [])
                bad = ms & STRUCT_DROP
                if not bad:
                    keep.append(e)
                    continue
                if ms <= STRUCT_DROP:
                    f1_dropped.append((i, e))
                    touched.update((merge.get(e['src'], e['src']), merge.get(e['dst'], e['dst'])))
                    continue
                fstat['F1_tach_nguon_cau_truc'] += 1
                e['methods'] = sorted(ms - STRUCT_DROP)
                e['provenance'] = [pv for pv in e.get('provenance') or [] if pv.get('source') not in STRUCT_DROP]
                e['attrs'] = {k: v for k, v in (e.get('attrs') or {}).items() if k not in STRUCT_DROP_ATTRS}
                keep.append(e)
            sources[n_s] = (i, keep)

    # endpoints missing from step*_nodes.json (e.g. a label of a LABEL_DISPUTE edge without any SIGNED_TO, dropped as degree 0 by
    # step 1; people / groups found only by the external source) are created instead of silently dropping the edge
    ents = {e['qid']: e for e in jl(B / 'corpus' / 'entities.jsonl')}
    XF = D / 'expand' / 'extra_entities.json'
    extra = {x['qid']: x for x in (json.load(open(XF, encoding='utf-8')) if XF.exists() else [])}
    ext_names = json.load(open(X / 'extra_nodes.json', encoding='utf-8')) if (X / 'extra_nodes.json').exists() else {}
    core = set(arts) | {q for q, e in ents.items() if not e.get('mo_rong')}

    def lookup(q, slot_types):
        for src, tab in (('external', ext_nodes), ('corpus', ents), ('expand', extra)):
            n = tab.get(q)
            if n and n.get('name') and n.get('type') in NODE_TYPE:
                return {'qid': q, 'name': n['name'], 'type': n['type']}, src
        name = (ext_names.get(q) or {}).get('name') or sq_label.get(q)
        if name and len(slot_types) == 1:
            # type only from a single-type relation slot (LEFT_GROUP_SOLO dst = GROUP, LABEL_DISPUTE dst = LABEL …); a person-or-group
            # slot with an unknown type is not guessed
            t = next(iter(slot_types))
            if F['F14'] and t == 'LABEL' and not is_record_label(q, name):
                # F14: the slot alone does not make a LABEL (a management company / film studio as dispute target) – the QID must be a
                # record label (label_ok / P31 Q18127), a stub must pass the strict label-name test; else no node and the edge is dropped
                fstat['F14_bo'] += 1   # lookup runs once per edge of a node never created → one count per dropped edge
                fstat['F14_bo_nut:' + q] += 1
                if len(fex['F14']) < N_EX and all(x['qid'] != q for x in fex['F14']):
                    fex['F14'].append({'qid': q, 'ten': name, 'p31': sorted(sq_p31.get(q) or [])})
                return None, 'F14'
            return {'qid': q, 'name': name, 'type': t}, 'ten_wikidata+vi_tri'
        return None, None

    def is_record_label(q, name):
        if q[:1] == 'Q' and q[1:].isdigit():
            return bool((label_ok.get(q) or {}).get('is_label')) or 'Q18127' in (sq_p31.get(q) or set())
        return bool(LABEL_NAME.search(re.sub(r'\s*\(.*\)$', '', name or '')))

    added = collections.Counter()
    for i, es in sources:
        for e in es:
            if e['rel'] not in SLOT:
                continue
            for q, ts in ((e['src'], SLOT[e['rel']][0]), (e['dst'], SLOT[e['rel']][1])):
                q = merge.get(q, q)
                if q in raw_nodes or not q:
                    continue
                if i == AUDIT_STEP:
                    # audit additions create only the group of a TACH_NHOM_SOLO edge, and only with a QID (name: dst_name / Wikidata label)
                    nm = (e.get('attrs') or {}).get('dst_name') or sq_label.get(q)
                    if e['rel'] == 'LEFT_GROUP_SOLO' and q == merge.get(e['dst'], e['dst']) and q[:1] == 'Q' and q[1:].isdigit() and nm:
                        raw_nodes[q] = {'qid': q, 'name': nm, 'type': 'GROUP', 'mo_rong': q not in core}
                        added['buoc5:GROUP:audit_tach_nhom'] += 1
                    else:
                        fstat['F19_bo_dau_mut_chua_co_nut:' + e['rel']] += 1
                    continue
                n, how = lookup(q, ts)
                if n and n['type'] in ts:
                    n['mo_rong'] = q not in core
                    raw_nodes[q] = n
                    added[f'buoc{i}:{n["type"]}:{how}'] += 1

    # F11: duplicate label nodes (Sony Music Q330629 / Q56760250, Sony BMG / Sony BMG Music Entertainment, Inc., Warner Records /
    # Warner Records Inc.) → one node; same country binding required (EMI Records ≠ EMI Records Japan, King Records US ≠ Japan)
    label_alias = collections.defaultdict(list)

    def desc_countries(q):
        """countries of every leading demonym of the Wikidata description ("former American …", "US record label", "Dutch–American …")"""
        m = FX.DEMONYM_RE.match(LR.descr.get(q) or '')
        return frozenset().union(*[FX.DEMONYM[x.lower()] for x in re.split(r'\s*[-–/]\s*|\s+and\s+', m.group(1))
                                   if x.lower() in FX.DEMONYM]) if m else frozenset()

    def fold_into(q, best, why, ex=None):
        """merge raw node q into best (chains resolved both ways), keep q's name as an alias of best"""
        best = merge.get(best, best)
        if q == best or q not in raw_nodes or best not in raw_nodes:
            return False
        merge[q] = best
        for kk, vv in list(merge.items()):
            if vv == q:
                merge[kk] = best
        label_alias[best] += [raw_nodes[q]['name']] + label_alias.pop(q, [])
        touched.add(best)
        fstat[why] += 1
        if len(fex[why.split(':')[0]]) < N_EX:
            fex[why.split(':')[0]].append({'tu': q, 'tu_ten': raw_nodes[q]['name'], 'sang': best, 'sang_ten': raw_nodes[best]['name'],
                                           **(ex or {})})
        del raw_nodes[q]
        return True
    if F['F11']:
        def dup_key(nm):
            k = re.sub(r'\s*\(.*\)$', '', nm or '').strip().lower()
            for _ in range(3):
                k = LEGAL_SUFFIX.sub('', k).strip()
                k = re.sub(r'^the\s+|\s+(?:music\s+)?entertainment$', '', k).strip()
            return re.sub(r'[^\w ]', '', re.sub(r'\s+', ' ', k)).strip()
        ldeg = collections.Counter()
        for _, es in sources:
            for e in es:
                for q in (e['src'], e['dst']):
                    ldeg[merge.get(q, q)] += 1
        grp = collections.defaultdict(list)
        for q, n in raw_nodes.items():
            if n['type'] == 'LABEL' and q[:1] == 'Q' and dup_key(n['name']):   # QID labels (stubs were aliased by step 1)
                grp[(dup_key(n['name']), LR.bound(q))].append(q)
        for (k, _), qs in grp.items():
            if len(qs) < 2:
                continue
            # two labels that both have their own enwiki article are distinct labels sharing a name (Mushroom Records AU / UK,
            # Modern Records 1945 / 1980); a QID without an article is a Wikidata duplicate (Sony Music Q56760250, EMI Q55965015)
            best = max(qs, key=lambda x: (x in LR.lt_q, ldeg[x], -len(x)))
            for q in qs:
                if q == best:
                    continue
                if q in LR.lt_q and best in LR.lt_q:
                    fstat['F11_giu_hai_bai_rieng'] += 1
                    continue
                dem = [FX.DEMONYM_RE.match(LR.descr.get(x) or '') for x in (q, best)]
                # Embassy: UK budget label ≠ Italian label. F11b compares the COUNTRIES of the demonyms ("US" = "American": Warner
                # Records Q64485314 / Warner Records Inc. were kept apart by the string compare)
                if all(dem) and (not (desc_countries(q) & desc_countries(best)) if F['F11b']
                                 else dem[0].group(1).lower() != dem[1].group(1).lower()):
                    fstat['F11_giu_khac_nuoc'] += 1
                    continue
                merge[q] = best
                for kk, vv in list(merge.items()):
                    if vv == q:
                        merge[kk] = best
                label_alias[best].append(raw_nodes[q]['name'])
                touched.add(best)
                fstat['F11_gop_nut'] += 1
                fstat['F11_canh_doi_dich'] += ldeg[q]
                if len(fex['F11']) < N_EX:
                    fex['F11'].append({'tu': q, 'tu_ten': raw_nodes[q]['name'], 'sang': best, 'sang_ten': raw_nodes[best]['name'],
                                       'so_canh': ldeg[q]})
                del raw_nodes[q]

    ldeg = collections.Counter()   # raw-id degree over every source (after the merges so far)
    for _, es in sources:
        for e in es:
            for q in (e['src'], e['dst']):
                ldeg[merge.get(q, q)] += 1
    is_q = lambda q: q[:1] == 'Q' and q[1:].isdigit()
    YEAR = re.compile(r'\b(1[89]\d\d|20[0-3]\d)\b')

    def years(q):
        ys = [int(y) for y in YEAR.findall((LR.descr.get(q) or '') + ' ' + ' '.join(t for t, v in LR_lt.items() if v['qid'] == q and v['title'] == t))]
        return (min(ys), max(ys)) if ys else None

    def compatible(q, best):
        """two label QIDs may be one label: not both with an own enwiki article; countries of the descriptions agree (a country-bound
        division never folds into a multinational one: EMI Records Japan-type ≠ EMI Records); active years overlap when both are known
        (CBS 1962–1990 ≠ CBS Records (2006))"""
        if q in LR.lt_q and best in LR.lt_q:
            return 'F11b_giu_hai_bai_rieng'
        cq, cb = desc_countries(q), desc_countries(best)
        if (cq and cb and not cq & cb) or (LR.bound(q) and not cb) or (LR.bound(best) and not cq):
            return 'F11b_giu_khac_nuoc'
        yq, yb = years(q), years(best)
        if yq and yb and (yq[1] < yb[0] or yb[1] < yq[0]):
            return 'F11b_giu_khac_thoi_ky'
        return None

    # F11b (rules of reports/intl/verify/entity_merge.md §9.4, audit_edges_s123f §6): two label nodes merge only on lineage or identity
    # evidence, never on a redirect title alone (a redirect often points to the parent / a sibling: Universal Records → UMG, RCA Victor →
    # RCA Records, Koch → MNRK). (1) lineage cached in the Wikidata description of a QID WITHOUT an enwiki article: "imprint of /
    # established by X" with the same label key (name minus Records / legal suffix; equal or a word prefix: RCA ← RCA Records, Dunhill ←
    # Dunhill Records, Inc.), or a rename "rebranding of / renamed from / successor of X" (Warner Records ← Warner Bros. Records), in
    # either direction; (2) same key, NEITHER with an own article (Wikidata duplicates); (3) a stub whose name is a label title that
    # resolves to a label node. Blocked: target is a parent / umbrella (… Group / SE / Holdings, description group / corporation /
    # conglomerate / division / umbrella / distributor / holding), a list / discography page, an artist; both with own articles;
    # countries or active years disagree. Parallel edges collapse in the edge merge.
    is_lab = lambda q: q in raw_nodes and raw_nodes[q]['type'] == 'LABEL'   # a label title may redirect to an artist (Jonas Records)
    PARENT_NAME = re.compile(r'(?i)\b(?:group|se|holdings?|kgaa|conglomerate)\b\.?$|\bgroup\b')
    PARENT_DESC = re.compile(r'(?i)\b(?:group|corporation|conglomerate|umbrella|distributor|holding|parent)\b')

    def is_parent(q):
        nm = (raw_nodes.get(q) or {}).get('name', '')
        own = re.split(r'(?i)\b(?:of|by|owned|for)\b', (LR.descr.get(q) or '').split(';')[0])[0]   # what the item says it IS
        return bool(PARENT_NAME.search(re.sub(r'\s*\(.*\)$', '', nm)) or PARENT_DESC.search(own)
                    or re.match(r'(?i)list of|.*discography', nm))
    if F['F17']:   # reviewed merges first: their keep side wins over the rule-based merges below
        mf = D / 'merge_entities.json'
        for it in (json.load(open(mf, encoding='utf-8')) if mf.exists() else []):
            if it.get('cls') == 1 and F['F13']:
                fstat['F17_gop_bo_qua_da_co_F13'] += 1
                continue
            keep = merge.get(it['raw_keep_id'], it['raw_keep_id'])
            if keep not in raw_nodes:
                fstat['F17_gop_khong_co_nut_giu'] += 1
                continue
            for q in it['raw_merge_ids']:
                if q not in raw_nodes:   # a name: / label: id that is no node (gold endpoints): id map only
                    if merge.get(q, q) != keep:
                        merge[q] = keep
                        fstat['F17_gop_chi_ban_do_id'] += 1
                    continue
                if raw_nodes[q]['type'] != raw_nodes[keep]['type']:
                    fstat['F17_gop_bo_khac_loai'] += 1
                    continue
                if it.get('confidence') != 'high' and raw_nodes[keep]['type'] == 'LABEL' and is_parent(keep):
                    fstat['F17_gop_bo_medium_xung_dot'] += 1
                    continue
                if it.get('confidence') not in ('high', 'medium'):
                    fstat['F17_gop_bo_do_tin_cay'] += 1
                    continue
                fold_into(q, keep, 'F17_gop:' + it['id'] + ':' + it.get('confidence', ''), {'so_canh': ldeg[q]})
    if F['F11b']:
        LR_lt = json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8'))
        key2 = lambda nm: re.sub(r'\s+(?:records?|recordings|record label|record company|label)$', '', dup_key(nm)).strip()
        IMPRINT = re.compile(r'(?i)\b(?:imprint|brand|trademark) of (?:the )?(?P<x>[^;,()]+)|\b(?:established|launched|created) by (?:the )?(?P<y>[^;,()]+)')
        RENAME = re.compile(r'(?i)\b(?:rebrand(?:ing)?|renaming|successor|continuation|new name) (?:of|to|for) (?:the )?(?P<x>[^;,()]+)'
                            r'|\b(?:formerly(?: known as)?|renamed(?: from)?) (?:the )?(?P<y>[^;,()]+)')
        labels_raw = lambda: [q for q, n in raw_nodes.items() if n['type'] == 'LABEL']
        lt_ok = lambda v: bool(v and v.get('qid') and (label_ok.get(v['qid']) or {}).get('is_label'))   # not a list page / no QID
        by_name = collections.defaultdict(set)
        for q in labels_raw():
            by_name[raw_nodes[q]['name'].lower()].add(q)
            by_name[re.sub(r'\s*\(.*\)$', '', raw_nodes[q]['name']).lower()].add(q)

        def resolve_title(t):
            """a node NAMED t first (the old name keeps its own item: "Warner Bros. Records"), else the label title → QID"""
            t = re.split(r'\s+(?:in effect|since|from|until|effective|in \d{4})\b', t.strip())[0]   # "X in effect since May 2019"
            t = LEGAL_SUFFIX.sub('', t.strip()).strip().rstrip('.')
            for c in (t, t + '.'):
                hit = {merge.get(x, x) for x in by_name.get(c.lower(), set())}
                if len(hit) == 1:
                    return next(iter(hit))
            for c in (t, t + '.', t + ' Records'):
                v = LR_lt.get(c)
                if lt_ok(v) and is_lab(merge.get(v['qid'], v['qid'])):
                    return merge.get(v['qid'], v['qid'])
            return None

        def try_merge(q, tgt, why, need_key):
            q, tgt = merge.get(q, q), merge.get(tgt, tgt)
            if not tgt or q == tgt or not is_lab(q) or not is_lab(tgt):
                return
            if is_parent(tgt):
                fstat['F11b_giu_dich_la_cong_ty_me'] += 1
                return
            kq, kt = key2(raw_nodes[q]['name']), key2(raw_nodes[tgt]['name'])
            if need_key and not (kq and (kq == kt or kt.startswith(kq + ' ') or kq.startswith(kt + ' '))):
                fstat['F11b_giu_khac_khoa'] += 1
                return
            bad = compatible(q, tgt)
            if bad:
                fstat[bad] += 1
                return
            fold_into(q, tgt, why, {'so_canh': ldeg[q], 'mo_ta': LR.descr.get(q)})
        # (1) lineage in the description
        folded = collections.defaultdict(list)   # descriptions of QIDs already folded into a node still carry lineage (Warner Records
        for k_, v_ in merge.items():               # Q64485314 "rebranding of Warner Bros. Records", folded by F11 into Warner Records Inc.)
            if is_q(k_):
                folded[v_].append(k_)
        for q in sorted(labels_raw()):
            if not is_q(q) or q not in raw_nodes:
                continue
            d = ' ; '.join(LR.descr.get(x) or '' for x in [q] + folded.get(q, []))
            for m in RENAME.finditer(d):   # q renamed from X: the old-name item (no article) folds into q, or q (no article) into X
                x = resolve_title(m.group('x') or m.group('y'))
                if x and x != merge.get(q, q):
                    if x not in LR.lt_q:
                        try_merge(x, q, 'F11b_gop_doi_ten', False)
                    elif q not in LR.lt_q:
                        try_merge(q, x, 'F11b_gop_doi_ten', False)
            if q in LR.lt_q or q not in raw_nodes:
                continue
            for m in IMPRINT.finditer(d):   # an imprint item of the same name → the label (an imprint of ANOTHER key stays: Gordy / Motown)
                x = resolve_title(m.group('x') or m.group('y'))
                if x:
                    try_merge(q, x, 'F11b_gop_dong_doi', True)
        # (2) same key, neither QID with an own article (Wikidata duplicates)
        grp = collections.defaultdict(list)
        for q in labels_raw():
            k = key2(raw_nodes[q]['name'])
            if k and is_q(q) and q not in LR.lt_q:
                grp[k].append(q)
        for k, qs in grp.items():
            if len(qs) >= 2:
                best = max(qs, key=lambda x: (ldeg[x], -len(x)))
                for q in qs:
                    if q != best:
                        try_merge(q, best, 'F11b_gop_cung_khoa_khong_bai', True)
        # (3) identity by QID: a stub whose name is a label title resolving to a label node folds into it; stubs whose titles resolve to
        # the SAME record-label QID that is no node are one label (Phonogram Inc. / Phonogram Records). Never by key alone.
        same_q = collections.defaultdict(list)
        for q in labels_raw():
            if not is_q(q) and q in raw_nodes:
                v = LR_lt.get(raw_nodes[q]['name'])
                if lt_ok(v) and is_lab(merge.get(v['qid'], v['qid'])):
                    try_merge(q, v['qid'], 'F11b_gop_stub_theo_tieu_de', False)
                elif v and v.get('qid') and ({'Q18127', 'Q2442401'} & set((label_ok.get(v['qid']) or {}).get('p31') or sq_p31.get(v['qid']) or [])):
                    # the shared QID must be a record label / record company (Vice Recordings → Vice Media is a media business: no)
                    same_q[v['qid']].append(q)
        for tq, qs in same_q.items():
            best = max(qs, key=lambda x: (ldeg[x], -len(x)))
            for q in qs:
                if q != best and q in raw_nodes:
                    fold_into(q, best, 'F11b_gop_stub_cung_qid', {'so_canh': ldeg[q], 'qid': tq})
        # F11c (final fix 17/12, general): a label node with no identity of its own – a QID WITHOUT an enwiki article, or a stub (no
        # QID) – folds into THE label node of the same key (name minus legal suffix / Records / a "(…)" qualifier) when that key has
        # exactly one node with an own article (QID) / exactly one QID node (stub). F11b (2) only folded two QIDs that BOTH lack an
        # article, so "Vogue" (French label, no article) ≠ "Vogue Records" and the stub "Upsetter Records (Jamaican record label)"
        # ≠ Upsetter Records stayed apart. Guards (try_merge): never into a parent / umbrella; countries (demonyms of the
        # description, and of a stub's qualifier) and active years must agree; a country-bound division stays (EMI Records Japan);
        # two nodes that both have an own article never merge (Mushroom Records AU / CA, Modern Records, Love Records).
        if F['F11c']:
            # lineage "division / subsidiary of X" (F11b (1) reads only imprint / brand / established by) for a QID without an article
            # whose key extends X's key (EMI Music "corporate music division of EMI, Ltd." → EMI); key-prefix + country / year guards
            for q in (sorted(labels_raw()) if F['F11c_qid'] else []):   # opt-in: parent / child stay apart (V10)
                if is_q(q) and q not in LR.lt_q and q in raw_nodes:
                    m = re.search(r'(?i)\b(?:division|subsidiary) of (?:the )?([^;,()]+)', LR.descr.get(q) or '')
                    x = resolve_title(m.group(1)) if m else None
                    if x and x != q and x in raw_nodes:
                        extra = key2(raw_nodes[q]['name'])[len(key2(raw_nodes[x]['name'])):].split()
                        if not all(w in ('music', 'entertainment', 'records', 'recordings', 'company', 'label') for w in extra):
                            fstat['F11c_giu_bo_phan_rieng'] += 1   # a genre / imprint division is its own label (Philips Classics)
                            continue
                        try_merge(q, x, 'F11c_gop_bo_phan', True)
            by_key = collections.defaultdict(set)
            for q in labels_raw():
                k = key2(raw_nodes[q]['name'])
                if k:
                    by_key[k].add(q)
            for k, qs in sorted(by_key.items()):
                qs = {merge.get(x, x) for x in qs} & set(raw_nodes)
                if len(qs) < 2:
                    continue
                arts_lab = sorted(x for x in qs if is_q(x) and x in LR.lt_q)
                qids = sorted(x for x in qs if is_q(x))
                for q in sorted(qs):
                    if is_q(q) and q not in LR.lt_q and len(arts_lab) == 1 and F['F11c_qid']:
                        dq = LR.descr.get(q) or ''
                        own = re.search(r'(?i)\b(?:imprint|division|subsidiary|branch|brand) of (?:the )?([^;,()]+)', dq)
                        if dq and not FX.DEMONYM_RE.match(dq) and re.match(r'(?:former |defunct )?[A-Z][a-z]+', dq):
                            fstat['F11c_giu_nuoc_khong_ro'] += 1   # "South African record label": a country the table cannot read
                            continue
                        if own and key2(own.group(1)) and not (key2(own.group(1)).startswith(k) or k.startswith(key2(own.group(1)))):
                            fstat['F11c_giu_thuoc_chu_khac'] += 1   # imprint of ANOTHER company (… of Universal Music Group)
                            continue
                        try_merge(q, arts_lab[0], 'F11c_gop_khong_bai_vao_bai', True)
                    elif not is_q(q) and q in raw_nodes:
                        tgt = arts_lab[0] if len(arts_lab) == 1 else (qids[0] if len(qids) == 1 else None)
                        if not tgt:
                            fstat['F11c_giu_stub_nhieu_dich'] += 1
                            continue
                        qual = re.search(r'\(([^)]*)\)\s*$', raw_nodes[q]['name'])
                        m = FX.DEMONYM_RE.match(qual.group(1)) if qual else None
                        sc = frozenset().union(*[FX.DEMONYM[x.lower()] for x in re.split(r'\s*[-–/]\s*|\s+and\s+', m.group(1))
                                                 if x.lower() in FX.DEMONYM]) if m else frozenset()
                        nb = re.sub(r'\s*\(.*\)$', '', raw_nodes[q]['name']).strip().lower()
                        tb = re.sub(r'\s*\(.*\)$', '', raw_nodes[tgt]['name']).strip().lower()
                        if nb not in (tb, tb + ' records', re.sub(r'\s+records$', '', tb)):
                            fstat['F11c_giu_stub_ten_khac'] += 1   # only "Records" / a "(…)" qualifier may differ (Universal Music s.r.o.
                            continue                               # is a national company, not Universal Music)
                        if sc and desc_countries(tgt) and not (sc & desc_countries(tgt)):
                            fstat['F11c_giu_stub_khac_nuoc'] += 1
                            continue
                        try_merge(q, tgt, 'F11c_gop_stub_vao_qid', True)

    # F12: genre duplicates – spelling variants (honky tonk / honky-tonk, avant-garde / avant-garde music: same key without spaces,
    # hyphens and a trailing "music") and enwiki redirects (traditional heavy metal → Heavy metal music): the redirects table of
    # enwiki_intl.sqlite and the title → (QID, canonical title) cache of expand_entities (opened read-only). The kept node is a music
    # genre by genre_ok / P31 Q188451 (honky tonk, not the bar honky-tonk; avant-garde music, not the art movement).
    gq = {}   # raw genre id → QID (HAS_GENRE provenance)
    for _, es in sources:
        for e in es:
            if e['rel'] == 'HAS_GENRE':
                for pv in e.get('provenance') or []:
                    if pv.get('qid'):
                        gq.setdefault(merge.get(e['dst'], e['dst']), pv['qid'])
    genre_ok = json.load(open(D / 'types' / 'genre_ok.json', encoding='utf-8')) if (D / 'types' / 'genre_ok.json').exists() else {}
    is_genre_q = lambda q: bool((genre_ok.get(q) or {}).get('is_music_genre')) or 'Q188451' in (sq_p31.get(q) or set())
    if F['F12']:
        G = [g for g, n in raw_nodes.items() if n['type'] == 'GENRE']
        gkey = lambda nm: re.sub(r'music$', '', re.sub(r'[^a-z0-9]', '', (nm or '').lower())) or re.sub(r'[^a-z0-9]', '', (nm or '').lower())
        grp = collections.defaultdict(list)
        for g in G:
            grp[gkey(raw_nodes[g]['name'])].append(g)
        for k, gs in grp.items():
            if len(gs) < 2:
                continue
            best = max(gs, key=lambda g: (is_genre_q(gq.get(g, '')), ldeg[g], -len(g)))
            for g in gs:
                if g != best:
                    fold_into(g, best, 'F12_gop_bien_the_chinh_ta', {'so_canh': ldeg[g]})
        t2q = {}
        try:
            if not a.genre_redirect_merge:   # entity_merge.md §9.5: a subgenre redirecting to a broader genre is not a duplicate
                raise StopIteration
            xdb = sqlite3.connect(f'file:{D / "expand" / "cache.sqlite"}?mode=ro', uri=True, timeout=60)
            names = {raw_nodes[g]['name'] for g in raw_nodes if raw_nodes[g]['type'] == 'GENRE'}
            for nm in names:
                for t in {nm, nm[:1].upper() + nm[1:]}:
                    r = xdb.execute('SELECT qid, canon FROM t2q WHERE title = ?', (t,)).fetchone()
                    if r and r[0]:
                        t2q.setdefault(nm, r)
            xdb.close()
        except StopIteration:
            pass
        except sqlite3.Error as ex:
            fstat['F12_khong_doc_duoc_cache:' + type(ex).__name__] += 1
        if a.genre_redirect_merge and Path(a.sqlite).exists():
            rdb = sqlite3.connect(f'file:{a.sqlite}?mode=ro', uri=True, timeout=120)
            for nm in {raw_nodes[g]['name'] for g in raw_nodes if raw_nodes[g]['type'] == 'GENRE'}:
                for t in {nm, nm[:1].upper() + nm[1:]}:
                    r = rdb.execute('SELECT qid FROM redirects WHERE from_title = ?', (t,)).fetchone()
                    if r and r[0] and nm not in t2q:
                        t2q[nm] = (r[0], None)
        by_q = collections.defaultdict(set)
        by_n = collections.defaultdict(set)
        for g, n in raw_nodes.items():
            if n['type'] == 'GENRE':
                if gq.get(g):
                    by_q[gq[g]].add(g)
                by_n[n['name'].lower()].add(g)
        for g in sorted(g for g, n in raw_nodes.items() if n['type'] == 'GENRE'):
            if g not in raw_nodes:
                continue
            r = t2q.get(raw_nodes[g]['name'])
            if not r or r[0] == gq.get(g):
                continue   # the title is this genre itself
            tq, canon = r
            if canon and canon.lower() == raw_nodes[g]['name'].lower():
                continue   # an article of its own (not a redirect) under another QID: not merged
            cand = {merge.get(x, x) for x in by_q.get(tq, set()) | (by_n.get(canon.lower(), set()) if canon else set())} - {g}
            cand = {x for x in cand if x in raw_nodes and raw_nodes[x]['type'] == 'GENRE'}
            if len(cand) == 1 and is_genre_q(tq):
                fold_into(g, next(iter(cand)), 'F12_gop_chuyen_huong', {'so_canh': ldeg[g], 'qid_dich': tq, 'tieu_de_dich': canon})
            elif cand:
                fstat['F12_giu_dich_khong_ro'] += 1

    # F13: one QID as both a LABEL node and a GENRE node (Q42201 "Indie music" LABEL vs genre:independent music) → one type: P31 /
    # genre_ok / label_ok first (music genre Q188451 vs record label Q18127), else the type with more edges. The losing node is folded
    # into the winner and its edges in a slot of the other type (SIGNED_TO → a genre) are dropped in the edge merge.
    xtype = set()
    if F['F13']:
        g_of_q = collections.defaultdict(set)
        for g, q in gq.items():
            if g in raw_nodes and raw_nodes[g]['type'] == 'GENRE':
                g_of_q[q].add(g)
        for q in [q for q, n in raw_nodes.items() if n['type'] == 'LABEL' and q in g_of_q]:
            gs = sorted(g_of_q[q])
            p31 = sq_p31.get(q) or set((label_ok.get(q) or {}).get('p31') or [])
            isg, isl = is_genre_q(q), 'Q18127' in p31 and not is_genre_q(q)
            win = 'GENRE' if isg else 'LABEL' if isl else ('GENRE' if sum(ldeg[g] for g in gs) >= ldeg[q] else 'LABEL')
            fstat[f'F13_mot_qid_hai_loai:{q}->{win}'] += 1
            if win == 'GENRE':
                xtype.add(gs[0])
                fold_into(q, gs[0], 'F13_gop_sang_the_loai', {'so_canh': ldeg[q], 'p31': sorted(p31)})
            else:
                xtype.add(q)
                for g in gs:
                    fold_into(g, q, 'F13_gop_sang_hang', {'so_canh': ldeg[g], 'p31': sorted(p31)})

    # F17: reviewed entity merges (data/intl/merge_entities.json, entity_merge.md: high always, medium only when the target passes the
    # F11b guards – same type, not a parent / list / artist) and edge re-attachments (data/intl/edge_reattach.json: move / merge into
    # existing / split provenance / drop; "review" actions are never applied automatically).
    if F['F17']:
        raw_t = lambda q: q[3:] if q.startswith('en:') else q
        rf = D / 'edge_reattach.json'
        acts = json.load(open(rf, encoding='utf-8')) if rf.exists() else []
        for x in acts:
            if x['action'] == 'review':
                fstat['F17_gan_lai_chi_xem_xet'] += 1
                continue
            rs, rd, rr = x['raw_edge']['src'], x['raw_edge']['dst'], x['raw_edge']['rel_goc']
            hit = 0
            for n_s, (i, es) in enumerate(sources):
                extra = []
                keep_es = []
                for e in es:
                    if e['rel'] != rr or merge.get(e['src'], e['src']) != rs or merge.get(e['dst'], e['dst']) != rd:
                        keep_es.append(e)
                        continue
                    hit += 1
                    if x['action'] == 'drop':
                        touched.update((rs, rd))
                        continue
                    ne = x['new_edge']
                    if x['action'] == 'split_provenance':
                        t0 = ne.get('provenance_text') or ''
                        mv = [pv for pv in e.get('provenance') or [] if t0 and t0 in (pv.get('text') or pv.get('quote') or '')]
                        rest = [pv for pv in e.get('provenance') or [] if pv not in mv]
                        if mv:
                            extra.append({**e, 'src': raw_t(ne['src']), 'dst': raw_t(ne['dst']), 'provenance': mv,
                                          'attrs': {**(e.get('attrs') or {}), 'quote': t0, 'gan_lai': x['id']}})
                        if rest:
                            keep_es.append({**e, 'provenance': rest})
                        continue
                    keep_es.append({**e, 'src': raw_t(ne['src']), 'dst': raw_t(ne['dst']), 'attrs': {**(e.get('attrs') or {}), 'gan_lai': x['id']}})
                    touched.update((rs, rd))
                sources[n_s] = (i, keep_es + extra)
            fstat[f'F17_gan_lai_{x["action"]}' if hit else 'F17_gan_lai_khong_thay_canh'] += 1
            if hit and len(fex['F17_gan_lai']) < N_EX:
                fex['F17_gan_lai'].append({'id': x['id'], 'action': x['action'], 'canh': x.get('edge_names'), 'so_canh_nguon': hit})

    # F21 (entity_merge.md §9.3, general for every group): a person and a group stay separate nodes; a sentence edge goes to whoever
    # the sentence is about. (A) src = group G, evidence sentence on G's page, and the clause naming dst has as subject a member / the
    # eponymous person of G (full name, unique surname, "<surname>'s", or he / she / his / her when G has exactly one eponymous person)
    # → the evidence moves to that person ("Manson's other influences include The Beatles" on the Marilyn Manson band page).
    # (B) src = person P, evidence on the page of a group G that P belongs to / names, P not named in the clause, and the clause is
    # about the band ("the band / the group / they" as subject, or "… influenced the band") → the evidence moves to G (Jack White →
    # AC/DC on the White Stripes page). Mixed evidence is split per sentence; an edge left without evidence disappears; duplicates
    # collapse in the edge merge. Moves are written to <out>/f21_moved_<ver>.jsonl for checking.
    f21_moved = []
    if F['F21']:
        bare = lambda nm: re.sub(r'\s*\(.*\)$', '', nm or '').strip()
        mem = collections.defaultdict(set)
        for _, es in sources:
            for e in es:
                if e['rel'] == 'MEMBER_OF':
                    mem[merge.get(e['dst'], e['dst'])].add(merge.get(e['src'], e['src']))
        pers_by_name = collections.defaultdict(set)
        for q, n in raw_nodes.items():
            if n['type'] == 'ARTIST' and len(bare(n['name']).split()) >= 1:
                pers_by_name[bare(n['name']).lower()].add(q)
        epon = collections.defaultdict(set)   # person whose full name is the group's name or a word span of it
        for g, n in raw_nodes.items():
            if n['type'] != 'GROUP':
                continue
            w = re.findall(r"[\w.'&-]+", bare(n['name']))
            for i0 in range(len(w)):
                for j0 in range(i0 + 1, len(w) + 1):
                    if j0 - i0 >= 2 or (len(w) == 1):
                        epon[g] |= pers_by_name.get(' '.join(w[i0:j0]).lower(), set())
        LEAD = re.compile(r'(?i)^(?:(?:in|by|during|after|before|on|at|as|since|from|following|like|unlike|according to|while|when|although)\b[^,;]{0,90},\s*'
                          r'|(?:however|also|additionally|later|musically|lyrically|vocally|stylistically|meanwhile|furthermore|moreover)\b,?\s*)+')
        BAND_SUBJ = re.compile(r"(?i)^(?:the (?:band|group|duo|trio|quartet|quintet)(?:'s)?|they|their)\b")
        BAND_OBJ = re.compile(r'(?i)\b(?:influenc\w*|inspir\w*)\s+(?:the (?:band|group)|them)\b')

        def name_alts(q):
            b = bare(raw_nodes.get(q, {}).get('name'))
            return [b] + ([b.split()[-1]] if len(b.split()) >= 2 and len(b.split()[-1]) >= 4 else [])

        def clause_of(t, dq):
            parts = re.split(r';|(?<=[.!?])\s+', t)
            dn = [x for x in name_alts(dq) if x]
            for c in parts:
                if any(re.search(r'(?<!\w)' + re.escape(x) + r'(?!\w)', c) for x in dn):
                    return c.strip()
            return t.strip()

        PERSONAL = re.compile(r"(?i)\b(?:his|her)\s+(?:own\s+)?(?:\w+\s+){0,2}?(?:influences?|idols?|heroes|hero|inspirations?|songwriting|"
                              r"playing|singing|vocals?|guitar\w*|style|technique)\b|^\s*as a (?:guitarist|singer|vocalist|drummer|bassist|"
                              r"songwriter|keyboardist|lyricist|frontman|frontwoman|producer|child|teenager|youth)\b")
        BAND_REF = re.compile(r"(?i)\b(?:the band|the group|band members|bandmates|the other members|the rest of the band|they|them|"
                              r"their|we|our|us)\b|\b(?:the|its|this|that)\s+(?:new\s+|change\s+of\s+|band's\s+)?(?:sound|album|record|follow-up)\b")

        def about_band(c, g):
            """the member speaks, but about the band ("Rose has stated that the band was influenced by …", "Valo has cited X as HIM's
            biggest inspiration", "Lifeson and Lee …"): such evidence stays with the group unless a personal marker says it is theirs"""
            if PERSONAL.search(c):
                return False
            gb = re.sub(r'(?i)^the\s+', '', bare(raw_nodes[g]['name']))
            return bool(BAND_REF.search(c) or (gb and re.search(r'(?<!\w)' + re.escape(gb) + r"(?:'s?)?(?!\w)", c)))

        # F21b: a clause may coordinate two predicates under ONE subject ("Quorthon described Bathory's early sound as a mixture of
        # Black Sabbath …, and was also influenced by the Exploited, Sex Pistols …"). The band mention of the first predicate says
        # nothing about the second: "about the band" is judged on the predicate that names dst; the subject stays the clause head.
        # A split point is ", and / but" followed directly by a verb or auxiliary (no subject of its own).
        VP_SPLIT = re.compile(r",?\s+(?:and|but)\s+(?=(?:(?:also|later|then|subsequently|further|even|has|have|had|was|were|is|been|"
                              r"would)\s+)*(?:was|were|has|had|is|cited|named|listed|credited|counted|described|called|said|stated|"
                              r"influenced|inspired|drew|took|admired|grew|became|acknowledged|praised|claimed|considered|felt|"
                              r"mentioned|referred|noted|added|explained|revealed)\b)")

        def pred_of(c, dq):
            parts = VP_SPLIT.split(c)
            if len(parts) < 2:
                return c
            dn = [x for x in name_alts(dq) if x]
            for p_ in parts:
                if any(re.search(r'(?<!\w)' + re.escape(x) + r'(?!\w)', p_) for x in dn):
                    return p_
            return c

        _NM = r"[A-Z][\w.'-]*(?:\s+[A-Z][\w.'-]*){0,2}"
        LISTED_SUBJ = re.compile(_NM + r"(?:,\s*" + _NM + r")+,?\s+(?:and|&)\s+" + _NM +
                                 r"\s+(?:were|are|have|had|all|both|each|later|then|also|became|formed|went|would|had)\b")

        def subject_person(c, g, cp=None):
            c0 = LEAD.sub('', c)
            if F['F21b_list2']:   # QA4 #7: ≥ 3 capitalised names DIRECTLY before the verb, only on a real predicate split, never
                # with a personal marker ("Valo, the band's vocalist, has cited X and Y as his influences" is one person)
                listed = cp is not None and cp != c and bool(LISTED_SUBJ.match(c0[:160])) and not PERSONAL.search(c)
            else:
                listed = cp is not None and bool(re.match(r"[\w.' -]{2,30}(?:,\s*[\w.' -]{2,30})+,?\s+(?:and|&)\s+[A-Z]", c0[:120]))
            if about_band(cp if cp is not None else c, g) or re.match(r"(?i)[\w.' -]{2,40}?\s+(?:and|&)\s+[A-Z]", c0[:80]) and not PERSONAL.search(c) \
                    or listed:
                # F21b: a listed subject "Holder, Lea, Hill and Powell were …" is several members, not one person
                return None, None
            cands = mem.get(g, set()) | epon.get(g, set())
            hits = set()
            for p_ in cands:
                b = bare(raw_nodes.get(p_, {}).get('name'))
                alts = [b] + ([b.split()[-1]] if len(b.split()) >= 2 and len(b.split()[-1]) >= 4 else [])
                for x in alts:
                    if x and re.match(r'(?i)' + re.escape(x) + r"(?:'s?)?(?!\w)", c0):
                        if x != b and sum(1 for o in cands if bare(raw_nodes.get(o, {}).get('name')).split()[-1:] == [x]) > 1:
                            continue   # a surname shared by two members (Ray / Dave Davies) is not resolved
                        hits.add(p_)
            if len(hits) == 1:
                return next(iter(hits)), 'ten'
            if not hits and re.match(r'(?i)(?:he|she|his|her)\b', c0) and len(epon.get(g, set())) == 1:
                return next(iter(epon[g])), 'dai_tu'
            return None, None
        MOVE = {'INSPIRED_BY', 'WROTE_FOR', 'PRODUCED'}
        for n_s, (i, es) in enumerate(sources):
            if i not in TEXT_STEPS:
                continue
            out_es = []
            for e in es:
                s0, d0 = merge.get(e['src'], e['src']), merge.get(e['dst'], e['dst'])
                if e['rel'] not in MOVE or s0 not in raw_nodes:
                    out_es.append(e); continue
                moves = collections.defaultdict(list)   # new src → provenance entries
                rest = []
                for pv in e.get('provenance') or []:
                    t, pg = pv.get('text'), merge.get(pv.get('page'), pv.get('page'))
                    tgt = None
                    if t and pg in raw_nodes and pg != s0:
                        c = clause_of(t, d0)
                        if raw_nodes[s0]['type'] == 'GROUP' and pg == s0:
                            pass
                        elif raw_nodes[s0]['type'] == 'ARTIST' and raw_nodes[pg]['type'] == 'GROUP' and \
                                (s0 in mem.get(pg, set()) | epon.get(pg, set())) and pg != d0 and \
                                not any(x and re.search(r'(?<!\w)' + re.escape(x) + r'(?!\w)', c) for x in name_alts(s0)) and \
                                (BAND_SUBJ.match(LEAD.sub('', c)) or BAND_OBJ.search(c)):
                            tgt, how = pg, 'nhom'
                    if t and raw_nodes[s0]['type'] == 'GROUP' and pg == s0:
                        c_ = clause_of(t, d0)
                        cp_ = pred_of(c_, d0) if F['F21b'] else None
                        tp, how = subject_person(c_, s0, cp_)
                        if tp and tp != d0 and cp_ is not None and cp_ != c_ and about_band(c_, s0):
                            how = 'ten_vi_ngu'   # moved only because of the predicate split (F21b), counted apart
                        if tp and tp != d0:
                            tgt = tp
                    if tgt:
                        moves[(tgt, how)].append(pv)
                    else:
                        rest.append(pv)
                if not moves:
                    out_es.append(e); continue
                for (tgt, how), pvs in moves.items():
                    ne = {**e, 'src': tgt, 'provenance': pvs, 'attrs': {**(e.get('attrs') or {}), 'quote': pvs[0].get('quote') or pvs[0].get('text'),
                                                                       'chuyen_theo_chu_ngu': {'tu': s0, 'cach': how}}}
                    out_es.append(ne)
                    fstat[f'F21_chuyen:{raw_nodes[s0]["type"]}->{raw_nodes[tgt]["type"]}:{how}'] += 1
                    fstat['F21_chuyen_bang_chung'] += len(pvs)
                    f21_moved.append({'src_cu': s0, 'src_cu_ten': raw_nodes[s0]['name'], 'src_moi': tgt, 'src_moi_ten': raw_nodes[tgt]['name'],
                                      'rel': e['rel'], 'dst': d0, 'dst_ten': (raw_nodes.get(d0) or {}).get('name'), 'cach': how, 'buoc': i,
                                      'cau': [pv.get('text') for pv in pvs]})
                    touched.update((s0, tgt))
                if rest:
                    out_es.append({**e, 'provenance': rest})
                    fstat['F21_tach_bang_chung'] += 1
                else:
                    fstat['F21_canh_cu_het_bang_chung'] += 1
            sources[n_s] = (i, out_es)

    # F15: a dispute / signing linked to a parent group (Warner Music Group, Universal Music Group, Sony Music) whose evidence sentence
    # names a specific label of that group that is a node (Avenged Sevenfold "sued by Warner Bros." → Warner Bros. Records) is relinked
    # to that label. Parent = a label named as "subsidiary / division / imprint / owned by / part of" in another label's description,
    # or a "… Group / … Entertainment / … corporation / conglomerate". The label must belong to the parent (its description names the
    # parent, or it shares the parent's first name word), the sentence must not name the parent itself, and exactly one such label.
    if F['F15']:
        lab = [q for q, n in raw_nodes.items() if n['type'] == 'LABEL']
        names_of = collections.defaultdict(set)
        for q in lab:
            names_of[q].add(raw_nodes[q]['name'])
        for t, v in json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8')).items():
            qq = merge.get(v['qid'], v['qid'])
            if qq in raw_nodes and raw_nodes[qq]['type'] == 'LABEL':
                names_of[qq].add(t)
        for kk, vv in merge.items():
            if vv in raw_nodes and raw_nodes[vv]['type'] == 'LABEL' and kk in LR.names:
                names_of[vv] |= LR.names[kk]
        PARENT_OF = re.compile(r'(?i)\b(?:subsidiary|division|imprint|label|unit|arm|part) of (?:the )?([^;,()]+)|\bowned by (?:the )?([^;,()]+)')
        parent_named = collections.Counter()
        name_to_q = collections.defaultdict(set)
        for q in lab:
            for nm in names_of[q]:
                name_to_q[re.sub(r'\s*\(.*\)$', '', nm).lower()].add(q)
        for q in lab:
            for m in PARENT_OF.finditer(LR.descr.get(q) or ''):
                hit = name_to_q.get((m.group(1) or m.group(2)).strip().lower(), set())
                if len(hit) == 1:
                    parent_named[next(iter(hit))] += 1
        parents = {q for q in lab if parent_named[q] >= 1 and
                   (any(re.search(r'(?i)\b(?:group|entertainment|holdings|corporation)\b', x) for x in names_of[q])
                    or re.search(r'(?i)\b(?:conglomerate|corporation|holding)\b', LR.descr.get(q) or ''))}

        def name_rx(nm):
            b = re.sub(r'\s*\(.*\)$', '', nm).strip()
            core = re.sub(r'(?i)\s+(?:records?|recordings)$', '', b)   # "Records" optional: "sued by Warner Bros."
            alts = sorted({re.escape(x) for x in (b, core) if len(x) >= 3}, key=len, reverse=True)
            return re.compile(r'(?<![\w&])(?:' + '|'.join(alts) + r')(?![\w&])') if alts else None
        rx_of = {q: [r for r in map(name_rx, names_of[q]) if r] for q in lab}
        first = lambda nm: (re.sub(r'(?i)^the\s+', '', nm).split() or [''])[0].lower()
        for i, es in sources:
            for e in es:
                if e['rel'] not in ('LABEL_DISPUTE', 'SIGNED_TO'):
                    continue
                p = merge.get(e['dst'], e['dst'])
                if p not in parents:
                    continue
                txts = [t for _, t, _ in texts_of(e, i)]
                if not txts:
                    continue
                pn = {first(x) for x in names_of[p]}
                ok = True
                cands = set()
                for t in txts:
                    if any(r.search(t) for r in rx_of[p]):
                        ok = False; break   # the sentence names the parent: the parent stays
                    for c in lab:
                        hits = [m.group(0).lower() for r in rx_of[c] for m in r.finditer(t)]
                        # the label must be named by more than the parent's own first word ("Sony" is Sony Music, not Sony Records)
                        if c == p or c in parents or not [h for h in hits if h.rstrip('.') not in pn]:
                            continue
                        dsc = LR.descr.get(c) or ''
                        belongs = any(re.search(r'(?i)(?<!\w)' + re.escape(re.sub(r'\s*\(.*\)$', '', x)) + r'(?!\w)', dsc) for x in names_of[p]) \
                            or bool({first(x) for x in names_of[c]} & pn)
                        if belongs:
                            cands.add(c)
                # longest-name label wins over a label whose name it contains (Warner Bros. Records vs "Warner Bros.")
                cands = {c for c in cands if not any(c != d and any(r.search(raw_nodes[d]['name']) for r in rx_of[c]) and
                                                     len(raw_nodes[d]['name']) > len(raw_nodes[c]['name']) for d in cands)}
                if not ok:
                    fstat['F15_giu_cau_neu_cong_ty_me'] += 1
                    continue
                if len(cands) != 1:
                    fstat['F15_giu_khong_co_hang_con' if not cands else 'F15_giu_nhieu_hang_con'] += 1
                    continue
                c = next(iter(cands))
                fstat['F15_doi'] += 1
                fstat[f'F15_doi:{e["rel"]}:{raw_nodes[p]["name"]}->{raw_nodes[c]["name"]}'] += 1
                if len(fex['F15']) < N_EX:
                    fex['F15'].append({'src': e['src'], 'rel': e['rel'], 'tu': raw_nodes[p]['name'], 'sang': raw_nodes[c]['name'],
                                       'buoc': i, 'cau': txts[0][:300]})
                touched.add(p)
                e['dst'] = c
                e['attrs'] = dict(e.get('attrs') or {}, doi_hang_tu=p)
        fstat['F15_cong_ty_me:' + '|'.join(sorted(raw_nodes[q]['name'] for q in parents))] += 1

    nodes, idmap = {}, {}
    for q, n in raw_nodes.items():
        t = NODE_TYPE[n['type']]
        nid = node_id(q, n['type'])
        idmap[q] = nid
        nodes[nid] = {'node_id': nid, 'name': n['name'], 'type': t, 'qid': q if q[:1] == 'Q' else '', 'name_vi': vi.get(q, ''),
                      'mo_rong': bool(n.get('mo_rong')), 'alias_gop': label_alias.get(q, [])}

    # --- edges: merge all steps, dedupe at the app-code level
    edges, seen, stats = [], {}, collections.Counter()
    genre_qid = {}
    for i, es in sources:
        for e in es:
            stats[f'step{i}_in'] += 1
            s, d = idmap.get(merge.get(e['src'], e['src'])), idmap.get(merge.get(e['dst'], e['dst']))
            if s and s == d:
                stats['bo_tu_vong_sau_gop'] += 1
                continue
            if e['rel'] not in REL:
                stats['bo_rel_la:' + e['rel']] += 1
                continue
            if not s or not d:
                stats[f'bo_thieu_nut_step{i}'] += 1
                continue
            if xtype and e['rel'] in SLOT and any(merge.get(q, q) in xtype and raw_nodes[merge.get(q, q)]['type'] not in ts
                                                  for q, ts in ((e['src'], SLOT[e['rel']][0]), (e['dst'], SLOT[e['rel']][1]))):
                fstat['F13_bo_canh_sai_loai:' + e['rel']] += 1   # SIGNED_TO into the node that became a genre (F13)
                fstat['F13_bo'] += 1
                continue
            rel = REL[e['rel']]
            attrs = dict(e.get('attrs') or {})
            if e['rel'] == 'SPOUSE_OF':
                attrs['quan_he'] = 'vo_chong'
            elif e['rel'] == 'RELATIVE_OF':
                attrs.setdefault('quan_he', 'khac')
                if attrs.get('cha_me'):
                    attrs['cha_me'] = idmap.get(attrs['cha_me'], attrs['cha_me'])
            if e['rel'] == 'HAS_GENRE':
                for pv in e.get('provenance') or []:
                    if pv.get('qid') and (not F['F12'] or merge.get(e['dst'], e['dst']) == e['dst']):   # a folded variant's QID is not the node's
                        genre_qid.setdefault(d, pv['qid'])
            prov = [dict(pv, step=i) for pv in (e.get('provenance') or [])] or [{'source': 'step%d' % i, 'step': i}]
            sym = rel in UNDIRECTED_APP
            k = (min(s, d), rel, max(s, d)) if sym else (s, rel, d)
            if k in seen:
                x = edges[seen[k]]
                stats['gop_trung'] += 1
                if i == EXT_STEP:
                    stats['external_trung_buoc_' + ''.join(map(str, sorted(x['_steps'])))] += 1
                x['methods'] = sorted(set(x['methods']) | set(e.get('methods') or []))
                if e['rel'] not in x['attrs']['rel_goc_ds']:
                    x['attrs']['rel_goc_ds'].append(e['rel'])
                if rel == 'NGUOI_THAN' and attrs.get('quan_he') != x['attrs'].get('quan_he'):
                    stats['nguoi_than_xung_dot_quan_he'] += 1
                    attrs.pop('quan_he', None)
                merge_attrs(x['attrs'], attrs)
                x['provenance'].extend(prov)
                x['_steps'].add(i)
                x['_tx'] += texts_of(e, i)
                x['_src'].append((i, dict(e.get('attrs') or {}), [t for _, t, _ in texts_of(e, i)]))
                continue
            if i == EXT_STEP:
                stats['external_moi'] += 1
            attrs.update({'rel_goc': e['rel'], 'rel_goc_ds': [e['rel']], 'loai_cu': [rel], 'nhom': NHOM[rel]})
            seen[k] = len(edges)
            edges.append({'src': k[0], 'rel': rel, 'dst': k[2], 'directed': not sym, 'methods': sorted(set(e.get('methods') or [])),
                          'nam_trong_cau': None, 'attrs': attrs, 'provenance': prov, '_steps': {i}, '_tx': texts_of(e, i),
                          '_src': [(i, dict(e.get('attrs') or {}), [t for _, t, _ in texts_of(e, i)])]})
    # F1 report: dropped structured-only edges whose (src, rel, dst) still exists from text / Infobox evidence
    name_of = lambda nid: (nodes.get(nid) or {}).get('name', nid)
    for i, e in f1_dropped:
        s, d = idmap.get(merge.get(e['src'], e['src'])), idmap.get(merge.get(e['dst'], e['dst']))
        rel = REL.get(e['rel'])
        k = ((min(s, d), rel, max(s, d)) if rel in UNDIRECTED_APP else (s, rel, d)) if s and d and rel else None
        m = '+'.join(sorted(set(e['methods']) & STRUCT_DROP))
        if k in seen:
            fstat[f'F1_giu_vi_co_cau_van:{rel}:{m}'] += 1
            continue
        fstat[f'F1_bo:{rel}:{m}'] += 1
        fstat['F1_bo'] += 1
        if len(fex['F1:' + m]) < N_EX:
            fex['F1:' + m].append({'src': name_of(s), 'rel': rel, 'dst': name_of(d), 'methods': e['methods'],
                                   'works': (e.get('attrs') or {}).get('works')})
    # F2: member <-> own group;  F3: LAP_HANG without a sentence;  F4: P264-only TRUC_THUOC → yeu
    sents_of = None

    def group_owner(pn, gn):
        """'ten' when the group's name carries the person's name (Paul McCartney and Wings), 'sang_lap' when a sentence of the person's /
        group's page says the person alone formed it, 'truong_nhom' when it says they lead it / are its only constant member"""
        nonlocal sents_of
        P, G = nodes.get(pn) or {}, nodes.get(gn) or {}
        pb, gb = re.sub(r'\s*\(.*\)$', '', P.get('name', '')), re.sub(r'\s*\(.*\)$', '', G.get('name', ''))
        pal = {pb} | ({pb.split()[-1]} if len(pb.split()) > 1 and len(pb.split()[-1]) >= 4 else set())   # surname: founding sentences only
        gal = {gb, re.sub(r'^The\s+', '', gb)}
        if pb and re.search(r'(?i)(?<!\w)' + re.escape(pb) + r'(?!\w)', gb):   # full name (a surname would hit Crosby, Stills, Nash & Young)
            return 'ten'
        if sents_of is None:
            sents_of = collections.defaultdict(list)
            for l in open(B / 'corpus' / 'sentences.jsonl', encoding='utf-8'):
                r = json.loads(l)
                sents_of[r['page']].append(r['text'])
        AP = '(?:' + '|'.join(re.escape(a) for a in sorted(pal, key=len, reverse=True) if a) + ')'
        AG = '(?:' + '|'.join(re.escape(a) for a in sorted(gal, key=len, reverse=True) if a) + ')'
        found_p = re.compile(r'(?:\b(?:He|She|he|she)\b|' + AP + r')(?:(?! and | & )[^.;]){0,40}?(?<!-)\b(?:formed|founded|assembled|put together|'
                             r'started|created)\s+(?:(?:the|a|his|her|own|new|band|group|rock|hard|heavy|metal)\s+){0,4}' + AG + r'(?!\s+(?:with|alongside)\b)')
        found_by = re.compile(r'(?:' + AG + r'|\b[Tt]he (?:band|group))(?:,[^.;,]{0,30},)? (?:was |were )?(?:originally |first |initially )?'
                              r'(?<!-)\b(?:formed|founded|started|created|assembled)\s+(?:in\s+[^.;]{0,30}?\s+)?by\s+(?:(?:singer|vocalist|guitarist|'
                              r'frontman|bassist|drummer|former|keyboardist)\s+){0,3}' + AP + r'(?!\s*(?:,|and\b|&))')
        lead_any = re.compile(AP + r'[^.;]{0,60}\b(?:band)?leader of ' + AG)   # any page; "only constant member" / "led by": group page only
        lead_g = re.compile(AP + r'[^.;]{0,60}\b(?:only|sole) (?:constant|consistent|continuous|permanent|remaining original) member|\bled by ' + AP)
        for q in (P.get('qid'), G.get('qid')):
            for t in sents_of.get(q, ()):
                if (q == P.get('qid') and found_p.search(t)) or found_by.search(t):
                    return 'sang_lap'
                if lead_any.search(t) or (q == G.get('qid') and lead_g.search(t)):
                    return 'truong_nhom'
        return None

    wd_mem = {}
    if F['F10b'] and (D / 'external' / 'wd_members.json').exists():
        for m in json.load(open(D / 'external' / 'wd_members.json', encoding='utf-8')):
            wd_mem[(m['person'], m['group'])] = m
    yr = lambda d: int(d[:4]) if d and d[:4].isdigit() else None

    def solo_before_ext(x, txt, breakup):
        """F10b (audit 17/12): the solo career started while the person was still a member –
        (a) "continue(d) his solo career", "had been releasing solo albums", "had already released a solo …" in every sentence;
        (b) a solo album (Wikidata, P175 = the person only, cached in external/wd_members.json; compilations / live shapes ignored)
            dated before the departure year (sentence year after a leaving / break-up cue, else the edge year, else the P463 end /
            dissolution year): Ferry → Roxy Music (1973 < 1983), Michael Jackson → The Jacksons (1972 < 1984);
        (c) a break-up edge and the group's page names the person's solo single / album / work (Dave Davies → The Kinks);
        (d) every sentence has the person forming / joining another group between leaving and going solo (Sykes → Blue Murder)"""
        if all(SOLO_BEFORE_EXT.search(t) for _, t, _ in txt):
            return 'F10b_solo_truoc_khi_roi_cum_tu'
        P, G = nodes.get(x['src']) or {}, nodes.get(x['dst']) or {}
        m = wd_mem.get((P.get('qid'), G.get('qid'))) or {}
        yds = [y for _, t, _ in txt for y in (YEAR_AFTER(DEPART, t), YEAR_AFTER(DISBAND, t)) if y]
        yd = min(yds) if yds else (x['attrs'].get('year') if isinstance(x['attrs'].get('year'), int) else None) \
            or (yr(m.get('end')) if not m.get('open_stint') else None) or yr(m.get('dissolved'))
        y0 = yr(m.get('start'))   # a solo record before joining is not "while a member" (Jimmy Page's 1965 single)
        ys = [y for y in (yr(al.get('date')) for al in m.get('solo_albums') or [] if not FX.NOT_STUDIO.search(al.get('name') or ''))
              if y and (y0 is None or y >= y0)]
        if a.solo_album_dates and not a.no_solo_album_dates and yd and ys and min(ys) < yd:
            return f'F10b_album_solo_khi_con_trong_nhom'
        if breakup and sents_of_page(G.get('qid')):
            full = re.sub(r'\s*\(.*\)$', '', P.get('name', ''))
            first = full.split()[0] if full.split() else ''
            rx = re.compile(r'(?i)(?:' + re.escape(full) + r"|\b" + re.escape(first) + r"'s)\b[^.;]{0,40}?\bsolo (?:single|album|record|LP|EP|work|material|release)s?\b") if full else None

            def during(t):   # dated before the break-up, or undated with a "while / also / during" cue; never "after (the break-up)"
                if re.search(r'(?i)\b(?:after|following|since|post-)\b', t):
                    return False
                ys_ = [int(y) for y in re.findall(r'\b(19\d\d|20[0-3]\d)\b', t)]
                return (bool(ys_) and yd is not None and max(ys_) < yd) or (not ys_ and bool(re.search(r'(?i)\b(?:while|whilst|during|also|alongside|still)\b', t)))
            if rx and any(rx.search(t) and during(t) for t in sents_of_page(G.get('qid'))):
                return 'F10b_nhom_neu_solo_khi_con_la_thanh_vien'
        if all(re.search(r'(?i)' + DEPART.pattern[4:] + r'[^.]*?' + NEW_GROUP.pattern[4:] + r'[^.]*?\bsolo\b', t) for _, t, _ in txt):
            return 'F10b_lap_nhom_moi_truoc_solo'
        return None

    def sents_of_page(q):
        nonlocal sents_of
        if sents_of is None:
            sents_of = collections.defaultdict(list)
            for l in open(B / 'corpus' / 'sentences.jsonl', encoding='utf-8'):
                r = json.loads(l)
                sents_of[r['page']].append(r['text'])
        return sents_of.get(q, ())

    # F18 (a): group Infobox members re-linked against the FINAL node set – people created after the corpus build (external new nodes,
    # expanded nodes: Fish, Ronnie Lane, the Eagles' Glenn Frey …) never got their THANH_VIEN, because the corpus resolved the member
    # links against the nodes of that time. Titles → QID via the page table, the redirects table and the expand cache (read-only).
    if F['F18']:
        t2q_db = None
        try:
            t2q_db = sqlite3.connect(f'file:{D / "expand" / "cache.sqlite"}?mode=ro', uri=True, timeout=60)
        except sqlite3.Error:
            pass
        page_q = {}
        if Path(a.sqlite).exists():
            sdb = sqlite3.connect(f'file:{a.sqlite}?mode=ro', uri=True, timeout=120)
            page_q = {t: q for q, t in sdb.execute('SELECT qid, title FROM pages')}
            page_q.update({t: q for t, q in sdb.execute('SELECT from_title, qid FROM redirects') if q and t not in page_q})
        by_nm = collections.defaultdict(set)
        for nid, n in nodes.items():
            if n['type'] == 'NGUOI':
                by_nm[n['name']].add(nid)

        def person_of(t):
            q = page_q.get(t)
            if not q and t2q_db is not None:
                r = t2q_db.execute('SELECT qid FROM t2q WHERE title = ?', (t,)).fetchone()
                q = r[0] if r else None
            nid = idmap.get(merge.get(q, q)) if q else None
            if nid in nodes and nodes[nid]['type'] == 'NGUOI':
                return nid
            hit = by_nm.get(t, set())
            return next(iter(hit)) if len(hit) == 1 else None
        have = {(x['src'], x['dst']) for x in edges if x['rel'] == 'THANH_VIEN'}
        for r in jl(B / 'corpus' / 'infobox.jsonl'):
            g = idmap.get(merge.get(r['qid'], r['qid']))
            if g not in nodes or nodes[g]['type'] != 'NHOM_NHAC':
                continue
            for fld, st in (('current_members', 'dang'), ('members', 'dang'), ('past_members', 'da_roi')):
                for t in (r.get(fld) or {}).get('targets') or []:
                    pn = person_of(t)
                    if not pn or (pn, g) in have:
                        continue
                    have.add((pn, g))
                    seen[(pn, 'THANH_VIEN', g)] = len(edges)
                    edges.append({'src': pn, 'rel': 'THANH_VIEN', 'dst': g, 'directed': True, 'methods': ['infobox:' + fld], 'nam_trong_cau': None,
                                  'attrs': {'trang_thai': st, 'rel_goc': 'MEMBER_OF', 'rel_goc_ds': ['MEMBER_OF'], 'loai_cu': ['THANH_VIEN'],
                                            'nhom': NHOM['THANH_VIEN'], 'lien_ket_lai': True},
                                  'provenance': [{'source': 'infobox:' + fld, 'title': t, 'page': r['qid'], 'step': 1}],
                                  '_steps': {1}, '_tx': [], '_src': []})
                    fstat['F18_them_thanh_vien_infobox'] += 1
                    fstat['F18_them_thanh_vien_infobox:' + st] += 1
                    if len(fex['F18_infobox']) < N_EX:
                        fex['F18_infobox'].append({'nguoi': name_of(pn), 'nhom': name_of(g), 'truong': fld})

    members = {(x['src'], x['dst']) for x in edges if x['rel'] == 'THANH_VIEN'}
    keep, f3_dropped = [], []
    for x in edges:
        if F['F2'] and x['rel'] in ('HOP_TAC', 'SAN_XUAT_CHO') and ((x['src'], x['dst']) in members or (x['dst'], x['src']) in members):
            fstat['F2_bo:' + x['rel']] += 1
            fstat['F2_bo'] += 1
            if len(fex['F2']) < N_EX:
                fex['F2'].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'methods': x['methods'],
                                  'buoc': sorted(x['_steps'])})
            touched.update((x['src'], x['dst']))
            continue
        if F['F3'] and x['rel'] == 'LAP_HANG' and not (x['_steps'] & SENT_STEPS):
            fstat['F3_bo'] += 1
            f3_dropped.append(x)
            if len(fex['F3']) < N_EX:
                fex['F3'].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'methods': x['methods'],
                                  'nam': x['attrs'].get('nam')})
            touched.update((x['src'], x['dst']))
            continue
        why = None
        txt = [(st, t, ms) for st, t, ms in x['_tx'] if st in TEXT_STEPS]
        if x['rel'] == 'SAN_XUAT_CHO':
            works = x['attrs'].get('works') or []
            struct_left = any(str(m).startswith('wikidata') for m in x['methods'])
            if F['F7'] and ((txt and all(clause_has(t, PRODUC, REMIX) for _, t, _ in txt))
                            or (not txt and works and all(REMIX.search(w) for w in works))):
                why = 'F7_remix_sample'
            elif F['F7'] and txt and not struct_left and all(st == 2 and ms <= {'pattern:prod_with_producer', 'pattern:prod_worked_with'}
                                                               for st, _, ms in txt) \
                    and any('pattern:prod_with_producer' in ms for _, _, ms in txt) \
                    and all(BAD_VERB.search(APPOS_PROD.sub(' ', t)) and not VERB_OK.search(APPOS_PROD.sub(' ', t)) for _, t, _ in txt):
                why = 'F7_producer_chi_la_chuc_danh'
            elif F['F8'] and txt and not struct_left and all(st in SENT_STEPS for st, _, _ in txt) \
                    and all(PLANNED.search(t) or UNFINISHED.search(t) for _, t, _ in txt):
                why = 'F8_du_dinh_dang_do'
        elif x['rel'] == 'TRANH_CHAP_HANG' and F['F9']:
            dq = nodes.get(x['dst'], {}).get('qid') or ''
            dname = nodes.get(x['dst'], {}).get('name', '')
            if dq and not (label_ok.get(dq) or {}).get('is_label') and not LABEL_NAME.search(dname):
                why = 'F9_dich_khong_phai_hang'
            elif not any(st == EXT_STEP for st, _, _ in txt) and txt:
                keys = {k for k in (step1_label_key(dname), step1_label_key(re.sub(r'\s*\(.*\)$', '', dname))) if k}

                def corp_only(t):
                    occ = [m for k in keys for m in re.finditer(r'(?i)(?<![\w&])' + re.escape(k) + r'(?![\w&])', t)]
                    return bool(occ) and all(CORP_AFTER.match(t[m.end():]) for m in occ)
                film = lambda t: bool(FILM_CTX.search(t)) and not MUSIC_CTX.search(t)   # O'Hara – Walt Disney over film billing
                ok_s = [t for _, t, _ in txt if LEGAL.search(t) and not corp_only(t) and not film(t)]
                if not ok_s:
                    why = ('F9_cong_ty_me' if any(corp_only(t) for _, t, _ in txt) else
                           'F9_tranh_chap_phim' if any(film(t) for _, t, _ in txt) else 'F9_khong_tu_phap_ly')
        elif x['rel'] == 'TACH_NHOM_SOLO' and F['F10'] and txt:
            # user decision 17/12: a group break-up followed by a solo career COUNTS; dropped only (a) the founder / leader of a group
            # they lead or that carries their name, when the group dissolved (Coverdale → Whitesnake), and (b) a solo career that
            # clearly started before the person left (Vai "continued his solo career"; Anderson / Toshi: solo year < departure year)
            def solo_before(t):
                # departure year = earliest year after a leaving / break-up cue (MC Ren: "disbanded in 1991 … leaving the label in 1998")
                yds = [y for y in (YEAR_AFTER(DEPART, t), YEAR_AFTER(DISBAND, t)) if y]
                yd, ys = (min(yds) if yds else None), YEAR_AFTER(SOLO, t)
                return bool(SOLO_BEFORE.search(t)) or bool(yd and ys and ys < yd)
            if F['F10b']:
                # (e) a temporary leave ("left the band for three months", "briefly", later rejoined) is not the departure: that
                # evidence is removed when other evidence remains (Ozzy → Black Sabbath keeps the 1979 "replaced by Dio" source and year)
                tmp = [t for _, t, _ in txt if DEPART.search(t) and TEMP_LEAVE.search(t)]
                if tmp and len(tmp) < len(txt):
                    x['provenance'] = [pv for pv in x['provenance'] if (pv.get('text') or pv.get('quote')) not in tmp]
                    x['_tx'] = [y for y in x['_tx'] if y[1] not in tmp]
                    txt = [y for y in txt if y[1] not in tmp]
                    src_ok = [sa for _, sa, ts in x['_src'] if ts and not set(ts) <= set(tmp)]
                    if src_ok:
                        for kk in ('year', 'nam', 'quote', 'trich', 'section', 'url', 'detail', 'confidence'):
                            if kk in x['attrs'] or kk in src_ok[0]:
                                x['attrs'][kk] = src_ok[0].get(kk)
                        if not x['attrs'].get('trich') and txt:
                            x['attrs']['trich'] = txt[0][1][:1000]
                    fstat['F10b_bo_bang_chung_roi_tam_thoi'] += 1
                    if len(fex['F10b_roi_tam_thoi']) < N_EX:
                        fex['F10b_roi_tam_thoi'].append({'src': name_of(x['src']), 'dst': name_of(x['dst']), 'bo': tmp[0][:200],
                                                        'nam': x['attrs'].get('year')})
            breakup = all(DISBAND.search(t) and not DEPART.search(t) for _, t, _ in txt)
            if F['F10b'] and group_owner(x['src'], x['dst']) == 'ten':
                # (f) the group carries the person's full name (Paul McCartney and Wings, The Alan Parsons Project): its leader does not
                # "leave the group to go solo", whatever the evidence says (entity_merge.md §9.3)
                why = 'F10b_nhom_mang_ten_nguoi'
            elif breakup and group_owner(x['src'], x['dst']):
                why = 'F10_chu_nhom_giai_tan:' + group_owner(x['src'], x['dst'])
            elif all(solo_before(t) for _, t, _ in txt):
                why = 'F10_solo_truoc_khi_roi'
            elif F['F10b']:
                why = solo_before_ext(x, txt, breakup)
        if why:
            fstat[why] += 1
            fstat[why.split('_')[0] + '_bo'] += 1
            if len(fex[why]) < N_EX:
                fex[why].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'methods': x['methods'],
                                 'cau': [t[:300] for _, t, _ in txt[:2]] or x['attrs'].get('works')})
            touched.update((x['src'], x['dst']))
            continue
        if F['F4'] and x['rel'] == 'TRUC_THUOC' and set(x['methods']) == {'wikidata:P264'}:
            x['attrs']['yeu'] = True
            fstat['F4_yeu'] += 1
            if len(fex['F4']) < N_EX:
                fex['F4'].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'methods': x['methods']})
        keep.append(x)
    edges[:] = keep

    # F18 (b): TACH_NHOM_SOLO(p, g) implies THANH_VIEN(p, g) with trang_thai = da_roi – created only when a solo evidence sentence names
    # the group (bare name, with or without a leading "The"); an existing membership is left as it is.
    if F['F18']:
        have = {(x['src'], x['dst']) for x in edges if x['rel'] == 'THANH_VIEN'}
        for x in [y for y in edges if y['rel'] == 'TACH_NHOM_SOLO']:
            if (x['src'], x['dst']) in have:
                continue
            gname = re.sub(r'\s*\(.*\)$', '', name_of(x['dst']))
            alts = {gname, re.sub(r'(?i)^the\s+', '', gname)} - {''}
            rx = re.compile(r'(?i)(?<!\w)(?:' + '|'.join(re.escape(z) for z in sorted(alts, key=len, reverse=True)) + r')(?!\w)')
            ev = [t for _, t, _ in x['_tx'] if rx.search(t)]
            if not ev:
                fstat['F18_tach_khong_co_cau_neu_nhom'] += 1
                continue
            have.add((x['src'], x['dst']))
            edges.append({'src': x['src'], 'rel': 'THANH_VIEN', 'dst': x['dst'], 'directed': True, 'methods': ['derived:tach_nhom_solo'],
                          'nam_trong_cau': None, 'attrs': {'trang_thai': 'da_roi', 'rel_goc': 'MEMBER_OF', 'rel_goc_ds': ['MEMBER_OF'],
                                                           'loai_cu': ['THANH_VIEN'], 'nhom': NHOM['THANH_VIEN'], 'quote': ev[0][:1000],
                                                           'suy_tu': 'TACH_NHOM_SOLO'},
                          'provenance': [{'source': 'derived:tach_nhom_solo', 'text': ev[0], 'step': sorted(x['_steps'])[0]}],
                          '_steps': set(x['_steps']), '_tx': [], '_src': []})
            fstat['F18_them_thanh_vien_tu_tach_nhom'] += 1
            if len(fex['F18_tach']) < N_EX:
                fex['F18_tach'].append({'nguoi': name_of(x['src']), 'nhom': name_of(x['dst']), 'cau': ev[0][:200]})

    # F24 (final fix 17/12): membership period and status from every source, not from the first one. Root cause: step 1 merges
    # MEMBER_OF sources with setdefault, so the FIRST source's trang_thai / tu / den win (an extra-entity P463 without qualifiers
    # says "dang" before the group's past_members says "da_roi": Jon Anderson → Yes, Gene Clark → The Byrds); TACH_NHOM_SOLO carried
    # its departure year as the generic `year`, which prepare_app_graph copies to `nam` (the app then read a leave year as the join
    # year: Bob Welch → Fleetwood Mac). Rule, per (person, group):
    #   tu_nam = start of the Wikidata P463 / P527 statement (P580); leave years = its end (P582) and the year of every
    #   TACH_NHOM_SOLO edge of the pair; the latest dated event decides: a start after every leave → current; else a leave →
    #   da_roi with den_nam = that leave year, UNLESS a later rejoin is evidenced: the group's current_members / the person's
    #   current_member_of infobox lists the person and no infobox lists them as past (the infobox states the present line-up).
    #   No dated event: an infobox past list (or a TACH_NHOM_SOLO without year) and no current list → da_roi; a current list only →
    #   dang. TACH_NHOM_SOLO stores its year as nam_roi / den_nam (leave year), never as `year` / `nam`.
    REJOIN = re.compile(r'(?i)\breunit\w*|\breunion|\brejoin\w*|\bre-?join\w*|\breturn\w*|\bre-?form\w*|\bcame back\b|\bback (?:to|in|with) the (?:band|group)\b|\bthen-new\b')
    if F['F24']:
        yr = lambda v: int(str(v)[:4]) if v is not None and re.match(r'(1[89]|20)\d\d', str(v)) else None
        per = {}
        for r in jl(D / 'structured' / 'membership.jsonl'):
            k = (idmap.get(merge.get(r['person'], r['person'])), idmap.get(merge.get(r['group'], r['group'])))
            if all(k):
                per[k] = (yr(r.get('start')), yr(r.get('end')))
        # F24e (18/12, opt-in): root cause of 603 / 423 THANH_VIEN without tu_nam / den_nam in pr2 – F24 read the years only from
        # structured/membership.jsonl (fetch_structured: BOTH endpoints in the 2.000-page list, first P580 / P582 seen), while
        # external/wd_members.json (fetch_external stage wd: every human member of every group, P580 = earliest start over all
        # statements, P582 = latest end, open_stint = some statement has no end) was only read by F10b / F24d. Rule: a year still
        # missing after membership.jsonl, the sentence readings (F24b) and the solo edges is taken from wd_members; the end only when no
        # statement is open (else it is an earlier stint's end). Wikidata years can be wrong (Stevie Nicks → Fleetwood Mac P580 1967 =
        # the band's founding year; "Buckingham and Nicks joined the band on New Year's Eve 1974"), so a Wikidata START (from either
        # file) is dropped when it is before the group's formation (earliest of P571 and the infobox years_active), before birth + 6,
        # after its end / the last known leave, or more than one year before the earliest "joined / recruited / became a member … <year>"
        # sentence that names the pair (group page naming the person, or person page naming the group; reunion sentences ignored);
        # a Wikidata END is dropped when before the start / formation or after the current year.
        wd_y, f24e_why = {}, {}
        if F['F24e'] and (D / 'external' / 'wd_members.json').exists():
            import sqlite3 as _sq
            _db = _sq.connect(f'file:{a.sqlite}?mode=ro', uri=True)
            _cl = {}
            def _claim_year(q, prop):
                if q not in _cl:
                    r_ = _db.execute('SELECT json FROM claims WHERE qid = ?', (q,)).fetchone()
                    _cl[q] = json.loads(r_[0]) if r_ else {}
                ys = [int(m_.group(1)) for v in _cl[q].get(prop) or [] if ((v.get('v') or {}).get('precision') or 0) >= 9
                      for m_ in [re.match(r'\+?(\d{4})-', str(((v.get('v') or {}).get('time')) or ''))] if m_]   # ≥ year precision
                                                                                     # (Sclavunos P569 "2000", precision 7 = century)
                return min(ys) if ys else None
            form_ib = {}
            for l in open(B / 'corpus' / 'infobox.jsonl', encoding='utf-8'):
                r = json.loads(l)
                ys_ = [int(v) for v in re.findall(r'\b(1[89]\d\d|20\d\d)\b', ((r.get('years_active') or {}).get('text') or ''))]
                if ys_:
                    form_ib[r['qid']] = min(ys_)
            JOINED = re.compile(r'(?i)\b(?:joined|joins|joining|(?:was|were) (?:recruited|hired|added|brought in|enlisted)|recruited|'
                                r'hired|enlisted|brought in|became (?:a |the |an )?(?:full[- ]time |permanent |official |new )?'
                                r'(?:\w+ )?member|signed on)\b')
            WD_YEAR = re.compile(r'\b(1[89]\d\d|20[0-2]\d)\b')
            join_s = collections.defaultdict(list)    # page qid → [(text, mentioned qids)] of joining sentences with a year
            for l in open(B / 'corpus' / 'sentences.jsonl', encoding='utf-8'):
                if 'oin' not in l and 'ecruit' not in l and 'ember' not in l and 'ired' not in l and 'nlist' not in l and \
                        'brought in' not in l and 'signed on' not in l:
                    continue
                r = json.loads(l)
                t = r['text']
                if JOINED.search(t) and WD_YEAR.search(t) and not REJOIN.search(t):
                    join_s[r['page']].append((t, set(r.get('mentions') or []) | set(r.get('mentions_text') or [])))

            # joining verb whose OBJECT must be the group (or "the band" / "them" on the group page): "Mike Inez joined Heart",
            # "Xiumin became a member of Exo's sub-unit", "Wood joined Ian McLagan's band" are other groups
            JV = r'(?:joined|joins|became (?:a |an |the )?(?:full[- ]time |permanent |official |new |founding )?member of|signed on with)'
            JV_PASS = r'(?:was|were) (?:recruited|hired|brought in|added|enlisted)'
            OBJ_V = r'(?:recruited|hired|brought in|enlisted|added)'
            NOT_MEMBER = re.compile(r'(?i)on ?stage|\bguest|\bencore|\bagain\b|\bfor (?:a|the|one|two|three|several|some|their|its) (?:[\w-]+ ){0,4}'
                                    r'(?:shows?|concerts?|gigs?|dates?|performances?|songs?|tracks?|numbers?|tours?|sets?)\b|'
                                    r'\bat (?:a|the|their) (?:\w+ )?(?:shows?|concerts?|gigs?|festival)|\bfill(?:ed|ing)? in\b|'
                                    r'\btemporar|\btouring (?:member|musician)|\bsession|\bsub-?unit|\bside project')
            YR = r'(1[89]\d\d|20[0-2]\d)'

            def _names(nid):
                nm = re.sub(r'\s*\(.*\)$', '', (nodes.get(nid) or {}).get('name', ''))
                out_ = {nm} if nm else set()
                if len(nm.split()) > 1 and len(nm.split()[-1]) >= 4:
                    out_.add(nm.split()[-1])
                out_ |= {re.sub(r'^The\s+', '', v) for v in out_}
                return '(?:' + '|'.join(re.escape(v) for v in sorted(out_, key=len, reverse=True) if v) + ')' if out_ else None

            def joined_years(pq, gq):
                """years of "P joined G / the band … <year>", "In <year>, … P joined G", "P was recruited … <year>",
                "G recruited P … <year>" (group page) and "In <year> he / P joined G" (person page); the group must be the object
                (not followed by 's), stage / guest / touring / session / sub-unit cues excluded"""
                pn, gn = idmap.get(merge.get(pq, pq)), idmap.get(merge.get(gq, gq))
                NP, NG = _names(pn), _names(gn)
                if not NP or not NG:
                    return []
                NPs = NP + r'\b(?![\'’]s)'   # "Rowland, who lived in Beyoncé's house, joined them": a possessive is not the subject
                OG = r'\s+(?:the\s+)?' + NG + r'\b(?![\'’]s)'
                OB = r'\s+(?:the\s+(?:\w+\s+){0,2}?(?:band|group|line-?up)\b|them\b|(?:the\s+)?' + NG + r'\b(?![\'’]s))'
                PRE = (r'\b(?:[Ii]n|[Bb]y|[Dd]uring)\s+(?:(?:late|early|mid|the|summer|autumn|fall|spring|winter|January|February|March|'
                       r'April|May|June|July|August|September|October|November|December)[- ]?\s*(?:of\s+)?){0,2}' + YR + r',?\s[^.;]{0,40}?\b')
                pats = [(gq, pq, [
                            re.compile(r'\b' + NPs + r'[^.;]{0,40}?\b(?:' + JV + OB + r'|' + JV_PASS + r')[^.;,]{0,50}?\b' + YR + r'\b'),
                            re.compile(PRE + NPs + r'[^.;]{0,30}?\b(?:' + JV + OB + r'|' + JV_PASS + r')'),
                            re.compile(r'\b(?:the (?:band|group)|they|' + NG + r')\s+' + OBJ_V + r'\s+(?:\w+\s+){0,3}?' + NP +
                                       r'\b[^.;,]{0,40}?\b' + YR + r'\b')]),
                        (pq, gq, [
                            re.compile(r'\b(?:' + NPs + r'|[Hh]e|[Ss]he)\b[^.;]{0,40}?\b' + JV + OG + r'[^.;,]{0,50}?\b' + YR + r'\b'),
                            re.compile(PRE + r'(?:' + NPs + r'|[Hh]e|[Ss]he)\b[^.;]{0,30}?\b' + JV + OG)])]
                out_ = []
                for page, other, ps in pats:
                    for t, men in join_s.get(page, ()):
                        if other not in men:
                            continue
                        for rx in ps:
                            for m_ in rx.finditer(t):
                                if not NOT_MEMBER.search(m_.group(0)) and not NOT_MEMBER.search(t[m_.end():m_.end() + 40]):
                                    out_.append(int(m_.group(1)))
                return out_
            now_y = __import__('datetime').date.today().year
            for m in json.load(open(D / 'external' / 'wd_members.json', encoding='utf-8')):
                k = (idmap.get(merge.get(m['person'], m['person'])), idmap.get(merge.get(m['group'], m['group'])))
                if not all(k):
                    continue
                s_w, e_w = yr(m.get('start')), (yr(m.get('end')) if not m.get('open_stint') else None)
                wd_y[k] = (s_w, e_w, m['person'], m['group'])
        def f24e_guard(k, s_w, e_w, leaves_, check_leave=True):
            """F24e sanity guards on Wikidata years of pair k → (start, end, reasons)"""
            pq, gq = (nodes.get(k[0]) or {}).get('qid'), (nodes.get(k[1]) or {}).get('qid')
            why_ = []
            forms = [v for v in (_claim_year(gq, 'P571') if gq else None, form_ib.get(gq)) if v]
            form = min(forms) if forms else None
            birth = _claim_year(pq, 'P569') if pq else None
            if e_w and (e_w > now_y or (s_w and e_w < s_w) or (form and e_w < form)):
                why_.append('den_vo_ly'); e_w = None
            if s_w:
                jy = joined_years(pq, gq) if pq and gq else []
                if jy:   # how often a Wikidata start agrees with a joining sentence (report only)
                    fstat['F24e_doi_chieu_cau_gia_nhap:' + ('khop_1_nam' if abs(s_w - min(jy)) <= 1 else
                                                           'wd_som_hon' if s_w < min(jy) else 'wd_muon_hon')] += 1
                if form and s_w < form:
                    why_.append('tu_truoc_khi_lap_nhom')
                elif birth and s_w < birth + 6:   # child groups exist (Destiny's Child 1990, members born 1981)
                    why_.append('tu_truoc_6_tuoi')
                elif (e_w and s_w > e_w) or (check_leave and leaves_ and s_w > max(leaves_)):
                    why_.append('tu_sau_nam_roi')
                elif jy and s_w < min(jy) - 1:
                    why_.append('tu_truoc_cau_gia_nhap')
                if why_ and why_[-1].startswith('tu_'):
                    s_w = None
            return s_w, e_w, why_
        solo_y = collections.defaultdict(list)
        solo_any = set()
        for x in edges:
            if x['rel'] == 'TACH_NHOM_SOLO':
                solo_any.add((x['src'], x['dst']))
                y = x['attrs'].get('year')
                y = yr(y) if y is not None else None
                if y:
                    solo_y[(x['src'], x['dst'])].append(y)
                x['attrs']['nam_roi'] = y
                x['attrs']['den_nam'] = y
                if 'year' in x['attrs']:
                    x['attrs']['year_goc'] = x['attrs'].pop('year')
                fstat['F24_solo_nam_roi' if y else 'F24_solo_khong_nam'] += 1
        # F24d (audit B, trich_sot_final_B.md): group end – Wikidata P576 (external/wd_members.json 'dissolved') or the group's own
        # infobox years_active whose last span has no "present"
        g_end = {}
        if F['F24d']:
            for m in wd_mem.values():
                if m.get('dissolved') and yr(m['dissolved']):
                    g_end[idmap.get(merge.get(m['group'], m['group']))] = yr(m['dissolved'])
            for l in open(B / 'corpus' / 'infobox.jsonl', encoding='utf-8'):
                r = json.loads(l)
                ya = ((r.get('years_active') or {}).get('text') or '').strip()
                if ya and not re.search(r'(?i)present|now|current', ya.split(',')[-1]):
                    ys_ = [int(v) for v in re.findall(r'\b(1[89]\d\d|20\d\d)\b', ya)]
                    nid_ = idmap.get(merge.get(r['qid'], r['qid']))
                    if ys_ and nid_ and (nodes.get(nid_) or {}).get('type') == 'NHOM_NHAC':
                        g_end.setdefault(nid_, max(ys_))
            fstat['F24d_nhom_da_giai_tan'] = len(g_end)
        CUR = {'infobox:current_members', 'infobox:current_member_of'}
        PAST = {'infobox:past_members', 'infobox:past_member_of'}
        for x in edges:
            if x['rel'] != 'THANH_VIEN':
                continue
            k = (x['src'], x['dst'])
            ms = set(x['methods'])
            cur_ib, past_ib = bool(ms & CUR), bool(ms & PAST)
            s, e = per.get(k, (None, None))
            leaves = ([e] if e else []) + solo_y.get(k, [])
            s_cau = None
            if F['F24b']:   # sentence years of step-3 MEMBER_OF readings (collab round): start = earliest, leave years added
                # a start year read from a reunion / return sentence is the REJOIN year, not the start (sample 20: Desrosiers → Simple
                # Plan 2019, Marlon → The Jacksons 2012)
                sa = [yr(a.get('tu_nam')) for i, a, ts in x.get('_src') or [] if i == 3 and not any(REJOIN.search(t or '') for t in ts)]
                la = [yr(a.get('den_nam')) for i, a, ts in x.get('_src') or [] if i == 3 and
                      not (F['F24c'] and any(REJOIN.search(t or '') for t in ts))]   # QA4 #8c: same reading-level filter as starts
                sa, la = [v for v in sa if v], [v for v in la if v]
                if not s and sa:
                    s = s_cau = min(sa); fstat['F24b_tu_nam_tu_cau'] += 1
                if la:
                    new_l = [v for v in la if v not in leaves]
                    if F['F24d'] and solo_y.get(k):
                        # F24d: the LEAVING year read from a sentence beats the solo edge's year (often a solo-album year: Bruce →
                        # Cream 1969 vs the 1968 split)
                        leaves = [v for v in leaves if v not in solo_y[k] or v in la]
                        fstat['F24d_nam_roi_cau_thay_nam_solo'] += 1
                    leaves = leaves + new_l
                    fstat['F24b_nam_roi_tu_cau'] += bool(new_l)
            f24e_fill = []
            if F['F24e']:
                if s and not s_cau and k in per and per[k][0] == s:   # a membership.jsonl (Wikidata) start: same guards
                    s2, _, w2 = f24e_guard(k, s, None, leaves, check_leave=False)   # a later start = rejoin (F24 logic)
                    if not s2:
                        s = None
                        fstat['F24e_bo_tu_nam_membership:' + w2[-1]] += 1
                        if len(fex['F24e_bo']) < 500:
                            fex['F24e_bo'].append({'nguoi': name_of(x['src']), 'nhom': name_of(x['dst']), 'tu_wd': per[k][0],
                                                   'ly_do': w2, 'nguon': 'membership.jsonl'})
                if k in wd_y and (not s or not leaves):
                    s_w, e_w, w2 = f24e_guard(k, wd_y[k][0] if not s else None, wd_y[k][1] if not leaves else None, leaves)
                    for w_ in w2:
                        fstat['F24e_bo_nam_wd:' + w_] += 1
                    if w2 and len(fex['F24e_bo']) < 500:
                        fex['F24e_bo'].append({'nguoi': name_of(x['src']), 'nhom': name_of(x['dst']), 'tu_wd': wd_y[k][0],
                                               'den_wd': wd_y[k][1], 'ly_do': w2, 'nguon': 'wd_members.json'})
                    if not s and s_w:
                        s = s_w; f24e_fill.append('tu_nam'); fstat['F24e_them_tu_nam'] += 1
                    if not leaves and e_w:
                        e = e_w; leaves = [e_w]; f24e_fill.append('den_nam'); fstat['F24e_them_nam_roi'] += 1
            old = (x['attrs'].get('trang_thai'), x['attrs'].get('tu'), x['attrs'].get('den'))
            den_nam, why = None, None
            if leaves and not (s and s > max(leaves)):
                if cur_ib and not past_ib:
                    st, why = 'dang', 'roi_roi_quay_lai_theo_infobox'
                elif F['F24c']:   # QA4 #8b: name the source of the decisive leave year (Wikidata end / solo edge / sentence)
                    ml = max(leaves)
                    src_l = 'roi_theo_wikidata' if e == ml else 'roi_theo_solo' if ml in solo_y.get(k, []) else 'roi_theo_cau'
                    st, den_nam, why = 'da_roi', ml, src_l
                else:
                    st, den_nam, why = 'da_roi', max(leaves), ('roi_theo_solo' if solo_y.get(k) and max(solo_y[k]) >= (e or 0)
                                                                else 'roi_theo_wikidata')
            elif leaves and F['F24c'] and past_ib and not cur_ib:
                # QA4 #8a: a start after the last leave with ONLY a past-members infobox is not a current membership
                st, den_nam, why = 'da_roi', None, 'infobox_da_roi_sau_vao_lai'
            elif leaves:
                st, why = 'dang', 'vao_lai_sau_khi_roi'
            elif past_ib and not cur_ib:
                st, why = 'da_roi', 'infobox_da_roi'
            elif k in solo_any and not cur_ib:
                st, why = 'da_roi', 'solo_khong_nam'
            elif cur_ib and not past_ib:
                st, why = 'dang', 'infobox_dang'
            elif F['F24d'] and not e and ms and all(str(m_).startswith('wikidata:') for m_ in ms):
                # F24d: Wikidata P463 / P527 without an end qualifier says nothing about the present: unknown, unless the group ended
                if x['dst'] in g_end:
                    st, why = 'da_roi', 'nhom_da_giai_tan'
                else:
                    st, why = None, 'p463_khong_ngay_ket_thuc'
            else:
                st = old[0]
            x['attrs']['trang_thai'] = st
            x['attrs']['tu_nam'] = s
            x['attrs']['den_nam'] = den_nam
            x['attrs']['tu'] = str(s) if s else None      # prepare_app_graph re-derives tu_nam / den_nam from tu / den
            x['attrs']['den'] = str(den_nam) if den_nam else None
            if F['F24b'] and why and not why.endswith('_cau') and (s_cau or (den_nam and den_nam not in ([e] if e else []) + solo_y.get(k, []))):
                why = why + '+cau'   # the decisive year came from a sentence reading
            if F['F24b'] and not why and s_cau:
                why = 'cau'
            if why:
                x['attrs']['nguon_trang_thai'] = why
            if f24e_fill:
                x['attrs']['nam_bo_sung_wd'] = f24e_fill   # F24e: these year fields came from external/wd_members.json
                fstat['F24e_canh:' + '+'.join(f24e_fill) + ':' + str(old[0]) + '->' + str(st)] += 1
            fstat['F24_thanh_vien:' + (why or 'giu')] += 1
            if old[0] != st:
                fstat[f'F24_doi_trang_thai:{old[0]}->{st}'] += 1
                if len(fex['F24']) < N_EX:
                    fex['F24'].append({'nguoi': name_of(x['src']), 'nhom': name_of(x['dst']), 'cu': old[0], 'moi': st, 'ly_do': why,
                                       'tu_nam': s, 'den_nam': den_nam, 'nguon': sorted(ms)})
            if s:
                fstat['F24_co_tu_nam'] += 1
            if den_nam:
                fstat['F24_co_den_nam'] += 1
            if old[2] and yr(old[2]) != den_nam:
                fstat['F24_doi_den_nam'] += 1

    # F16: safety net for F1 / F3 (audit_edges_s123f E8: Ester Dean → Loreen, Gene Simmons → Simmons Records were dropped although a
    # page sentence states them). For every structured-only edge dropped by F1 / F3, look for a corpus sentence naming both endpoints
    # (link, recognised name, or – for a label – its name / redirect titles in the text of the artist's page) whose keyword family and
    # section allow that relation (filter_candidates.rels_of). If that pair was never read by step 3 FOR THAT RELATION (relation-aware
    # read set of step3_agents) the sentence is queued as a step-3 candidate (recall_queue_<ver>.jsonl, candidates format) instead of
    # the edge silently disappearing. The edge itself stays dropped until a reader confirms it.
    if F['F16'] and (f1_dropped or f3_dropped):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import filter_candidates as FC
        import step3_agents as S3
        read_rel = S3.read_pairs_rel(B)
        rev = {v: k for k, v in idmap.items()}
        todo = []   # (src raw, dst raw, original rel, reason)
        for i, e in f1_dropped:
            s, d = merge.get(e['src'], e['src']), merge.get(e['dst'], e['dst'])
            rel = REL.get(e['rel'])
            k = (s and d and rel) and ((min(idmap.get(s, s), idmap.get(d, d)), rel, max(idmap.get(s, s), idmap.get(d, d))) if rel in UNDIRECTED_APP
                                       else (idmap.get(s, s), rel, idmap.get(d, d)))
            if rel and k not in seen:
                todo.append((s, d, e['rel'], 'F1:' + '+'.join(sorted(set(e['methods']) & STRUCT_DROP))))
        for x in f3_dropped:
            todo.append((rev.get(x['src'], x['src']), rev.get(x['dst'], x['dst']), 'FOUNDED_LABEL', 'F3:' + '+'.join(x['methods'])))
        sents = [json.loads(l) for l in open(B / 'corpus' / 'sentences.jsonl', encoding='utf-8')]
        idx = collections.defaultdict(set)
        for j, s_ in enumerate(sents):
            for q in {s_['page'], *s_.get('mentions', []), *(s_.get('mentions_text') or [])}:
                idx[merge.get(q, q)].add(j)
        lt_all = json.load(open(D / 'types' / 'label_title_qid.json', encoding='utf-8'))

        def label_names(q):
            nm = {raw_nodes.get(q, {}).get('name', ''), *label_alias.get(q, [])} | {t for t, v in lt_all.items() if merge.get(v['qid'], v['qid']) == q}
            if LR:
                nm |= set(LR.names.get(q, ()))
            return [re.compile(r'(?<![\w&])' + re.escape(re.sub(r'\s*\(.*\)$', '', x)) + r'(?![\w&])') for x in nm if len(re.sub(r'\s*\(.*\)$', '', x)) >= 4]
        info = lambda q: raw_nodes.get(q) or ents.get(q) or {'name': q, 'type': '?'}
        queue, qn = collections.OrderedDict(), collections.Counter()
        for s, d, rel, why in todo:
            js = idx.get(s, set())
            if info(d).get('type') == 'LABEL':
                rx = label_names(d)
                js = {j for j in js if d in idx and j in idx[d] or any(r.search(sents[j]['text']) for r in rx)}
            else:
                js = js & idx.get(d, set())
            # a sentence of one of the two endpoints' own pages (on a third page both are usually items of a list: "worked with
            # producers Timbaland and Kanye West")
            js = [j for j in sorted(js) if sents[j]['page'] in (s, d) and rel in FC.rels_of(sents[j])]
            if not js:
                qn['F16_khong_co_cau:' + rel] += 1
                continue
            new = [j for j in js if rel not in read_rel.get((sents[j]['page'], sents[j]['text'], frozenset((s, d))), set())]
            if not new:
                qn['F16_cau_da_doc_cho_quan_he:' + rel] += 1
                continue
            qn['F16_xep_hang_doc:' + rel] += 1
            qn['F16_xep_hang_doc'] += 1
            for j in new:
                r = queue.setdefault(j, {'sid': j, 'page': sents[j]['page'], 'title': sents[j]['title'], 'section': sents[j]['section'],
                                         'kind': sents[j]['kind'], 'text': sents[j]['text'],
                                         'context_before': sents[j - 1]['text'][-300:] if j and sents[j - 1]['page'] == sents[j]['page'] else '',
                                         'context_after': sents[j + 1]['text'][:300] if j + 1 < len(sents) and sents[j + 1]['page'] == sents[j]['page'] else '',
                                         'pairs': []})
                p = next((p for p in r['pairs'] if {p['a'], p['b']} == {s, d}), None)
                if p:
                    p['hint'] = sorted(set(p['hint']) | {rel}); p['queue'] = sorted(set(p['queue']) | {why})
                else:
                    r['pairs'].append({'a': s, 'b': d, 'name_a': info(s).get('name'), 'name_b': info(d).get('name'), 'type_a': info(s).get('type'),
                                       'type_b': info(d).get('type'), 'hint': [rel], 'queue': [why]})
        qf = out / f'recall_queue_{ver}.jsonl'
        out.mkdir(parents=True, exist_ok=True)
        with open(qf, 'w', encoding='utf-8') as f:
            for r in queue.values():
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
        fstat.update(qn)
        fstat['F16_cau'] += len(queue)
        fstat['F16_cap'] += sum(len(r['pairs']) for r in queue.values())
        fex['F16'] = [{'cau': r['text'][:200], 'cap': [(p['name_a'], p['hint'], p['name_b'], p['queue']) for p in r['pairs']]}
                      for r in list(queue.values())[:N_EX]]

    # F26 (cum_vun_core1_b.md (ii) / proposal 8, c_linking): a nationality adjective in front of a noun ("Egyptian music",
    # "Egyptian composer Halim El-Dabh") was resolved to the same-name GROUP / ARTIST node (band "Egyptian" Q5348367). An evidence
    # sentence whose every occurrence of such an endpoint name is "<Name> <music noun>" (music, composer, singer, folk …) and whose name is one capitalized
    # demonym-shaped word (-ian / -ese / -ish / -ic / -i, or a demonym of fetch_external.DEMONYM) does not name that node: the evidence
    # is dropped; an edge left with no evidence (and no structured source) goes. --no-demonym-guard = off.
    if F['F26']:
        DEM = re.compile(r'^[A-Z][a-z]+(?:ian|ese|ish|ic|i)$')
        # QA4 #9: the suffix shape alone matched 97 band / artist names (Fugazi, Chic, Traffic, Yanni …); a name counts as a demonym
        # only when it is in fetch_external.DEMONYM or is a CAPITALISED dictionary word of that shape (/usr/share/dict: "Egyptian")
        _dict = set()
        if F['F26b']:
            for f_ in ('/usr/share/dict/american-english', '/usr/share/dict/british-english', '/usr/share/dict/words'):
                if Path(f_).exists():
                    _dict |= {w.strip() for w in open(f_, encoding='utf-8', errors='ignore') if w[:1].isupper()}
        is_dem = (lambda n: n.lower() in getattr(FX, 'DEMONYM', {}) or (DEM.match(n) and n in _dict)) if F['F26b'] else \
            (lambda n: DEM.match(n) or n.lower() in getattr(FX, 'DEMONYM', {}))
        dem_names = {nid: nn['name'] for nid, nn in nodes.items() if nn['type'] in ('NGUOI', 'NHOM_NHAC')
                     and is_dem(nn['name'])} if LR is not None else {}
        fstat['F26_ten_dang_quoc_tich'] = len(dem_names)
        if dem_names:
            keep_e = []
            for x in edges:
                hit = [nid for nid in (x['src'], x['dst']) if nid in dem_names]
                if not hit:
                    keep_e.append(x); continue
                def adj_only(t, nm):
                    occ = list(re.finditer(r'(?<!\w)' + re.escape(nm) + r'(?!\w)', t or ''))
                    return bool(occ) and all(re.match(r"\s+(?:music|musicians?|composers?|singers?|songs?|folk|bands?|artists?|rappers?|"
                                                      r"pop|rock|jazz|traditional|classical|culture|melod\w+|rhythms?|scales?|"
                                                      r"instruments?|styles?|diva|vocalists?|guitarists?|percussion|cinema|film)\b",
                                                      t[m.end():]) for m in occ)
                pv = x.get('provenance') or []
                bad = [p_ for p_ in pv if p_.get('text') and any(adj_only(p_['text'], dem_names[n]) for n in hit)]
                if not bad:
                    keep_e.append(x); continue
                rest = [p_ for p_ in pv if p_ not in bad]
                fstat['F26_tinh_tu_quoc_tich_bo_bang_chung'] += len(bad)
                if len(fex['F26']) < N_EX:
                    fex['F26'].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'cau': bad[0]['text'][:200]})
                if rest:
                    x['provenance'] = rest
                    # QA4 #9: F26 now runs BEFORE the finalisation loop; evidence text / methods of the dropped sentence go too
                    gone = {p_['text'] for p_ in bad}
                    for k_ in ('quote', 'trich'):
                        if x['attrs'].get(k_) in gone:
                            x['attrs'].pop(k_)
                    if not x['attrs'].get('quote'):
                        nq = next((p_.get('quote') or p_.get('text') for p_ in rest if p_.get('text')), None)
                        if nq:
                            x['attrs']['quote'] = nq
                    steps_left = {p_.get('step') for p_ in rest}
                    if 2 not in steps_left and any(p_.get('step') == 2 for p_ in bad):
                        x['methods'] = [m for m in x['methods'] if not str(m).startswith('pattern:')] or x['methods']
                    if 3 not in steps_left and any(p_.get('step') == 3 for p_ in bad):
                        x['methods'] = [m for m in x['methods'] if not str(m).startswith('agent:step3')] or x['methods']
                    keep_e.append(x)
                else:
                    fstat['F26_bo_canh:' + x['rel']] += 1
                    touched.update((x['src'], x['dst']))
            edges[:] = keep_e
    # F27 (G10, 18/12, opt-in --contributor-chain-guard): INSPIRED_BY evidence whose every mention of dst is the owner slot of a
    # contributor chain ("A's work on dst's song inspired …") is dropped; an edge left without evidence goes (see f27_chain_only).
    if F['F27']:
        keep_e = []
        for x in edges:
            if x['rel'] not in ('TRUYEN_CAM_HUNG', 'SAN_XUAT_CHO'):
                keep_e.append(x); continue
            dn = nodes.get(x['dst']) or {}
            forms = f27_forms(dn.get('name') or '', sorted(dn.get('alias_gop') or ()))
            test = f27_chain_only if x['rel'] == 'TRUYEN_CAM_HUNG' else f27_cover_only
            pv = x.get('provenance') or []
            bad = [p_ for p_ in pv if p_.get('text') and test(p_['text'], forms)]
            if not bad:
                keep_e.append(x); continue
            rest = [p_ for p_ in pv if p_ not in bad]
            fstat['F27_chuoi_dong_gop_bo_bang_chung' if x['rel'] == 'TRUYEN_CAM_HUNG' else 'F27b_ban_cover_bo_bang_chung'] += len(bad)
            if len(fex['F27']) < N_EX:
                fex['F27'].append({'src': name_of(x['src']), 'rel': x['rel'], 'dst': name_of(x['dst']), 'cau': bad[0]['text'][:200],
                                   'con_bang_chung': len(rest)})
            if rest:
                x['provenance'] = rest
                gone = {p_['text'] for p_ in bad}
                for k_ in ('quote', 'trich'):
                    if x['attrs'].get(k_) in gone or any(x['attrs'].get(k_) and x['attrs'][k_] in g for g in gone):
                        x['attrs'].pop(k_)
                if not x['attrs'].get('quote'):
                    nq = next((p_.get('quote') or p_.get('text') for p_ in rest if p_.get('text')), None)
                    if nq:
                        x['attrs']['quote'] = nq
                keep_e.append(x)
            else:
                fstat['F27_bo_canh:' + x['rel']] += 1
                touched.update((x['src'], x['dst']))
        edges[:] = keep_e
    for x in edges:
        struct = all(str(m).startswith(STRUCT_PREFIX) for m in x['methods']) and x['_steps'] == {1}
        x['group'] = 'CAU_TRUC' if struct else ('CAU_VAN' if 1 not in x['_steps'] else 'CAU_TRUC+CAU_VAN')
        # the version goes to its own attribute; an existing nguon_bo_sung (audit_verified_1712 …) is the load / rollback tag and stays
        # (an edge that also has evidence from another step keeps the version as nguon_bo_sung, so rolling back the tag never removes
        # step-1/2/3 evidence; the extra tag is kept in nguon_bo_sung_kem)
        x['attrs']['phien_ban'] = ver
        tag = x['attrs'].get('nguon_bo_sung')
        if not tag or tag == ver or x['_steps'] != {AUDIT_STEP}:
            if tag and tag != ver:
                x['attrs']['nguon_bo_sung_kem'] = tag
            x['attrs']['nguon_bo_sung'] = ver
        x['attrs']['buoc'] = sorted(x.pop('_steps'))
        x.pop('_tx', None)
        x.pop('_src', None)
        if x['attrs'].get('cha_me') and x['attrs']['cha_me'] not in (x['src'], x['dst']):
            x['attrs'].pop('cha_me')
        ev = evidence_of(x)
        if ev:
            x['attrs'].setdefault('trich', ev[:1000])
    for nid, q in genre_qid.items():
        if not nodes[nid]['name_vi'] and vi.get(q):
            nodes[nid]['name_vi'] = vi[q]
        nodes[nid]['qid'] = nodes[nid]['qid'] or q

    # QA4 #3: node universe BEFORE any pruning (F25b, isolated-after-filter, F25) – eval_run scores R_tx against it, so pruning a
    # degree-0 node never moves a gold edge out of the R_tx denominator (nodes_truoc_cat_<ver>.csv: node_id, name, type, qid)
    pre_prune = [(nid, nn['name'], nn['type'], nn.get('qid') or '') for nid, nn in nodes.items()]
    # F25b: a non-core GROUP / ARTIST node that is a list page or a generic lower-case concept ("list of band members of Anthrax",
    # "girl group") is not an entity of the network (expand_entities typed it from a member / genre slot): node and edges go.
    if F['F25']:
        GENERIC = {'group', 'band', 'orchestra', 'choir', 'ensemble', 'girl', 'boy', 'big', 'supergroup', 'duo', 'trio', 'quartet',
                   'quintet', 'vocal', 'pop', 'rock', 'music', 'idol', 'boy band', 'girl group'}
        gen_ids = {nid for nid, nn in nodes.items() if nn['type'] in ('NGUOI', 'NHOM_NHAC') and nn.get('mo_rong') and
                   (re.match(r'(?i)list of\b|.*\bdiscography\b', nn['name']) or
                    (nn['name'] == nn['name'].lower() and len(nn['name'].split()) >= 2 and all(w in GENERIC for w in nn['name'].split())))}
        if gen_ids:
            n0 = len(edges)
            edges[:] = [x for x in edges if x['src'] not in gen_ids and x['dst'] not in gen_ids]
            fstat['F25b_bo_canh_nut_chung_chung'] += n0 - len(edges)
            for nid in gen_ids:
                fstat['F25b_bo_nut_chung_chung:' + nodes[nid]['type']] += 1
                fex['F25b'].append({'ten': nodes[nid]['name'], 'loai': nodes[nid]['type']}) if len(fex['F25b']) < N_EX else None
                del nodes[nid]

    # --- write
    deg = collections.Counter()
    for x in edges:
        deg[x['src']] += 1
        deg[x['dst']] += 1
    for q in touched:   # nodes isolated by F1–F5 (labels, genres, expanded nodes; core artists stay)
        nid = idmap.get(q, q)
        n = nodes.get(nid)
        if n and not deg[nid] and (n['type'] in ('CONG_TY', 'DONG_NHAC') or n['mo_rong']):
            del nodes[nid]
            fstat['bo_nut_co_lap_sau_loc:' + n['type']] += 1
    # F25 (cum_vun_core1_b.md proposal A): every non-core node left with degree 0 goes, not only those in `touched`. step1_nodes
    # loads all 13 k enrichment entities, so ~1 000 expansion nodes (and generic / "list of" pages typed GROUP: orchestra, big
    # band) had no edge at all and only inflated the isolated-node count. Core artists (own corpus page) always stay.
    if F['F25']:
        for nid in [k for k, n in nodes.items() if not deg[k] and n.get('mo_rong')]:
            fstat['F25_bo_nut_mo_rong_bac_0:' + nodes[nid]['type']] += 1
            del nodes[nid]
    out.mkdir(parents=True, exist_ok=True)
    # QA fix 1 (2.1): the input files this version was built from (path + md5), so intl/eval_run.py scores the step files of THIS
    # version and refuses to score when they changed since
    def _md5(pth):
        import hashlib
        h = hashlib.md5()
        with open(pth, 'rb') as fh:
            for blk in iter(lambda: fh.read(1 << 20), b''):
                h.update(blk)
        return h.hexdigest()
    _inp = {'step1': B / 'step1_edges.jsonl', 'step2': B / f'step2_edges{a.step2_suffix}.jsonl',
            'step3': Path(a.step3_file) if a.step3_file else B / 'step3_edges.jsonl', 'corpus_sentences': B / 'corpus' / 'sentences.jsonl'}
    if not a.no_external:
        _inp['external'] = X / 'edges.jsonl'
    if F['F19']:
        _inp['audit'] = Path(a.audit_file)
    # QA Review 2 (1.2): every other file the build reads, with md5 (sqlite: + row counts / max rowid per table; dirs: one entry per
    # file). The first six keys keep their old names / layout (eval_run --score-from steps reads step2 / step3).
    import freeze_inputs as FI
    for i in (1, 2, 3):
        _inp[f'step{i}_nodes'] = B / f'step{i}_nodes.json'
    _inp.update({'step1_merge': B / 'step1_merge.json', 'step1_alias': B / 'step1_alias.json', 'corpus_dir': B / 'corpus',
                 'sqlite_enwiki': Path(a.sqlite), 'artists': D / 'artists.json', 'vi_label_overrides': D / 'vi_label_overrides.json',
                 'types_genre_ok': D / 'types' / 'genre_ok.json', 'types_label_ok': D / 'types' / 'label_ok.json',
                 'types_label_title_qid': D / 'types' / 'label_title_qid.json',
                 'expand_extra_entities': D / 'expand' / 'extra_entities.json', 'expand_cache_sqlite': D / 'expand' / 'cache.sqlite',
                 'merge_entities': D / 'merge_entities.json', 'edge_reattach': D / 'edge_reattach.json',
                 'external_wd_members': D / 'external' / 'wd_members.json',
                 'fx_loc_corpus_artists': D / 'loc' / 'corpus' / 'artists.json', 'fx_loc_step1_edges': D / 'loc' / 'step1_edges.jsonl'})
    if not a.no_external:
        _inp.update({'external_new_nodes': X / 'new_nodes.json', 'external_extra_nodes': X / 'extra_nodes.json'})
    _files = {k: {'path': str(Path(v).resolve()), 'md5': _md5(v) if Path(v).exists() else None} for k, v in _inp.items()
              if k in ('step1', 'step2', 'step3', 'corpus_sentences', 'external', 'audit')}
    _files.update({k: FI.entry(v) for k, v in _inp.items() if k not in _files})
    (out / f'inputs_{ver}.json').write_text(json.dumps(
        {'version': ver, 'src_dir': str(B.resolve()), 'data_dir': str(D.resolve()), 'argv': sys.argv[1:],
         'freeze': {'manifest': a.freeze, 'verified': bool(a.freeze)} if a.freeze else None,
         'flags': F, 'files': _files}, ensure_ascii=False, indent=1), encoding='utf-8')
    cols = ['node_id', 'name', 'type', 'node_group', 'subtypes', 'has_page', 'page_id', 'url', 'aliases', 'degree', 'phien_ban', 'name_vi', 'qid', 'mo_rong']
    tt = {}
    with open(out / f'nodes_truoc_cat_{ver}.csv', 'w', encoding='utf-8', newline='') as f:
        w_ = csv.writer(f)
        w_.writerow(['node_id', 'name', 'type', 'qid'])
        w_.writerows(pre_prune)
    with open(out / f'nodes_{ver}.csv', 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for nid, n in nodes.items():
            art = arts.get(n['qid']) or {}
            occ = {o.lower() for o in art.get('occupations') or []}
            subs = [c for c, keys in SUBTYPE if occ & keys] if n['type'] == 'NGUOI' else []
            title = art.get('title')
            aliases = [x for x in {n['name_vi'], title, *n.get('alias_gop', [])} if x and x != n['name']]
            w.writerow({'node_id': nid, 'name': n['name'], 'type': n['type'], 'node_group': NODE_GROUP[n['type']], 'subtypes': '|'.join(subs),
                        'has_page': '1' if title else '0', 'page_id': '',
                        'url': 'https://en.wikipedia.org/wiki/' + quote(title.replace(' ', '_')) if title else '',
                        'aliases': '|'.join(sorted(aliases)), 'degree': deg[nid], 'phien_ban': ver, 'name_vi': n['name_vi'], 'qid': n['qid'],
                        'mo_rong': '1' if n['mo_rong'] else '0'})
            t = {k: v for k, v in (('name_vi', n['name_vi']), ('qid', n['qid'])) if v}
            if t:
                tt[nid] = t
    with open(out / f'edges_{ver}.jsonl', 'w', encoding='utf-8') as f:
        for x in edges:
            f.write(json.dumps({k: x[k] for k in ('src', 'rel', 'dst', 'group', 'directed', 'methods', 'nam_trong_cau', 'attrs', 'provenance')},
                               ensure_ascii=False) + '\n')
    (out / f'thuoc_tinh_{ver}.json').write_text(json.dumps(tt, ensure_ascii=False), encoding='utf-8')

    # --- report
    nt = collections.Counter(n['type'] for n in nodes.values())
    rt = collections.Counter(x['rel'] for x in edges)
    sub = collections.Counter((x['rel'], x['attrs'].get('quan_he')) for x in edges if x['rel'] == 'NGUOI_THAN')
    iso = sum(1 for nid in nodes if not deg[nid])
    print(f'{ver} <- {B}')
    print('  in :', {k: v for k, v in stats.items() if k.endswith('_in')}, '| bo/gop:', {k: v for k, v in stats.items() if not k.endswith('_in')})
    print(f'  nút {len(nodes)} {dict(nt)} | cô lập {iso} | có name_vi {sum(1 for n in nodes.values() if n["name_vi"])} | '
          f'mo_rong {sum(1 for n in nodes.values() if n["mo_rong"])}')
    print(f'  nút tạo cho đầu mút thiếu {sum(added.values())}:', dict(added))
    print('  cạnh có nguồn ngoài:', sum(1 for x in edges if EXT_STEP in x['attrs']['buoc']),
          '| chỉ nguồn ngoài:', sum(1 for x in edges if x['attrs']['buoc'] == [EXT_STEP]))
    print(f'  cạnh {len(edges)} {dict(rt.most_common())} | NGUOI_THAN {dict(sub)}')
    print('  nhóm:', dict(collections.Counter(x['group'] for x in edges)))
    ok = {'nút ≥ 2000': len(nodes) >= 2000, 'cạnh ≥ 5000': len(edges) >= 5000, 'loại ≥ 10': len(rt) >= 10}
    print('  yêu cầu:', {k: ('ĐẠT' if v else 'CHƯA') for k, v in ok.items()}, f'({len(rt)} loại)')
    if f21_moved:
        with open(out / f'f21_moved_{ver}.jsonl', 'w', encoding='utf-8') as f:
            for r in f21_moved:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    if any(F.values()) or fstat:
        (out / f'filters_{ver}.json').write_text(json.dumps({'flags': F, 'counts': dict(sorted(fstat.items())), 'examples': fex},
                                                            ensure_ascii=False, indent=1), encoding='utf-8')
        print('  lọc:', {k: v for k, v in F.items()}, '|', {k: v for k, v in sorted(fstat.items()) if ':' not in k or k.startswith('bo_nut')})
    print('  ->', out)


if __name__ == '__main__':
    main()
