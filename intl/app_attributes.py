"""Node attributes of the international graph for the QA app (rerunnable after every reload): app/data/thuoc_tinh.json,
app/data/gioi_tinh.json and Neo4j node props tt_<key>.

Sources, all local (no Wikipedia / Wikidata API call):
  - Wikidata claims cached in <data>/enwiki_intl.sqlite (table claims): P569 / P570 birth / death, P27 citizenship,
    P495 country of origin, P106 occupation, P136 genre, P1303 instrument, P264 record label, P2031 / P2032 work period,
    P571 / P576 inception / dissolved, P26 spouse, P22 / P25 parents, P40 children;
  - nodes outside the 2,000 core artists (expanded people …): claims of <data>/expand/cache.sqlite table ent (read-only);
  - choice among several values: deprecated rank dropped, preferred rank first (when the cache keeps ranks); dates then agree with
    the enwiki infobox birth_date / death_date, else the most precise value (Julian old-style dates shown in Gregorian);
    if no Wikidata date agrees with the infobox, the infobox date is shown and the Wikidata one kept as <key>_wd;
    citizenship drops historical states whose modern successor is listed, puts current states first, the lead-sentence demonym
    ('is a Colombian singer') breaks ties;
  - value labels: vi_labels (Vietnamese) → vi_label_overrides.json fixes → English label as fallback;
  - <data>/loc/corpus/infobox.jsonl: origin (que_quan), years_active when Wikidata has no work period;
  - gender: Wikidata has no P21 in the cache, so it is read from the enwiki article text (pronoun counts she/her vs
    he/his/him in the prose, ≥ 5 hits and ≥ 4× the other side; otherwise unknown) – nguon 'dai_tu_enwiki'.
  - kin (18/12, flag --no-kin-split / INTL_KIN_SPLIT=0 gives the old output): cha_me stays the merged P22 + P25 column; the split
    columns cha (P22) and me (P25) are added next to it, and _gioi_than {value label: 'nam' | 'nu'} gives the gender of every
    cha / me / vo_chong / con value (JSON only, not a Neo4j property). No P21 is cached, so a value's gender comes from local
    evidence, first source that decides: the parent role (the value is a P22 / P25 value somewhere in the claims) → the value's
    Wikidata description ('former wife of …', 'eldest son of …', 'actress') → pronouns of the value's own enwiki article (core pages
    or the page cache <data>/external/cache.sqlite) → kin nouns next to the value's name in the articles of the people who list it
    ('his wife Debbie Rowe', 'a daughter, Paris'), only nouns of the column's relation (wife / husband for P26, son / daughter
    for P40), majority ≥ 2×. No rule assumes a spouse's gender from the person's own gender.
Keys and value format follow the Vietnamese app (ngay_sinh '13 tháng 12 năm 1989', the_loai 'nhạc pop, nhạc đồng quê' …),
so the existing readers (dialogue / schema / tu_nhien) work unchanged.

Run:  python3 intl/app_attributes.py [--data data/intl] [--no-neo4j]
"""
import argparse
import collections as C
import json
import os
import re
import shutil
import sqlite3
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from common import neo4j_driver, load_env  # noqa: E402
sys.path.insert(0, str(ROOT))
os.environ.setdefault('APP_DOMAIN', 'intl')
from app import domain as DOM  # noqa: E402

DATA_DEFAULT = Path(__file__).resolve().parents[1] / 'data' / 'intl'
# Wikidata property → (key of the app, kind); kind: 'item' list of labels, 'date' formatted date, 'year' year only
PROPS = [('P569', 'ngay_sinh', 'date'), ('P570', 'ngay_mat', 'date'), ('P27', 'quoc_tich', 'item'), ('P495', 'quoc_gia', 'item'),
         ('P106', 'nghe_nghiep', 'item'), ('P136', 'the_loai', 'item'), ('P1303', 'nhac_cu', 'item'), ('P264', 'hang', 'item'),
         ('P571', 'thanh_lap', 'year'), ('P26', 'vo_chong', 'item'), ('P40', 'con', 'item')]
PARENTS = ('P22', 'P25')
PARENT_SPLIT = {'P22': ('cha', 'nam'), 'P25': ('me', 'nu')}
KIN_GENDER_PROPS = {'P26': 'vo_chong', 'P40': 'con'}      # columns whose values get a gender from evidence
# gendered nouns of a Wikidata description; the earliest hit decides ('husband of actress X' → nam)
DESC_WORDS = {**{w: 'nu' for w in ('wife', 'widow', 'daughter', 'mother', 'sister', 'half-sister', 'stepdaughter', 'stepmother',
                                    'actress', 'businesswoman', 'sportswoman', 'congresswoman', 'chairwoman', 'queen', 'princess',
                                    'duchess', 'countess', 'empress', 'baroness', 'girlfriend', 'heiress', 'songstress', 'comedienne')},
              **{w: 'nam' for w in ('husband', 'widower', 'son', 'father', 'brother', 'half-brother', 'stepson', 'stepfather',
                                     'businessman', 'sportsman', 'congressman', 'king', 'prince', 'duke', 'emperor', 'baron', 'earl',
                                     'boyfriend')}}
_DESC_RE = re.compile(r'(?i)(?<![\w-])(' + '|'.join(sorted(map(re.escape, DESC_WORDS), key=len, reverse=True)) + r')s?(?![\w-])')
# kin nouns of the listing person's article, per column (only nouns of the column's own relation count)
KIN_TEXT_WORDS = {'vo_chong': {'wife': 'nu', 'husband': 'nam', 'widow': 'nu', 'widower': 'nam'},
                  'con': {'son': 'nam', 'daughter': 'nu', 'stepson': 'nam', 'stepdaughter': 'nu'}}
_KIN_MOD = r'(?:(?:ex-|former |late |first |second |third |fourth |then-|future |eldest |oldest |youngest |elder |older |younger |only |adopted |biological )\s*)*'
RE_F = re.compile(r'(?i)\b(?:she|her|hers|herself)\b')
RE_M = re.compile(r'(?i)\b(?:he|his|him|himself)\b')
JULIAN = 'Q1985786'
RANK = {'preferred': 0, 'normal': 1}          # 'deprecated' values are dropped; a claim without rank counts as normal
# P31 classes of a state that no longer exists (historical country, former administrative entity, former colony …)
HIST_P31 = {'Q3024240', 'Q19953632', 'Q1790360', 'Q28171280', 'Q15379753'}
# historical states whose successors do not share their name (the name test in `successors` covers Kingdom of Italy → Italy,
# Nazi Germany → Germany, Russian Empire → Russia via the demonym …): territory split between several modern states
SUCC_EXTRA = {'Q15180': {'Q159', 'Q212', 'Q184', 'Q232', 'Q230', 'Q399', 'Q227', 'Q191', 'Q211', 'Q37', 'Q217', 'Q265', 'Q813',
                         'Q863', 'Q874'},                                          # Soviet Union → post-Soviet states
              'Q2184': {'Q159'}, 'Q2305208': {'Q159'}, 'Q133356': {'Q212'},      # RSFSR, Ukrainian SSR
              'Q36704': {'Q403', 'Q224', 'Q215', 'Q225', 'Q221', 'Q236', 'Q1246'},  # Yugoslavia (all forms)
              'Q83286': {'Q403', 'Q224', 'Q215', 'Q225', 'Q221', 'Q236', 'Q1246'},
              'Q1277557': {'Q403', 'Q224', 'Q215', 'Q225', 'Q221', 'Q236', 'Q1246'},
              'Q838261': {'Q403', 'Q236', 'Q1246'}, 'Q37024': {'Q403', 'Q236'},
              'Q33946': {'Q213', 'Q214'},                                          # Czechoslovakia
              'Q129286': {'Q668', 'Q843', 'Q902', 'Q836'}, 'Q1775277': {'Q668'},   # British Raj, Dominion of India
              'Q13426199': {'Q148', 'Q865'}, 'Q1054923': {'Q148', 'Q8646'},         # Republic of China (1912–49), British Hong Kong
              'Q170468': {'Q79', 'Q858'}, 'Q157904': {'Q924'}, 'Q12560': {'Q43'},   # United Arab Republic, Zanzibar, Ottoman Empire
              'Q174193': {'Q145', 'Q27'}, 'Q221457': {'Q36'}}                       # UK of GB and Ireland, Congress Poland
# lead-sentence demonym → modern state(s); longest form matched first ('northern irish' before 'irish')
DEMONYM = {
    'american': {'Q30'}, 'british': {'Q145'}, 'english': {'Q145'}, 'scottish': {'Q145'}, 'welsh': {'Q145'}, 'northern irish': {'Q145'},
    'irish': {'Q27'}, 'canadian': {'Q16'}, 'australian': {'Q408'}, 'new zealand': {'Q664'}, 'french': {'Q142'}, 'german': {'Q183'},
    'italian': {'Q38'}, 'spanish': {'Q29'}, 'portuguese': {'Q45'}, 'dutch': {'Q29999', 'Q55'}, 'belgian': {'Q31'}, 'swiss': {'Q39'},
    'austrian': {'Q40'}, 'swedish': {'Q34'}, 'norwegian': {'Q20'}, 'danish': {'Q756617', 'Q35'}, 'finnish': {'Q33'},
    'icelandic': {'Q189'}, 'russian': {'Q159'}, 'soviet': {'Q15180'}, 'ukrainian': {'Q212'}, 'belarusian': {'Q184'},
    'polish': {'Q36'}, 'czech': {'Q213'}, 'slovak': {'Q214'}, 'hungarian': {'Q28'}, 'romanian': {'Q218'}, 'bulgarian': {'Q219'},
    'greek': {'Q41'}, 'turkish': {'Q43'}, 'serbian': {'Q403'}, 'croatian': {'Q224'}, 'bosnian': {'Q225'}, 'slovenian': {'Q215'},
    'macedonian': {'Q221'}, 'albanian': {'Q222'}, 'kosovar': {'Q1246'}, 'montenegrin': {'Q236'}, 'yugoslav': {'Q36704'},
    'estonian': {'Q191'}, 'latvian': {'Q211'}, 'lithuanian': {'Q37'}, 'georgian': {'Q230'}, 'armenian': {'Q399'},
    'azerbaijani': {'Q227'}, 'kazakh': {'Q232'}, 'kazakhstani': {'Q232'}, 'cypriot': {'Q229'}, 'monegasque': {'Q235'},
    'sammarinese': {'Q238'}, 'maltese': {'Q233'}, 'luxembourgish': {'Q32'},
    'mexican': {'Q96'}, 'cuban': {'Q241'}, 'puerto rican': {'Q1183'}, 'dominican': {'Q786'}, 'jamaican': {'Q766'},
    'haitian': {'Q790'}, 'barbadian': {'Q244'}, 'trinidadian': {'Q754'}, 'colombian': {'Q739'}, 'venezuelan': {'Q717'},
    'brazilian': {'Q155'}, 'argentine': {'Q414'}, 'argentinian': {'Q414'}, 'chilean': {'Q298'}, 'peruvian': {'Q419'},
    'uruguayan': {'Q77'}, 'panamanian': {'Q804'}, 'guatemalan': {'Q774'}, 'ecuadorian': {'Q736'}, 'bolivian': {'Q750'},
    'paraguayan': {'Q733'}, 'costa rican': {'Q800'}, 'salvadoran': {'Q792'}, 'honduran': {'Q783'}, 'nicaraguan': {'Q811'},
    'japanese': {'Q17'}, 'south korean': {'Q884'}, 'korean': {'Q884'}, 'north korean': {'Q423'}, 'chinese': {'Q148'},
    'taiwanese': {'Q865'}, 'hong kong': {'Q8646', 'Q148'}, 'filipino': {'Q928'}, 'indonesian': {'Q252'}, 'malaysian': {'Q833'},
    'singaporean': {'Q334'}, 'thai': {'Q869'}, 'vietnamese': {'Q881'}, 'indian': {'Q668'}, 'pakistani': {'Q843'},
    'bangladeshi': {'Q902'}, 'sri lankan': {'Q854'}, 'nepali': {'Q837'}, 'nepalese': {'Q837'}, 'iranian': {'Q794'},
    'israeli': {'Q801'}, 'lebanese': {'Q822'}, 'egyptian': {'Q79'}, 'syrian': {'Q858'}, 'iraqi': {'Q796'},
    'palestinian': {'Q219060'}, 'jordanian': {'Q810'}, 'saudi': {'Q851'}, 'emirati': {'Q878'}, 'moroccan': {'Q1028'},
    'algerian': {'Q262'}, 'tunisian': {'Q948'}, 'nigerian': {'Q1033'}, 'ghanaian': {'Q117'}, 'senegalese': {'Q1041'},
    'malian': {'Q912'}, 'cameroonian': {'Q1009'}, 'beninese': {'Q962'}, 'guinean': {'Q1006'}, 'gabonese': {'Q1000'},
    'cape verdean': {'Q1011'}, 'ivorian': {'Q1008'}, 'congolese': {'Q974', 'Q971'}, 'kenyan': {'Q114'}, 'ethiopian': {'Q115'},
    'tanzanian': {'Q924'}, 'south african': {'Q258'}, 'zimbabwean': {'Q954'}, 'ugandan': {'Q1036'}, 'angolan': {'Q916'},
    'mozambican': {'Q1029'},
}
_DEM_RE = re.compile(r'(?i)\b(' + '|'.join(re.escape(k) for k in sorted(DEMONYM, key=len, reverse=True)) + r')\b(?!-born)')
MONTHS = {m: i for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september',
                                      'october', 'november', 'december'], 1)}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
_MON = '(' + '|'.join(sorted(MONTHS, key=len, reverse=True)) + r')\.?'


def _time(v):
    """Wikidata time value → (year, month, day, precision) or None."""
    if not isinstance(v, dict) or not v.get('time'):
        return None
    m = re.match(r'[+-](\d+)-(\d\d)-(\d\d)', v['time'])
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), v.get('precision', 9)


def julian_to_gregorian(y, m, d):
    """proleptic Julian calendar date → Gregorian date (through the Julian day number)."""
    a = (14 - m) // 12
    yy, mm = y + 4800 - a, m + 12 * a - 3
    jdn = d + (153 * mm + 2) // 5 + 365 * yy + yy // 4 - 32083
    a = jdn + 32044
    b = (4 * a + 3) // 146097
    c = a - 146097 * b // 4
    dd = (4 * c + 3) // 1461
    e = c - 1461 * dd // 4
    mo = (5 * e + 2) // 153
    return 100 * b + dd - 4800 + mo // 10, mo + 3 - 12 * (mo // 10), e - (153 * mo + 2) // 5 + 1


def date_forms(v):
    """Wikidata time value → list of (y, m, d, precision) readings: the Gregorian reading first; a day-precision value in the Julian
    calendar (old-style dates, e.g. Russia before 1918) also keeps its raw Julian reading, so an infobox giving either style matches."""
    t = _time(v)
    if not t:
        return []
    y, mo, d, p = t
    if p >= 11 and d and mo and y >= 1582 and JULIAN in str(v.get('calendarmodel', '')):
        return [julian_to_gregorian(y, mo, d) + (p,), t]
    return [t]


def _same(a, b):
    """two (y, m, d, precision) readings agree at the coarser of their precisions."""
    p = min(a[3], b[3])
    return a[0] == b[0] and (p < 10 or a[1] == b[1]) and (p < 11 or a[2] == b[2])


def pick_time(claims, ref=None):
    """choose one date among the claims of P569 / P570 / P571: deprecated rank dropped; preferred rank first; among the rest the value
    agreeing with the enwiki infobox (`ref`); then the most precise one (claim order breaks ties). → (y, m, d, p) or None."""
    cands = []
    for i, c in enumerate(claims or []):
        r = RANK.get(c.get('rank', 'normal'))
        fs = date_forms(c.get('v'))
        if r is not None and fs:
            cands.append((r, i, fs))
    if not cands:
        return None
    best = min(r for r, _, _ in cands)
    cands = [x for x in cands if x[0] == best]
    if ref:
        hit = [(i, f) for _, i, fs in cands for f in fs if _same(f, ref)]
        if hit:
            return max(hit, key=lambda x: (x[1][3], -x[0]))[1]
    return max(((i, fs[0]) for _, i, fs in cands), key=lambda x: (x[1][3], -x[0]))[1]


def _text_date(s):
    s = re.sub(r'(?i)&nbsp;|\[\[|\]\]', ' ', s)
    m = re.search(r'(?i)\b(\d{1,2})\s+' + _MON + r',?\s+(\d{3,4})\b', s)
    if m:
        return int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)), 11
    m = re.search(r'(?i)\b' + _MON + r'\s+(\d{1,2}),?\s+(\d{3,4})\b', s)
    if m:
        return int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)), 11
    m = re.search(r'\b(\d{4})-(\d\d)-(\d\d)\b', s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3)), 11
    m = re.search(r'(?i)\b' + _MON + r'\s+(\d{3,4})\b', s)
    if m:
        return int(m.group(2)), MONTHS[m.group(1).lower()], 0, 10
    m = re.search(r'\b(\d{3,4})\b', s)
    return (int(m.group(1)), 0, 0, 9) if m else None


def infobox_date(wikitext, field):
    """value of an infobox field birth_date / death_date → (y, m, d, precision) or None. Reads {{birth date (and age)|y|m|d}},
    {{bda}}, {{death date and age|y|m|d|…}}, {{birth year and age|y}}, {{OldStyleDate|…}} and plain text dates."""
    m = re.search(r'(?im)^[ \t]*\|[ \t]*' + field + r'[ \t]*=[ \t]*(.*)$', wikitext or '')   # an empty field must not read the next line
    if not m:
        return None
    v = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?(?:</ref>|$)|<!--.*?(?:-->|$)', ' ', m.group(1)).strip()
    if not v:
        return None
    t = re.match(r'\{\{\s*([^|{}]+?)\s*\|([^{}]*)\}\}', v) or re.search(r'\{\{\s*((?:birth|death|b|d)[ -]?(?:date|year|da)[^|{}]*)\|([^{}]*)\}\}', v, re.I)
    if t and re.search(r'(?i)based on age|age as of', t.group(1)):
        return None   # {{birth based on age as of date|24|2019|4|30}}: an age at a date, no birth date
    if t and re.search(r'(?i)^(?:birth|death|b|d)[ -]?(?:date|year|da)|^bda$|^dda$', t.group(1).strip()):
        pos = [x.strip() for x in t.group(2).split('|') if '=' not in x]
        nums = []
        for x in pos:
            if not re.fullmatch(r'\d{1,4}', x):
                break
            nums.append(int(x))
        if 'year' in t.group(1).lower() and nums:
            return nums[0], 0, 0, 9
        if len(nums) >= 3 and 1 <= nums[1] <= 12 and 1 <= nums[2] <= 31:
            return nums[0], nums[1], nums[2], 11
        if len(nums) == 2 and 1 <= nums[1] <= 12:
            return nums[0], nums[1], 0, 10
        if len(nums) == 1:
            return nums[0], 0, 0, 9
        return _text_date(' '.join(pos))
    return _text_date(re.sub(r'[{}|]', ' ', v))


def lead_demonyms(wikitext):
    """modern states named by the demonyms of the lead sentence ('is a Colombian singer', 'was a Russian-born American composer'
    → only American: an '-born' demonym names the birthplace, not the nationality), in order of appearance."""
    s = wikitext or ''
    s = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->', ' ', s, flags=re.S)
    for _ in range(4):
        s = re.sub(r'\{\{[^{}]*\}\}', ' ', s)
    s = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', s)
    s = s.replace('&nbsp;', ' ').replace("'''", '').replace("''", '')
    for para in s.split('\n'):
        m = re.search(r'\b(?:is|was|are|were)\s+(?:an?|the|one of the)\s+(.{0,160})', para)
        if m and not para.lstrip().startswith(('|', '{', '[', '=', '*')):
            frag = re.split(r'[.;]\s', m.group(1))[0]
            out = []
            for d in _DEM_RE.findall(frag):
                for q in sorted(DEMONYM[d.lower()]):
                    if q not in out:
                        out.append(q)
            return out
    return []


def fmt_date(t):
    y, mo, d, p = t
    if p >= 11 and d:
        return f'{d} tháng {mo} năm {y}'
    if p == 10 and mo:
        return f'tháng {mo} năm {y}'
    return str(y)


def prose(wikitext):
    s = re.sub(r'<ref[^>]*/>|<ref[^>]*>.*?</ref>', ' ', wikitext, flags=re.S)
    for _ in range(3):
        s = re.sub(r'\{\{[^{}]*\}\}', ' ', s)
    return s


def gender_of(wikitext):
    s = prose(wikitext)[:40000]
    f, m = len(RE_F.findall(s)), len(RE_M.findall(s))
    if f >= 5 and f >= 4 * m:
        return 'nu', f, m
    if m >= 5 and m >= 4 * f:
        return 'nam', f, m
    return None, f, m


def desc_gender(desc):
    """gender named by a Wikidata description ('former wife of Michael Jackson' → nu, 'eldest son of …' → nam), earliest word."""
    # only the head of the description: in 'eldest child of Rainier III, Prince of Monaco' the title belongs to the parent
    m = _DESC_RE.search(re.split(r'\s(?:of|to)\s', desc or '', maxsplit=1)[0])
    return DESC_WORDS[m.group(1).lower()] if m else None


def plain_text(wikitext):
    """article prose with links unwrapped ([[A|B]] → B), refs / templates / bold marks dropped – for name-next-to-noun matching."""
    s = prose(wikitext or '')
    s = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', s)
    return s.replace('&nbsp;', ' ').replace("'''", '').replace("''", '')


def name_forms(label, owner_tokens=()):
    """name variants of a kin value used in the listing person's article: the full label (parenthesis dropped), and its first /
    last token (≥ 3 letters, capitalised) unless the listing person carries that token too ('Jackson' of Michael Jackson's
    children says nothing)."""
    full = re.sub(r'\s*\([^)]*\)', '', label or '').strip()
    if len(full) < 3:
        return []
    out = [full]
    tok = full.split()
    if len(tok) >= 2:
        for t in (tok[0], tok[-1]):
            if len(t) >= 3 and t[:1].isupper() and t.lower() not in owner_tokens and t not in out:
                out.append(t)
    return out


def kin_text_votes(text, label, col, owner_tokens=(), owner_gender=None):
    """kin nouns of column `col` written next to the value's name in the listing person's article → Counter {'nam', 'nu'}.
    'his wife Debbie Rowe', 'a daughter, Paris', 'Rowe, his wife', 'Lisa Marie Presley was his wife'. A possessive that does not
    fit the listing person's known gender ('… from Leigh, her husband also applied' in Olivier's article: a clause break, not an
    apposition) does not vote."""
    POSS = {'his': 'nam', 'her': 'nu'}
    words = KIN_TEXT_WORDS.get(col)
    votes = C.Counter()
    if not words or not text:
        return votes
    kw = _KIN_MOD + '(' + '|'.join(words) + ')s?'
    for n in name_forms(label, owner_tokens):
        N = re.escape(n)
        pats = [r'(?<![\w-])(?:(his|her|their)\s+)?' + kw + r',?\s+(?:named\s+|called\s+)?' + N + r'(?![\w])',
                r'(?<![\w])' + N + r'(?:\s*\([^)]{0,80}\))?,?\s+(his|her|their)\s+' + kw + r'(?![\w])',
                r'(?<![\w])' + N + r'(?:\s*\([^)]{0,80}\))?\s+(?:is|was|became)\s+(his|her|their)\s+' + kw + r'(?![\w])']
        for p in pats:
            for m in re.finditer(p, text):
                poss = POSS.get((m.group(1) or '').lower())
                if poss and owner_gender and poss != owner_gender:
                    continue
                votes[words[m.group(2).lower()]] += 1
    return votes


def page_cache_text(path, titles):
    """wikitext of cached enwiki pages {title: (qid, wikitext)} from the page cache (table kv, key 'page:<title>'), read-only."""
    out = {}
    if not path or not Path(path).exists() or not titles:
        return out
    con = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=60)
    titles = sorted(set(titles))
    for i in range(0, len(titles), 500):
        part = ['page:' + t for t in titles[i:i + 500]]
        for k, v in con.execute(f'SELECT k, v FROM kv WHERE k IN ({",".join("?" * len(part))})', part):
            try:
                s = zlib.decompress(v).decode('utf-8', 'replace') if isinstance(v, bytes) else v
                j = json.loads(s)
            except Exception:
                continue
            if isinstance(j, dict) and j.get('wt'):
                out[k[5:]] = (j.get('qid'), j['wt'])
    con.close()
    return out


def kin_genders(claims, kin_owner, info, wt, node_gender, ext_path):
    """gender of kin values → ({qid: 'nam' | 'nu'}, {qid: source}).
    kin_owner: {value qid: [(owner qid, column)]} for P26 / P40 values. Sources in order (first that decides):
      vai_cha_me : the value is a P22 (→ nam) / P25 (→ nu) value somewhere in the claims, and only of one of them;
      mo_ta      : gendered noun of its Wikidata description;
      dai_tu     : pronouns of its own enwiki article (graph node gender, core page, or the page cache);
      van_ban    : kin nouns next to its name in the owners' articles (≥ 1 vote, ≥ 2× the other side)."""
    role = C.defaultdict(set)
    for c in claims.values():
        for p, (_, g) in PARENT_SPLIT.items():
            for x in c.get(p) or []:
                v = x.get('v')
                if isinstance(v, dict) and v.get('id') and x.get('rank') != 'deprecated':
                    role[v['id']].add(g)
    out, src = {}, {}
    need = set(kin_owner)
    for q in need:
        if len(role.get(q, ())) == 1:
            out[q], src[q] = next(iter(role[q])), 'vai_cha_me'
            continue
        g = desc_gender((info.get(q) or ('', '', set()))[1])
        if g:
            out[q], src[q] = g, 'mo_ta'
            continue
        g = node_gender.get(q) or (gender_of(wt[q])[0] if q in wt else None)
        if g:
            out[q], src[q] = g, 'dai_tu'
    titles = {(info.get(q) or ('',))[0]: q for q in need - set(out) if (info.get(q) or ('',))[0]}
    for t, (pq, w) in page_cache_text(ext_path, list(titles)).items():
        q = titles.get(t)
        if q and pq in (None, q):
            g = gender_of(w)[0]
            if g:
                out[q], src[q] = g, 'dai_tu'
    texts = {}
    for q in need - set(out):
        votes = C.Counter()
        label = (info.get(q) or ('',))[0]
        for owner, col in kin_owner[q]:
            if owner not in wt:
                continue
            if owner not in texts:
                texts[owner] = plain_text(wt[owner])
            own_tok = {t.lower() for t in re.findall(r'\w+', (info.get(owner) or ('',))[0])}
            votes += kin_text_votes(texts[owner], label, col, own_tok, node_gender.get(owner))
        (a, na), (b, nb) = (votes.most_common() + [(None, 0), (None, 0)])[:2]
        if a and na >= 1 and na >= 2 * nb:
            out[q], src[q] = a, 'van_ban'
    return out, src


def read_ent(path, qids, tries=8):
    """claims of the expansion cache (table ent; filled by expand_entities.py while we read) for `qids`, in the claims-table shape
    {P: [{'v': value, 'q': {}}]} plus the labels {'en', 'vi'}. Opened read-only; a locked database is retried with back-off."""
    import time
    out = {}
    qids = sorted(set(qids))
    for i in range(0, len(qids), 500):
        part = qids[i:i + 500]
        for k in range(tries):
            try:
                con = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=60)
                rows = con.execute(f'SELECT qid, json FROM ent WHERE qid IN ({",".join("?" * len(part))})', part).fetchall()
                con.close()
                break
            except sqlite3.OperationalError as e:
                if k == tries - 1:
                    raise
                print('  ent bận:', e, '→ thử lại', flush=True)
                time.sleep(2 * (k + 1))
        for q, j in rows:
            e = json.loads(j)
            cl = {}
            for p, vs in (e.get('claims') or {}).items():
                cl[p] = [{'v': {'id': v} if isinstance(v, str) else v, 'q': {}} for v in vs if v]
            out[q] = {'claims': cl, 'en': e.get('en'), 'vi': e.get('vi')}
    return out


def successors(h, hist_info, current):
    """modern states among `current` that succeed the historical state h: listed in SUCC_EXTRA, or named in h's label /
    description by their English name or demonym (Kingdom of Italy → Italy, East Germany 'unified into modern Germany' → Germany,
    Russian Empire → Russia)."""
    out = set(SUCC_EXTRA.get(h, ())) & set(current)
    lab, desc = hist_info.get(h, ('', ''))
    txt = f'{lab} {desc}'
    for q in current:
        names = [hist_info.get(q, ('', ''))[0]] + [d for d, qs in DEMONYM.items() if q in qs]
        if any(n and re.search(r'\b' + re.escape(n) + r'\b', txt, re.I) for n in names):
            out.add(q)
    return out


def order_nationality(claims, hist_info, is_hist, lead):
    """P27 values in display order. Deprecated rank dropped. A historical state (P31 historical country …) is dropped when one of its
    modern successors is also listed (Stockhausen: Nazi Germany + Germany → Germany). Order: preferred rank > current state (not
    historical, no end-time qualifier P582) > named by the lead-sentence demonym (Shakira 'Colombian' → Colombia before Spain) >
    claim order. → list of QIDs."""
    vals = []
    for i, c in enumerate(claims or []):
        v = c.get('v')
        r = RANK.get(c.get('rank', 'normal'))
        if r is None or not isinstance(v, dict) or not v.get('id'):
            continue
        ended = bool((c.get('q') or {}).get('P582'))
        vals.append({'q': v['id'], 'r': r, 'i': i, 'old': is_hist(v['id']) or ended})
    current = {x['q'] for x in vals if not is_hist(x['q'])}
    vals = [x for x in vals if not (is_hist(x['q']) and successors(x['q'], hist_info, current))]
    lead_pos = {q: k for k, q in enumerate(lead)}

    def lead_rank(q):
        if q in lead_pos:
            return lead_pos[q]
        hit = [lead_pos[s] for s in successors(q, hist_info, set(lead_pos))] if is_hist(q) else []
        return min(hit) if hit else len(lead_pos) + 1
    vals.sort(key=lambda x: (x['r'], x['old'], lead_rank(x['q']), x['i']))
    return list(dict.fromkeys(x['q'] for x in vals))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=str(DATA_DEFAULT))
    ap.add_argument('--no-neo4j', action='store_true')
    ap.add_argument('--ent', default=str(DATA_DEFAULT / 'expand' / 'cache.sqlite'), help='expansion cache (table ent), read-only')
    ap.add_argument('--out', default=str(ROOT / 'app' / 'data'), help='folder of thuoc_tinh.json / gioi_tinh.json')
    ap.add_argument('--ext', default=None, help='enwiki page cache (table kv), read-only; default <data>/external/cache.sqlite')
    ap.add_argument('--no-kin-split', action='store_true', help='old output: no cha / me / _gioi_than (also INTL_KIN_SPLIT=0)')
    ap.add_argument('--nodes-csv', default=None, help='offline test: read the nodes from nodes_<V>.csv instead of Neo4j (implies '
                                                       '--no-neo4j, skips the genre-label table update)')
    a = ap.parse_args()
    load_env(ROOT / '.env')
    data = Path(a.data)
    db = sqlite3.connect(f'file:{data / "enwiki_intl.sqlite"}?mode=ro', uri=True)
    en = dict(db.execute('SELECT qid, label FROM labels'))
    vi = dict(db.execute('SELECT qid, label_vi FROM vi_labels'))
    ov = json.load(open(data / 'vi_label_overrides.json', encoding='utf-8')) if (data / 'vi_label_overrides.json').exists() else {}
    vi.update({q: x['vi'] for q, x in ov.items() if x.get('vi')})
    claims = {q: json.loads(j) for q, j in db.execute('SELECT qid, json FROM claims')}
    info = {q: (l or '', dsc or '', set(json.loads(p31 or '[]'))) for q, l, dsc, p31 in db.execute('SELECT qid, label, descr, p31 FROM labels')}
    wt = {q: zlib.decompress(z).decode('utf-8', 'replace') for q, z in db.execute('SELECT qid, wikitext_z FROM pages') if z}
    ib = {}
    ibf = data / 'loc' / 'corpus' / 'infobox.jsonl'
    if ibf.exists():
        for l in open(ibf, encoding='utf-8'):
            r = json.loads(l)
            ib[r['qid']] = r

    kin_split = not a.no_kin_split and os.environ.get('INTL_KIN_SPLIT', '1') != '0'
    sys.path.insert(0, str(ROOT / 'intl'))
    import attr_labels as AL
    if a.nodes_csv:
        import csv
        a.no_neo4j, d = True, None
        nodes = [{'id': r['node_id'], 'type': r['type'], 'name': r['name'], 'qid': r.get('qid') or None, 'name_vi': r.get('name_vi') or None}
                 for r in csv.DictReader(open(a.nodes_csv, encoding='utf-8'))]
    else:
        d = neo4j_driver()
        with d.session() as s:
            nodes = [dict(r) for r in s.run('MATCH (n:Entity) RETURN n.node_id AS id, n.type AS type, n.name AS name, n.qid AS qid, n.name_vi AS name_vi')]
    by_qid = {n['qid']: n for n in nodes if n['qid']}
    # genre nodes sharing a display label get '<label> (<English name>)' in nhan_vi_intl.json before any label is read
    # (DOM loads the table lazily on its first call, which is below)
    if d is not None:
        print('thể loại trùng nhãn:', AL.the_loai_tu_dong(d))
    # nodes outside the 2,000 core artists (expanded people, labels, genres …) have no row in `claims`: read the expansion cache
    ent_path = Path(a.ent)
    src = {}
    if ent_path.exists():
        miss = [q for q in by_qid if q not in claims]
        ent = read_ent(ent_path, miss)
        for q, e in ent.items():
            claims[q] = e['claims']
            src[q] = 'ent'
        vals = {v['v']['id'] for e in ent.values() for cs in e['claims'].values() for v in cs if isinstance(v['v'], dict) and v['v'].get('id')}
        for q, e in read_ent(ent_path, [v for v in vals if v not in en or v not in vi]).items():
            if e.get('en'):
                en.setdefault(q, e['en'])
                info.setdefault(q, (e['en'], '', {x['v']['id'] for x in e['claims'].get('P31', []) if isinstance(x['v'], dict)}))
            if e.get('vi') and q not in vi:
                vi[q] = e['vi']
        print(f'ent: {len(ent)} / {len(miss)} nút ngoài claims có trong cache mở rộng '
              f'({C.Counter(by_qid[q]["type"] for q in ent)})')
    hist_info = {q: (l, dsc) for q, (l, dsc, _) in info.items()}
    is_hist = lambda q: bool(info.get(q, ('', '', set()))[2] & HIST_P31)

    def lab(q, key=None):
        # a value that is a node of the graph keeps the graph's (English) name; else Vietnamese label, else English label.
        # instruments / genres go through the app's label table (app/domain.py, app/data/nhan_vi_intl.json): an instrument is never
        # labelled with a player noun ('nghệ sĩ guitar' is an occupation), common genres get their usual Vietnamese name
        if q in by_qid and by_qid[q]['type'] in ('NGUOI', 'NHOM_NHAC', 'CONG_TY'):
            return by_qid[q]['name']
        if key == 'nhac_cu':
            return DOM.nhan_nhac_cu(en.get(q), vi.get(q))
        if key == 'the_loai':
            return DOM.nhan_the_loai(en.get(q), vi.get(q) or (by_qid.get(q) or {}).get('name_vi'))
        return vi.get(q) or en.get(q)

    tt, gioi, stat = {}, {}, C.Counter()
    kin_label_g, kin_vals, kin_owner = C.defaultdict(dict), C.defaultdict(list), C.defaultdict(list)
    for n in nodes:
        q = n['qid']
        if not q:
            continue
        cl = claims.get(q) or {}
        x = {'qid': q}
        if n.get('name_vi'):
            x['name_vi'] = n['name_vi']
        w = wt.get(q)
        for p, key, kind in PROPS:
            cs = [c for c in cl.get(p) or [] if c.get('rank') != 'deprecated']
            if p == 'P27':
                ids = order_nationality(cs, hist_info, is_hist, lead_demonyms(w) if w else [])
                ls = list(dict.fromkeys(l for l in (lab(v, key) for v in ids) if l))
                if ls:
                    x[key] = ', '.join(ls)
            elif kind == 'item':
                vals = [c.get('v') for c in cs]
                ls = list(dict.fromkeys(l for l in (lab(v.get('id'), key) for v in vals if isinstance(v, dict)) if l))
                if ls:
                    x[key] = ', '.join(ls)
            else:
                ref = infobox_date(w, {'P569': 'birth_date', 'P570': 'death_date'}[p]) if w and p in ('P569', 'P570') else None
                t = pick_time(cs, ref)
                if ref and (not t or not _same(t, ref)):
                    # the topic is built on enwiki text + infobox: when no Wikidata value agrees, the infobox wins; the Wikidata
                    # choice stays in <key>_wd (Neo4j tt_<key>_wd) for traceability
                    x[key] = fmt_date(ref)
                    if t:
                        x[key + '_wd'] = fmt_date(t)
                    stat['infobox_thang_' + key] += 1
                elif t:
                    x[key] = fmt_date(t) if kind == 'date' else str(t[0])
        par = list(dict.fromkeys(l for p in PARENTS for c in cl.get(p) or [] if isinstance(c.get('v'), dict) for l in [lab(c['v'].get('id'))] if l))
        if par:
            x['cha_me'] = ', '.join(par)
        if kin_split:
            # split parent columns (same values as cha_me, so cha ∪ me = cha_me) and the kin values whose gender is looked up below
            for p, (key, g) in PARENT_SPLIT.items():
                ls = list(dict.fromkeys(l for c in cl.get(p) or [] if isinstance(c.get('v'), dict) for l in [lab(c['v'].get('id'))] if l))
                if ls:
                    x[key] = ', '.join(ls)
                    for l in ls:
                        kin_label_g[n['id']].setdefault(l, set()).add(g)
            for p, col in KIN_GENDER_PROPS.items():
                for c in cl.get(p) or []:
                    v = c.get('v')
                    if c.get('rank') == 'deprecated' or not isinstance(v, dict) or not v.get('id'):
                        continue
                    l = lab(v['id'], col)
                    if l:
                        kin_vals[n['id']].append((v['id'], l))
                        kin_owner[v['id']].append((q, col))
        start = [t[0] for c in cl.get('P2031') or [] for t in [_time(c.get('v'))] if t]
        end = [t[0] for c in cl.get('P2032') or [] for t in [_time(c.get('v'))] if t]
        dis = [t[0] for c in cl.get('P576') or [] for t in [_time(c.get('v'))] if t]
        if start:
            x['nam_hoat_dong'] = f'{min(start)}–' + (str(max(end)) if end else 'nay')
        elif (ib.get(q) or {}).get('years_active', {}).get('text'):
            x['nam_hoat_dong'] = ib[q]['years_active']['text'].replace('present', 'nay')
        if dis:
            x.setdefault('_khac', {})['giải thể'] = str(min(dis))
        org = ((ib.get(q) or {}).get('origin') or {}).get('text')
        if org:
            x['que_quan'] = org
        tt[n['id']] = x
        stat.update(k for k in x if k not in ('qid',))
    # gender from the article text (people only)
    for qid, w in wt.items():
        n = by_qid.get(qid)
        if not n or n['type'] != 'NGUOI':
            continue
        g, f, m = gender_of(w)
        if g:
            gioi[n['id']] = {'gioi': g, 'nguon': 'dai_tu_enwiki', 'dem': [f, m]}
    if kin_split:
        # gender of each kin value (P22 / P25 by the column itself, P26 / P40 from local evidence) → tt[node]['_gioi_than']
        node_gender = {by_id_q: gioi[i]['gioi'] for i, by_id_q in ((nn['id'], nn['qid']) for nn in nodes if nn['qid']) if i in gioi}
        ext = Path(a.ext) if a.ext else data / 'external' / 'cache.sqlite'
        kg, ksrc = kin_genders(claims, kin_owner, info, wt, node_gender, ext)
        for nid, vals in kin_vals.items():
            for vq, l in vals:
                if vq in kg:
                    kin_label_g[nid].setdefault(l, set()).add(kg[vq])
        for nid, m_ in kin_label_g.items():
            one = {l: next(iter(gs)) for l, gs in m_.items() if len(gs) == 1}   # one label read as both genders → unknown
            if one and nid in tt:
                tt[nid]['_gioi_than'] = one
        n_kin = sum(len(v) for v in kin_vals.values())
        n_kin_g = sum(1 for v in kin_vals.values() for vq, _ in v if vq in kg)
        print(f'giới tính người thân (P26 / P40): {n_kin_g} / {n_kin} giá trị; nguồn {dict(C.Counter(ksrc.values()))}; '
              f'cha / mẹ tách: cha {sum("cha" in x for x in tt.values())}, me {sum("me" in x for x in tt.values())} nút')
    # label rules of app/data/nhan_vi_intl.json (intl/attr_labels.py): instrument brands / software / voice, duplicate or English
    # occupations, 'Anh' → 'Vương quốc Anh'; then report what is still English-only so the tables can be extended after a reload
    sys.path.insert(0, str(ROOT / 'intl'))
    import attr_labels as AL
    print('nhãn thuộc tính:', dict(AL.chuan_hoa(tt).most_common()))
    print('nhãn còn chưa dịch:', {k: v.most_common(20) for k, v in AL.chua_dich(tt).items()})
    out_tt, out_g = Path(a.out) / 'thuoc_tinh.json', Path(a.out) / 'gioi_tinh.json'
    for f in (out_tt, out_g):  # keep one copy of the Vietnamese-graph files the first time
        bak = f.with_name(f.name + '.bak_vn')
        if f.exists() and not bak.exists():
            shutil.copy(f, bak)
    out_tt.write_text(json.dumps(tt, ensure_ascii=False), encoding='utf-8')
    out_g.write_text(json.dumps(gioi, ensure_ascii=False), encoding='utf-8')
    n_people = sum(1 for n in nodes if n['type'] == 'NGUOI')
    print(f'thuoc_tinh: {len(tt)} nút; khoá: {dict(stat.most_common())}')
    print(f'gioi_tinh: {len(gioi)} / {n_people} người ({C.Counter(v["gioi"] for v in gioi.values())})')
    if not a.no_neo4j:
        rows = [{'id': k, 'p': {'tt_' + kk: vv for kk, vv in v.items() if isinstance(vv, str)}} for k, v in tt.items()]
        with d.session() as s:
            # a key that no longer has a value (e.g. a dropped historical state left no nationality) must not keep its old tt_* value
            have = {r['id']: set(r['ks']) for r in s.run("MATCH (n:Entity) WHERE n.node_id IN $ids "
                                                          "RETURN n.node_id AS id, [k IN keys(n) WHERE k STARTS WITH 'tt_'] AS ks", ids=list(tt))}
            stale = C.defaultdict(list)
            for r in rows:
                for k in have.get(r['id'], set()) - set(r['p']):
                    stale[k].append(r['id'])
            for k, ids in stale.items():
                s.run(f'MATCH (n:Entity) WHERE n.node_id IN $ids REMOVE n.`{k}`', ids=ids).consume()
            if stale:
                print('neo4j: xoá tt_* cũ', {k: len(v) for k, v in stale.items()})
            for i in range(0, len(rows), 1000):
                s.run('UNWIND $rows AS r MATCH (n:Entity {node_id: r.id}) SET n += r.p', rows=rows[i:i + 1000]).consume()
            for i in range(0, len(gioi), 1000):
                part = [{'id': k, 'g': v['gioi']} for k, v in list(gioi.items())[i:i + 1000]]
                s.run('UNWIND $rows AS r MATCH (n:Entity {node_id: r.id}) SET n.gioi_tinh = r.g', rows=part).consume()
        print('neo4j: ghi tt_* cho', len(rows), 'nút')
    if d is not None:
        d.close()


if __name__ == '__main__':
    main()
