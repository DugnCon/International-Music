"""International music network – step 3: final artist set, sections, infobox and linked sentences.

- Final set: persons whose Wikidata occupations (P106) include a music occupation; groups (P31 band / group / duo …); citizens of
  Vietnam excluded (P27 / P495 = Q881). Removes non-musicians that slipped in through film genres (Walt Disney, Spielberg…).
- Sections (by heading, any level): STYLE = "Musical style and influences" and variants (musical style, influences, artistry,
  musicianship, songwriting), LEGACY = legacy / influence on others (direction reversed), CAREER = career / life and career /
  history / biography and their sub-sections.
- Infobox (musical artist): genre, label, associated_acts, current_members, past_members, years_active, origin.
- Sentences: refs and templates removed, wikilinks kept → each sentence carries its link targets; a link is an entity when it is an
  artist / group of the set, or a record label (Wikidata P264 values of the set, or a linked page whose title looks like a label).
Output: data/intl/corpus/{artists,infobox,sentences}.jsonl

Run: python3 intl/build_corpus.py               # filtered set → data/intl/loc/corpus
     python3 intl/build_corpus.py --khong-loc    # every fetched page (to compare) → data/intl/raw/corpus
     --out DIR (another dir) · --no-business (or INTL_BUSINESS=0): no BUSINESS sections (old section rule)
Sections of kind BUSINESS (own heading business / ventures / entrepreneur / record label(s) / a label name) feed FOUNDED_LABEL and
LABEL_DISPUTE only. entities.jsonl: persons get 'aliases' (real names from redirects stated in the lead / infobox), labels get
'strict_label' (Wikidata record label).
"""
import collections
import json
import os
import re
import sqlite3
import unicodedata
import zlib
from pathlib import Path

import mwparserfromhell as mw

import node_guards   # intl/node_guards.py: person scope, infobox field boundary, label guards (audit_nodes 17/12)

ROOT = Path(__file__).resolve().parents[1]
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
DB = D / 'enwiki_intl.sqlite'
OUT = D / 'loc' / 'corpus'      # filtered (international singers / songwriters); --khong-loc → data/intl/raw/corpus
# ---- node fixes from reports/intl/verify/audit_nodes.md (17/12). Each one has its own flag; '0' restores the old rule exactly.
#   INTL_PERSON_SCOPE  core person filter by the lead sentence's occupation nouns (music context only; non-music primary job out)
#   INTL_IB_FIELD      an infobox field is read only up to its own boundary (no nested infobox / non-list template inside it)
#   INTL_LABEL_GUARDS  LABEL nodes: P31 / description / name deny (publishers, agencies, venues, people, works…), stub label-name test,
#                      piped label links, tightened LABEL_NAME fallback
#   INTL_GUARDS_V2     enrichment guards: wider MUSIC_OCC / GROUP_P31, music_person by occupation families, type-changing redirects
PERSON_SCOPE = os.environ.get('INTL_PERSON_SCOPE', '1') != '0'
IB_FIELD_FIX = os.environ.get('INTL_IB_FIELD', '1') != '0'
LABEL_GUARDS = os.environ.get('INTL_LABEL_GUARDS', '1') != '0'
GUARDS_V2 = os.environ.get('INTL_GUARDS_V2', '1') != '0'
#   INTL_IB_PEOPLE     person infobox fields current_member_of / past_member_of / spouse / partner / relatives / children / parents
#                      (audit trich_sot_B): infobox.jsonl rows gain these fields with per-link notes and touring evidence; step 1 turns
#                      them into MEMBER_OF / SPOUSE_OF / RELATIVE_OF
IB_PEOPLE = os.environ.get('INTL_IB_PEOPLE', '1') != '0'
# ---- recall round X (18/12, trich_sot_pr2_gold §3.1 / §7 #2, trich_sot_pr2_blind §5.3 / §5.5, audit B #5). Every flag is OFF by default
# ('0' = the core_v1 rule exactly); the corpus_core_v2 run turns on the ones that passed their 20-sample gate (work/recall_X/).
#   INTL_X_LOWPAGE_PROSE  the "lower-case word of the page" blocker of one-word aliases is computed on prose only (no refs, templates,
#                         URLs, link targets): Coldplay / Audioslave / Bee Gees were blocked by ".../artists/coldplay/" in a cite url
#   INTL_X_THE_CI         a "The X" alias also matches "the X" (the Pogues, the Ronettes)
#   INTL_X_HYPHEN         an alias may be followed by a role suffix: Timbaland-produced, Buckingham-produced, -penned, -written, -led
#   INTL_X_PAGENAMES      names of LABEL entities linked elsewhere on the page also match without the label suffix Records /
#                         Recordings / Entertainment / Music (Innervision) – page-unique, low_page rule, not glued to another
#                         capitalised word, a one-word base only in a sentence with label context (sign / contract / album …)
#   INTL_X_PAGENAMES_THE  GROUP names without "The" (Beatles) – gate 17/20, OFF (song / show titles: "Time for Miracles")
#   INTL_X_REALNAME       real-name aliases (entities.jsonl 'aliases') of persons linked on the page (Robert Diggs = RZA), full only
#   INTL_X_REALNAME_SUR   + their surnames (Osterberg = Iggy Pop) – gate 13/20, OFF (Johnson = Rick James, Gershwin's "George")
#   INTL_X_GAZETTEER      full person name (ARTIST, person-shaped) unique in the entity set matches on every page even without a
#                         wikilink there (Phil Ramone, Dinah Washington) – gate 15/20, OFF (show / film titles "Later... with Jools
#                         Holland", "Butch Cassidy and the Sundance Kid"; namesakes: critic Tony Palermo)
#   INTL_X_SPLIT_BANG     split_sents does not split at a "!" inside a wikilink or inside a known entity name (Lookout! Records)
#   INTL_X_EARLY_CAREER   an EARLY heading that says "career", or carries a year range on a GROUP page (or with a career word: formation,
#                         band, debut …) and is not only childhood / education / family, is CAREER ("Early life and career", W.A.S.P.
#                         "Early years (1982–1985)"); a person's "Early years (1913–1938)" stays EARLY
#   --aux-entities FILE   auxiliary endpoint entities from intl/aux_entities.py (cache QIDs without English label, stale
#                         extra_entities, occupation evidence) loaded as enrichment nodes (mo_rong, aux)
_xf = lambda k: os.environ.get(k, '0') == '1'
X_LOWPAGE_PROSE, X_THE_CI, X_HYPHEN, X_PAGENAMES = _xf('INTL_X_LOWPAGE_PROSE'), _xf('INTL_X_THE_CI'), _xf('INTL_X_HYPHEN'), _xf('INTL_X_PAGENAMES')
X_REALNAME, X_GAZETTEER, X_SPLIT_BANG, X_EARLY_CAREER = _xf('INTL_X_REALNAME'), _xf('INTL_X_GAZETTEER'), _xf('INTL_X_SPLIT_BANG'), _xf('INTL_X_EARLY_CAREER')
# sub-flags (gate 18/12): the "without The" part of PAGENAMES and the surname part of REALNAME failed their gate → separate flags
X_PAGENAMES_THE, X_REALNAME_SUR = _xf('INTL_X_PAGENAMES_THE'), _xf('INTL_X_REALNAME_SUR')
X_ROLE_SUFFIX = r'-(?:co-)?(?:produced|penned|written|led|fronted|helmed|composed|influenced|inspired|backed|signed|era)\b'
X_LABEL_SUFFIX = re.compile(r'\s+(?:Records|Recordings|Entertainment|Music(?: Group| Entertainment)?)(?:,? Inc\.?)?$')
X_LABEL_CTX = re.compile(r'(?i)\b(?:sign|label|contract|deal|imprint|distribut|dropped|catalog|royalt|su(?:ed|ing|e)\b|lawsuit|'
                         r'releas|record(?:ed|ing)? (?:for|with|on)|album|single|EP\b)')
X_YEAR_RANGE = re.compile(r'\b(?:1[89]|20)\d\d\s*[–—-]\s*(?:(?:1[89]|20)?\d\d|present)\b')
X_ONLY_CHILDHOOD = re.compile(r'(?i)childhood|education|upbringing|family|schooling|early life|^life\b|youth|birth')
X_CAREERISH = re.compile(r'(?i)career|formation|band|group|music|rise|debut|beginnings|signing|record')

MUSIC_OCC_V1 = re.compile(r'(?i)singer|musician|rapper|record producer|music producer|songwriter|composer|guitarist|drummer|bassist|pianist|keyboardist|'
                          r'\bdj\b|disc jockey|vocalist|instrumentalist|beatmaker|lyricist|violinist|saxophonist|trumpeter|frontman|bandleader')
# + conductors / classical musicians / arrangers / more instrumentalists (Lorin Maazel, Heinz Holliger, Persichetti were rejected)
MUSIC_OCC_V2 = re.compile(MUSIC_OCC_V1.pattern + r'|conductor|music director|musical director|arranger|orchestrator|oboist|percussionist|cellist|'
                          r'organist|flautist|flutist|harpist|harpsichordist|clarinetist|clarinettist|trombonist|bassoonist|accordionist|banjoist|'
                          r'mandolinist|fiddler|violist|tubist|hornist|chansonnier|recording artist|choirmaster|tenor\b|soprano|baritone|'
                          r'mezzo-soprano|contralto|countertenor|turntablist|beatboxer')
GROUP_P31_V1 = re.compile(r'(?i)band|musical group|duo|trio|girl group|boy band|music ensemble|vocal group|supergroup|quartet')
# + "musical ensemble" (The Blue Caps: 'music ensemble' did not match it), production teams (Stargate, Xenomania, The Matrix), solo projects
GROUP_P31_V2 = re.compile(GROUP_P31_V1.pattern + r'|musical ensemble|production team|production duo|musical project|orchestra')
MUSIC_OCC = MUSIC_OCC_V2 if GUARDS_V2 else MUSIC_OCC_V1
GROUP_P31 = GROUP_P31_V2 if GUARDS_V2 else GROUP_P31_V1
# non-music occupations collapse into one family each ("film actor", "television actor", "voice actor" = one actor), generic ones drop
_OCC_FAMILY = [(re.compile(r'(?i)\bactor|\bactress'), 'actor'), (re.compile(r'(?i)\bdirector\b|filmmaker'), 'director'),
               (re.compile(r'(?i)\b(film|television|tv|theatrical|executive|stage) producer'), 'producer'),
               (re.compile(r'(?i)writer|author|novelist|essayist'), 'writer'), (re.compile(r'(?i)\bmodel\b'), 'model'),
               (re.compile(r'(?i)presenter|\bhost\b|personality'), 'presenter')]
_OCC_GENERIC = re.compile(r'(?i)^(artist|performing artist|entertainer|performer|celebrity)$')


def music_person(occupations):
    """music evidence for a person from Wikidata P106 labels (in Wikidata order): at least one music occupation AND music is the main
    career – the first listed occupation is a music one, or music occupations are at least as many as the others (drops actors /
    directors / politicians / writers who also have "singer" or "composer" somewhere in P106).
    GUARDS_V2: "the others" are counted by family (actor variants once, generic 'artist' / 'entertainer' not at all), so a singer whose
    list starts with actor (Al Jolson, Maurice Chevalier, Steve Lawrence) passes when its music occupations outnumber the families;
    an actor with one 'singer' entry among five actor variants (Jeremy Irons, Ben Kingsley) does not. The old rule still accepts."""
    occ = [o for o in occupations or [] if o]
    m = sum(1 for o in occ if MUSIC_OCC.search(o))
    if not GUARDS_V2:
        return m > 0 and (bool(MUSIC_OCC.search(occ[0])) or m >= len(occ) - m)
    if not m:
        return False
    if MUSIC_OCC.search(occ[0]) or m >= len(occ) - m:
        return True
    music = {o.lower() for o in occ if MUSIC_OCC.search(o)}
    other = {next((f for rx, f in _OCC_FAMILY if rx.search(o)), o.lower()) for o in occ
             if not MUSIC_OCC.search(o) and not _OCC_GENERIC.match(o)}
    return len(music) > len(other)


# ---- enrichment guards (web_check_trich_sot 17/12, part B: redirects that change the entity type, "music company" labels, comedy /
# fictional / tribute groups). Shared by intl/expand_entities.py and the extra_entities loading below; INTL_EXTRA_GUARDS=0 disables.
EXTRA_GUARDS = os.environ.get('INTL_EXTRA_GUARDS', '1') != '0'
# (restored 17/12 by the step1 fix: these 16 definitions were lost when SURNAME_GUARD was inserted; extra_type_ok / title_ok /
#  title_type_hint raised NameError)
LABEL_P31_STRICT = re.compile(r'(?i)record label|record company')            # not a bare "music company" (publishers, funds)
GROUP_P31_BAD = re.compile(r'(?i)comedy|comedic|fictional|tribute|parody|cover band')
_STOP = {'the', 'and', 'of', 'a', 'an', 'de', 'la', 'le', 'el', 'los', 'las', 'der', 'die', 'das', 'y', 'et', 'und'}
_PARTICLE = {'van', 'von', 'de', 'da', 'del', 'della', 'di', 'du', 'la', 'le', 'bin', 'al', 'el', 'dos', 'das', 'der', 'den', 'ter', 'y', 'st.'}
_HINT_SUFFIX = [(re.compile(r'(?i)\((?:[\w\s-]*\s)?(?:band|group|duo|trio|ensemble|orchestra)\)$'), 'GROUP'),
                (re.compile(r'(?i)\((?:[\w\s-]*\s)?(?:singer|musician|rapper|producer|composer|songwriter|guitarist|drummer|bassist|'
                            r'pianist|dj|vocalist|conductor|keyboardist|saxophonist|trumpeter|violinist|entertainer)\)$'), 'ARTIST'),
                (re.compile(r'(?i)\((?:[\w\s-]*\s)?(?:record label|label|records)\)$'), 'LABEL'),
                (re.compile(r'(?i)\((?:[\w\s-]*\s)?(?:song|single|album|ep|film|tv series|studio|company|publisher|musical|'
                            r'soundtrack|novel|book|magazine|festival|venue|tour)\)$'), 'OTHER')]
_HINT_OTHER = re.compile(r'(?i)\b(studios?|fund|publishing|publishers?|songs|management|sounds|interchange|pictures|films|television|'
                         r'magazine|festival|awards?|hall|arena|theatre|theater|university|college|school)\b')
_HINT_LABEL = re.compile(r'(?i)\b(records|recordings|label|music group|entertainment)\b')
_HINT_GROUP = re.compile(r'(?i)^the\s|\b(band|brass|orchestra|experience|brothers|sisters|boys|girls|crew|gang|quartet|quintet|trio|duo|'
                         r'ensemble|singers|choir|threes|allstars|all-stars|collective|project|sound system|machine|posse|squad|'
                         r'family|club|revue|players)\b|\s(?:&|and) the\s')
# gate_core1_step3 (Lana Del Rey: "Frank Sinatra" → Nancy Sinatra): a page alias that is only a person's SURNAME must not be the tail
# of ANOTHER person's name: a capitalised word glued to it (whitespace only, not the sentence's first word) that is neither a part of the
# entity's own name (Lloyd Webber, Van Heusen, Matt ~ Matthew, J. R. ~ J.R.) nor another alias of the page (Stock Aitken Waterman)
# rejects the match. Off: INTL_SURNAME_GUARD=0
SURNAME_GUARD = os.environ.get('INTL_SURNAME_GUARD', '1') != '0'


def surname_standalone(text, start, end, full, others=()):
    """the surname match text[start:end] can name the entity whose full name is `full` (see SURNAME_GUARD); `others` = the page's
    alias keys"""
    if full and full in text[max(0, start - len(full)):end + len(full)]:
        return True
    norm = lambda w: re.sub(r"[^\w]", '', unicodedata.normalize('NFKD', w).encode('ascii', 'ignore').decode()).lower()   # Céline ~ Celine
    own = [norm(t) for t in re.split(r'[\s.]+', full or '') if norm(t)]
    ok = lambda w: norm(w) and (any(t.startswith(norm(w)) or (len(t) >= 3 and norm(w).startswith(t)) for t in own)
                                or w.strip(".'") in others)
    before, after = text[:start], text[end:]
    pc = re.search(r"([A-Z][\w.'-]*)[^\S\n]+$", before)
    if pc and before[:pc.start()].strip() and not ok(pc.group(1)) \
            and not re.fullmatch(r"(?:[A-Z]\.){2,}|(?:Mr|Mrs|Ms|Dr|Sir|Dame|Lord|Lady|Saint|St)\.?|[\w.-]+'s?", pc.group(1)):
        # exempt: U.S. Jackson, Sir Elton, a possessive (the Drifters' Samwell, Wonder's Jackson)
        return False
    nx = re.match(r"[^\S\n]+([A-Z][\w.'-]*)", after)   # not after a possessive: "Bowie's Low" is fine
    return not (nx and not ok(nx.group(1)))


def name_tokens(t):
    t = re.sub(r'\s*\(.*\)$', '', t or '')
    return [w for w in re.findall(r'[^\W_]+', t.lower())]


def shares_name(t, name):
    """t and name share a word (articles / 'and' / 'of' aside), or one is the acronym of the other (AIR ↔ Associated Independent Recording)"""
    a, b = name_tokens(t), name_tokens(name)
    if (set(a) - _STOP) & (set(b) - _STOP):
        return True
    ca, cb = ''.join(a), ''.join(b)
    ia, ib = ''.join(w[0] for w in a), ''.join(w[0] for w in b)
    return bool(ca and cb) and (ca == cb or ca == ib or cb == ia or (len(ca) >= 2 and ca in {ib, ''.join(w[0] for w in b if w not in _STOP)}))


def title_type_hint(t):
    """the entity type a link title suggests by its form: ARTIST | GROUP | LABEL | OTHER (song / album / studio / fund …) | None"""
    t = (t or '').strip()
    for rx, h in _HINT_SUFFIX:
        if rx.search(t):
            return h
    base = re.sub(r'\s*\(.*\)$', '', t)
    if _HINT_OTHER.search(base):
        return 'OTHER'
    if _HINT_LABEL.search(base):
        return 'LABEL'
    if _HINT_GROUP.search(base):
        return 'GROUP'
    w = base.split()
    if any(x[:1].islower() and x.lower() not in _PARTICLE for x in w):
        return 'OTHER'     # a title-case phrase with function words ("Silver and Gold", "Monkey on My Back") = a work, not a name
    if 2 <= len(w) <= 4 and all(x[:1].isupper() or x.lower() in _PARTICLE for x in w) and not any(c.isdigit() for c in base):
        return 'ARTIST'    # person-shaped (Mos Def, Tim Simenon, Achinoam Nini)
    return None


def title_ok(title, typ, names):
    """a link title (or redirect) may stand for an entity of type typ named names[...] unless it shares no word with any of the names
    AND its form says another type (Tijuana Brass → Herb Alpert, Tim Simenon → Bomb the Bass, Sounds Interchange → Change Records,
    Silver and Gold → ASAP)
    GUARDS_V2: a redirect (title ≠ every name) that changes the entity type is rejected even when it shares a word (type_change)."""
    if not EXTRA_GUARDS:
        return True
    if GUARDS_V2 and type_change(title, typ, names):
        return False
    if any(shares_name(title, n) for n in names if n):
        return True
    h = title_type_hint(title)
    return h is None or h == typ


_GROUP_FORM = re.compile(r'(?i)\s(?:and|&)\s+the\s|\S/\S|\bfest\b|\((?:[\w\s-]*\s)?(?:band|group|duo|trio)\)$')
_AND_FORM = re.compile(r'(?i)\s(?:and|&|\+)\s|\S/\S')


def strong_hint(t):
    """title_type_hint without the weak shape rules (lower-case words = a work, 2–4 capitalised words = a person): only the
    disambiguator, the OTHER / LABEL / GROUP words and the group forms ("X and the Y", "X/Y", "… Fest")"""
    t = (t or '').strip()
    for rx, h in _HINT_SUFFIX:
        if rx.search(t):
            return h
    base = re.sub(r'\s*\(.*\)$', '', t)
    if _HINT_OTHER.search(base) or re.search(r'(?i)\bfest\b', base):
        return 'OTHER'
    if _HINT_LABEL.search(base):
        return 'LABEL'
    if _HINT_GROUP.search(base) or _GROUP_FORM.search(t):
        return 'GROUP'
    return None


def type_change(title, typ, names, fragment=False):
    """a redirect title whose form says another type than its target (audit_nodes §4): a group form (Frank Black and the Catholics,
    Rory Storm and the Hurricanes, The Jimi Hendrix Experience → a section of Jimi Hendrix) must not resolve to a person, a person
    (Robert Randolph (guitarist), Jerry Leiber, Kenny Gamble, Magoo) not to a duo / band named "X and Y", a studio / festival / publisher
    (Scepter Studios, OVO Fest, Roc Nation Publishing) not to a label. fragment=True (redirect to a section #): never group → person."""
    t = (title or '').split('#')[0].strip()
    if not t or any(norm(t) == norm(n) for n in names if n):
        return False                     # the entity's own title, not a redirect
    h = strong_hint(t)
    if typ == 'ARTIST':
        return h in ('GROUP', 'LABEL', 'OTHER') or bool(fragment and title_type_hint(t) != 'ARTIST')
    if typ == 'GROUP':
        if h in ('ARTIST', 'LABEL', 'OTHER'):
            return True
        target_and = any(_AND_FORM.search(n or '') for n in names)
        acronym = t.isupper() and len(t) <= 6
        return target_and and h != 'GROUP' and not _AND_FORM.search(t) and not acronym
    if typ == 'LABEL':
        return h in ('ARTIST', 'GROUP', 'OTHER')
    return False


def extra_type_ok(typ, p31, name=None):
    """entity-level guard on the Wikidata P31 labels of an extra entity: a LABEL must be a record label / record company (not a bare
    "music company"); a GROUP must not be a comedy / fictional / tribute act.
    INTL_LABEL_GUARDS: a LABEL is also not a promoter / retailer / nightclub / venue / publisher / agency (P31 deny set, or the name:
    Live Nation, Paradigm Talent Agency, Crush Management, WME, Prescription Songs → publishing …)"""
    if not EXTRA_GUARDS:
        return True
    p31 = [x for x in p31 or [] if x]
    if typ == 'LABEL':
        ok = any(LABEL_P31_STRICT.search(x) for x in p31)
        if ok and LABEL_GUARDS:
            ok = node_guards.label_verdict(name or '', p31) is None
        return ok
    if typ == 'GROUP':
        return not any(GROUP_P31_BAD.search(x) for x in p31)
    return True


def extra_ok(x):
    """post-filter of data/intl/expand/extra_entities.json rows (same rule as intl/expand_entities.py, so the output of an earlier run
    is cleaned too): ARTIST rows must pass music_person; GROUP / LABEL rows pass extra_type_ok (P31)."""
    t = x.get('type')
    return (t in ('GROUP', 'LABEL') and extra_type_ok(t, x.get('p31'), x.get('name'))) or (t == 'ARTIST' and music_person(x.get('occupations')))


def extra_titles(x):
    """titles of an extra entity that may be resolved to it (title_ok against its Wikidata name)"""
    return [t for t in x.get('titles', []) if title_ok(t, x.get('type'), [x.get('name')])]
STYLE = re.compile(r'(?i)\bstyles?\b|influences|artistry|musicianship|songwriting|musical influence|production style')
LEGACY = re.compile(r'(?i)legacy|influence on|impact|influence$')
CAREER = re.compile(r'(?i)career|history|biography|^life and|^early life and career|formation|beginnings|solo|reunion|hiatus|breakup|break-up|disband')
EXCLUDE = re.compile(r'(?i)^personal|^death|^later life and death|filmograph|discograph|videograph|bibliograph|^awards|^accolades|^honou?rs|chart history|release history|'
                     r'acting career|film career|television career|tv career|political career|business career|wrestling|^tours?$|concert tours')
EARLY = re.compile(r'(?i)^early (life|years)|childhood|upbringing|^background')
DISPUTE = re.compile(r'(?i)legal|lawsuit|litigation|controvers|dispute|feud|plagiarism|copyright')
YEAR = re.compile(r'\b(1[89]|20)\d\d(?:s|\b)')
# BUSINESS (17/12, user-approved after the business_exp experiment): sections about the artist's own companies, read ONLY for
# FOUNDED_LABEL / LABEL_DISPUTE (step 2 / filter_candidates / step 3). A section is BUSINESS only by its OWN heading (business /
# ventures / entrepreneur(ship) / record label(s), or the heading is the name of a label), and only where the old rules gave it no
# kind (never replaces CAREER / STYLE …, so nothing read before is lost); sub-sections never inherit it (Philanthropy, Fashion,
# Acting, Activism, Endorsements under "Business ventures" stay out). Pure "Endorsements" / "Products" / "Fashion" headings do not
# match and stay excluded. "Business career" (an EXCLUDE term) becomes BUSINESS. --no-business / INTL_BUSINESS=0 turns it off.
BUSINESS_ON = os.environ.get('INTL_BUSINESS', '1') != '0'
BUSINESS = re.compile(r'(?i)\bbusiness|\bventures?\b|\bentrepreneur|\brecord(?:ing)? labels?\b|^(?:(?:own|new|independent) )?(?:record )?labels?$')
BIZ_CAREER = re.compile(r'(?i)business career')


def section_kind(head, parent, business=False, label_name=None, is_group=False):
    """kind of a section from its own heading, else inherited from the parent (CAREER / STYLE only). business=False gives exactly the
    old rule; business=True adds BUSINESS where the old rule gave None (label_name(head) → True when the heading names a label)."""
    hx = BIZ_CAREER.sub('', head) if business else head
    if EXCLUDE.search(hx):
        return None
    for k, rx in (('STYLE', STYLE), ('LEGACY', LEGACY), ('DISPUTE', DISPUTE), ('EARLY', EARLY)):
        if rx.search(head):
            if k == 'EARLY' and X_EARLY_CAREER and (re.search(r'(?i)career', head) or (
                    X_YEAR_RANGE.search(head) and (is_group or X_CAREERISH.search(head))
                    and (not X_ONLY_CHILDHOOD.search(head) or X_CAREERISH.search(head)))):
                return 'CAREER'
            return k
    if CAREER.search(hx) or YEAR.search(head):
        return 'CAREER'
    if business and hx != head:
        return 'BUSINESS'          # "Business career" (excluded before)
    inherited = parent if parent in ('CAREER', 'STYLE') else None
    if business and inherited is None and (BUSINESS.search(head) or (label_name is not None and label_name(head))):
        return 'BUSINESS'
    return inherited


REAL_NAME_FIELDS = ('birth_name', 'name', 'alias', 'also_known_as', 'native_name')


def real_name_text(wt):
    """plain text where a person's real name is stated: the article lead (parentheses kept: "Elton John (born Reginald Kenneth
    Dwight)") and the infobox birth_name / name / alias fields"""
    w = re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt)
    lead = re.split(r'\n==', w, 1)[0]
    code = mw.parse(lead, skip_style_tags=True)
    out = []
    for tp in code.filter_templates(recursive=False):
        if str(tp.name).strip().lower().startswith('infobox'):
            out += [tp.get(f).value.strip_code(keep_template_params=True) for f in REAL_NAME_FIELDS if tp.has(f)]
        if not KEEP_TPL.match(str(tp.name).strip()):
            try:
                code.remove(tp)
            except ValueError:
                pass
    paras = [p for p in (render(x)[0].strip() for x in str(code).split('\n\n')) if p]
    out.append(' '.join(paras)[:800])
    return ' '.join(out)


def real_names(titles, own_name, text):
    """redirect titles of a person that are their real / other names: person-shaped (2–5 capitalised words, no digits, quotes or
    brackets), not the page name, and every word of 2+ letters is stated in the lead / infobox name fields (Kenneth Edmonds →
    Babyface; drops redirects of relatives, albums and misspellings: Rumi Carter, Jayden James Federline → their parent)"""
    words = set(re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", text or ''))
    out = []
    for t in titles:
        if re.search(r'[\d"“”(),:/@+&]', t) or norm(t) == norm(own_name) or norm(t) == norm(re.sub(r'\s*\(.*\)$', '', own_name)):
            continue
        w = t.split()
        if not 2 <= len(w) <= 5 or not all(x[:1].isupper() or x.lower() in _PARTICLE for x in w):
            continue
        if title_type_hint(t) not in ('ARTIST', None):   # the artist's label / band / studio redirecting to them (Wall Recordings → Afrojack)
            continue
        toks = [x for x in re.findall(r"[^\W\d_]+(?:['-][^\W\d_]+)*", t) if len(x) >= 2]
        if len(toks) >= 2 and all(x in words for x in toks):
            out.append(t)
    return out
LABEL_TITLE = re.compile(r'(?i)records\b|recordings\b|\bmusic\b|entertainment|label|sony|universal|warner|emi\b|capitol|columbia|atlantic|interscope|'
                         r'def jam|island|virgin|geffen|epic|rca\b|motown|parlophone|polydor|elektra|decca|mercury|republic|big machine|xl recordings|sub pop')
LABEL_STRICT = re.compile(r'(?i)^(?!.*\b(award|awards|hall|festival|college|school|university|chart|charts|song|album|ep|single|film|magazine)\b).*\b(records|recordings|music group|music entertainment)(\s*\(.*\))?$')
MUSIC_IB = re.compile(r'(?i)\{\{\s*infobox[ _]+(musical[ _]+artist|classical[ _]+composer|composer|singer|band|rapper|dj)\b')
MUSIC_NOUN = re.compile(r'(?i)\b(singer|songwriter|singer-songwriter|musician|rapper|composer|conductor|pianist|guitarist|drummer|bassist|'
                        r'violinist|cellist|organist|saxophonist|trumpeter|keyboardist|vocalist|tenor|baritone|bass-baritone|soprano|mezzo-soprano|'
                        r'contralto|countertenor|\bDJ\b|disc jockey|record producer|music producer|producer and|lyricist|band|duo|group|'
                        r'crooner|frontman|bandleader|chansonnier|yodeler|beatboxer|turntablist|music executive)\b')
LABEL_NAME = re.compile(r'(?i)^(?!.*\b(list of|discography|album|song|single|film|award|tour)\b).*\b(records|recordings|music|label)\b')
SENT = re.compile(r'[.!?]["”’\')]*\s+(?=["“(]?[A-Z0-9])')
ABBR = re.compile(r'(?:\b(?:Dr|St|Mr|Mrs|Ms|Jr|Sr|vs|No|Nos|Vol|feat|ft|Inc|Co|Bros|Ltd|Mt|Ft|Lt|Sgt|Gen|Col|Capt|Rev|Prof|Op|pp|ca|c|approx|Corp|Ave|Pt)\.|\b[A-Z]\.|(?:\b[A-Za-z]\.){2,})$')
KEEP_TPL = re.compile(r"(?i)^(nowrap|lang|langx|ill|interlanguage link|translation|korean|nihongo|abbr|sic|not a typo|small|nobr|'|'s|'\"|nbsp|nbs|snd|ndash|mdash|spaces|thinspace|convert|usd|us\$|blockquote|quote|as of)$")
NS = re.compile(r'(?i)^\s*(file|image|category|media|wikt|wiktionary|s|commons):')


def split_sents(t, spans=(), bang=()):
    """sentence spans; spans (link spans of t) / bang (entity names with an inner "!") only used with INTL_X_SPLIT_BANG"""
    out, start = [], 0
    for m in SENT.finditer(t):
        if ABBR.search(t[start:m.start() + 1]):
            continue
        p = m.start()
        if X_SPLIT_BANG and t[p] == '!' and (any(sb <= p < se - 1 for sb, se, *_ in spans) or
                                             any(t[p - i:p - i + len(n)] == n for n, i in bang)):
            continue
        out.append((start, m.end())); start = m.end()
    out.append((start, len(t)))
    return out


def tpl_text(tp):
    n = str(tp.name).strip().lower()
    if n in ("'", "'s", "'\""):
        return n.replace("'s", "’s")
    if n in ('nbsp', 'nbs', 'thinspace', 'spaces'):
        return ' '
    if n in ('snd', 'ndash', 'mdash'):
        return ' – '
    if n in ('ill', 'interlanguage link'):
        return tp.get('lt').value.strip_code() if tp.has('lt') else (tp.params[0].value.strip_code() if tp.params else '')
    if n == 'convert':
        return ' '.join(p.value.strip_code() for p in tp.params[:2] if not p.showkey)
    pos = [p for p in tp.params if not p.showkey]
    if not pos:
        return tp.get('text').value.strip_code() if tp.has('text') else ''
    return (pos[1] if n in ('lang', 'langx') and len(pos) > 1 else pos[-1] if n in ('korean', 'nihongo') else pos[0]).value.strip_code()


def render(para):
    """Plain text of a paragraph plus (start, end, link target) spans of its wikilinks."""
    buf, spans, pos = [], [], 0
    for n in mw.parse(para, skip_style_tags=True).nodes:
        if isinstance(n, mw.nodes.Wikilink):
            tgt = str(n.title).strip()
            if NS.match(tgt):
                continue
            txt = n.text.strip_code() if n.text is not None else tgt
            txt = re.sub(r"'{2,}", '', txt)
            spans.append((pos, pos + len(txt), tgt))
        elif isinstance(n, mw.nodes.Template):
            txt = tpl_text(n) if KEEP_TPL.match(str(n.name).strip()) else ''
        else:
            txt = re.sub(r"'{2,}", '', mw.wikicode.Wikicode([n]).strip_code())
        buf.append(txt); pos += len(txt)
    return ''.join(buf), spans


def lead_sentence(wt):
    """Plain text of the first sentence of the article lead (before the first heading)."""
    lead = re.split(r'\n==', re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt), 1)[0]
    code = mw.parse(lead, skip_style_tags=True)
    for tp in code.filter_templates(recursive=False):
        if not KEEP_TPL.match(str(tp.name).strip()):
            code.remove(tp)
    txt = ' '.join(p for p in (render(x)[0].strip() for x in str(code).split('\n\n')) if p)
    txt = re.sub(r'\([^()]*\)', '', txt)
    sp = split_sents(txt)
    return txt[sp[0][0]:sp[0][1]].strip() if sp else ''


def node_maps(db, arts):
    lab = {q: (l, d, json.loads(p or '[]')) for q, l, d, p in db.execute('SELECT qid, label, descr, p31 FROM labels')}
    claims = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM claims')}
    return lab, claims


def vals(cl, p):
    return [s['v']['id'] for s in cl.get(p, []) if isinstance(s.get('v'), dict) and s['v'].get('id')]


def norm(t):
    return re.sub(r'\s+', ' ', (t or '').replace('_', ' ')).strip().lower()


def main(loc=True, out=None, business=None, argv=()):
    business = BUSINESS_ON if business is None else business
    OUT = Path(out) if out else D / ('loc' if loc else 'raw') / 'corpus'
    OUT.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB, timeout=120)
    arts = json.load(open(D / 'artists.json', encoding='utf-8'))
    import corpus_ext   # --extra-artists FILE: extension sets (artists_ext_usuk.json), flagged ext_usuk
    arts += corpus_ext.extra_artists(argv, arts)
    lab, claims = node_maps(db, arts)
    assert claims and lab, 'claims / labels empty – run intl/fetch_pages.py to completion first'
    pages = corpus_ext.only_listed({q: (t, zlib.decompress(z).decode()) for q, t, z in db.execute('SELECT qid, title, wikitext_z FROM pages')}, arts)
    keep, drop = [], {'khong_phai_nghe_am_nhac': [], 'viet_nam': [], 'khong_co_trang': []}
    owner = {norm(a['title']): a['qid'] for a in arts if a['qid'] in pages and norm(pages[a['qid']][0]) == norm(a['title'])}
    # music claims of a person (INTL_PERSON_SCOPE, music-section rule): what step 1 turns into music edges – record labels (P264),
    # membership of a core group (P463), music genres (P136 with genre_ok.is_music_genre; not comedy / film genres)
    _gok = json.load(open(D / 'types' / 'genre_ok.json', encoding='utf-8')) if (D / 'types' / 'genre_ok.json').exists() else {}
    _core_groups = {a['qid'] for a in arts
                    if any(GROUP_P31.search(lab.get(o, ('', '', []))[0] or '') for o in vals(claims.get(a['qid']) or {}, 'P31'))}

    def music_claims(cl):
        return len(vals(cl, 'P264')) + sum(1 for g in vals(cl, 'P463') if g in _core_groups) + \
            sum(1 for g in vals(cl, 'P136') if (_gok.get(g) or {}).get('is_music_genre'))

    for a in arts:
        q = a['qid']
        cl = claims.get(q) or {}
        if q not in pages:
            drop['khong_co_trang'].append(a['title']); continue
        reason = None if cl else 'khong_co_claims'
        if 'Q881' in vals(cl, 'P27') + vals(cl, 'P495'):
            reason = reason or 'viet_nam'
        occ = [lab.get(o, ('', '', []))[0] or '' for o in vals(cl, 'P106')]
        p31 = [lab.get(o, ('', '', []))[0] or '' for o in vals(cl, 'P31')]
        is_group = any(GROUP_P31.search(x) for x in p31)
        if not is_group and not any(MUSIC_OCC.search(x) for x in occ):
            reason = reason or 'khong_phai_nghe_am_nhac'
        # Wikidata P106 "singer / musician" is also given to many actors / writers → a person must have a music infobox
        # (incl. embedded) or a music noun in the first lead sentence
        if not is_group and not reason and not PERSON_SCOPE and not MUSIC_IB.search(pages[q][1]) \
                and not MUSIC_NOUN.search(lead_sentence(pages[q][1])):
            reason = 'khong_phai_nghe_am_nhac_cau_dau'
        # INTL_PERSON_SCOPE: kept with a music infobox, or a music noun in the lead (music context only – "producer and" no longer
        # matches "director, producer and screenwriter"), or a Discography / music-career section and ≥ 3 music claims
        if not is_group and not reason and PERSON_SCOPE and \
                not node_guards.person_in_scope(lead_sentence(pages[q][1]), bool(MUSIC_IB.search(pages[q][1])),
                                                node_guards.has_music_section(pages[q][1]),
                                                music_claims(cl),
                                                any(MUSIC_OCC.search(x) and not node_guards.EXEC_OCC.search(x) for x in occ)):
            reason = 'khong_phai_nghe_am_nhac_cau_dau'
        # page fetched through a redirect and owned by another qid (The Wailers → Bob Marley and the Wailers): one page = one node
        if norm(pages[q][0]) != norm(a['title']) and owner.get(norm(pages[q][0]), q) != q:
            reason = reason or 'trung_trang'
        if reason:
            drop.setdefault(reason, []).append(a['title'])
            if loc:
                continue
        keep.append({**a, 'loc_ly_do': reason, 'kind': 'group' if is_group else 'person', 'title': pages[q][0], 'occupations': occ,
                     'genres': [lab.get(g, ('',))[0] for g in vals(cl, 'P136')], 'labels': vals(cl, 'P264')})
    by_title = {norm(a['title']): a['qid'] for a in keep}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='redirects'").fetchone():
        keep_ids = set(by_title.values())
        by_title.update({norm(f): q for f, q in db.execute('SELECT from_title, qid FROM redirects') if q in keep_ids and norm(f) not in by_title})
    label_ids = {x for a in keep for x in a['labels']}
    by_label_name = {norm(lab[x][0]): x for x in label_ids if x in lab and lab[x][0]}
    # redirects to set members are handled by also indexing the plain wikilink text when it equals an artist title
    ents = {a['qid']: {'qid': a['qid'], 'name': a['title'], 'type': 'GROUP' if a['kind'] == 'group' else 'ARTIST'} for a in keep}
    corpus_ext.mark(ents, keep)
    ents.update({x: {'qid': x, 'name': lab[x][0], 'type': 'LABEL'} for x in label_ids if x in lab and lab[x][0]})

    # entities outside the chosen artist set that the pages link to (intl/expand_entities.py: musicians / groups / labels, checked on
    # Wikidata) – nodes with mo_rong = True, so sentences about them are no longer lost
    XF = D / 'expand' / 'extra_entities.json'
    if XF.exists():
        for x in json.load(open(XF, encoding='utf-8')):
            if x['qid'] in ents or x['type'] not in ('ARTIST', 'GROUP', 'LABEL') or not extra_ok(x):
                continue
            tl = extra_titles(x)
            if not tl:   # every title that led to it is a type-changing redirect → not this entity
                continue
            ents[x['qid']] = {'qid': x['qid'], 'name': x['name'], 'type': x['type'], 'mo_rong': True}
            if x['type'] == 'LABEL':
                ents[x['qid']]['strict_label'] = any(LABEL_P31_STRICT.search(p or '') for p in x.get('p31') or [])
            for t in tl:
                if x['type'] == 'LABEL':
                    by_label_name.setdefault(norm(t), x['qid'])
                else:
                    by_title.setdefault(norm(t), x['qid'])
    # --aux-entities FILE (intl/aux_entities.py, recall round X): rows already classified there (aux_ok) with the same type guards;
    # titles still pass title_ok here. Enrichment nodes like extra_entities (mo_rong), marked 'aux' with the reason.
    n_aux = collections.Counter()
    if '--aux-entities' in argv:
        for x in json.load(open(argv[list(argv).index('--aux-entities') + 1], encoding='utf-8')):
            if x['qid'] in ents or not x.get('aux_ok') or x['type'] not in ('ARTIST', 'GROUP', 'LABEL'):
                n_aux['bo_da_co'] += 1; continue
            if x['type'] != 'ARTIST' and not extra_type_ok(x['type'], x.get('p31'), x.get('name')):
                n_aux['bo_p31'] += 1; continue
            tl = extra_titles(x)
            if not tl:
                n_aux['bo_tieu_de'] += 1; continue
            ents[x['qid']] = {'qid': x['qid'], 'name': x['name'], 'type': x['type'], 'mo_rong': True, 'aux': x.get('aux_why') or True}
            n_aux[x['type'] + ':' + str(x.get('aux_why'))] += 1
            if x['type'] == 'LABEL':
                ents[x['qid']]['strict_label'] = any(LABEL_P31_STRICT.search(p or '') for p in x.get('p31') or [])
            for t in tl:
                (by_label_name if x['type'] == 'LABEL' else by_title).setdefault(norm(t), x['qid'])

    label_voc = set()
    for t, w in pages.values():
        for ib in mw.parse(re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>', '', w), skip_style_tags=True).filter_templates():
            if str(ib.name).strip().lower().startswith('infobox') and ib.has('label'):
                lv = node_guards.field_code(ib.get('label').value, mw) if IB_FIELD_FIX else ib.get('label').value
                label_voc.update(norm(str(l.title).split('#')[0]) for l in lv.filter_wikilinks())
    label_voc.discard('')

    TY = D / 'types'
    title_qid = {norm(t): v for t, v in json.load(open(TY / 'label_title_qid.json', encoding='utf-8')).items() if v.get('qid')} \
        if (TY / 'label_title_qid.json').exists() else {}
    label_ok = json.load(open(TY / 'label_ok.json', encoding='utf-8')) if (TY / 'label_ok.json').exists() else {}

    ltypes = node_guards.LabelTypes(db, label_ok, D / 'expand' / 'cache.sqlite') if LABEL_GUARDS else None
    n_label_guard = collections.Counter()

    def label_like(q, name):
        """Record label on Wikidata (P31/P279* Q18127), or a company whose name has the form of a label (Polar Music, Stage Door Records).
        INTL_LABEL_GUARDS: never when P31 / description / name says person, work, genre, list, school, publisher, agency, promoter,
        venue … (Live Nation, Warner Chappell, Akashic records, Indie music, KM Music Conservatory, Upsetter Records); the name fallback
        needs a capitalised label word after the parenthetical is stripped (not Bighead (music producer), Independent record label)"""
        if not LABEL_GUARDS:
            return (label_ok.get(q) or {}).get('is_label') or bool(LABEL_NAME.search(name or ''))
        why = ltypes.verdict(q, name)
        if why:
            n_label_guard[why] += 1
            return False
        return bool((label_ok.get(q) or {}).get('is_label')) or ltypes.fallback_ok(q, name)

    for x in [x for x, e in ents.items() if e['type'] == 'LABEL' and label_ok and not label_like(x, e['name'])]:
        del ents[x]   # P264 values that are not record labels (songs, management agencies, people …)

    # real / other names of persons (redirect titles stated in the lead or infobox name fields) → entities.jsonl 'aliases', used by
    # step 2 for entity spans (Kenneth Edmonds / Edmonds = Babyface)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='redirects'").fetchone():
        label_names = set(by_label_name) | set(title_qid) | {norm(e['name']) for e in ents.values() if e['type'] == 'LABEL'}
        rd = collections.defaultdict(list)
        for f, q in db.execute('SELECT from_title, qid FROM redirects'):
            if q in ents and ents[q]['type'] == 'ARTIST' and q in pages:
                rd[q].append(f)
        for q, ts in rd.items():
            rn = [t for t in real_names(ts, ents[q]['name'], real_name_text(pages[q][1])) if norm(t) not in label_names]
            if rn:
                ents[q]['aliases'] = rn

    def label_name(head):
        """the heading is the name of a label: a LABEL entity / enwiki label title (strict record label), or label-shaped (… Records)"""
        # a proper name only: every word capitalised ("Third Man Records", "Mad Decent"; not "Hit records", "Notable recordings"),
        # and a one-word name only with a label word (the labels "Reaction" / "Echo" are also ordinary headings)
        k = norm(head)
        w = head.split()
        if k in by_title or not w or not all(x[:1].isupper() or x[:1].isdigit() for x in w):
            return False
        if len(w) < 2 and not LABEL_NAME.search(head):
            return False
        q = by_label_name.get(k) or (title_qid.get(k) or {}).get('qid')
        if q and ((ents.get(q) or {}).get('type') == 'LABEL' or (label_ok.get(q) or {}).get('is_label')):
            return True
        return len(w) >= 2 and bool(LABEL_STRICT.search(k))

    # INTL_LABEL_GUARDS: keys of the QID labels a stub may still be folded into by step 1 (label:maverick records → Maverick Records)
    qid_label_keys = {node_guards.label_key(e['name']) for q, e in ents.items() if e['type'] == 'LABEL' and not q.startswith('label:')}

    def resolve(target, field=None, display=None):
        k = norm(target.split('#')[0])
        if not k or NS.match(k) or field == 'genre':
            return None
        if k in by_title:
            return by_title[k]
        if k in by_label_name and by_label_name[k] in ents:
            return by_label_name[k]
        if field == 'label' or k in label_voc or LABEL_STRICT.search(k):
            t2q = title_qid.get(k)
            if t2q:   # enwiki title (through redirects) → Wikidata QID: 'Elektra Records' and Wikidata 'Elektra' are one node
                if t2q['qid'] in ents:
                    return t2q['qid'] if ents[t2q['qid']]['type'] == 'LABEL' or field != 'label' else None
                if label_like(t2q['qid'], t2q['title']):
                    ents[t2q['qid']] = {'qid': t2q['qid'], 'name': t2q['title'], 'type': 'LABEL'}
                    qid_label_keys.add(node_guards.label_key(t2q['title']))
                    return t2q['qid']
                # INTL_LABEL_GUARDS: the label-word requirement is for STUBS only – a QID is accepted by label_like when Wikidata says
                # record label (P279*), or its P31 / description says record label / record company / music company (fallback_ok)
                # a label-field link whose title only REDIRECTS to its founder (Easy Eye Sound → Dan Auerbach, Acoustic Disc → David
                # Grisman) is the label's own name: it keeps a stub without the label-word test (mark 'ib_redirect' for step 1). Only a
                # redirect to a PERSON (not LiveNation → Live Nation, Sony/ATV → a publisher); a piped link only when its text is part of
                # the title ([[Easy Eye Sound|Easy Eye]])
                if LABEL_GUARDS and field == 'label' and norm(t2q['title']) != k \
                        and (display is None or norm(display) in k) and 'Q5' in ltypes.p31_q(t2q['qid']) \
                        and node_guards.label_verdict(target.split('#')[0].strip()) is None:
                    sid = 'label:' + k
                    ents.setdefault(sid, {'qid': sid, 'name': target.split('#')[0].strip(), 'type': 'LABEL', 'ib_redirect': True})
                    n_label_guard['stub_chuyen_huong_truong_label'] += 1
                    return sid
                # (a label-shaped title that only redirects to a person / list – Cheeky Records → Rollo Armstrong, Wu-Tang Records →
                # list of labels – keeps its stub below)
                if LABEL_GUARDS and ltypes.verdict(t2q['qid'], t2q['title']) and \
                        (norm(t2q['title']) == k or not node_guards.stub_label_ok(target.split('#')[0].strip())):
                    # the title is a known entity that P31 / description / name says is no record label (KM Music Conservatory,
                    # Johnny Wright (music manager)) → no stub either; a QID that only fails the name fallback still gets the stub test
                    n_label_guard['stub_qid_khong_phai_hang'] += 1
                    return None
            if LABEL_GUARDS:
                name = target.split('#')[0].strip()
                # a piped link [[Mathew Knowles|Music World]] stands for its TARGET: a person / album / show / other company is no label,
                # and the display text is never used instead; any stub must pass the label-name test unless step 1 folds it into a QID
                piped = display is not None and norm(display) != k
                if piped and title_type_hint(name) != 'LABEL' and not LABEL_STRICT.search(k) and not node_guards.stub_label_ok(name):
                    n_label_guard['stub_link_ong_dan'] += 1
                    return None
                if not node_guards.stub_label_ok(name) and node_guards.label_key(name) not in qid_label_keys:
                    n_label_guard['stub_ten_khong_phai_hang'] += 1
                    return None
            sid = 'label:' + k
            ents.setdefault(sid, {'qid': sid, 'name': target.split('#')[0].strip(), 'type': 'LABEL'})
            return sid
        return None

    # INTL_X_GAZETTEER: full names (≥ 2 words besides a leading "The", every word capitalised / a particle) that name exactly one
    # entity of the set → that entity on every page; INTL_X_SPLIT_BANG: entity names with an inner "!"
    gaz, bang = {}, []
    if X_GAZETTEER:
        own = collections.defaultdict(set)
        for q, e in ents.items():
            nm = re.sub(r'\s*\(.*\)$', '', e['name'] or '').strip()
            w = nm.split()
            core_w = w[1:] if w[:1] == ['The'] else w
            if e['type'] == 'ARTIST' and title_type_hint(nm) == 'ARTIST' and len(core_w) >= 2 and all(x[:1].isupper() or x[:1].isdigit() or x.lower() in _PARTICLE or x in ('&', 'and', 'of', 'the')
                                        for x in core_w) and w[-1][:1].isupper() and len(nm) >= 6:
                own[nm].add(q)
        gaz = {k: next(iter(v)) for k, v in own.items() if len(v) == 1}
    if X_SPLIT_BANG:
        bang = sorted({(e['name'], e['name'].index('!')) for e in ents.values() if '!' in (e['name'] or '')[:-1]
                       and len(e['name']) >= 6}, key=lambda x: -len(x[0]))
    n_x = collections.Counter()

    def gaz_hits(text):
        """(qid, start) of gazetteer names in text, longest first, not glued to another capitalised word"""
        out, taken = [], []
        toks = [(m.start(), m.end()) for m in re.finditer(r"[^\s]+", text)]
        starts = {b for b, e in toks}
        for i, (b, e) in enumerate(toks):
            if not text[b:b + 1].isupper() and not text[b:b + 1].isdigit():
                continue
            for j in range(min(len(toks), i + 7) - 1, i, -1):
                end = toks[j][1]
                frag = text[b:end]
                core = frag.rstrip(".,;:!?)\"'”’")
                core = re.sub(r"(?:'s|’s|'|’)$", '', core)
                q = gaz.get(core)
                if q is None:
                    continue
                ce = b + len(core)
                if any(b < te and ce > tb for tb, te in taken):
                    break
                pc = re.search(r"([A-Z][\w.'-]*)[^\S\n]+$", text[:b])
                nx = re.match(r"[^\S\n]+([A-Z][\w.'-]*)", text[ce:])
                if (pc and text[:pc.start()].strip() and not re.fullmatch(r"(?:Mr|Mrs|Ms|Dr|Sir|Dame|Lord|Lady|St)\.?|[\w.-]+'s?", pc.group(1))) \
                        or nx or re.match(r'[\w]', text[ce:ce + 1]) or (text[ce:ce + 1] == '-' and not re.match(X_ROLE_SUFFIX, text[ce:])):
                    break
                out.append(q); taken.append((b, ce))
                break
        return out

    n_sent = 0
    with open(OUT / 'sentences.jsonl', 'w', encoding='utf-8') as fs, open(OUT / 'infobox.jsonl', 'w', encoding='utf-8') as fi:
        for a in keep:
            title, wt = pages[a['qid']]
            code = mw.parse(re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt), skip_style_tags=True)
            ibs = [t for t in code.filter_templates() if str(t.name).strip().lower().startswith('infobox')]  # incl. module = {{Infobox musical artist|embed=yes}}
            if ibs:
                row = {'qid': a['qid'], 'title': title, 'infobox': ' + '.join(str(t.name).strip() for t in ibs)}
                for f in ('genre', 'label', 'associated_acts', 'current_members', 'past_members', 'members', 'years_active', 'origin', 'occupation'):
                    ib = next((t for t in ibs if t.has(f) and t.get(f).value.strip()), None)
                    if ib is not None:
                        v = ib.get(f).value
                        if IB_FIELD_FIX:   # read the field only up to its own boundary (Seal: label ran into {{Infobox person}})
                            v = node_guards.field_code(v, mw) if f in ('genre', 'label', 'associated_acts', 'current_members',
                                                                       'past_members', 'members') else node_guards.drop_nested_infobox(v, mw)
                        wl = [l for l in v.filter_wikilinks() if str(l.title).split('#')[0].strip()] if IB_FIELD_FIX else v.filter_wikilinks()
                        tg = [str(l.title).split('#')[0].strip() for l in wl]
                        disp = [l.text.strip_code().strip() if l.text is not None else None for l in wl]
                        rs = [resolve(t, 'label' if f == 'label' else 'genre' if f == 'genre' else None, d) for t, d in zip(tg, disp)]
                        row[f] = {'text': re.sub(r'\s*\n\s*\*?\s*', '; ', v.strip_code(keep_template_params=True).strip(' *\n'))[:500],
                                  'targets': tg, 'links': [x for x in rs if x], 'unlinked': [t for t, x in zip(tg, rs) if not x and f != 'genre']}
                if IB_PEOPLE and a['kind'] == 'person':
                    for f in node_guards.PERSON_FIELDS:
                        ib = next((t for t in ibs if t.has(f) and t.get(f).value.strip()), None)
                        if ib is None:
                            continue
                        v = node_guards.field_code(ib.get(f).value, mw)   # {{marriage|[[X]]|…}}, flatlist / hlist / plainlist / ubl kept
                        wl = [l for l in v.filter_wikilinks() if str(l.title).split('#')[0].strip()]
                        tg = [str(l.title).split('#')[0].strip() for l in wl]
                        rs = [resolve(t) for t in tg]
                        notes = node_guards.link_notes(v)
                        row[f] = {'text': re.sub(r'\s*\n\s*\*?\s*', '; ', v.strip_code(keep_template_params=True).strip(' *\n'))[:500],
                                  'targets': tg, 'pairs': [[t, x] for t, x in zip(tg, rs)], 'notes': {t: notes.get(t, '') for t in tg},
                                  'links': [x for x in rs if x], 'unlinked': [t for t, x in zip(tg, rs) if not x]}
                        if f.endswith('member_of'):
                            # touring / session evidence: the note next to the link, or a sentence of the person's page naming the group
                            # (or of the group's page naming the person) that says touring / fill-in / temporary / session
                            tour, gment = [], {}
                            for t, x in zip(tg, rs):
                                if not x or (ents.get(x) or {}).get('type') != 'GROUP':
                                    continue
                                gw = pages[x][1] if x in pages else None
                                if node_guards.TOURING.search(notes.get(t, '')) or re.search(r'(?i)touring|session', notes.get(t, '')) \
                                        or node_guards.touring_note(wt, node_guards.name_forms(ents[x]['name']) | {t}, gw,
                                                                    node_guards.name_forms(title)):
                                    tour.append(x)
                                gment[x] = None if gw is None else node_guards.mentions(gw, {node_guards.base_name(title)})   # full name only
                            row[f]['touring'] = tour
                            row[f]['group_mentions_person'] = gment
                fi.write(json.dumps(row, ensure_ascii=False) + '\n')
            # names of the entities linked anywhere on the page (Wikipedia links only the first mention): full name, and the surname of a
            # person when no other entity of the page shares it
            page_ents = {x for x in (resolve(str(l.title)) for l in code.filter_wikilinks()) if x in ents} - {a['qid']}
            alias, sur_of = {}, {}   # sur_of: surname-only alias → the person's full name (SURNAME_GUARD)
            xsrc = {}                # recall round X: alias key → the X rule that added it (sentences.jsonl 'mentions_x', audit only)
            if X_LOWPAGE_PROSE:   # prose only: no refs / comments / templates (cite urls) / bare or bracketed URLs / link targets
                prose = re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt)
                for _ in range(3):
                    prose = re.sub(r'(?s)\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\}', ' ', prose)
                prose = re.sub(r'\[?(?:https?:)?//[^\s\]|}<]*', ' ', prose)
                prose = re.sub(r'\[\[[^\]|]*\|', '[[', prose)
                low_page = set(re.findall(r'\b[a-z][a-z-]+\b', prose))
                old_low = set(re.findall(r'\b[a-z][a-z-]+\b', wt))
            else:
                low_page = set(re.findall(r'\b[a-z][a-z-]+\b', wt))
            for q in page_ents | {a['qid']}:   # the page subject takes part so that its own (sur)name never resolves to another entity
                nm = re.sub(r'\s*\(.*\)$', '', ents[q]['name'])
                if len(nm) >= 4:
                    alias.setdefault(nm, set()).add(q)
                if ents[q]['type'] == 'ARTIST' and len(nm.split()) >= 2 and len(nm.split()[-1]) >= 4:
                    alias.setdefault(nm.split()[-1], set()).add(q)
                    sur_of[nm.split()[-1]] = nm
            # recall round X keys: a second pass, so that they never add an owner to a core_v1 key (no core mention is lost to a
            # new ambiguity); xfull: key → the full name the standalone guard (surname_standalone) checks it against
            core_keys, xfull = set(alias), {}

            def xadd(k, q, tag, full):
                if k in core_keys:
                    return
                alias.setdefault(k, set()).add(q); xsrc.setdefault(k, tag); xfull.setdefault(k, full)
            for q in page_ents | {a['qid']}:
                nm = re.sub(r'\s*\(.*\)$', '', ents[q]['name'])
                if X_PAGENAMES_THE and ents[q]['type'] == 'GROUP' and nm.startswith('The ') and len(nm) >= 8:
                    xadd(nm[4:], q, 'pagenames_the', nm)
                if X_PAGENAMES and ents[q]['type'] == 'LABEL':
                    base = X_LABEL_SUFFIX.sub('', nm)
                    if base != nm and len(base) >= 4:
                        xadd(base, q, 'pagenames_label', nm)
                if X_REALNAME and ents[q]['type'] == 'ARTIST':
                    for rn in ents[q].get('aliases') or []:
                        xadd(rn, q, 'realname', rn)
                        if X_REALNAME_SUR and len(rn.split()) >= 2 and len(rn.split()[-1]) >= 4 and not rn.split()[-1].endswith('.'):
                            xadd(rn.split()[-1], q, 'realname_sur', rn)
            alias = {k: next(iter(v)) for k, v in alias.items()
                     if len(v) == 1 and k[0].isupper() and a['qid'] not in v and (' ' in k or k.lower() not in low_page)}
            if X_LOWPAGE_PROSE:
                for k in alias:
                    if ' ' not in k and k.lower() in old_low and k in core_keys:
                        xsrc[k] = 'lowpage_prose'
            if X_THE_CI:
                for k, q in list(alias.items()):
                    if k.startswith('The ') and 'the ' + k[4:] not in alias:
                        alias['the ' + k[4:]] = q; xsrc['the ' + k[4:]] = 'the_ci'
            _end = r'(?=[^\w-]|$|' + X_ROLE_SUFFIX + r')' if X_HYPHEN else r'(?![\w-])'
            alias_rx = re.compile(r'(?<![\w-])(' + '|'.join(sorted(map(re.escape, alias), key=len, reverse=True)) + r')' + _end) if alias else None
            stack = []
            for sec in code.get_sections(levels=[2, 3, 4, 5], include_lead=False, flat=True):
                hs = sec.filter_headings()
                if not hs:
                    continue
                head = hs[0].title.strip_code().strip()
                lvl = hs[0].level
                stack = [x for x in stack if x[0] < lvl]
                parent = stack[-1][1] if stack else None
                kind = section_kind(head, parent, business, label_name, a['kind'] == 'group')
                stack.append((lvl, kind))
                if not kind:
                    continue
                body = str(sec).split('\n', 1)[1] if '\n' in str(sec) else ''
                body = re.sub(r'(?s)\{\{(?:[^{}]|\{\{[^{}]*\}\})*\}\}', '', body)  # drop templates (quotes boxes, citations left over)
                for para in body.split('\n'):
                    para = para.strip()
                    if not para or para.startswith(('|', '{', '!', '[[File:', '[[Image:', '[[Category:')):
                        continue
                    ptext, spans = render(para.lstrip('*#:; '))
                    ptext = re.sub(r'[ \t]{2,}', ' ', ptext)
                    for b, e in split_sents(ptext, spans, bang):
                        here = [(t, resolve(t)) for sb, se, t in spans if b <= sb < e]
                        mentions = list(dict.fromkeys(x for t, x in here if x and x != a['qid']))
                        text = ptext[b:e].strip()
                        if len(text) < 25:
                            continue
                        mx = {}
                        if alias_rx:
                            for m in alias_rx.finditer(text):
                                k, q = m.group(1), alias[m.group(1)]
                                if q in mentions or (SURNAME_GUARD and k in sur_of and sur_of[k] != k
                                                     and not surname_standalone(text, m.start(1), m.end(1), sur_of[k], alias)):
                                    continue
                                if k in xfull and xfull[k] != k and not surname_standalone(text, m.start(1), m.end(1), xfull[k], alias):
                                    continue   # X key glued to another capitalised word (New Yardbirds, David Geffen, Selena Marie Gomez)
                                if k in xfull and xfull[k] == k and not surname_standalone(text, m.start(1), m.end(1), '', alias):
                                    continue   # a full real name inside a longer name / title (The Marshall Mathers LP)
                                if xsrc.get(k) == 'pagenames_label' and ' ' not in k and not X_LABEL_CTX.search(text):
                                    continue   # a one-word label base needs label context (Apple, London, American, Hollywood)
                                tag = xsrc.get(k) or ('hyphen' if text[m.end(1):m.end(1) + 1] == '-' else None)
                                if q not in mx or (mx[q] and not tag):
                                    mx[q] = tag      # an untagged (core_v1) match of the same entity wins
                        by_text = list(mx)
                        if X_GAZETTEER:
                            g = [q for q in dict.fromkeys(gaz_hits(text)) if q not in mentions and q not in by_text and q != a['qid']]
                            n_x['gazetteer_mention'] += len(g)
                            by_text += g
                            mx.update({q: 'gazetteer' for q in g})
                        mx = {q: t for q, t in mx.items() if t}
                        for t in mx.values():
                            n_x[t] += 1
                        fs.write(json.dumps({'page': a['qid'], 'title': title, 'section': head, 'kind': kind, 'text': text,
                                             'mentions': mentions + by_text, 'mentions_text': by_text,
                                             'unlinked': [t for t, x in here if not x and not NS.match(t)]}
                                            | ({'mentions_x': mx} if mx else {}), ensure_ascii=False) + '\n')
                        n_sent += 1
    with open(OUT / 'entities.jsonl', 'w', encoding='utf-8') as fe:
        for e in ents.values():
            if e['type'] == 'LABEL':   # strict record label (Wikidata P31/P279* record label, or P31 record label / company for extras)
                e['strict_label'] = bool(label_ok[e['qid']].get('is_label')) if e['qid'] in label_ok else bool(e.get('strict_label'))
            fe.write(json.dumps(e, ensure_ascii=False) + '\n')
    (OUT / 'artists.json').write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding='utf-8')
    (OUT / 'dropped.json').write_text(json.dumps(drop, ensure_ascii=False, indent=1), encoding='utf-8')
    print('giữ', len(keep), {k: len(v) for k, v in drop.items()}, '| người', sum(a['kind'] == 'person' for a in keep), '| nhóm', sum(a['kind'] == 'group' for a in keep))
    print('câu', n_sent, '| thực thể', len(ents), '| hãng', sum(e['type'] == 'LABEL' for e in ents.values()))
    print('cờ', {'PERSON_SCOPE': PERSON_SCOPE, 'IB_FIELD': IB_FIELD_FIX, 'LABEL_GUARDS': LABEL_GUARDS, 'GUARDS_V2': GUARDS_V2,
                'IB_PEOPLE': IB_PEOPLE},
          '| chặn hãng', dict(n_label_guard))
    print('cờ X', {'LOWPAGE_PROSE': X_LOWPAGE_PROSE, 'THE_CI': X_THE_CI, 'HYPHEN': X_HYPHEN, 'PAGENAMES': X_PAGENAMES, 'REALNAME': X_REALNAME,
                   'PAGENAMES_THE': X_PAGENAMES_THE, 'REALNAME_SUR': X_REALNAME_SUR,
                   'GAZETTEER': X_GAZETTEER, 'SPLIT_BANG': X_SPLIT_BANG, 'EARLY_CAREER': X_EARLY_CAREER},
          '| aux', dict(n_aux), '| gaz tên', len(gaz), dict(n_x))


if __name__ == '__main__':
    import sys
    main(loc='--khong-loc' not in sys.argv, out=sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None,
         business=False if '--no-business' in sys.argv else None, argv=sys.argv)
