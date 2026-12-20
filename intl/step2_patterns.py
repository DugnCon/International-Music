"""International network – step 2 (as src/extract_relations.py for Nhạc Việt): directed sentence patterns for the four main relations.

Input: data/intl/{loc|raw}/corpus/sentences.jsonl ({page, title, section, kind, text, mentions}) + entities.jsonl ({qid, name, type}).
1. Entity spans. Each sentence is matched against
   (a) page-scoped aliases of the page subject and of every entity linked anywhere on the page (Wikipedia links only the first
       mention): full name, name without "(band)" / leading "The", surname of persons, label name without "Records / Music /
       Entertainment"; an alias shared by two entities is dropped (the subject keeps its own surname);
   (b) unambiguous global names of the set: multi-word names, or single words that are not disambiguated titles ("Prince
       (musician)") and never appear lowercase in the corpus; labels only with "Records / Music / Entertainment" in the name.
   Longest match wins.
2. Spans → placeholders ⟨i⟩ (⟨S⟩ = page subject). Pronouns in subject slots (he / she / they / the band / the singer …) mean the page
   subject only when they fit it (he/she by the page's dominant pronoun, they / the band for groups) and no other named person
   precedes them in the sentence. Object pronouns (him / her / them) mean the speaker of "X said …", else the page subject.
3. Pattern classes = regexes over the placeholder text with named role groups; each match gives directed edge(s):
   INSPIRED_BY (A influenced by B), PRODUCED (producer → artist), LABEL_DISPUTE (artist → label), LEFT_GROUP_SOLO (person → group),
   FOUNDED_LABEL (artist → label they founded; the target must be a LABEL entity), WROTE_FOR (writer → performer; a member writing
   for their own group / a bandmate is dropped, as PRODUCED). PLANNED-type intentions ("planned to launch his own label") and
   COLLAB / film contexts are dropped for these too. Performer guard (17/12, audit E3; OPT-IN --performer-guard since QA fix 1, default off): WROTE_FOR /
   PRODUCED dropped when the sentence shows src performing on the same work (writer_performs: featuring src, src's record featuring
   dst, duet with src, src wrote and sang, src appeared on dst's record, joint record; src's bands count as src).
   Node types are checked (INSPIRED_BY / PRODUCED: artist or group on both sides; LABEL_DISPUTE: artist/group → LABEL;
   LEFT_GROUP_SOLO: ARTIST → GROUP). Precision over recall: step 3 agents read what the patterns miss.
Output: data/intl/{loc|raw}/step2_edges.jsonl (edge layout of intl/step1_infobox_structured.py: src, rel, dst, directed,
methods ['pattern:<class>'], attrs {quote, section, year}, provenance [{page, sid}]) + step2_samples.jsonl (20 random matches per
class, for precision checks). sid = line index in sentences.jsonl (as intl/filter_candidates.py), or the 'sid' field when present.

BUSINESS sentences (build_corpus 17/12: business / ventures / record-label sections) are read only for FOUNDED_LABEL and LABEL_DISPUTE,
and the label must be a strict record label (entities.jsonl strict_label / types/label_ok.json is_label; --business-any-label: any).
FOUNDED_LABEL fixes (default; --no-fl-fixes = old patterns): co-founders ("he and X founded L", "X co-founded L with Y" → both),
appositive "L, an American record label founded / established / started by X", possessive "X's (newly founded) label L", more label
adjectives and "his Live Nation venture, Roc Nation" → Roc Nation. Real names (entities.jsonl 'aliases', from redirects stated in the
lead / infobox; --no-real-names to ignore) are entity names too; the subject's real surname (Edmonds = Babyface) is a page alias
unless it is the whole name of another entity of the page. "X's label L" without an owner word (own / newly founded …) counts only for
a named person (not the page subject / a group) and a small label (≤ --poss-max-signed SIGNED_TO artists in step 1).

Run: python3 intl/step2_patterns.py [--khong-loc] [--corpus DIR --out DIR] [--dump FILE] [--suffix _v2]
     (--suffix writes step2_edges<suffix>.jsonl / step2_samples<suffix>.jsonl and leaves the existing files alone)
     [--no-fl-fixes] [--no-real-names] [--business-any-label]
"""
import argparse
import collections
import json
import random
import re
import unicodedata
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# INTL_DATA_DIR (release core_v1): read every data/intl input from a frozen snapshot (data/intl/freeze_core_v1) instead of the live
# dir; unset = data/intl as before. Outputs are given explicitly (--out / --out-dir) in the frozen chain.
D = Path(__import__('os').environ['INTL_DATA_DIR']).resolve() if __import__('os').environ.get('INTL_DATA_DIR') else ROOT / 'data' / 'intl'
PERSONISH = {'ARTIST', 'GROUP'}
TYPES = {'INSPIRED_BY': (PERSONISH, PERSONISH), 'PRODUCED': (PERSONISH, PERSONISH), 'LABEL_DISPUTE': (PERSONISH, {'LABEL'}),
         'LEFT_GROUP_SOLO': ({'ARTIST'}, {'GROUP'}), 'FOUNDED_LABEL': (PERSONISH, {'LABEL'}), 'WROTE_FOR': (PERSONISH, PERSONISH)}
MONTHS = r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Christmas|New Year)'


def fold(t):
    """Accent folding that keeps string length (é → e, ’ → '), so spans stay valid."""
    out = []
    for c in t:
        if ord(c) < 128:
            out.append(c)
            continue
        if c in '’‘':
            out.append("'")
            continue
        d = ''.join(x for x in unicodedata.normalize('NFKD', c) if not unicodedata.combining(x))
        out.append(d[0] if len(d) == 1 else c)
    return ''.join(out)


def base_name(n):
    return re.sub(r'\s*\([^)]*\)\s*$', '', n).strip()


def name_aliases(e, page_scope):
    n = base_name(e['name'])
    al = {n}
    if n.startswith('The '):
        al |= {n[4:], 'the ' + n[4:]}
    if page_scope and e['type'] == 'ARTIST':
        toks = [t for t in n.split() if t.strip('.,') not in ('Jr', 'Sr', 'II', 'III')]
        if len(toks) > 1 and len(toks[-1]) > 2 and toks[-1][0].isupper():
            al.add(toks[-1])
    if page_scope and e['type'] == 'LABEL':
        s = re.sub(r'\s+(Records|Recordings|Music Group|Music Entertainment|Entertainment|Music|Label Group)$', '', n)
        if s != n and len(s) > 2:
            al.add(s)
    return {fold(a) for a in al if len(a) > 1}


# ---------------------------------------------------------------- building blocks (over placeholder text)
LB = r"(?<![\w'-])"
E = r'⟨(?:\d+|S)⟩'
PRON_S = LB + r'(?:[Hh]e|[Ss]he|[Tt]hey|[Tt]he (?:band|group|duo|trio|quartet|quintet|singer|rapper|musician|artist|singer-songwriter|songwriter|star|producer|DJ))\b'
PRON_O = LB + r'(?:him|her|them|the (?:band|group|duo|trio|singer|rapper|musician|artist))\b'
POSS_P = LB + r'(?:[Hh]is|[Hh]er|[Tt]heir|[Ii]ts)\b'
A = rf'(?<!other )(?:{E}|{PRON_S})'
POSS = rf"(?:{POSS_P}|{E}'s?|{LB}the (?:band|group|singer|rapper)'s)"
NAME = r"(?:[A-Z][\w.'&!-]*(?: (?:[A-Z0-9][\w.'&!-]*|of|the|de|la|von|van|and the))*)"
ITEM = rf"(?:{E}|{NAME})"
SEP = r'(?:, and |, & |, | and | & )'
LIST = rf'(?:{ITEM}(?:{SEP}{ITEM}){{0,30}})'
ELIST = rf'(?:{E}(?:{SEP}{E}){{0,30}})'
GAP = r"[^⟨.;]"
ADV = (r'(?:(?:also|later|often|frequently|repeatedly|since|previously|publicly|has|have|had|always|particularly|especially|notably|'
       r'reportedly|consistently|primarily|mainly|heavily|strongly|deeply|greatly|largely|very|most|both|all|each|further|additionally|'
       r'similarly|been|being|would|then|once|famously|openly|herself|himself|themselves|subsequently|eventually|ultimately) )*')
INFL_N = r'(?:influences?|inspirations?|idols?|heroes|hero|role models?)\b'
INFL_ADJ = (r'(?:(?:a |an |one of (?:his|her|their|the) |among (?:his|her|their|the) |his |her |their |the )?'
            r'(?:(?:early|earliest|first|major|main|key|primary|biggest|big|greatest|great|important|significant|strong|formative|chief|'
            r'principal|lasting|musical|vocal|stylistic|lyrical|songwriting|childhood|personal|direct|initial|original|defining|core|'
            r'fundamental|central|huge|massive|enormous|crucial|seminal|considerable|profound|particular|notable|top|prime|other|further|'
            r'own|single|lifelong|long-time|longtime|guitar|drumming|production|creative|artistic|female|male|biggest female|'
            r'(?:most|more) \w+)(?:,? (?:and )?| ))*)')
CITE_V = (r'(?:cit(?:ed|es|e|ing)|credit(?:ed|s|ing)?|nam(?:ed|es|ing)|list(?:ed|s|ing)|acknowledg(?:ed|es|ing)|identifie[sd]|identify|'
          r'mention(?:ed|s)?|consider(?:ed|s)|regard(?:ed|s)|describ(?:ed|es)|recogni[sz](?:ed|es)|refer(?:red|s) to|declared)')
LEAD_IN = rf"(?:^|(?<=, )|(?<=; )|(?<=: )|(?<=\bthat ))"     # start of a clause
MUSIC_N = (r'(?:album|LP|EP|single|song|record|track|mixtape|debut|recording|sessions?|follow-up|material|songs|tracks|singles|albums|'
           r'records|ballad|anthem|soundtrack|remix|duet|compilation|it|which|this)')
NOT_FILM = r'(?!.*\b(?:film|films|movie|documentary|television|TV|series|sitcom|show|musical|play|video game|concert film|stage|Broadway)\b)'
PROD_N = (r'(?:(?:record |music |hip hop |hip-hop |rap |executive |co-|longtime |long-time |frequent |veteran |British |American |'
          r'English |Swedish |Canadian |Norwegian |Danish |Jamaican |Australian |Irish |Scottish |German |French |famed |renowned |'
          r'legendary |acclaimed |superstar |star |hit |pop |R&B |rock |dance |EDM |country |production |songwriter and |songwriter-|'
          r'writer and |writer-|musician and |DJ and |rapper and |singer and )*(?:producers?|production (?:team|duo)))')
LEAVE_V = (r'(?:left|leaves|quit|quits|departed(?: from)?|departs|depart(?: from)?|exited|split from|parted ways with|broke away from|'
           r'walked out on|resigned from|ended (?:his|her) (?:association|tenure|time) with|would leave|decided to leave|chose to leave|announced (?:his|her) (?:departure|exit) from)')
SOLO_N = (r'(?:(?:a |an |his |her |their |own )*(?:full-time |successful |lucrative |separate |independent |initial |first |debut )*'
          r'solo (?:career|careers|projects?|work|recordings?|material|music|endeavou?rs?|venture|ventures|path|act|artist|singer|'
          r'performer|debut|album|LP|EP|single|record|band|outing|offering))')
SOLO_V = (r'(?:launched|began|started|pursued|embarked on|commenced|kick-started|kickstarted|forged|established|focused on|'
          r'concentrated on|released|recorded|issued|signed|went|turned|resumed|continued|returned to|debuted)')
BREAK_V = (r'(?:disbanded|split(?: up)?|broke up|dissolved|went on (?:an? )?(?:indefinite )?hiatus|disbanding|splitting up|breaking up|'
           r'dissolution|break-?up|breakup|split|hiatus|disbandment|demise)')
LEGAL_DO = (r'(?:sued|su(?:es|ing)|countersued|filed (?:a |an |another )?(?:\$[\d.,]+(?:[–-]\d+)? (?:million |billion )?)?(?:[\w$.-]+ ){0,3}'
            r'(?:lawsuit|suit|complaint|claim|action|countersuit)s? against|brought (?:a |an )?(?:\w+ ){0,2}(?:lawsuit|suit|action|case) '
            r'against|took (?:legal|court) action against|launched (?:a |an )?(?:\w+ ){0,2}(?:lawsuit|legal action|suit) against|'
            r'initiated (?:\w+ ){0,2}(?:proceedings|legal action|lawsuit) against|won (?:a |an |the |her |his |their )?(?:\w+ ){0,2}'
            r'(?:lawsuit|case|court case|suit|legal battle) against)')
LEGAL_N = (r'(?:(?:long-running |lengthy |protracted |bitter |highly publici[sz]ed |public |prolonged |ongoing |\w+-year |years-long |'
           r'costly |acrimonious |high-profile |contentious |court |legal |contract(?:ual)? |copyright |royalty |royalties |financial |'
           r'business |intellectual property |ownership |\$[\d.,]+ (?:million )?)*(?:legal battles?|legal disputes?|legal fights?|'
           r'court battles?|court cases?|lawsuits?|litigation|contract(?:ual)? disputes?|royalty disputes?|royalties dispute|'
           r'copyright disputes?|legal proceedings|legal action|legal wrangl(?:e|ing)|disputes? over (?:\w+ ){0,3}(?:masters|'
           r'master recordings|royalties|rights|contract|ownership)|suit|arbitration))')
LABEL_GLUE = (rf"(?:(?:(?:his|her|their|its|the) )?(?:former |then-|then |own |longtime |record |parent |previous |old |original |new )*"
              rf"(?:record )?(?:label|company|parent company|distributor|publisher)s?,? )?(?:{E}'s? (?:parent company|parent label|"
              rf"owner|distributor),? )?(?:the )?")

# FOUNDED_LABEL pieces (fixes 17/12)
FL_V = r'(?:(?:co-?)?founded|launched|started|established|formed|created|set up)'
FL_MOD = (r"(?:(?:own|new|first|second|short-lived|independent|indie|boutique|vanity|small|personal|fledgling|jazz|punk|hip hop|hip-hop|"
          r"rap|dance|electronic|country|gospel|reggae|metal|rock|R&B|soul|Christian|American|British|English|Canadian|Australian|"
          r"Swedish|Japanese|Korean|South Korean|French|German|Italian|Jamaican) )*")
FL_NOUN = r'(?:(?:record|recording|music) )?(?:label|imprint|record company)'
FL_OBJ = (rf"(?:(?:his|her|their|its|a|an|the) )?{FL_MOD}(?:{FL_NOUN}(?: imprint)?(?: (?:in|on) [^⟨,;]{{1,25}}?)?,? "
          rf"(?:(?:called|named|titled|known as) )?)?(?:{E} (?:venture|joint venture|partnership),? )?")
# the label name only modifies the next noun ("his Live Nation venture, Roc Nation": Live Nation is not what he founded)
NOT_MOD = r"(?! (?:venture|joint venture|partnership|deal|subsidiary|division|tour|brand|clothing|fashion|campaign|contract)\b)"
FILLER = (r"(?:(?:(?:his|her|their|longtime|long-time|fellow|childhood|close|former|business) )+(?:(?:business )?partners?|friends?|managers?|"
          r"producers?|rappers?|singers?|musicians?|bandmates?|brothers?|sisters?|wife|husband|cousins?|collaborators?|colleagues?|DJs?|"
          r"frontman|guitarist|drummer|bassist|songwriters?),? |(?:(?:business )?partner|friend|manager|producer|rapper|singer|musician|"
          r"bandmate|collaborator|DJ) )?")
# at least two founders joined by a final "and" / "&" (a bare comma joins clauses: "After the death of Darrell, Abbott formed …")
FOUNDERS = rf"(?:{E}|{PRON_S})(?:, {FILLER}(?:{E}|{PRON_S})){{0,3}},? (?:and|&) {FILLER}(?:{E}|{PRON_S})"
FL_POSS_MOD = (r"(?:(?:newly[- ](?:founded|formed|established|launched|created)|fledgling|new|own|independent|indie|vanity|boutique|personal|"
               r"small|jazz|punk|hip hop|hip-hop|rap|dance|electronic|country|gospel|reggae|metal|rock|R&B|soul) )*")
OWNER_W = re.compile(r'\b(?:own|newly|fledgling|vanity|boutique|personal)\b')
FL_FIX_CLS = {'fl_cofounded', 'fl_founded_with', 'fl_founded_by_appos', 'fl_poss_label'}
BUSINESS_RELS = {'FOUNDED_LABEL', 'LABEL_DISPUTE'}   # the only relations read in BUSINESS sections (build_corpus)


def mk(cls, rel, rx, src, dst):
    return {'cls': cls, 'rel': rel, 'rx': re.compile(rx), 'src': src, 'dst': dst}


PATTERNS = [
    # ================= INSPIRED_BY  (src influenced by dst)
    # X (has also) cited Y (and Z) as (one of her biggest) influence(s)
    mk('inf_cited_as', 'INSPIRED_BY', rf"(?P<a>{A}) {ADV}{CITE_V} (?P<b>{LIST})(?:'s? {GAP}{{0,70}}?)?,? (?:as|among) {INFL_ADJ}{INFL_N}", 'a', 'b'),
    # Y was cited by X as an influence
    mk('inf_cited_by', 'INSPIRED_BY', rf"(?P<b>{A}) (?:was|were|has been|have been|is|are|had been) {ADV}{CITE_V} by (?P<a>{LIST}) as {INFL_ADJ}{INFL_N}", 'a', 'b'),
    # X cited as influences Y, Z
    mk('inf_cited_as_pre', 'INSPIRED_BY', rf"(?P<a>{A}) {ADV}{CITE_V} as {INFL_ADJ}{INFL_N},? (?:artists |musicians |singers |acts |bands |performers |such as |including )*(?P<b>{LIST})", 'a', 'b'),
    # X('s music) was (heavily) influenced / inspired by Y
    mk('inf_by', 'INSPIRED_BY',
       rf"(?P<a>(?<!other ){ELIST}|{A})(?:'s? (?:music|sound|style|work|songwriting|vocals?|singing|vocal style|musical style|early work|lyrics|guitar playing|"
       rf"playing|image|aesthetic|stage persona|persona|performances?|early music))? (?:was|were|is|are|has been|have been|had been|became|been) "
       rf"{ADV}(?:(?:musically|stylistically|initially|early|first|also|later|heavily|strongly|greatly|deeply|particularly|especially|primarily|"
       rf"mostly|largely|partly|equally|significantly|very much|profoundly|hugely|massively) )*(?:influenced|inspired)(?: (?:both|early|musically))? by "
       rf"(?:the (?:music|work|songs|style|sound|records|recordings|songwriting|vocals|example|likes) of |(?:artists|acts|musicians|singers|bands) "
       rf"(?:such as|like|including) |such (?:artists|acts|musicians) as |the likes of |(?:fellow |singers? |rappers? |musicians? |bands? |artists? |acts? ))?"
       rf"(?P<b>{LIST})(?!'s? (?:father|mother|brother|sister|death|manager|wife|husband|son|daughter))", 'a', 'b'),
    # her third album (, X&Y,) was influenced by Y; ⟨X⟩'s single "Crazy" was inspired by Y
    mk('inf_work_by', 'INSPIRED_BY',
       rf"(?P<poss>{POSS}) (?:[\w&-]+ ){{0,3}}(?:album|albums|record|records|music|sound|songs|debut|LP|EP|style|single|song|material|songwriting)"
       rf"(?:,? (?:\"[^\"]{{1,60}}\"|[^⟨,;]{{1,40}}),)?(?: \([^)]{{1,30}}\))? (?:was|were|is|are|has been|had been) {ADV}(?:(?:musically|stylistically|heavily|"
       rf"strongly|greatly|deeply|particularly|especially|primarily|mostly|largely|partly|partially|also|clearly) )*(?:influenced|inspired) by "
       rf"(?:the (?:music|work|songs|style|sound) of |(?:artists|acts|bands) such as |the likes of )?(?P<b>{LIST})"
       rf"(?!'s? (?:father|mother|brother|sister|death|manager|wife|husband|son|daughter|quote))", 'poss', 'b'),
    # other artists that the group has cited as influences include Y; bands stated as an influence on X include Y
    mk('inf_cited_include', 'INSPIRED_BY',
       rf"(?:(?:artists|acts|bands|musicians|singers|rappers|groups|performers)(?: [\w-]+){{0,2}} (?:that|whom|who) (?P<a>{A}) (?:has |have |had )?(?:also )?"
       rf"{CITE_V} as {INFL_ADJ}{INFL_N}|(?:[Aa]rtists|[Aa]cts|[Bb]ands|[Mm]usicians|[Ss]ingers)(?: [\w-]+){{0,2}} (?:stated|cited|named|listed|credited) as "
       rf"(?:an? |major |key )*(?:influences?|inspirations?) (?:on|for) (?P<a2>{E})) (?:include|includes|included|are|were) (?P<b>{LIST})", 'a|a2', 'b'),
    # Y was his (biggest) influence / idol
    mk('inf_main', 'INSPIRED_BY', rf"(?P<b>{ELIST}) (?:was|were|is|are|became|remained|remains|had been|has been) (?P<poss>{POSS}) {INFL_ADJ}{INFL_N}", 'poss', 'b'),
    # X's (biggest) influences include(d) / were Y, Z
    mk('inf_poss_include', 'INSPIRED_BY',
       rf"{LEAD_IN}(?:[^⟨,;]{{0,50}}, )?(?P<poss>{POSS}) {INFL_ADJ}{INFL_N} (?:(?:have |has )?(?:include|includes|included|are|were|was|is|range from|"
       rf"ranged from|comprise|comprised|span|spanned|consist of|consisted of)) (?:artists |musicians |singers |acts |bands |such as |the likes of )*(?P<b>{LIST})", 'poss', 'b'),
    # (Other / Early) influences include Y — implicit page subject (STYLE sections)
    mk('inf_other_include', 'INSPIRED_BY',
       rf"^(?:(?:[Oo]ther|[Ff]urther|[Aa]dditional|[Ee]arly|[Ll]ater|[Mm]usical|[Mm]ajor|[Kk]ey|[Pp]rimary|[Cc]hildhood|[Vv]ocal) )+{INFL_N} "
       rf"(?:include|includes|included|were|are|range from|ranged from) (?:artists |musicians |singers |acts |bands |such as |the likes of )*(?P<b>{LIST})", 'SUBJ', 'b'),
    mk('inf_among_poss', 'INSPIRED_BY', rf"(?:[Aa]mong|[Ii]ncluded among) (?P<poss>{POSS}) {INFL_ADJ}{INFL_N} (?:are|were|is|was|have been|being) (?P<b>{LIST})", 'poss', 'b'),
    # Y influenced / inspired X; Y had a (major) influence on X
    mk('inf_active', 'INSPIRED_BY',
       rf"(?P<b>{ELIST}) (?:has |have |had |also |greatly |heavily |strongly |deeply |directly |profoundly )*(?:influenced|inspired) "
       rf"(?:(?:fellow |other |later |younger |contemporary |subsequent |many |numerous |several |various )?(?:artists|musicians|acts|singers|bands|"
       rf"rappers|performers|stars|groups) (?:such as|including|like) |such (?:artists|acts|musicians|singers|bands) as |the likes of )?"
       rf"(?P<a>{ELIST}|{PRON_O})(?! (?:to|in) (?:record|cover|perform|write a|sing a|sample|name|title))(?!'s? (?:album|song|single|music video|video))", 'a', 'b'),
    mk('inf_on', 'INSPIRED_BY',
       rf"(?P<b>{ELIST}) (?:was|were|is|are|had been|has been|have been|had|has|have|became|remains|remained|exerted|exercised) (?:also )?"
       rf"(?:an? |one of the |the )?(?:(?:early|major|big|biggest|huge|great|greatest|key|important|significant|strong|formative|profound|primary|"
       rf"main|lasting|enormous|considerable|crucial|seminal|large|deep|direct|notable|particular|musical|stylistic|strongest|earliest) )*"
       rf"(?:influences?|inspirations?) (?:on|for|upon|to) (?:(?:fellow |younger |later )?(?:artists|musicians|acts|singers|bands|rappers) "
       rf"(?:such as|including|like) |such (?:artists|acts|musicians|singers|bands) as |the likes of )?(?P<a>{ELIST}|{PRON_O})(?! (?:album|song|single))", 'a', 'b'),
    # legacy: Z (and W) (have) cited X / him / the band as an influence
    mk('inf_legacy_cited', 'INSPIRED_BY',
       rf"(?P<a>{ELIST}),? (?:and (?:many |numerous |several )?others,? )?(?:(?:have|has|had|all|both|each|also|who|which|themselves) )*{ADV}"
       rf"{CITE_V} (?P<b>{E}|{PRON_O}) (?:as |among ){INFL_ADJ}{INFL_N}", 'a', 'b'),
    # legacy: several acts have cited the group as an influence, including Z, W
    mk('inf_legacy_including', 'INSPIRED_BY',
       rf"(?:[Aa]rtists|[Mm]usicians|[Aa]cts|[Ss]ingers|[Bb]ands|[Rr]appers|[Pp]erformers|[Gg]roups|[Pp]eers|[Ss]ongwriters|[Ee]ntertainers|[Dd]rummers|"
       rf"[Gg]uitarists)(?: [\w-]+){{0,3}} (?:that |who )?(?:have |has |had )?(?:also )?{CITE_V} (?P<b>{E}|{PRON_O}) (?:as |among ){INFL_ADJ}{INFL_N}"
       rf"(?: (?:on|for) (?:their|his|her) (?:\w+ ){{0,2}})?(?:,? (?:including|such as|among them|like)|,? (?:include|includes|included|are|were)) (?P<a>{LIST})", 'a', 'b'),
    # legacy: artists acknowledging Dylan's influence include Z, W / artists influenced by X include Z
    mk('inf_legacy_include', 'INSPIRED_BY',
       rf"(?:[Aa]rtists|[Mm]usicians|[Aa]cts|[Ss]ingers|[Bb]ands|[Rr]appers|[Pp]erformers|[Gg]roups|[Ss]ongwriters|[Dd]rummers|[Gg]uitarists)"
       rf"(?: [\w-]+){{0,3}} (?:(?:who|that) (?:have |has )?(?:acknowledged|cited|credited|claimed) |acknowledging |citing |crediting |"
       rf"(?:who were |that were )?(?:influenced|inspired) by )(?P<b>{E}|{PRON_O})(?:'s? (?:influence|music|work))?(?: as an influence)? "
       rf"(?:include|includes|included|are|were|range from) (?P<a>{LIST})", 'a', 'b'),
    # X credits Y with inspiring him; X said Y inspired her
    mk('inf_credit_with', 'INSPIRED_BY', rf"(?P<a>{A}) {ADV}(?:credit(?:ed|s)|thanked|praised) (?P<b>{ELIST}) (?:with|for) (?:inspiring|influencing|shaping|teaching|encouraging) (?:him|her|them)", 'a', 'b'),
    mk('inf_said_inspired', 'INSPIRED_BY',
       rf"(?P<a>{A}) (?:has )?(?:said|stated|explained|revealed|noted|recalled|admitted|claimed|told|wrote|says|states|acknowledged) "
       rf"(?:{GAP}{{0,40}} )?(?:that )?(?P<b>{ELIST}) (?:had |has |was |were )?(?:inspired|influenced) (?:him|her|them)\b(?! (?:involvement|interest in (?:fashion|acting|politics|charity)|to (?:act|join|donate|support|run|become an? (?:actor|actress|activist|model))))", 'a', 'b'),
    # X idolised / modelled himself on / drew inspiration from Y
    mk('inf_idolized', 'INSPIRED_BY',
       rf"(?P<a>{A}) {ADV}(?:idoli[sz]ed|looked up to|modell?ed (?:himself|herself|themselves|(?:his|her|their) (?:style|singing|voice|image|"
       rf"career|sound|vocals|look)) (?:after|on)|emulated|drew (?:\w+ )?inspiration from|took (?:\w+ )?inspiration from|draws (?:\w+ )?"
       rf"inspiration from|takes (?:\w+ )?inspiration from|derived inspiration from) (?:the (?:music|work|style|sound) of )?(?P<b>{LIST})", 'a', 'b'),

    # ================= PRODUCED  (producer → artist)
    # (the album / song / "Title") (was) produced by Y (and Z)
    mk('prod_by', 'PRODUCED',
       rf"^{NOT_FILM}(?P<pre>.*?(?:\b{MUSIC_N}\b|\"[^\"]{{1,60}}\")(?:[^⟨;]{{0,80}}?(?:,? (?:was|were|is|are|had been|has been|being|been|all|both)|,)|"
       rf"(?:,? (?:was|were|is|are|had been|has been|being|been)))) (?:(?:mainly|mostly|primarily|largely|entirely|solely|chiefly|also|again|all|"
       rf"both|jointly|partly|then|later|ultimately|eventually|which was|which were|each) )*(?:co-)?produced (?:(?:entirely |solely |primarily |"
       rf"mainly |mostly |largely |again |also )*)by (?:(?:longtime |long-time |frequent |record |hip hop |veteran |the |collaborator |collaborators |"
       rf"producers? |production duo |production team |frequent collaborators? |mentor |friend )*)(?P<b>{LIST})", 'b', 'OWNER'),
    # "Party All the Time" (produced by Y)
    mk('prod_paren', 'PRODUCED', rf"^{NOT_FILM}(?P<pre>.*?\"[^\"]{{1,60}}\",?) \((?:co-)?produced by (?P<b>{LIST})[),;]", 'b', 'OWNER'),
    # Y (co-)produced (her / X's / the) album; Y, who had produced Lennon's single
    mk('prod_active', 'PRODUCED',
       rf"(?P<b>{ELIST}|{PRON_S})(?:,? who)? (?:(?:had |has |have |also |later |subsequently |would |then |eventually |again |previously |went on to )*)"
       rf"(?:co-)?produced(?: and (?:co-)?(?:wrote|arranged|mixed|engineered|recorded|co-wrote))? (?P<det>{POSS}|the|an|a|several|most of|all of|"
       rf"many of|some of|two|three|four) (?P<gap>(?:(?!film|video|documentary|show|series|commercial|tour|concert|movie|musical)[^⟨.;]){{0,40}}?)"
       rf"\b(?:album|LP|EP|single|song|record|track|mixtape|debut|songs|tracks|singles|albums|records)\b", 'b', 'OWNER_AFTER'),
    # (X) worked / collaborated / recorded with producer(s) Y; enlisted producers Y and Z; with the help of producer Y
    mk('prod_worked_with', 'PRODUCED',
       rf"(?P<a>{A}) {ADV}(?:(?:was|were|is|are|had been|has been) )?(?:worked|working|collaborated|collaborating|teamed up|teaming up|reunited|"
       rf"recorded|recording|re-teamed|partnered|began working|started working|went into the studio|entered the studio|returned to the studio|"
       rf"wrote and recorded|began work on {GAP}{{0,60}}?|started work on {GAP}{{0,60}}?) (?:{GAP}{{0,50}}? )?with (?:(?:the |his |her |their |"
       rf"longtime |long-time |frequent |new |several |various |other |a number of |multiple |numerous |many |such |a team of |established )*)"
       rf"{PROD_N},? (?:(?:such as|including|like|namely) )?(?P<b>{LIST})", 'b', 'a'),
    mk('prod_enlisted', 'PRODUCED',
       rf"(?P<a>{A}) {ADV}(?:enlisted|recruited|hired|brought in|employed|tapped|chose|selected|turned to|approached|contacted|engaged|"
       rf"commissioned) (?:(?:the |his |her |their |longtime |long-time |frequent |new |several |various |other |a number of |multiple |numerous |"
       rf"many |such |a team of )*){PROD_N},? (?:(?:such as|including|like|namely) )?(?P<b>{LIST})", 'b', 'a'),
    mk('prod_with_producer', 'PRODUCED',
       rf"(?<!written )(?<!wrote )(?<!penned )(?<!composed )(?<!co-wrote )\b(?:with|alongside) (?:the (?:help|assistance|aid) of )?(?:(?:the |his |her |their |longtime |long-time |frequent |new |several |"
       rf"various |other )*){PROD_N},? (?:(?:such as|including|like|namely) )?(?P<b>{LIST})", 'b', 'SUBJ_NEAR'),
    # Y served as (executive) producer on / of the album
    mk('prod_served_as', 'PRODUCED',
       rf"(?P<b>{ELIST}) (?:also |later |would |again )*(?:served|acted|worked|was|were|is|are|signed on|came on board|returned) as "
       rf"(?:the |an? |its |sole |main |lead )?(?:primary |main |sole |lead |chief |principal |co-|executive |album |record )*producers? "
       rf"(?:of|on|for) (?P<det>{POSS}|the|an|a) (?P<gap>(?:(?!film|video|documentary|show|series|commercial|tour|concert|movie|musical)[^⟨.;]){{0,40}}?)"
       rf"\b(?:album|LP|EP|single|song|record|track|mixtape|debut|songs|tracks|singles|albums|records|project)\b", 'b', 'OWNER_AFTER'),

    # ================= LABEL_DISPUTE  (artist → label)
    mk('dis_sued', 'LABEL_DISPUTE',
       rf"(?P<a>{A})(?: (?:and|,) (?:{E}|{NAME}))? {ADV}{LEGAL_DO} (?:{GAP}{{0,25}}? )?{LABEL_GLUE}(?P<b>{ELIST})", 'a', 'b'),
    mk('dis_sued_by', 'LABEL_DISPUTE',
       rf"(?P<b>{E})(?:/{NAME})? (?:(?:and |, )?(?:its |the )?(?:parent company|owners?|founders?|executives?|label)(?: {E})?,? )?{ADV}{LEGAL_DO} "
       rf"(?:{POSS_P} (?:former )?(?:artists?|signees?|band|group|singer|rapper),? )?(?P<a>{ELIST}|{PRON_O})", 'a', 'b'),
    mk('dis_was_sued_by', 'LABEL_DISPUTE',
       rf"(?P<a>{A}) (?:was|were|had been|has been|have been|is|are) {ADV}(?:sued|countersued|taken to court) by {LABEL_GLUE}(?P<b>{E})", 'a', 'b'),
    # (legal battle | lawsuit | contract dispute) with / against L
    mk('dis_battle_with', 'LABEL_DISPUTE',
       rf"(?:(?P<poss>{POSS})|(?P<a>{A}) {ADV}(?:(?:was|were|became|got|had been|has been|remained|is|are) )?(?:(?:engaged|embroiled|involved|"
       rf"locked|entangled|mired|caught up)(?: in)? |entered |began |had |fought |won |lost |settled |faced |launched |initiated |started |waged |"
       rf"ended |resolved |continued )(?:an? |the |another |his |her |their |its |several |many |numerous |a series of |a number of )?)"
       rf"(?:\w+ )?{LEGAL_N} (?:with|against) {LABEL_GLUE}(?P<b>{E})", 'poss|a', 'b'),
    # (Despite) the legal battle with L — the page subject, when no other person / group is named in the sentence
    mk('dis_battle_subj', 'LABEL_DISPUTE',
       rf"(?:^|, |\b(?:[Dd]espite|[Aa]fter|[Dd]uring|[Ff]ollowing|[Dd]ue to|[Bb]ecause of|[Aa]mid|[Ii]n) )(?:the|a|an|another|an ongoing|the ongoing) "
       rf"(?:\w+ )?{LEGAL_N} (?:with|against) {LABEL_GLUE}(?P<b>{E})", 'SUBJ_ALONE', 'b'),
    # dispute / lawsuit between X and (his record label,) L
    mk('dis_between', 'LABEL_DISPUTE',
       rf"\b(?:{LEGAL_N}|disputes?) between (?:(?P<a>{A}|{POSS_P}) and {LABEL_GLUE}(?P<b>{E})|"
       rf"{LABEL_GLUE}(?P<b2>{E}) and (?P<a2>{ELIST}|{PRON_O}))", 'a|a2', 'b|b2'),
    # X ... in a dispute with L over (masters | royalties | contract)
    mk('dis_over', 'LABEL_DISPUTE',
       rf"(?P<a>{A}){GAP}{{0,60}}?\b(?:dispute|disputes|feud|fight|battle|conflict|row|standoff|stand-off|disagreement|clash)(?:ed)? with "
       rf"{LABEL_GLUE}(?P<b>{E}){GAP}{{0,40}}? over (?:the )?(?:\w+ ){{0,3}}(?:masters?|master recordings|master tapes|royalties|rights|contract|"
       rf"ownership|recordings|catalog(?:ue)?|unpaid|money|payments?|copyright|publishing|release|creative control)", 'a', 'b'),
    # L settled the lawsuit filed by X / L settled with X
    mk('dis_settled', 'LABEL_DISPUTE',
       rf"(?P<b>{E})(?:/{NAME})? (?:eventually |later |finally |ultimately )?settled (?:a |the |an |its |their |his |her )?(?:[\w-]+ ){{0,3}}"
       rf"(?:lawsuit|suit|case|dispute|legal battle|litigation)(?: (?:filed|brought))? (?:by|with) (?P<a>{ELIST}|{PRON_O})", 'a', 'b'),

    # ================= LEFT_GROUP_SOLO  (person → group)
    # X left (the band | G) (in 1995) (in order) to pursue a solo career
    mk('solo_left_to', 'LEFT_GROUP_SOLO',
       rf"(?P<a>{A})(?:,? (?:who|after|having){GAP}{{0,40}},)? {ADV}(?:officially |eventually |ultimately |abruptly |amicably |would )?{LEAVE_V} "
       rf"(?P<g>{E}|the (?:band|group|duo|trio|quartet|quintet|act)\b|{POSS_P} (?:band|group|bandmates)\b)(?P<tail>[^⟨;]{{0,90}}?)\b{SOLO_N}", 'a', 'g'),
    # X's departure from G (to pursue) … solo; X announced his departure from G
    mk('solo_departure', 'LEFT_GROUP_SOLO',
       rf"(?:(?P<poss>{POSS}) (?:departure|exit|leaving|split|resignation|decision to leave)|(?P<a>{A}) (?:announced|confirmed|revealed) "
       rf"(?:{POSS_P}|the) (?:departure|exit|decision to leave)) (?:from )?(?P<g>{E}|the (?:band|group|duo|trio)\b)(?P<tail>[^⟨;]{{0,60}}?)\b{SOLO_N}", 'poss|a', 'g'),
    # on a group page: X left / quit (in 1999) to pursue a solo career
    mk('solo_left_noobj', 'LEFT_GROUP_SOLO',
       rf"(?P<a>{E}) {ADV}(?:officially |eventually |ultimately |abruptly |amicably )?(?:left|quit|departed|exited|resigned)(?: (?:in|on|after|during|at){GAP}{{0,40}}?)?,? "
       rf"(?:in order )?to (?:pursue|focus on|concentrate on|launch|begin|start|embark on|go) {SOLO_N}", 'a', 'PAGEGROUP'),
    # After leaving G, X launched a solo career
    mk('solo_after_left', 'LEFT_GROUP_SOLO',
       rf"(?:[Aa]fter|[Ff]ollowing|[Ss]oon after|[Ss]hortly after|[Uu]pon|[Ss]ince) (?:(?:his|her) )?(?:leaving|departing|quitting|exiting|"
       rf"departure from|exit from|split from|having left|he left|she left|(?P<a0>{E}) left) (?P<g>{E}|the (?:band|group|duo|trio)\b)"
       rf"(?: (?:in|on){GAP}{{0,30}}?)?, (?P<a>{A}) {ADV}(?:\w+ ){{0,2}}?{SOLO_V} (?:on |to )?(?:{GAP}{{0,40}}?, )?{SOLO_N}", 'a0|a', 'g'),
    # After G disbanded (in 2006), X launched a solo career
    mk('solo_after_break', 'LEFT_GROUP_SOLO',
       rf"(?:[Aa]fter|[Ff]ollowing|[Ww]ith|[Ww]hen|[Aa]s|[Uu]pon|[Ii]n the wake of|[Ss]hortly after|[Ss]oon after|[Aa]mid) (?:the )?"
       rf"(?:(?P<g>{E}|the (?:band|group|duo|trio)\b)(?:'s?)? {BREAK_V}|{BREAK_V} of (?P<g2>{E}|the (?:band|group|duo|trio)\b)|"
       rf"(?P<gp>{POSS_P}) (?:band|group|band's|group's) {BREAK_V})(?: (?:in|on){GAP}{{0,30}}?)?, (?P<a>{A}) {ADV}(?:\w+ ){{0,2}}?{SOLO_V} (?:on |to )?{SOLO_N}",
       'a', 'g|g2|gp'),
    # X went solo / launched a solo career after leaving G
    mk('solo_then_left', 'LEFT_GROUP_SOLO',
       rf"(?P<a>{A}) {ADV}(?:\w+ )?(?:went solo|{SOLO_V} (?:on |to )?{SOLO_N}) (?:{GAP}{{0,20}} )?(?:after|following|upon) (?:(?:his|her) )?"
       rf"(?:leaving|departing|quitting|exiting|departure from|exit from|having left|the (?:break-?up|breakup|split|dissolution|disbandment) of) "
       rf"(?P<g>{E}|the (?:band|group|duo|trio)\b)", 'a', 'g'),

    # ================= FOUNDED_LABEL  (artist → label)
    # X (co-)founded / launched / started / established / set up (his own record label) L
    mk('fl_founded', 'FOUNDED_LABEL',
       rf"(?P<a>{A}|{ELIST}) {ADV}(?:(?:co-?)?founded|launched|started|established|formed|created|set up|founds|launches|starts|establishes) "
       rf"(?:(?:his|her|their|its|a|an|the) )?(?:own )?(?:new )?(?:independent )?(?:(?:record|recording|music) )?"
       rf"(?:(?:label|imprint|record company|vanity label|company)(?: imprint)?,? (?:called |named |titled |known as )?)?(?P<b>{E})(?!')", 'a', 'b'),
    # his own (record) label / imprint (,) L ;  L, his own label
    mk('fl_own_label', 'FOUNDED_LABEL',
       rf"(?:(?P<poss>{POSS}) (?:own |new |independent |vanity |personal )*(?:own )(?:(?:record|recording|music) )?(?:label|imprint|record company),? "
       rf"(?:(?:called|named|titled|known as) )?(?P<b>{E})|(?P<b2>{E}),? (?P<poss2>{POSS}) (?:own |newly )+(?:founded |formed |launched |established )?"
       rf"(?:(?:record|recording|music) )?(?:label|imprint|record company))", 'poss|poss2', 'b|b2'),
    # L, the label (that) he founded / L, which she co-founded (appositive label noun or relative pronoun required: 'After leaving
    # Elektra the band created …' is not about Elektra)
    mk('fl_label_he_founded', 'FOUNDED_LABEL',
       rf"(?P<b>{E}),? (?:(?:the|a) (?:(?:record|independent|music) )?(?:label|imprint|company) (?:that |which )?|(?:that|which) )(?P<a>{A}) "
       rf"(?:had |has |also |later |would )*(?:co-?)?(?:founded|established|launched|started|set up|formed|created)\b", 'a', 'b'),
    # L was (co-)founded by X (and Y)
    mk('fl_founded_by', 'FOUNDED_LABEL',
       rf"(?P<b>{E}),? (?:an? (?:(?:record|independent|music) )?(?:label|imprint|company) )?(?:which |that )?(?:was |had been |is )?"
       rf"(?:co-?)?founded (?:in (?:\d{{4}}|[A-Z]\w+ \d{{4}}) )?by (?P<a>{ELIST})", 'a', 'b'),
    # ---- FOUNDED_LABEL fixes (business_exp 17/12; --no-fl-fixes drops them and restores the old fl_founded)
    # he and X founded L / X and (his longtime friend) Y co-founded L → every linked founder (role alist: pronouns of the list count)
    mk('fl_cofounded', 'FOUNDED_LABEL',
       rf"(?P<a>{FOUNDERS}) {ADV}(?:(?:jointly|together) )?{FL_V}(?: together)? {FL_OBJ}(?P<b>{E})(?!'){NOT_MOD}", 'alist', 'b'),
    # X co-founded L with (his partner) Y → X and Y
    mk('fl_founded_with', 'FOUNDED_LABEL',
       rf"(?P<a>{A}|{E}) {ADV}{FL_V} {FL_OBJ}(?P<b>{E})(?!'){NOT_MOD}(?:,? (?:in|on) [^⟨,;]{{1,25}}?,?)? (?:together )?(?:with|alongside) "
       rf"{FILLER}(?P<a2>{E}(?:{SEP}{FILLER}{E}){{0,3}})(?!'s?\b)(?! (?:as|on|signed|for|to|after|under)\b)", 'a+a2', 'b'),
    # L, (Inc.,) an American (hip hop) record label founded / established / started by X (and Y)
    mk('fl_founded_by_appos', 'FOUNDED_LABEL',
       rf"(?P<b>{E})(?:,? (?:Inc\.|LLC|Ltd\.?))?,? (?:(?:an?|the) {FL_MOD}(?:[A-Z][\w-]+ ){{0,2}}{FL_MOD}(?:{FL_NOUN}|company)"
       rf"(?: and (?:[\w-]+ ){{1,3}}?)?,? )?(?:(?:which|that) )?(?:(?:was|had been|is|were) )?(?:(?:jointly|originally|later|first|also) )?"
       rf"{FL_V}(?: (?:in|on) [^⟨,;]{{1,25}}?)? (?:together )?by {FILLER}(?P<a>{E}(?:{SEP}{FILLER}{E}){{0,4}})", 'a', 'b'),
    # X's (newly founded) record label L / X and Y's newly founded L — a named PERSON's label (the subject / a group / a pronoun
    # only with an owner word: own, newly founded, fledgling, vanity …; "Swift's record label Big Machine" is where she is signed)
    mk('fl_poss_label', 'FOUNDED_LABEL',
       rf"(?P<poss>{E}(?:{SEP}{E}){{0,3}})'s? (?P<mod>{FL_POSS_MOD})(?P<noun>{FL_NOUN}(?: imprint)?,? (?:(?:called|named|titled|known as) )?)?(?P<b>{E})(?!')",
       'poss', 'b'),

    # ================= WROTE_FOR  (writer → performer)
    # X wrote / penned / co-wrote (a song / several songs / "Title") for Y
    mk('wf_wrote_for', 'WROTE_FOR',
       rf"(?P<a>{A}|{ELIST})(?:,? who)? {ADV}(?:co-?)?(?:wrote|penned|composed|written|co-penned)(?: and (?:co-)?(?:produced|arranged|composed))? "
       rf"(?:(?:the|a|an|several|two|three|four|five|many|some|numerous|most of|all of|his|her|their|new|original|hit|first|second|"
       rf"other|additional|more|songs|\w+) ){{0,5}}(?:songs?|singles?|tracks?|albums?|hits?|ballads?|material|lyrics|numbers?|tunes?|"
       rf"\"[^\"]{{1,60}}\")(?:,? (?:\"[^\"]{{1,60}}\",?))?(?: (?:specifically|especially|originally|also))? for "
       rf"(?:(?:the )?(?:singer|band|group|rapper|artist|artists such as|acts such as|such artists as|artists including|including|"
       rf"other artists,? (?:including|such as)|(?:fellow )?(?:singers?|rappers?|artists?|acts?)) )*(?P<b>{LIST})", 'a', 'b'),
    # a song (that) X had written (specifically) for Y; X wrote for Y
    mk('wf_had_written_for', 'WROTE_FOR',
       rf"(?P<a>{A}) (?:had |has |have |also |originally |once )*(?:co-?)?(?:written|wrote|penned|composed) (?:(?:it|them|the song|the track) )?"
       rf"(?:(?:specifically|especially|originally|also) )?for (?P<b>{ELIST})", 'a', 'b'),
    # (the song / "Title") written (specifically) for Y by X ;  written by X (specifically) for Y
    mk('wf_written_for_by', 'WROTE_FOR',
       rf"(?:(?:originally |specifically |especially )?written (?:(?:specifically|especially|originally) )?for (?P<b>{E}) by (?P<a>{ELIST})|"
       rf"written by (?P<a2>{ELIST}) (?:(?:specifically|especially|originally) )?for (?P<b2>{E}))", 'a|a2', 'b|b2'),
    # X gave / offered the song ("Title") to Y ; X gave Y the song
    mk('wf_gave', 'WROTE_FOR',
       rf"(?P<a>{A}) {ADV}(?:gave|offered|handed|pitched|sold|passed|donated) (?:(?:the|a|his|her|their|one|two) )?"
       rf"(?:(?:song|track|tune|composition|single|songs|tracks|it|them)|\"[^\"]{{1,60}}\")(?: \"[^\"]{{1,60}}\")?,? (?:\w+ ){{0,2}}?to (?P<b>{ELIST})"
       rf"|(?P<a2>{A}) {ADV}(?:gave|offered|handed) (?P<b2>{E}) (?:the|a|his|her) (?:song|track|tune|composition)", 'a|a2', 'b|b2'),
]
# fl_founded with the fixes (default; --no-fl-fixes keeps the old rx): more label adjectives ("his own short-lived record label", "his
# first label"), a date between noun and name ("his own vanity label in 2000, Posthuman Records") and NOT_MOD ("his Live Nation
# venture, Roc Nation" → Roc Nation, not Live Nation)
FL_FOUNDED_FIX = re.compile(
    rf"(?P<a>{A}|{ELIST}) {ADV}(?:(?:co-?)?founded|launched|started|established|formed|created|set up|founds|launches|starts|establishes) "
    rf"(?:{FL_OBJ}|(?:(?:his|her|their|its|a|an|the) )?{FL_MOD}(?:company|vanity label)(?: imprint)?,? (?:(?:called|named|titled|known as) )?)"
    rf"(?P<b>{E})(?!'){NOT_MOD}")
for _P in PATTERNS:
    if _P['cls'] == 'fl_founded':
        _P['rx_fix'] = FL_FOUNDED_FIX
# intention only ("planned to launch his own label", "was to write songs for Y") – the PLANNED rule of PRODUCED for the new relations
PLANNED_NEW = re.compile(r'(?i)\b(?:would|was to|were to|planned|plans|planning|set to|scheduled to|intended|expected to|going to|in talks|hoped)\b'
                         r'[^.;]{0,90}\b(?:found|co-found|launch|start|establish|set up|form|creat|wr[io]t|pen|co-wr|compos|gave|give|offer)')
WRITE_COLLAB = re.compile(r'(?i)\b(?:featur(?:ing|ed|es)|feat\.|ft\.|duet\w*|remix\w*|guest(?:ed)? (?:vocal|appearance|verse)\w*|joint (?:single|album|song)|'
                          r'cover(?:ed|s)? (?:of|version)|covered)\b')
# "X collaborated with DJ Y on Z" / featuring / duet / remix is a joint record of Y, not Y producing for X (verify_1: Zedd → Selena Gomez,
# DJ Snake → Lisa, Alan Walker → Ava Max, David Guetta → OneRepublic)
COLLAB = re.compile(r'(?i)\b(?:collaborat\w*|featur(?:ing|ed|es)|feat\.|ft\.|duet\w*|remix\w*|guest(?:ed)? (?:vocal|appearance|verse)\w*|joint (?:single|album|song))\b')
COLLAB_CLS = {'prod_worked_with', 'prod_with_producer', 'prod_enlisted', 'prod_active'}
# only a plan / intention to produce (verify_2: "Sabbath were to work with Rick Rubin" for a cancelled album)
PLANNED = re.compile(r'(?i)\b(?:would|was to|were to|planned|plans|planning|set to|scheduled to|intended|expected to|going to|in talks|hoped)\b[^.;]{0,90}\bproduc')
RERECORD = re.compile(r'(?i)\bre-?record\w*|\bremake\b|\bnew version\b|\bre-?version\w*|\bremade\b')


def writer_performs(T, S, D, S_poss=None):
    """audit_edges_s123f E3 (joint record): src S is a credited performer of the very work, so "S wrote / produced for D" is not a
    writer → performer (producer → artist) relation. S, D: regex alternations for src / dst (names, ⟨k⟩ placeholders, src's bands);
    S_poss: extra possessive forms of S (his / her / their when S is the page subject). Returns the rule name or None.
      featuring S / feat. S / with guest vocals by S          (S is the featured voice on D's record)
      S ('s …) featuring D                                     (D is a guest on S's record)
      duet with / alongside S, S's duet, S and D's duet, S … duetted with D
      S co-wrote and sang / performed / recorded (it)          (Feist → Jane Birkin)
      S's album / single / song … with D as (a) guest / on vocals; D … as a guest / on vocals … on S's record (U2 "The Wanderer" + Cash)
      joint / collaborative single / album with both named"""
    SP = f'(?:{S}' + (f'|{S_poss}' if S_poss else '') + ')'
    G = r'[^.;]{0,120}?'
    rules = [
        # a featuring CREDIT ("featuring S", "feat. S"), not the verb "featured / features" ("features Gibb on guitar", "it featured
        # Nico's version", "Spears featured will.i.am on her song" – he still produced her tracks); a session instrument is not a credit
        ('featuring_src', rf"(?i)\b(?:featuring|feat\.|ft\.|with guest vocals? (?:from|by))\s+(?:the\s+)?(?:{S})(?!\w)"
                          rf"(?!\s+on\s+(?:the\s+)?(?:guitars?|bass|drums|keyboards?|piano|organ|sax\w*|trumpet|violin|percussion|harmonica|synth\w*))"),
        ('src_featured_on_dst', rf"(?i)(?:{S})\s+(?:was|is|were|are)\s+(?:also\s+)?featured\s+(?:on|in)\s+(?:{D})'s?\s"),
        ('src_featuring_dst', rf"(?i)(?:\bby\s+|^|[\s\"(])(?:{S})(?:'s?\s+(?:[\w-]+\s+){{0,3}}?(?:song|single|track|album|record|EP|LP)s?\b[^.;]{{0,60}}?)?"
                              rf"\s*(?:\"[^\"]{{1,60}}\"\s*)?,?\s*\b(?:featuring|feat\.|ft\.)\s+(?:the\s+)?(?:{D})(?!\w)"),
        ('duet', rf"(?i)\bduet(?:s|ted|ting)?\b (?:with|alongside|featuring|by) (?:\w+\s+){{0,2}}?(?:{S})|{SP}'s? duet|(?:{S}) duet(?:ted|s)? with|"
                 rf"(?:{S}) and (?:{D})'s? duet|(?:{D}) and (?:{S})'s? duet"),
        ('src_appeared_on_dst', rf"(?i)(?:{S})\s+(?:also\s+)?(?:appeared|appears|guested|guests|sang|sings|rapped|featured|features)\s+on\s+(?:{D})'s?\s"),
        ('wrote_and_sang', rf"(?i){SP}\b[^.;]{{0,40}}?\b(?:co-?)?wr(?:ote|itten|ite|iting) (?:and|&) (?:also )?(?:sang|sung|sings|performed|recorded|"
                           rf"duetted|featured)\b(?!\s+(?:the\s+|some\s+)?backing)"),
        ('guest_on_src_record', rf"(?i){SP}'s?\s+(?:[\w-]+\s+){{0,3}}?(?:album|record|single|song|track|soundtrack|EP|LP){G}\bwith (?:\w+\s+){{0,2}}?(?:{D})"
                                rf"[^.;]{{0,40}}?\b(?:as (?:a |the )?guest|on (?:guest |lead )?vocals|providing (?:guest |lead )?vocals)|"
                                rf"(?:{D})[^.;]{{0,60}}?\b(?:as (?:a |the )?guest|guest(?:ed|s)? on|on (?:guest )?vocals)\b[^.;]{{0,60}}?{SP}'s?\s"),
        ('joint_record', rf"(?i)\b(?:joint|collaborative) (?:single|album|song|record|EP|LP)\b(?=[^.;]*(?:{S}))(?=[^.;]*(?:{D}))"),
    ]
    for name, rx in rules:
        # QA fix 1 (gate): a duet on a later RE-recording ("re-recorded the hit … a duet with its songwriter") is not the work the
        # writer wrote for dst – the original record is dst's own, so the duet rule does not apply
        if name == 'duet' and RERECORD.search(T):
            continue
        if re.search(rx, T):
            return name
    return None


FILM = re.compile(r'\b(?:film|films|movie|movies|screenplay|directed|director|to direct|television series|TV series|sitcom|Broadway|'
                  r'video game|documentary)\b')
MEMBER_AFTER = (r"(?:'s?(?= )|'s?$| (?:members?|frontman|frontwoman|lead singer|singer|vocalist|guitarist|lead guitarist|drummer|bassist|"
                r"keyboardist|co-founder|founder|rapper|producer|bandmates?)\b)")
SOLO_TAIL_BAD = re.compile(r"\b(?:while|whereas|but|although|though|replaced|replacement|joined|join|rejoin|rejoined|formed|form|founded|"
                           r"other members?|remaining members?|the rest|returned|return|re-?joined)\b")


FUNC_WORDS = {'The', 'A', 'An', 'In', 'On', 'At', 'By', 'For', 'From', 'With', 'After', 'Before', 'During', 'Following', 'When', 'While',
              'As', 'Although', 'Though', 'Since', 'Both', 'His', 'Her', 'Their', 'Its', 'This', 'That', 'These', 'Those', 'And', 'But', 'Or',
              'Like', 'Unlike', 'According', 'Despite', 'Later', 'Also', 'However', 'Meanwhile', 'Singer', 'Rapper', 'Producer', 'Guitarist',
              'Drummer', 'Bassist', 'Musician', 'Artist', 'Songwriter', 'Pop', 'Rock', 'Country', 'Comedian', 'Actor', 'Actress', 'Then',
              'Among', 'Including', 'Other', 'Many', 'Several', 'Some', 'Fellow', 'Former', 'Bandmate', 'Frontman', 'Vocalist', 'Only', 'Even',
              'Until', 'Upon', 'Over', 'Between', 'Through', 'Throughout', 'Under', 'Of', 'To', 'Into', 'Where', 'Whereas', 'If'}


def single_ok(ft, st, en):
    """A one-word alias must not be glued to another capitalised word (David [Knopfler], [West] Coast, producer [Scott] Storch)."""
    nxt = re.match(r"\s+([A-Z][\w.'-]*)", ft[en:])
    if nxt and not ft[en:en + 1] in ',;:)' and nxt.group(1) not in ('Records', 'Music') and ft[en:en + 2] != "'s":
        return False
    prv = re.search(r"([A-Z][\w.'-]*)\s+$", ft[:st])
    if prv and prv.group(1) not in FUNC_WORDS:
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--khong-loc', action='store_true')
    ap.add_argument('--corpus')
    ap.add_argument('--out')
    ap.add_argument('--step1', help='step1_edges.jsonl built from the same corpus (default: next to --corpus, else data/intl/<loc|raw>)')
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--dump', help='write the placeholder text of every sentence (debugging)')
    ap.add_argument('--suffix', default='', help='output file suffix: step2_edges<suffix>.jsonl (keeps the existing step2_edges.jsonl)')
    ap.add_argument('--no-fl-fixes', action='store_true', help='old FOUNDED_LABEL patterns only (no co-founders / appositive / possessive)')
    ap.add_argument('--no-real-names', action='store_true', help='ignore entities.jsonl aliases (real names from redirects)')
    ap.add_argument('--business-any-label', action='store_true', help='BUSINESS sentences: accept any LABEL target (not only strict)')
    ap.add_argument('--poss-max-signed', type=int, default=25, help="fl_poss_label without an owner word: the label has at most this many "
                    "SIGNED_TO artists in step 1 (\"Blunt's label, Atlantic\" / \"Dylan's label, Columbia\" are where they are signed)")
    ap.add_argument('--performer-guard', action='store_true', help='OPT-IN (QA fix 1, default OFF until it passes a 20-sample gate): '
                    'drop WROTE_FOR / PRODUCED when src performs on the same work (featuring src, duet with src, the record of src with '
                    'dst as guest); every drop is written to step2_performer_guard<suffix>.json')
    ap.add_argument('--no-performer-guard', action='store_true', help='kept for old command lines; the guard is off by default')
    args = ap.parse_args()
    fixes, real = not args.no_fl_fixes, not args.no_real_names
    B = D / ('raw' if args.khong_loc else 'loc')
    CORP = Path(args.corpus) if args.corpus else B / 'corpus'
    OUT = Path(args.out) if args.out else B
    OUT.mkdir(parents=True, exist_ok=True)
    ents = {e['qid']: e for e in map(json.loads, open(CORP / 'entities.jsonl', encoding='utf-8'))}
    sents = [json.loads(l) for l in open(CORP / 'sentences.jsonl', encoding='utf-8')]
    for i, s in enumerate(sents):
        s.setdefault('sid', i)
    LOK = D / 'types' / 'label_ok.json'
    label_ok = json.load(open(LOK, encoding='utf-8')) if LOK.exists() else {}

    def strict_label(q):
        """record label on Wikidata (build_corpus 'strict_label'; older corpora: label_ok is_label); label: stubs never"""
        e = ents.get(q) or {}
        return bool(e['strict_label']) if 'strict_label' in e else bool((label_ok.get(q) or {}).get('is_label'))

    def real_aliases(e):
        return [fold(r) for r in e.get('aliases') or []] if real else []

    # ---- global unambiguous names
    low_words = collections.Counter()
    for s in sents:
        low_words.update(set(re.findall(r'\b[a-z][a-z-]+\b', fold(s['text']))))
    gl = collections.defaultdict(set)
    for q, e in ents.items():
        n = base_name(e['name'])
        if e['type'] == 'LABEL':
            if len(n.split()) >= 2 and re.search(r'(?i)\b(records|recordings|music|entertainment)\b', n):
                gl[fold(n)].add(q)
                short = re.sub(r'\s+(Records|Recordings|Music Group|Music Entertainment|Entertainment|Music|Label Group)$', '', n)
                if short != n and len(short.split()) >= 2:
                    gl[fold(short)].add(q)
            continue
        if n != e['name'] and len(n.split()) == 1:
            continue            # disambiguated single word: Prince (musician), Drake (musician), Queen (band)
        for a in name_aliases(e, False):
            core = a[4:] if a.startswith('the ') else a
            if len(core.split()) == 1 and (low_words[core.lower()] >= 3 or len(core) < 4 or not core[0].isupper()):
                continue
            gl[a].add(q)
        for a in real_aliases(e):     # real names (multi-word, build_corpus.real_names)
            gl[a].add(q)
    gl = {a: next(iter(qs)) for a, qs in gl.items() if len(qs) == 1}

    by_page = collections.defaultdict(list)
    for s in sents:
        by_page[s['page']].append(s)

    edges, seen = [], {}
    samples = collections.defaultdict(list)
    cnt, n_bad = collections.Counter(), collections.Counter()
    dump = open(args.dump, 'w', encoding='utf-8') if args.dump else None

    groups_of = collections.defaultdict(set)   # MEMBER_OF from step 1 (Infobox + Wikidata) of THIS corpus
    signed_in = collections.Counter()           # SIGNED_TO in-degree of each label in step 1 (size of the label in the network)
    S1 = Path(args.step1) if args.step1 else B / 'step1_edges.jsonl'
    if args.corpus and not args.step1:   # never mix: a custom corpus uses the step 1 next to it (or in --out), not B's
        S1 = next((d / 'step1_edges.jsonl' for d in (CORP.parent, OUT) if (d / 'step1_edges.jsonl').exists()), CORP.parent / 'step1_edges.jsonl')
    if not S1.exists():
        print('CẢNH BÁO: không có', S1, '→ không có MEMBER_OF (luật producer / cùng nhóm không áp)', file=sys.stderr)
    else:
        for l in open(S1, encoding='utf-8'):
            e = json.loads(l)
            if e['rel'] == 'MEMBER_OF':
                groups_of[e['src']].add(e['dst'])
            elif e['rel'] == 'SIGNED_TO':
                signed_in[e['dst']] += 1

    guard_drops = []   # --performer-guard: every dropped (src, rel, dst, sentence)

    def add(s, rel, d, cls, sent):
        if not s or not d or s == d or s not in ents or d not in ents:
            return
        if sent['kind'] == 'BUSINESS' and rel in BUSINESS_RELS and not args.business_any_label and not strict_label(d):
            n_bad[cls + ':business_khong_phai_hang'] += 1; return   # BUSINESS: strict record label only (not Live Nation stubs, albums …)
        if rel == 'PRODUCED':
            if PLANNED.search(sent['text']):
                n_bad[cls + ':du_dinh'] += 1; return
            # a producer of a member on their band's page produced the band (Rick Rubin → Linkin Park, not Mike Shinoda); bandmates
            # "producing each other" produced the band's record (the Glimmer Twins) → not a producer → artist edge between them
            if sent['page'] in groups_of.get(d, ()) and ents.get(sent['page'], {}).get('type') == 'GROUP':
                d = sent['page']
            if groups_of.get(s, set()) & (groups_of.get(d, set()) | {d}) and s != d:
                n_bad[cls + ':cung_nhom'] += 1; return
        if rel in ('FOUNDED_LABEL', 'WROTE_FOR') and PLANNED_NEW.search(sent['text']):
            n_bad[cls + ':du_dinh'] += 1; return
        if rel == 'WROTE_FOR' and (d in groups_of.get(s, ()) or groups_of.get(s, set()) & groups_of.get(d, set())):
            n_bad[cls + ':cung_nhom'] += 1; return   # a member writing for their own group / a bandmate (as step 1 wrote_for)
        ts, td = TYPES[rel]
        if ents[s]['type'] not in ts or ents[d]['type'] not in td:
            n_bad[cls] += 1
            return
        y = re.search(r'\b(19[0-9]\d|20[0-4]\d)\b', sent['text'])
        prov = {'page': sent['page'], 'sid': sent['sid'], 'text': sent['text']}   # text: sids drift when the corpus is rebuilt
        k = (s, rel, d)
        if k in seen:
            e = edges[seen[k]]
            e['methods'] = sorted(set(e['methods']) | {'pattern:' + cls})
            if prov not in e['provenance']:
                e['provenance'].append(prov)
        else:
            seen[k] = len(edges)
            edges.append({'src': s, 'rel': rel, 'dst': d, 'directed': True, 'methods': ['pattern:' + cls],
                          'attrs': {'quote': sent['text'][:300], 'section': sent['section'], 'year': int(y.group(1)) if y else None},
                          'provenance': [prov]})
        cnt[cls] += 1
        samples[cls].append({'cls': cls, 'rel': rel, 'src': s, 'src_name': ents[s]['name'], 'dst': d, 'dst_name': ents[d]['name'],
                             'page': sent['page'], 'title': sent['title'], 'sid': sent['sid'], 'section': sent['section'],
                             'kind': sent['kind'], 'text': sent['text']})

    for page, ps in by_page.items():
        if page not in ents:
            continue
        subj = ents[page]
        # pronoun that fits the page subject
        alltxt = ' '.join(s['text'] for s in ps).lower()
        nm = len(re.findall(r'\b(?:he|his|him)\b', alltxt))
        nf = len(re.findall(r'\b(?:she|her|hers)\b', alltxt))
        gender = 'G' if subj['type'] == 'GROUP' else 'M' if nm > 2 * nf else 'F' if nf > 2 * nm else None
        scope = {page} | {m for s in ps for m in s['mentions'] if m in ents}
        al = collections.defaultdict(set)
        for q in scope:
            for a in list(name_aliases(ents[q], True)) + real_aliases(ents[q]):
                al[a].add(q)
        subj_al = {a for a in name_aliases(subj, True) if a[0].isupper() or subj['type'] != 'GROUP'}
        for r in real_aliases(subj):   # the subject's real name and its surname (Edmonds = Babyface), unless another entity of the page owns it
            subj_al.add(r)
            sn = [t for t in r.split() if t.strip('.,') not in ('Jr', 'Sr', 'II', 'III')][-1]
            # the subject keeps its real surname over other entities' surnames (Jackson on 50 Cent's page = Curtis Jackson, as the
            # subject keeps its own surname), not over an entity whose whole name it is (Monica)
            if len(sn) >= 4 and sn[0].isupper() and not any(base_name(fold(ents[x]['name'])) == sn for x in al.get(sn, set()) - {page}):
                subj_al.add(sn)
        local = {a: page for a in subj_al}
        for a, qs in al.items():
            if a not in local and len(qs) == 1:
                local[a] = next(iter(qs))
        maxlen = max([len(a.split()) for a in list(local) + list(gl)[:0]] + [1])
        recent_groups = collections.deque(maxlen=4)
        for sent in ps:
            text = sent['text']
            ft = fold(text)
            toks = [(m.start(), m.end()) for m in re.finditer(r'\S+', ft)]
            cands = []
            for i in range(len(toks)):
                st = toks[i][0]
                while st < toks[i][1] and ft[st] in '("“[\'':
                    st += 1
                for j in range(i, min(len(toks), i + 8)):
                    en = toks[j][1]
                    ends = {en}
                    e2 = en
                    while e2 > st and ft[e2 - 1] in ',.;:)"”]!?\'':
                        e2 -= 1
                        ends.add(e2)
                    for x in list(ends):
                        if ft[st:x].endswith("'s"):
                            ends.add(x - 2)
                    for x in ends:
                        key = ft[st:x]
                        if key not in local and key not in gl:
                            continue
                        if ' ' not in key and not single_ok(ft, st, x):
                            continue      # "David Knopfler", "West Coast", "Scott Storch": part of a longer name
                        cands.append((st, x, local[key], 2) if key in local else (st, x, gl[key], 1))
            for q in sent['mentions']:   # linked entity whose anchor text differs from the title: its first word, standing alone
                if q in ents and not any(c[2] == q for c in cands):
                    fw = fold(base_name(ents[q]['name'])).split()[0]
                    if len(fw) > 3 and fw[0].isupper():
                        for mm in re.finditer(r'(?<![\w-])' + re.escape(fw) + r"(?![\w-])(?! [A-Z])", ft):
                            cands.append((mm.start(), mm.end(), q, 0))
            cands.sort(key=lambda c: (-(c[1] - c[0]), -c[3]))
            taken = []
            for c in cands:
                if all(c[1] <= t[0] or c[0] >= t[1] for t in taken):
                    taken.append(c)
            taken.sort()
            pieces, buf, pos = [], [], 0
            for b, e, q, _ in taken:
                buf.append(ft[pos:b])
                if q == page:
                    buf.append('⟨S⟩')
                else:
                    buf.append('⟨%d⟩' % len(pieces))
                    pieces.append(q)
                pos = e
            buf.append(ft[pos:])
            T = ''.join(buf)

            def qid(tok):
                return page if tok == 'S' else pieces[int(tok)]

            def ids_in(txt):
                return [qid(m) for m in re.findall(r'⟨(\d+|S)⟩', txt or '')]

            def other_actor_before(pos_):
                pre = T[:pos_]
                if any(ents[qid(m)]['type'] in PERSONISH for m in re.findall(r'⟨(\d+)⟩', pre)):
                    return True
                pre2 = re.sub(rf'\b{MONTHS}\b', '', pre)
                return bool(re.search(r"(?<!^)\b[A-Z][a-z]+(?:-[A-Z][a-z]+)? (?:[A-Z]\. )?[A-Z][a-z]+(?:-[A-Z][a-z]+)?\b", pre2[3:]))

            def pron_fits(p, pos_):
                p = p.lower()
                if p in ('he', 'his', 'him'):
                    ok = gender == 'M'
                elif p in ('she', 'her', 'hers'):
                    ok = gender == 'F'
                elif p in ('they', 'their', 'them', 'its') or p.startswith('the band') or p.startswith('the group') or p.split()[-1] in ('duo', 'trio', 'quartet', 'quintet'):
                    ok = gender == 'G'
                else:   # the singer / the rapper / the star
                    ok = subj['type'] == 'ARTIST'
                return ok and not other_actor_before(pos_)

            sp = re.match(rf"^(?:[^⟨]{{0,40}}?)?(?P<x>{E}) (?:has |had |also |later |once )*(?:said|stated|explained|revealed|noted|recalled|admitted|"
                          rf"claimed|told|wrote|says|states|acknowledged|cited|credited|praised|called)\b", T)
            speaker = ids_in(sp.group('x'))[0] if sp else None
            groups_here = [q for q in ([page] + pieces) if ents[q]['type'] == 'GROUP']

            def resolve(role, m, rel, is_group_slot):
                if '+' in role:      # co-founders: every role of the union
                    return list(dict.fromkeys(x for r in role.split('+') for x in resolve(r, m, rel, is_group_slot)))
                if role == 'alist':  # a founders list that may mix names and pronouns ("he and Paul Rosenberg")
                    ids = resolve('a', m, rel, is_group_slot)
                    for x in re.finditer(PRON_S, m.group('a')):
                        if pron_fits(x.group(0), m.start('a') + x.start()):
                            ids = ids + [page]
                    return list(dict.fromkeys(ids))
                for name in role.split('|'):
                    if name == 'SUBJ':
                        return [page]
                    if name == 'SUBJ_NEAR':      # page subject, when the nearest preceding actor is the page subject
                        pre = T[:m.start()]
                        acts = [(x.start(), 'S' if x.group(1) == 'S' else x.group(1)) for x in re.finditer(r'⟨(\d+|S)⟩', pre)
                                if x.group(1) == 'S' or ents[qid(x.group(1))]['type'] in PERSONISH]
                        prs = [(x.start(), 'P') for x in re.finditer(PRON_S, pre) if pron_fits(x.group(0), x.start())]
                        allx = sorted(acts + prs)
                        return [page] if allx and allx[-1][1] in ('S', 'P') else []
                    if name == 'PAGEGROUP':
                        return [page] if subj['type'] == 'GROUP' else []
                    if name == 'SUBJ_ALONE':
                        return [] if any(ents[q]['type'] in PERSONISH for q in pieces) else [page]
                    if name in ('OWNER', 'OWNER_AFTER'):
                        return owner(name, m)
                    txt = m.groupdict().get(name)
                    if not txt:
                        continue
                    if name in ('poss', 'det', 'gp'):
                        ids = ids_in(txt)
                    else:   # drop "of ⟨G⟩", "⟨X⟩'s friend", "⟨G⟩ member / frontman": the group / person is not the actor
                        ids = []
                        for x in re.finditer(r'⟨(\d+|S)⟩', txt):
                            a0, a1 = m.start(name) + x.start(), m.start(name) + x.end()
                            if re.search(r'\b(?:of|from) (?:the )?$', T[max(0, a0 - 10):a0]) or re.match(MEMBER_AFTER, T[a1:a1 + 40]):
                                continue
                            ids.append(qid(x.group(1)))
                        if not ids and re.search(E, txt):
                            return []
                    if ids:
                        return ids
                    t = txt.strip()
                    tl = t.lower()
                    if is_group_slot and re.fullmatch(r"(?:his|her|their) (?:band|group|bandmates)|the (?:band|group|duo|trio|quartet|quintet|act)", tl):
                        return ['GROUP?']
                    if re.fullmatch(r"(?:his|her|their|its)", tl) or re.fullmatch(PRON_S, t):
                        return [page] if pron_fits(re.sub(r"'s$", '', tl), m.start(name)) else []
                    if re.fullmatch(r"the (?:band|group|singer|rapper)'s", tl):
                        return [page] if pron_fits(tl[:-2], m.start(name)) else []
                    if re.fullmatch(PRON_O, t):
                        if speaker:
                            return [speaker]
                        return [page] if pron_fits(tl, m.start(name)) else []
                    return []
                return []

            def owner(kind_, m):
                if kind_ == 'OWNER':      # nearest "X's" / "by X" before "produced by"
                    pre = m.group('pre')
                    c = [(x.start(), x.group(1)) for x in re.finditer(r"⟨(\d+|S)⟩(?:'s?|(?= (?:[\w-]+ ){0,3}(?:song|single|album|track|record|LP|EP)s?\b))", pre)]
                    c += [(x.start(), x.group(1)) for x in re.finditer(r"\b(?:by|from) ⟨(\d+|S)⟩", pre)]
                    c = [x for x in c if ents[qid(x[1])]['type'] in PERSONISH]
                    if c:
                        return [qid(max(c)[1])]
                    if re.search(r'\bwhose\b|\(', pre):
                        return []
                    if re.search(r"\b(?!The\b|Her\b|His\b|Their\b|Its\b|In\b|On\b|After\b|By\b|Its\b|This\b|It\b)[A-Z][\w.-]+(?:'s\b|'(?=\s)| (?:released|recorded|issued)\b)", pre):
                        return []         # someone else's record ("Clipse released their debut album, produced by …")
                    if re.search(PRON_S, pre) and not any(pron_fits(x.group(0), x.start()) for x in re.finditer(PRON_S, pre)):
                        return []
                    return [page]
                det, gap = m.group('det'), m.group('gap')
                ids = ids_in(det) or [qid(x) for x in re.findall(r"⟨(\d+|S)⟩'s?", gap)]
                if ids:
                    return ids[-1:]
                if re.fullmatch(POSS_P, det):
                    return [page] if pron_fits(det.lower(), m.start('det')) else []
                after = T[m.end():m.end() + 50]
                mo = re.match(r"(?:\s*\"[^\"]*\")?[^⟨.;]{0,30}?\b(?:on|for|by|from) (?:(?:[a-z][\w-]*|the) ){0,4}⟨(\d+|S)⟩(?!'s? (?:member|frontman|singer|guitarist))", after)
                if mo:
                    return [qid(mo.group(1))]
                if re.search(r"[A-Z][\w.-]+'s?\b", gap + after[:40]) or det.lower() != 'the':
                    return []
                return [page]

            if dump:
                dump.write(json.dumps({'sid': sent['sid'], 'title': sent['title'], 'kind': sent['kind'], 'T': T,
                                       'ents': [ents[q]['name'] for q in pieces]}, ensure_ascii=False) + '\n')
            for P in PATTERNS:
                rel = P['rel']
                if (rel == 'INSPIRED_BY' and sent['kind'] == 'DISPUTE') or (rel != 'INSPIRED_BY' and sent['kind'] == 'EARLY'):
                    continue
                if sent['kind'] == 'BUSINESS' and rel not in BUSINESS_RELS:
                    continue
                if not fixes and P['cls'] in FL_FIX_CLS:
                    continue
                rx = P['rx_fix'] if fixes and P.get('rx_fix') is not None else P['rx']
                if rel == 'PRODUCED' and (FILM.search(T) or (P['cls'] in COLLAB_CLS and COLLAB.search(T))):
                    continue
                if rel == 'WROTE_FOR' and (FILM.search(T) or WRITE_COLLAB.search(T)):
                    continue
                for m in rx.finditer(T):
                    if rel == 'INSPIRED_BY' and re.match(r" (?:were|was|are|is|had|have|has)\b", T[m.end():]):
                        continue          # the list ran into the next clause ("… looked up to X, and Y and Z were fans")
                    if rel == 'LEFT_GROUP_SOLO' and m.groupdict().get('tail') and SOLO_TAIL_BAD.search(m.group('tail')):
                        continue
                    srcs = resolve(P['src'], m, rel, False)
                    dsts = resolve(P['dst'], m, rel, rel == 'LEFT_GROUP_SOLO')
                    if P['cls'] == 'fl_poss_label':
                        # "X's label L": a named person other than the page subject; the subject / a group need an owner word (own,
                        # newly founded, fledgling …); without a label noun (X's newly founded L) the owner word is required too
                        own = bool(OWNER_W.search(m.group('mod') or ''))
                        small = signed_in[ents[dsts[0]]['qid']] <= args.poss_max_signed if dsts and dsts[0] in ents else False
                        srcs = [x for x in srcs if own or (m.group('noun') and small and x != page and ents[x]['type'] == 'ARTIST')]
                    if dsts == ['GROUP?']:   # "the band": the page group, else the only group of this / the previous sentences
                        if subj['type'] == 'GROUP':
                            cand = {page}
                        else:
                            cand = {q for q in groups_here if q not in srcs} or set(recent_groups)
                        dsts = list(cand) if len(cand) == 1 else []
                    for s_ in srcs:
                        for d_ in dsts:
                            if rel in ('WROTE_FOR', 'PRODUCED') and args.performer_guard and not args.no_performer_guard and s_ in ents and d_ in ents:
                                # src performs on the same work (joint record, featured voice, duet) → not writer / producer for dst
                                tok = lambda q: '|'.join(['⟨S⟩'] if q == page else []) or '|'.join(
                                    '⟨%d⟩' % k for k, x in enumerate(pieces) if x == q)
                                S_ = '|'.join(t for t in [tok(s_)] + [tok(g) for g in groups_of.get(s_, ()) if g == page or g in pieces] if t)
                                D_ = tok(d_)
                                why = S_ and D_ and writer_performs(T, S_, D_, r'\b(?:[Hh]is|[Hh]er|[Tt]heir|[Hh]e|[Ss]he|[Tt]hey)\b' if s_ == page else None)
                                if why:
                                    n_bad[P['cls'] + ':nguoi_viet_trinh_dien:' + why] += 1
                                    guard_drops.append({'src': ents[s_].get('name'), 'rel': rel, 'dst': ents[d_].get('name'), 'cls': P['cls'],
                                                        'luat': why, 'page': page, 'sid': sent.get('sid'), 'cau': sent.get('text')})
                                    continue
                            add(s_, rel, d_, P['cls'], sent)
            for q in groups_here:
                if q != page:
                    recent_groups.append(q)

    with open(OUT / f'step2_edges{args.suffix}.jsonl', 'w', encoding='utf-8') as f:
        for e in edges:
            f.write(json.dumps(e, ensure_ascii=False) + '\n')
    rnd = random.Random(args.seed)
    with open(OUT / f'step2_samples{args.suffix}.jsonl', 'w', encoding='utf-8') as f:
        for P in PATTERNS:
            xs = samples.get(P['cls'], [])
            for x in rnd.sample(xs, min(20, len(xs))):
                f.write(json.dumps(x, ensure_ascii=False) + '\n')
    print(OUT, '| câu', len(sents), '| cạnh', len(edges), dict(collections.Counter(e['rel'] for e in edges)))
    for P in PATTERNS:
        print(f"  {P['rel']:16s} {P['cls']:22s} khớp {cnt[P['cls']]:5d}  (bỏ do sai loại nút {n_bad[P['cls']]})")
    pg = {k: v for k, v in n_bad.items() if ':nguoi_viet_trinh_dien:' in k}
    print('  bỏ do người viết / sản xuất trình diễn trên chính tác phẩm (--performer-guard để bật):', sum(pg.values()), pg)
    if args.performer_guard:
        (OUT / f'step2_performer_guard{args.suffix}.json').write_text(json.dumps(guard_drops, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
