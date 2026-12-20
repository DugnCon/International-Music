"""Normalise reader inconsistencies of a step-3 result round before collect (PR round 18/12, coordinator rules; general, no names).

Reads lo_*.json / kq_*.json of a batch dir + result dir, writes normalised kq_*.json to --out-dir (the input files are never changed)
and the counts / examples to --stats. Rules (each can be switched off):
  N1 featured guest (--no-featured): PRODUCED src → dst where dst is named only as a featured guest of the record ("… featuring dst",
     "feat. dst", "ft. dst") → NONE. A co-lead / duet partner (named as a main artist, "X and Y's duet") is not touched.
  N2 producer credential (--no-credential):
     (a) a role descriptor that names the artist – "<artist>'s producer, <P>", "the <artist> producer <P>", "former <artist> producer
         <P>" – is a production credit: PRODUCED P → artist at medium (NONE / low / high rows of that pair are set to medium; the
         artist must be named in full, the producer may be named by surname);
     (b) "worked with / had worked with / is known for his work with <artist>" with no named release in that clause → low (dropped by
         collect, R1 / R2): no quoted title and no "on / for <Title>" / album / single / record word after the artist name.
  N4 other band (--no-solo-other-band): LEFT_GROUP_SOLO whose sentence has no solo cue (solo / on his own / own career) and says
     the person formed / founded / joined / continued as another group → NONE (gate pr2: Krieger → Butts Band, Liam → Beady Eye).
  N3 pair guard (--no-pair-guard): a row whose src / dst is not the batched pair {a, b} is set to NONE (a member's influence read "for
     the band" while only the member pair was batched never becomes a new group edge).
Run: python3 intl/pr_normalise.py --batches DIR --results DIR --out-dir DIR --corpus DIR --stats FILE [--no-featured] [--no-credential]
     [--no-pair-guard]
"""
import argparse
import collections
import json
import re
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batches', required=True)
    ap.add_argument('--results', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--corpus', required=True)
    ap.add_argument('--stats', required=True)
    ap.add_argument('--no-featured', action='store_true')
    ap.add_argument('--no-credential', action='store_true')
    ap.add_argument('--no-pair-guard', action='store_true')
    ap.add_argument('--no-solo-other-band', action='store_true')
    a = ap.parse_args()
    ent = {}
    for l in open(Path(a.corpus) / 'entities.jsonl', encoding='utf-8'):
        e = json.loads(l)
        ent[e['qid']] = e
    full = lambda q: re.sub(r'\s*\(.*\)$', '', (ent.get(q) or {}).get('name') or '').strip()

    def alts(q, surname):
        n = full(q)
        out = {n, re.sub(r'^The\s+', '', n)}
        p = n.split()
        if surname and (ent.get(q) or {}).get('type') == 'ARTIST' and len(p) >= 2 and len(p[-1]) >= 4:
            out.add(p[-1])
        return '(?:' + '|'.join(re.escape(x) for x in sorted(out, key=len, reverse=True) if x) + ')'

    def cred(g, p):   # "<g>'s producer, <p>" / "the <g> producer <p>"
        return re.compile(r"(?<![\w-])" + alts(g, False) + r"(?:'s?)?\s+(?:(?:long-?time|former|regular|original|usual|frequent|chief|"
                          r"main|then|record)\s+)*(?:co-)?producers?,?\s+(?:[A-Z][\w.'-]*\s+){0,2}?" + alts(p, True) + r"(?![\w-])")
    WORK = r"(?:(?:had |has |have |who had |previously |also )*worked with|known for (?:his|her|their) work with|famous for (?:his|her|their) work with)"
    RELEASE_AFTER = re.compile(r"""^[^.;]{0,40}?(?:\bon\b\s+(?:[\w']+\s+){0,2}[A-Z"“]|\bfor\b\s+(?:the\s+)?[A-Z"“]|["“]|\b(?:album|single|EP|LP|record|song|track|soundtrack)s?\b)""")
    st, ex = collections.Counter(), collections.defaultdict(list)
    Path(a.out_dir).mkdir(parents=True, exist_ok=True)
    for kf in sorted(Path(a.results).glob('kq_*.json')):
        lf = Path(a.batches) / ('lo_' + kf.stem[3:] + '.json')
        items = json.load(open(lf, encoding='utf-8')) if lf.exists() else []
        txt = {}
        for it in items:
            txt.setdefault(it['sid'], it['text'])
        rows = json.load(open(kf, encoding='utf-8'))
        for r in rows:
            t = txt.get(r.get('sid')) or ''
            r0 = dict(r)
            pair = {r.get('a'), r.get('b')}
            if r.get('rel') not in (None, 'NONE') and not a.no_pair_guard and r.get('src') and {r.get('src'), r.get('dst')} != pair:
                r.update(rel='NONE', note=(r.get('note') or '') + ' [N3: src/dst outside the batched pair]')
                st['N3_cap_ngoai_lo'] += 1
            if r.get('rel') == 'PRODUCED' and not a.no_featured and r.get('dst'):
                m = re.search(r'(?:\bfeaturing|\bfeat\.|\bft\.)\s+(?:(?:the|and|[A-Z][\w.\'&-]*),?\s+){0,4}?' + alts(r['dst'], False) +
                              r'(?![\w-])', t)
                if m:
                    r.update(rel='NONE', note=(r.get('note') or '') + ' [N1: dst only a featured guest]')
                    st['N1_khach_moi'] += 1
            if r.get('rel') == 'LEFT_GROUP_SOLO' and not a.no_solo_other_band and \
                    not re.search(r'(?i)\bsolo\b|\bon (?:his|her|their) own\b|\bown (?:name|career|records?)\b', t) and \
                    r.get('src') and re.search('(?:' + alts(r['src'], True) + '|' + re.escape((full(r['src']).split() or ['§'])[0]) + r")(?![\w-])[^.;]{0,70}?\b(?:formed|founded|joined|co-founded|"
                                               r"continued? (?:on )?(?:under|as))\b", t):
                # N4 (gate pr2 LEFT_GROUP_SOLO 17/20): leaving to form / join / continue as ANOTHER group, no solo cue → not a solo career
                r.update(rel='NONE', note=(r.get('note') or '') + ' [N4: left for another group, no solo cue]')
                st['N4_roi_sang_nhom_khac'] += 1
            if not a.no_credential:
                hit = None
                for p, g in ((r.get('a'), r.get('b')), (r.get('b'), r.get('a'))):
                    if p in ent and g in ent and (ent[g]['type'] in ('ARTIST', 'GROUP')) and cred(g, p).search(t):
                        hit = (p, g)
                if hit and (r.get('rel') in ('NONE', 'PRODUCED')):
                    before = (r.get('rel'), r.get('confidence'))
                    if before != ('PRODUCED', 'medium'):
                        r.update(rel='PRODUCED', src=hit[0], dst=hit[1], confidence='medium',
                                 quote=r.get('quote') or t[:300],
                                 note=(r.get('note') or '') + ' [N2a: role descriptor names the artist]')
                        st[f'N2a_chuc_danh:{before[0]}:{before[1]}'] += 1
                    else:
                        st['N2a_chuc_danh:da_medium'] += 1
                elif r.get('rel') == 'PRODUCED' and r.get('confidence') in ('medium', 'high') and r.get('dst'):
                    m = re.search(WORK + r"\s+(?:[^.;]{0,60}?)" + alts(r['dst'], True) + r"(?![\w-])", t, re.I)
                    named = m and (RELEASE_AFTER.search(t[m.end():]) or re.search(r'["“]', t[m.start():m.end()]) or
                                   re.match(r"'s?\s+[A-Z]", t[m.end():]) or re.search(r"\bon\b\s+(?:[\w']+\s+){0,2}[A-Z]", t[m.start():m.end()]))
                    if m and not named:
                        r.update(confidence='low', note=(r.get('note') or '') + ' [N2b: "worked with" without a named release]')
                        st['N2b_lam_viec_voi_khong_ban_ghi:' + r0['confidence']] += 1
            if r != r0 and len(ex[r.get('note', '')[-12:]]) < 8:
                ex[(r.get('note') or '')[-60:]].append({'file': kf.name, 'sid': r.get('sid'), 'truoc': [r0.get('rel'), r0.get('confidence')],
                                                         'sau': [r.get('rel'), r.get('confidence')], 'src': full(r.get('src')),
                                                         'dst': full(r.get('dst')), 'cau': t[:220]})
        (Path(a.out_dir) / kf.name).write_text(json.dumps(rows, ensure_ascii=False, indent=0), encoding='utf-8')
        st['tep'] += 1
        st['dong'] += len(rows)
    Path(a.stats).write_text(json.dumps({'dem': st, 'vi_du': ex}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(dict(st))


if __name__ == '__main__':
    main()
