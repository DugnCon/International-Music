"""Recall round 2 (18/12, agent Y): new step-3 batches for the candidate pairs of the recall-2 rules (intl/filter_candidates.py --r2 …)
that were never read FOR THAT RELATION on that sentence, + the generic re-read classes of the gold audit (trich_sot_pr2_gold.md):
  collab_only  pairs read only in the collab round (AGENT_PROMPT_COLLAB: "other relations → NONE") whose sentence has the keyword family
               of PRODUCED / WROTE_FOR / INSPIRED_BY / … (filter_candidates.rels_of, old keywords, same section-kind rules) → re-read with
               the normal prompt for those relations;
  recall_queue pairs of build_graph's F16 recall_queue_<ver>.jsonl never read for their hint (F16 used an empty 'already read' set).
Read-only on every input. 'Already read' = (page, normalised text, {a, b}) → relations, over EVERY batch dir data/intl/loc/step3_batches*
whose kq_<id>.json exists in the matching result dir (step3_results[_<tag>][_r2]) – as truy_nguyen.Ctx.batches – with the relations of
the item's prompt_rels (collab round: COLLABORATED_WITH / MEMBER_OF; older batches: step3_agents.batch_rels), or reread_for.

Three prompt variants (one per batch; the batch name says which):
  lo_r2_nNN  normal relations (INSPIRED_BY, PRODUCED, WROTE_FOR, FOUNDED_LABEL, LABEL_DISPUTE, LEFT_GROUP_SOLO) → intl/AGENT_PROMPT.md
             (+ round notes intl/AGENT_PROMPT_RECALL2.md)
  lo_r2_cNN  COLLABORATED_WITH / MEMBER_OF → intl/AGENT_PROMPT_COLLAB.md
  lo_r2_sNN  SIGNED_TO → intl/AGENT_PROMPT_SIGNED.md
Results: <results-dir>/kq_r2_nNN.json … (batch_id('lo_r2_n01') = 'r2_n01').

Run: python3 intl/recall2_batches.py --cand-normal FILE --cand-collab FILE --corpus DIR --version intl_loc_core_pr2
        --out-dir data/intl/loc/step3_batches_recall2 [--per-batch 65] [--split 8] [--rules kw_produce,…] [--dry]
"""
import argparse
import collections
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'intl'))
import filter_candidates as FC   # noqa: E402
from step3_agents import batch_rels   # noqa: E402

L = ROOT / 'data' / 'intl' / 'loc'
NORMAL = ('INSPIRED_BY', 'PRODUCED', 'WROTE_FOR', 'FOUNDED_LABEL', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO')
CM = ('COLLABORATED_WITH', 'MEMBER_OF')
VAR = {**{r: 'n' for r in NORMAL}, **{r: 'c' for r in CM}, 'SIGNED_TO': 's'}
PROMPT_RELS = {'n': sorted(NORMAL), 'c': list(CM), 's': ['SIGNED_TO']}
PROMPT = {'n': 'intl/AGENT_PROMPT.md + intl/AGENT_PROMPT_RECALL2.md', 'c': 'intl/AGENT_PROMPT_COLLAB.md + intl/AGENT_PROMPT_RECALL2.md',
          's': 'intl/AGENT_PROMPT_SIGNED.md'}


def nt(t):
    """key text: relink_step3.norm_txt (case / punctuation / quotes insensitive) – corpus_core_v2 re-split some sentences"""
    t = (t or '').replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', t.lower())).strip()


def jload(f):
    try:
        return json.load(open(f, encoding='utf-8'))
    except (ValueError, OSError):
        return None


def read_index(exclude_dir=None):
    """(page, norm text, frozenset(a, b)) → relations read for; + count of read batches per dir"""
    done, nb = collections.defaultdict(set), collections.Counter()
    for d in sorted(L.glob('step3_batches*')):
        if not d.is_dir() or (exclude_dir and d.resolve() == Path(exclude_dir).resolve()):
            continue
        tag = d.name[len('step3_batches'):]
        rdirs = [L / f'step3_results{tag}_r2', L / f'step3_results{tag}']
        for f in d.glob('lo_*.json'):
            b0 = f.stem.split('_', 1)[1]
            kq = next((jload(r / f'kq_{b0}.json') for r in rdirs if (r / f'kq_{b0}.json').exists()), None)
            if not isinstance(kq, list):
                continue
            batch = jload(f) or []
            rels = set(CM) if tag == '_collab' else batch_rels(batch, kq)
            nb[d.name] += 1
            for r in batch:
                for p in r['pairs']:
                    done[(r['page'], nt(r['text']), frozenset((p['a'], p['b'])))] |= set(p.get('reread_for') or r.get('prompt_rels') or rels)
    return done, nb


def known_signed(ver):
    """{frozenset(artist, label)} with a TRUC_THUOC edge in the graph (raw qids, through the build's merge table)"""
    sys.path.insert(0, str(ROOT / 'intl'))
    import eval_run as E
    mm, _n, _i = E.scorer_merge_map(ver)
    raw = lambda n: n[3:] if n.startswith('en:') else n
    out = set()
    for l in open(ROOT / 'data' / 'clean' / ver / f'edges_{ver}.jsonl', encoding='utf-8'):
        e = json.loads(l)
        if e['rel'] == 'TRUC_THUOC':
            out.add(frozenset((raw(e['src']), raw(e['dst']))))
    return out, mm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cand-normal', required=True)
    ap.add_argument('--cand-collab', required=True)
    ap.add_argument('--corpus', default=str(L / 'corpus_core_v1'))
    ap.add_argument('--version', default='intl_loc_core_pr2', help='graph for the SIGNED_TO known-edge filter and the F16 recall queue')
    ap.add_argument('--out-dir', default=str(L / 'step3_batches_recall2'))
    ap.add_argument('--per-batch', type=int, default=65)
    ap.add_argument('--split', type=int, default=8)
    ap.add_argument('--rules', default='', help='only pairs of these r2 rules (+ collab_only / recall_queue); default all rules present')
    ap.add_argument('--step2', action='append', help='step-2 edge file(s): pairs caught there are not queued (repeatable)')
    ap.add_argument('--old-corpus', help='previous corpus dir: tag pairs whose endpoint is a NEW mention (dau_moi_v2) / sentence new (cau_moi_v2)')
    ap.add_argument('--all-pairs', action='store_true', help='recall 3: also candidate pairs without an r2 rule (why co_ban); every '
                    'pair is tagged mentions_x (an endpoint linked by agent X, corpus mentions_x) or khac')
    ap.add_argument('--no-collab-only', action='store_true')
    ap.add_argument('--no-recall-queue', action='store_true')
    ap.add_argument('--stats', default=str(ROOT / 'reports' / 'intl' / 'verify' / 'recall2_batches_stats.json'))
    ap.add_argument('--dry', action='store_true', help='stats only, no batch written')
    ap.add_argument('--prefix', default='r2_', help='batch id prefix (lo_<prefix><variant>NN); r2u_ = rules that did not pass the gate')
    a = ap.parse_args()
    keep_rules = {x for x in a.rules.split(',') if x}
    out = Path(a.out_dir)
    done, nb = read_index(exclude_dir=out)
    # pairs step 2 already caught on that sentence (as step3_agents.prepare) count as read for every relation
    for f in a.step2 or []:
        for l in open(f, encoding='utf-8'):
            e = json.loads(l)
            for p in e.get('provenance') or []:
                if p.get('page') and p.get('text'):
                    done[(p['page'], nt(p['text']), frozenset((e['src'], e['dst'])))] |= set(VAR)
                    nb['step2_cap'] += 1
    C = Path(a.corpus)
    sents = [json.loads(l) for l in open(C / 'sentences.jsonl', encoding='utf-8')]
    ents = {e['qid']: e for e in map(json.loads, open(C / 'entities.jsonl', encoding='utf-8'))}
    sid_of = {(s['page'], nt(s['text'])): i for i, s in enumerate(sents)}
    old_m = {}
    if a.old_corpus:   # recall 3: mentions of the previous corpus → a pair endpoint linked only in the new corpus = dau_moi_v2
        for l in open(Path(a.old_corpus) / 'sentences.jsonl', encoding='utf-8'):
            s0 = json.loads(l)
            old_m[(s0['page'], nt(s0['text']))] = set(s0.get('mentions') or [])
    mx_of = {(s['page'], nt(s['text'])): s['mentions_x'] for s in sents if s.get('mentions_x')}   # agent X linking (corpus_core_v2)
    gold = set()
    for f in (ROOT / 'data' / 'intl' / 'gold').glob('*_todo.json'):
        gold |= {(x['page'], nt(x['text'])) for x in json.load(open(f, encoding='utf-8'))}
    st = collections.Counter()
    items = collections.OrderedDict()   # (page, norm text, variant) → item

    def add(r, p, rels, why):
        k = (r['page'], nt(r['text']), frozenset((p['a'], p['b'])))
        new = sorted(set(rels) - done.get(k, set()))
        st['cap_vao'] += 1
        if not new:
            st['bo_da_doc:' + '+'.join(why)] += 1
            return
        for v in sorted({VAR[h] for h in new}):
            hs = [h for h in new if VAR[h] == v]
            key = (r['page'], nt(r['text']), v)
            it = items.get(key)
            if it is None:
                sid = sid_of.get((r['page'], nt(r['text'])))
                if sid is None:
                    st['bo_cau_khong_con_trong_corpus'] += 1
                    continue
                it = items[key] = {'sid': sid, 'page': r['page'], 'title': r['title'], 'section': r['section'], 'kind': r['kind'],
                                   'text': r['text'], 'context_before': r.get('context_before', ''), 'context_after': r.get('context_after', ''),
                                   'pairs': [], 'prompt_rels': PROMPT_RELS[v], 'recall2_variant': v,
                                   **({'in_gold': True} if (r['page'], nt(r['text'])) in gold else {})}
            q = next((x for x in it['pairs'] if frozenset((x['a'], x['b'])) == frozenset((p['a'], p['b']))), None)
            if q is None:
                q = {kk: p[kk] for kk in ('a', 'b', 'name_a', 'name_b', 'type_a', 'type_b')}
                q.update({'hint': [], 'r2': []})
                if p.get('kw_family'):
                    q['kw_family'] = p['kw_family']
                it['pairs'].append(q)
            q['hint'] = sorted(set(q['hint']) | set(hs))
            q['r2'] = sorted(set(q['r2']) | set(why))
            for h in hs:
                st[f'cap_moi:{h}'] += 1
                for w in why:
                    st[f'cap_moi:{h}:{w}'] += 1

    # 1. recall-2 candidate pairs
    sig_known, mm = known_signed(a.version)
    for fn in (a.cand_normal, a.cand_collab):
        for l in open(fn, encoding='utf-8'):
            r = json.loads(l)
            for p in r['pairs']:
                why = [w for w in p.get('r2') or [] if not keep_rules or w in keep_rules or w.split(':')[0] in keep_rules]
                if a.all_pairs and not p.get('r2'):
                    why = ['co_ban']   # recall 3: the normal candidate generation too (pairs never read for that relation)
                if why and a.all_pairs:
                    mx = mx_of.get((r['page'], nt(r['text'])), {})
                    k0 = (r['page'], nt(r['text']))
                    m_old = old_m.get(k0)
                    newm = m_old is not None and any(x != r['page'] and x not in m_old for x in (p['a'], p['b']))
                    why = why + (['mentions_x'] if p['a'] in mx or p['b'] in mx else
                                 ['dau_moi_v2'] if newm else ['cau_moi_v2'] if old_m and m_old is None else ['khac'])
                if not why:
                    continue
                hints = list(p['hint'])
                if 'SIGNED_TO' in hints and frozenset((mm.get(p['a'], p['a']), mm.get(p['b'], p['b']))) in sig_known:
                    hints.remove('SIGNED_TO'); st['bo_signed_da_co_canh'] += 1
                if hints:
                    add(r, p, hints, why)
    # 2. pairs read only in the collab round whose sentence has a normal family keyword (old keywords, section-kind rules)
    if not a.no_collab_only:
        FC.R2.clear(); FC.CM_ON = False
        for f in sorted((L / 'step3_batches_collab').glob('lo_c*.json')):
            if not (L / 'step3_results_collab' / f'kq_{f.stem[3:]}.json').exists():
                continue
            for r in jload(f) or []:
                rels = FC.rels_of(r)
                if not rels:
                    continue
                for p in r['pairs']:
                    k = (r['page'], nt(r['text']), frozenset((p['a'], p['b'])))
                    if done.get(k, set()) - set(CM):
                        continue   # read by a normal round too
                    ok = []
                    for rel in rels:
                        ta, tb = FC.TYPES[rel]
                        if rel == 'LEFT_GROUP_SOLO' and {p['type_a'], p['type_b']} != {'ARTIST', 'GROUP'}:
                            continue
                        if (p['type_a'] in ta and p['type_b'] in tb) or (rel not in FC.ONE_WAY and p['type_b'] in ta and p['type_a'] in tb):
                            ok.append(rel)
                    if ok:
                        add(r, p, ok, ['collab_only'])
    # 3. F16 recall queue pairs never read for their hint
    rq = ROOT / 'data' / 'clean' / a.version / f'recall_queue_{a.version}.jsonl'
    if not a.no_recall_queue and rq.exists():
        for l in open(rq, encoding='utf-8'):
            r = json.loads(l)
            for p in r['pairs']:
                add(r, p, p['hint'], ['recall_queue'])
    # split long items, batch per variant
    rows = collections.defaultdict(list)
    for it in items.values():
        ps = it['pairs']
        parts = [ps[i:i + a.split] for i in range(0, len(ps), a.split)] if a.split > 0 else [ps]
        for n, part in enumerate(parts):
            rows[it['recall2_variant']].append({**it, **({'item': f'{n + 1}/{len(parts)}'} if len(parts) > 1 else {}), 'pairs': part})
    summary = {'doc_roi_theo_thu_muc': dict(nb), 'dem': dict(sorted(st.items())), 'bien_the': {}}
    written = []
    if not a.dry:
        out.mkdir(parents=True, exist_ok=True)
        clash = list(L.glob(f'step3_batches*/lo_{a.prefix}*.json')) + list(out.glob(f'lo_{a.prefix}*.json'))
        assert not clash, f'lo_{a.prefix}* names already used: {clash[:3]}'
    for v, rs in rows.items():
        nbat = -(-len(rs) // a.per_batch)
        summary['bien_the'][v] = {'prompt': PROMPT[v], 'muc': len(rs), 'cau': len({(r['page'], nt(r['text'])) for r in rs}),
                                  'cap': sum(len(r['pairs']) for r in rs), 'lo': nbat,
                                  'muc_cau_gold': sum(1 for r in rs if r.get('in_gold'))}
        for i in range(nbat):
            f = out / f'lo_{a.prefix}{v}{i + 1:02d}.json'
            if not a.dry:
                f.write_text(json.dumps(rs[i * a.per_batch:(i + 1) * a.per_batch], ensure_ascii=False, indent=0), encoding='utf-8')
            written.append(str(f))
    summary['lo'] = written
    Path(a.stats).parent.mkdir(parents=True, exist_ok=True)
    Path(a.stats).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps({k: v for k, v in summary.items() if k != 'lo'}, ensure_ascii=False, indent=1))
    print(len(written), 'lô', '(dry)' if a.dry else '→ ' + str(out))


if __name__ == '__main__':
    main()
