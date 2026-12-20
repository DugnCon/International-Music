"""Node guards for build_corpus.py / step1_infobox_structured.py (audit reports/intl/verify/audit_nodes.md, 17/12).

Kept in a module of their own so the diff of build_corpus.py stays small while other agents edit it. The flags that switch each rule on
or off live in build_corpus.py (INTL_PERSON_SCOPE, INTL_IB_FIELD, INTL_LABEL_GUARDS, INTL_GUARDS_V2); these functions are pure.

1. person_in_scope(lead, has_music_ib): a core person is a musician when the FIRST occupation noun of the lead sentence is a music noun,
   or (a non-music noun comes first) the person has a music infobox and the lead names a music occupation, or music nouns are at least
   as many as the non-music ones. Occupation nouns count only in a music context: "producer" alone is no evidence ("director, producer
   and screenwriter" let J. J. Abrams in), neither are "band" / "duo" / "group".
2. field_code(value): an infobox field read only up to its own boundary: nested infoboxes and every template that is not a list /
   formatting wrapper (flatlist, hlist, plainlist, ubl, nowrap …) are removed, so Seal's label field no longer runs into the embedded
   {{Infobox person}} (spouse Heidi Klum, child Leni Klum).
3. Labels: label_verdict(name, p31 labels, p31 qids, description) → a reason when the entity is not a record label (person, work, list,
   genre, disambiguation, school; publishers, agencies, managements, promoters, venues, nightclubs, shops – by P31 / description / name);
   label_name_ok(name): the tightened LABEL_NAME fallback (parenthetical stripped, a capitalised label word, not a work title);
   stub_label_ok(name): test for a label stub without a QID.
"""
import json
import re
import sqlite3

# ---------------------------------------------------------------- 1. person scope
MUSIC_NOUN_PERSON = re.compile(
    r'(?i)\b(singer-songwriter|singer|songwriter|musician|rapper|composer|conductor|pianist|guitarist|drummer|bassist|violinist|cellist|'
    r'organist|saxophonist|trumpeter|trombonist|clarinett?ist|flautist|flutist|harpist|percussionist|keyboardist|vocalist|tenor|baritone|'
    r'bass-baritone|soprano|mezzo-soprano|contralto|countertenor|DJ|disc jockey|record producer|music producer|'
    r'(?:hip hop|record|music|musical) (?:producer|executive|entrepreneur|manager|director|artist|entertainer)|band manager|lyricist|crooner|'
    r'frontman|frontwoman|bandleader|chansonnier|chanteuse|yodeler|beatboxer|turntablist|arranger|orchestrator|multi-instrumentalist|'
    r'instrumentalist|accordionist|banjoist|mandolinist|fiddler|beatmaker|troubadour|cantor)s?\b')
NONMUSIC_NOUN = re.compile(
    r'(?i)\b(actor|actress|comedian|comedienne|(?:film|television|theatre|theater|stage) director|director|filmmaker|screenwriter|writer|'
    r'author|novelist|poet|playwright|essayist|journalist|businessman|businesswoman|businessperson|business magnate|entrepreneur|investor|'
    r'socialite|(?:media|television|tv|internet|radio|reality television) personality|youtuber|streamer|influencer|model|athlete|'
    r'(?:basketball|football|baseball|soccer|tennis|hockey) player|footballer|wrestler|boxer|politician|diplomat|activist|philanthropist|'
    r'(?:television|tv|talk show|game show) host|presenter|broadcaster|(?:film|television|tv) producer|painter|sculptor|photographer|'
    r'fashion designer|designer|teacher|lawyer|physician|scientist|chef|restaurateur|dancer|choreographer|sportscaster|analyst)s?\b')
_BAND_CTX = re.compile(r'(?i)\b(band|musical group|musical duo)\b')


# INTL_EXEC_CLASS (usuk_reconcile §2, default '1'; '0' = old rule): music-business nouns (record / music executive, A&R, artist /
# band / music manager, music entrepreneur) are their own class 'E' – not music nouns: a person described only by them stays in scope
# only with performing / writing / producing evidence (a music occupation in P106 other than executive / manager, or a music infobox,
# or the music-section + claims rule). Combined modifiers are expanded before matching: "record and film producer" → "record producer
# and film producer" (Lou Adler was matched as a film producer only).
EXEC_CLASS = __import__('os').environ.get('INTL_EXEC_CLASS', '1') != '0'
EXEC_NOUN = re.compile(r'(?i)\b((?:hip hop|record|music|musical|recording|entertainment) (?:industry )?(?:executive|entrepreneur|manager|'
                       r'mogul|businessman|businesswoman)|(?:record|music) (?:label|company) (?:executive|owner|founder)|'
                       r'(?:artist|band|talent|music) manager|A&R(?: executive| man| representative)?|impresario|talent scout|'
                       r'(?:record|music) (?:company )?(?:president|chairman|chairwoman|ceo))s?\b')
_MODS = r'record|music|musical|film|movie|television|tv|theatre|theater|stage|radio|video|hip hop|recording'
_COMPOUND = re.compile(r'(?i)\b((?:(?:' + _MODS + r'),\s+)*(?:' + _MODS + r'),?\s+(?:and|&|/)\s+(?:' + _MODS + r'))\s+'
                       r'(producers?|executives?|directors?|managers?)\b')
# executive / manager words removed from the music-noun list under EXEC_CLASS (they are matched by EXEC_NOUN instead)
MUSIC_NOUN_PERSON_V2 = re.compile(MUSIC_NOUN_PERSON.pattern
                                  .replace('(?:producer|executive|entrepreneur|manager|director|artist|entertainer)', '(?:producer|director|artist|entertainer)')
                                  .replace('band manager|', ''))
EXEC_OCC = re.compile(r'(?i)executive|manager|entrepreneur|businessperson|business|impresario|A&R|talent scout|music industry')


def expand_compounds(lead):
    """'record and film producer' → 'record producer and film producer'; 'film, television and record producer' likewise"""
    def rep(m):
        mods = [x.strip() for x in re.split(r'(?i),|\band\b|&|/', m.group(1)) if x.strip()]
        return ' and '.join(f'{x} {m.group(2)}' for x in mods)
    return _COMPOUND.sub(rep, lead or '')


def occ_nouns(lead):
    """occupation nouns of a lead sentence in order: [(pos, 'M' | 'N' | 'E', text)]; a noun inside a longer match of the other kind is
    dropped ("music producer" is one music noun, not music + "producer"). 'E' (music-business) only under EXEC_CLASS."""
    if EXEC_CLASS:
        lead = expand_compounds(lead)
        es = [(m.start(), m.end(), 'E', m.group(0)) for m in EXEC_NOUN.finditer(lead or '')]
        ms = [(m.start(), m.end(), 'M', m.group(0)) for m in MUSIC_NOUN_PERSON_V2.finditer(lead or '')]
        ms = [m for m in ms if not any(a <= m[0] and m[1] <= b for a, b, _, _ in es)]
    else:
        es = []
        ms = [(m.start(), m.end(), 'M', m.group(0)) for m in MUSIC_NOUN_PERSON.finditer(lead or '')]
    ns = [(m.start(), m.end(), 'N', m.group(0)) for m in NONMUSIC_NOUN.finditer(lead or '')]
    ns = [n for n in ns if not any(a <= n[0] and n[1] <= b for a, b, _, _ in ms + es)]
    ms = [m for m in ms if not any(a <= m[0] and m[1] <= b and (b - a) > (m[1] - m[0]) for a, b, _, _ in ns)]
    return [(s, k, t) for s, e, k, t in sorted(ms + ns + es)]


MUSIC_SECTION = re.compile(r'(?im)^==+\s*([^=\n]*?(?:discograph|music(?:al)? career|recording career|singing career|^music\b|'
                           r'music and|and music|recordings)[^=\n]*?)\s*==+\s*$')
MIN_MUSIC_EDGES = 3


def has_music_section(wt):
    """a heading "Discography", "Music career", "Musical career", "Recording career", "Music and writing" …"""
    return bool(MUSIC_SECTION.search(wt or ''))


def person_in_scope(lead, has_music_ib, music_section=False, music_edges=0, p106_music_nonexec=None):
    """revised rule (coordinator 17/12): a core person stays when they have a music infobox (incl. embedded), or the lead sentence names
    a music occupation (music nouns in a music context only: "producer" alone, band / duo / group do not count – J. J. Abrams,
    Ricky Gervais), or they have a music section (Discography / music career) and ≥ MIN_MUSIC_EDGES music claims (P264 / P463 / P136,
    the facts step 1 turns into SIGNED_TO / MEMBER_OF / HAS_GENRE). Dropped only without all three."""
    if has_music_ib:
        return True
    ks = [k for _, k, _ in occ_nouns(lead)]
    if 'M' in ks or (not ks and _BAND_CTX.search(lead or '')):
        return True
    # EXEC_CLASS: only music-business nouns → kept with a performing / writing / producing occupation in P106 (None = not given)
    if EXEC_CLASS and 'E' in ks and p106_music_nonexec:
        return True
    return bool(music_section and music_edges >= MIN_MUSIC_EDGES)


# ---------------------------------------------------------------- 2. infobox field boundary
LIST_TPL = re.compile(r'(?i)^(flatlist|flat list|hlist|plainlist|plain list|ubl|ublist|unbulleted list|bulleted list|blist|collapsible list|'
                      r'nowrap|nobr|small|lang|langx|br separated entries|comma separated entries|startflatlist|endflatlist|startplainlist|'
                      r'endplainlist|flatlist start|flatlist end|plainlist start|plainlist end|sic|marriage|married)$')


def field_code(value, mw):
    """copy of an infobox field value without nested infoboxes / non-list templates (citations, efn, marriage, url …); links inside list
    wrappers (flatlist / hlist / plainlist / ubl …) are kept"""
    code = mw.parse(str(value), skip_style_tags=True)

    def clean(c):
        for tp in c.filter_templates(recursive=False):
            if LIST_TPL.match(str(tp.name).strip()):
                for p in tp.params:
                    clean(p.value)
            else:
                try:
                    c.remove(tp)
                except ValueError:
                    pass
    clean(code)
    return code


def drop_nested_infobox(value, mw):
    """copy of a field value without nested {{Infobox …}} templates (for plain-text fields: years_active, origin, occupation)"""
    code = mw.parse(str(value), skip_style_tags=True)
    for tp in code.filter_templates(recursive=False):
        if str(tp.name).strip().lower().startswith('infobox'):
            try:
                code.remove(tp)
            except ValueError:
                pass
    return code


# ---------------------------------------------------------------- 2b. person infobox fields (audit trich_sot_B)
PERSON_FIELDS = ('current_member_of', 'past_member_of', 'spouse', 'partner', 'relatives', 'children', 'parents')
ROLE = r'(?:member|musician|vocalist|singer|guitarist|drummer|bassist|keyboardist|keyboard player|player|percussionist|frontman)'
TOURING = re.compile(r'(?i)\btouring ' + ROLE + r'|\bas (?:a |an |their |the band\'s )?(?:touring|session|fill-in|stand-in|substitute|temporary)\b|'
                     r'\bfill-in ' + ROLE + r'|\btemporary (?:replacement|' + ROLE[3:] + r'|\breplaced temporarily\b|\btemporarily replac|'
                     r'\bsession ' + ROLE + r'|\bstand-in ' + ROLE + r'|\bhired gun\b|'
                     r'\b' + ROLE + r' for [^.]{0,40}\bon (?:their|its|the) [^.]{0,50}\btour\b')


def link_notes(code):
    """{link target: the text right after the link up to the next link / list item} of a field ("[[Solange Knowles]] (sister)",
    "[[X]] (touring)")"""
    s = str(code)
    out = {}
    for m in re.finditer(r'\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]', s):
        rest = s[m.end():m.end() + 80]
        rest = re.split(r'\[\[|\n|\*|\|', rest, 1)[0]
        out.setdefault(m.group(1).strip(), re.sub(r'\{\{|\}\}|<[^>]*>', ' ', rest).strip())
    return out


def _sentences(wt):
    w = re.sub(r'(?is)<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', '', wt or '')
    w = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', w)
    return re.split(r'(?<=[.!?])\s+|\n', w)


def name_forms(title):
    """plain-text forms of a page title for co-mention: the title without its disambiguator, and a person's surname (5+ letters)"""
    b = base_name(title)
    out = {b}
    w = b.split()
    if len(w) >= 2 and len(w[-1]) >= 5:
        out.add(w[-1])
    return {x for x in out if x}


def touring_note(wt_a, names_b, wt_b=None, names_a=(), near=80):
    """a sentence of page A names B (or of page B names A) within `near` characters of a touring / session / fill-in / temporary
    replacement phrase (Axl Rose: "toured with AC/DC as a fill-in vocalist"; Deep Purple: "replaced temporarily by Joe Satriani";
    Simon Phillips: "the drummer for the Who on their 1989 American reunion tour"). Names match case-insensitively."""
    for wt, names in ((wt_a, names_b), (wt_b, names_a)):
        if not wt or not names:
            continue
        rx = re.compile(r'(?i)(?<![\w-])(' + '|'.join(map(re.escape, sorted(names, key=len, reverse=True))) + r')(?![\w-])')
        for s in _sentences(wt):
            ns = [m.span() for m in rx.finditer(s)]
            if not ns:
                continue
            for t in TOURING.finditer(s):
                if any(min(abs(t.start() - e), abs(b - t.end()), 0 if b <= t.start() <= e or t.start() <= b <= t.end() else near + 1) <= near
                       for b, e in ns):
                    return True
    return False


def mentions(wt, names):
    if not wt or not names:
        return False
    return bool(re.search(r'(?<![\w-])(' + '|'.join(map(re.escape, sorted(names, key=len, reverse=True))) + r')(?![\w-])', wt))


# ---------------------------------------------------------------- 3. labels
REC_P31 = re.compile(r'(?i)record label|record company|imprint|vanity label')
# never a label, whatever else P31 says
HARD_P31 = re.compile(r'(?i)^(human|wikimedia disambiguation page|music genre|album|studio album|live album|compilation album|extended play|'
                      r'single|song|film|television series|television program|radio program|wikimedia list article|discography|concept|'
                      r'musical group|rock band|musical duo|musical ensemble|band|girl group|boy band|fictional character|literary work)$')
# QIDs whose labels are often not cached locally: Wikimedia disambiguation page, album, Wikimedia list article, literary work, magazine,
# website
HARD_Q = {'Q4167410', 'Q482994', 'Q13406463', 'Q7725634', 'Q41298', 'Q35127', 'Q5'}
# not a label unless P31 also says record label
SOFT_P31 = re.compile(r'(?i)talent agency|management|talent manager|publisher|publishing|school|conservatory|college|university|magazine|'
                      r'fanzine|website|manufacturer|film production company|record production team|festival|recording studio|record shop|'
                      r'retail|store|venue|nightclub|promoter|production music|booking agency|radio station|broadcaster|newspaper|museum')
# not a label even when P31 also says record label – unless the name has a label form (… Records / … Recordings / (record label))
STRONG_P31 = re.compile(r'(?i)promoter|retail|record shop|record store|nightclub|night club|music venue|^venue$|production music|festival')
DESCR_DENY = re.compile(r'(?i)\b(talent agency|management company|artist management|music publish|publishing company|publisher|'
                        r'concert promot|promoter|nightclub|night club|music venue|concert venue|record shop|record store|retailer|'
                        r'production music library|college|school|conservatory|university|disambiguation|electronics|manufacturer)\b')
LABEL_FORM = re.compile(r'(?i)\b(records|recordings|record company|record label)\b|\((?:[\w\s.-]*\s)?(?:record )?label\)$|\(record company\)$')
# Release QA Review 2 (2.2): the name lists used to carry company names (chappell, live nation, endeavor, william morris, wme, caa, uta,
# icm) – a per-entity list, and the short tokens also matched inside real label names. INTL_LABEL_CLASS_RULE (default '1') replaces them
# with class words only plus a P31 / description class rule (BUSINESS_P31 / BUSINESS_DESCR below); '0' = the old lists, byte for byte.
import os as _os
LABEL_CLASS_RULE = _os.environ.get('INTL_LABEL_CLASS_RULE', '1') != '0'
# name words that deny a label whatever P31 / the description say (MTH Publishing: "Estonian record label" but a publisher by name)
NAME_DENY_ALWAYS = re.compile(r'(?i)\b(publishing|publishers?|discography|bootleg|list of)\b') if LABEL_CLASS_RULE else \
    re.compile(r'(?i)\b(publishing|publishers?|chappell|discography|bootleg|list of)\b')
# name words that deny a label even when P31 says record label (Sony Music Publishing, Paradigm Talent Agency) – class words only
NAME_DENY = re.compile(r'(?i)\b(agency|agencies|talent|publishing|publishers?|songs|nightclub|night club|venue|'
                       r'conservatory|school|academy|universit(?:y|ies)|college|book of records|'
                       r'discography|bootleg|list of)\b') if LABEL_CLASS_RULE else \
    re.compile(r'(?i)\b(agency|agencies|talent|publishing|publishers?|chappell|live nation|songs|nightclub|night club|venue|'
               r'conservatory|school|academy|universit(?:y|ies)|college|book of records|endeavor|william morris|wme|caa|uta|icm|'
               r'discography|bootleg|list of)\b')
# class rule (INTL_LABEL_CLASS_RULE), applied after the label-form / record-label-description exemption: a P31 class or an English
# description of a music-business kind that is not a record label – music publisher, talent / booking agency, artist management,
# concert promoter / live-entertainment company, venue – denies the label when no P31 says record label; next to a record-label P31
# only the promoter / live-entertainment / venue classes deny (AGENCY_P31).
BUSINESS_P31 = re.compile(r'(?i)music publish|publishing house|publisher|talent agenc|booking agenc|literary agenc|artist management|'
                          r'talent management|management company|talent manager|concert promot|event promot|promoter|'
                          r'live entertainment|ticket|music venue|concert hall|^venue$|nightclub|night club|arena|stadium|amphitheat')
# the subset that still denies next to a record-label P31: promoters / live-entertainment / ticketing / venues only. Talent agencies and
# management companies are NOT in it: K-pop companies are both (DSP Media, Kakao M, LDH, Mystic Story: P31 record label + talent
# agency) and are real labels of the core; publishers neither (VEB Deutsche Schallplatten, Pony Canyon, BMG Rights Management).
AGENCY_P31 = re.compile(r'(?i)concert promot|event promot|promoter|live entertainment|ticket|music venue|concert hall|^venue$|'
                        r'nightclub|night club|arena|stadium|amphitheat')
BUSINESS_DESCR = re.compile(r'(?i)\b(music publish\w*|publishing company|publisher|talent (?:and \w+ )?agency|booking agency|'
                            r'artist management|talent management|management company|concert promot\w*|event promot\w*|'
                            r'live[- ]entertainment|ticketing|music venue|concert venue|nightclub)\b')
# name words that deny a label only when P31 does not say record label (BMG Rights Management, Dynamic Sounds Studio, Disques Festival stay)
NAME_DENY_SOFT = re.compile(r'(?i)\b(management|mgmt|promotions?|promoters?|club|arena|ballroom|theat(?:re|er)|studios?|radio|magazine|'
                            r'festival|fest|awards?|partners|holdings?)\b')
DESCR_REC = re.compile(r'(?i)record label|record company')
DESCR_AGENCY = re.compile(r'(?i)talent agency|management company|artist management|musician management')
MUSIC_COMPANY_NAME = re.compile(r'\b(Records|Recordings|Music|Entertainment|Label)\b')
WORK_NAME = re.compile(r'(?i)\b(list of|discography|album|song|single|film|award|tour|bootleg|complete|anthology|sessions|collection|'
                       r'greatest|best of|unreleased|book of)\b|:|\s[–—-]\s|^the\b.*\brecordings$|\blive\b')
LABEL_WORD = re.compile(r'\b(Records|Recordings|Record Company|Music|Musique|Musik|Label|Disques|Discos|Schallplatten)\b')
STUB_PAREN_BAD = re.compile(r'(?i)album|song|single|tv|series|film|musician|singer|rapper|producer|band|manufacturer|production company|'
                            r'magazine|book|novel|radio')


LABEL_SUFFIX = re.compile(r'(?i)\s*\((record )?label\)$|^the\s+|\s+(records|recordings|music|record company|entertainment)$')


def label_key(name):
    """same key as step1_infobox_structured.label_key (stub → QID alias: 'Elektra Records' ~ 'Elektra')"""
    k = (name or '').strip().lower()
    for _ in range(3):
        k = LABEL_SUFFIX.sub('', k).strip()
    return k


def base_name(name):
    return re.sub(r'\s*\([^()]*\)$', '', (name or '').strip())


def label_verdict(name, p31=(), p31_q=(), descr=''):
    """None when nothing says the entity is not a record label; otherwise the reason. A description that itself says "record label"
    (Oriental Star Agencies: "British based record label"; Honest Jon's: "record label and shop") overrides the business / name rules."""
    p = [x for x in p31 or [] if x]
    rec = any(REC_P31.search(x) for x in p)
    form = bool(LABEL_FORM.search(name or ''))
    descr_rec = bool(descr and DESCR_REC.search(descr))
    b = base_name(name)
    if any(HARD_P31.match(x.strip()) for x in p) or (set(p31_q or ()) & HARD_Q):
        return 'p31_khong_phai_hang'
    if NAME_DENY_ALWAYS.search(b) and not form:
        return 'ten_khong_phai_hang'
    if form or descr_rec:
        return None
    if any(STRONG_P31.search(x) for x in p):
        return 'p31_kinh_doanh_khac'
    if LABEL_CLASS_RULE and not rec and (any(BUSINESS_P31.search(x) for x in p) or (descr and BUSINESS_DESCR.search(descr))):
        return 'lop_kinh_doanh_khong_phai_hang'
    if LABEL_CLASS_RULE and rec and any(AGENCY_P31.search(x) for x in p):
        return 'lop_kinh_doanh_khong_phai_hang'
    if not rec and any(SOFT_P31.search(x) for x in p):
        return 'p31_kinh_doanh_khac'
    # a description of a business that is not a label: always without a record-label P31; with one, only an agency / management
    # company whose name is not label-shaped (Crush Management, Sublime Artist Agency; not Pledis Entertainment, Parkwood Entertainment)
    if descr and DESCR_DENY.search(descr) and (not rec or (DESCR_AGENCY.search(descr) and not MUSIC_COMPANY_NAME.search(b))):
        return 'mo_ta_khong_phai_hang'
    if NAME_DENY.search(b) or (not rec and NAME_DENY_SOFT.search(b)):
        return 'ten_khong_phai_hang'
    return None


def label_name_ok(name):
    """tightened LABEL_NAME fallback: parenthetical stripped (Bighead (music producer)), a capitalised label word (not 'Akashic records',
    'Indie music', 'Independent record label'), not a work / list title, at most 6 words"""
    b = base_name(name)
    if re.search(r'(?i)\((?:[\w\s.-]*\s)?(?:record )?label\)$|\(record company\)$', (name or '').strip()):
        return bool(b) and not WORK_NAME.search(b)       # X2 (record label)
    return bool(b) and bool(LABEL_WORD.search(b)) and not WORK_NAME.search(b) and len(b.split()) <= 6


def stub_label_ok(name):
    """a label stub (no QID) must look like a label: label-name test, a disambiguator that is not a work / person / show, no deny word"""
    n = (name or '').strip()
    if not n or n.startswith(':') or '(page does not exist)' in n:
        return False
    par = re.search(r'\(([^()]*)\)$', n)
    if par and STUB_PAREN_BAD.search(par.group(1)) and not re.search(r'(?i)label|record company', par.group(1)):
        return False
    return label_name_ok(n) and label_verdict(n) is None


class LabelTypes:
    """P31 labels / description of a QID from local data only: data/intl/types/label_ok.json (p31 QIDs), the enwiki_intl labels table
    (label, description, P31 of 13k QIDs) and, read-only, the enrichment cache data/intl/expand/cache.sqlite (ent: labels + P31)"""

    def __init__(self, db, label_ok, cache_path=None):
        self.lab = {q: (l, d, json.loads(p or '[]')) for q, l, d, p in db.execute('SELECT qid, label, descr, p31 FROM labels')}
        self.label_ok = label_ok or {}
        self.ent = {}
        if cache_path and cache_path.exists():
            try:
                c = sqlite3.connect('file:%s?mode=ro' % cache_path, uri=True, timeout=60)
                self.ent = {q: json.loads(j) for q, j in c.execute('SELECT qid, json FROM ent')}
                c.close()
            except sqlite3.Error:
                self.ent = {}

    # labels of two P31 classes that are not cached locally, inferred from the items carrying them: Q2442401 sits on 40+ record
    # companies (Rhino Entertainment "American record company", Concord Music Group, Demon Music Group, EGREM, Polar Music
    # International), Q1762059 on film studios (Yash Raj Films, MGM, Lakeshore Entertainment, World of Wonder, United Artists)
    KNOWN_Q = {'Q2442401': 'record company', 'Q1762059': 'film production company'}

    def name(self, q):
        return (self.lab.get(q) or ('',))[0] or (self.ent.get(q) or {}).get('en') or self.KNOWN_Q.get(q, '')

    def p31_q(self, q):
        return list((self.label_ok.get(q) or {}).get('p31') or (self.lab.get(q) or ('', '', []))[2]
                    or ((self.ent.get(q) or {}).get('claims') or {}).get('P31') or [])

    def descr(self, q):
        return (self.lab.get(q) or ('', ''))[1] or ''

    def fallback_ok(self, q, name):
        """a QID that Wikidata does not put under record label (P279*) is still a label when its name is label-shaped or its English
        description says record label / record company (SPV GmbH, Columbia Graphophone Company, Telarc International Corporation)"""
        rx = re.compile(r'(?i)record label|record company|music company')
        return label_name_ok(name) or bool(rx.search(self.descr(q))) or any(rx.search(self.name(v)) for v in self.p31_q(q))

    def verdict(self, q, name):
        pq = self.p31_q(q)
        return label_verdict(name, [self.name(v) for v in pq], pq, (self.lab.get(q) or ('', ''))[1] or '')
