"""Recall round 2 (18/12): collect the lo_r2_* results and merge them into one step-3 file for build_graph (read-only on every input).

  n (normal relations): stage view (symlinks) in the layout step3_agents.collect expects (corpus/, step1_edges.jsonl, step3_batches/,
      step3_results/) holding only lo_r2_n* / kq_r2_n* → step3_agents.collect (drops low; member → own group PRODUCED / WROTE_FOR; LABEL_DISPUTE
      member → band) → step3_postprocess.run (no old review verdicts, list hub, notes) → <out stem>_n_pp.jsonl
  c (COLLABORATED_WITH / MEMBER_OF): intl/collab_collect.py --batch-dir … --results-dir … --batch-glob 'lo_r2_c*.json' → <out stem>_c.jsonl
  s (SIGNED_TO): validated rows (same length / order as the batch, rel SIGNED_TO, src = the artist side, dst = the label side, not low)
      → <out stem>_s.jsonl
  merge: --base (default step3_edges_core1_full2_collab_pr2.jsonl) + n + c + s → --out; an edge with the same src / rel / dst gets the
  new (page, text) evidences appended. Optional --normalise runs intl/pr_normalise.py on the n results first (as the PR round).

Run: python3 intl/recall2_collect.py [--batch-dir data/intl/loc/step3_batches_recall2] [--results-dir data/intl/loc/step3_results_recall2]
       [--corpus data/intl/loc/corpus_core_v1] [--step1 data/intl/loc/core1b/step1_edges.jsonl]
       [--base data/intl/loc/step3_edges_core1_full2_collab_pr2.jsonl] [--out data/intl/loc/step3_edges_core1_full2_collab_pr2_r2.jsonl]
"""
import argparse
import collections
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'intl'))
L = ROOT / 'data' / 'intl' / 'loc'
PFX = 'r2_'


def link(l, tgt):
    tgt = Path(tgt).resolve()
    if l.is_symlink() and Path(os.readlink(l)) != tgt:
        l.unlink()
    if not l.exists() and not l.is_symlink():
        l.symlink_to(tgt)


def stage_n(bd, rd, corpus, step1, stage):
    stage.mkdir(parents=True, exist_ok=True)
    link(stage / 'corpus', corpus)
    link(stage / 'step1_edges.jsonl', step1)
    for sub, d, pat in (('step3_batches', bd, f'lo_{PFX}n*.json'), ('step3_results', rd, f'kq_{PFX}n*.json')):
        (stage / sub).mkdir(exist_ok=True)
        for f in (stage / sub).glob('*.json'):
            f.unlink()
        for f in Path(d).glob(pat):
            (stage / sub / f.name).symlink_to(f.resolve())
    return stage


def collect_s(bd, rd, out, n):
    edges, idx = [], {}
    for lf in sorted(Path(bd).glob(f'lo_{PFX}s*.json')):
        kf = Path(rd) / f'kq_{lf.stem[3:]}.json'
        if not kf.exists():
            n['s_chua_co_kq'] += 1; continue
        B = json.load(open(lf, encoding='utf-8'))
        K = json.load(open(kf, encoding='utf-8'))
        flat = [(r, p) for r in B for p in r['pairs']]
        if len(flat) != len(K) or any((r['sid'], p['a'], p['b']) != (k.get('sid'), k.get('a'), k.get('b')) for (r, p), k in zip(flat, K)):
            n['s_kq_lech_lo:' + kf.name] += 1; continue
        for (r, p), k in zip(flat, K):
            n['s_cap'] += 1
            if k.get('rel') != 'SIGNED_TO':
                continue
            if k.get('confidence') == 'low':
                n['s_bo_low'] += 1; continue
            src, dst = (p['a'], p['b']) if p['type_b'] == 'LABEL' else (p['b'], p['a'])
            key = (src, 'SIGNED_TO', dst)
            prov = {'page': r['page'], 'sid': r['sid'], 'text': r['text'], 'lo': lf.stem[3:], 'quote': k.get('quote'),
                    'confidence': k.get('confidence')}
            if key in idx:
                edges[idx[key]]['provenance'].append(prov); continue
            idx[key] = len(edges)
            edges.append({'src': src, 'rel': 'SIGNED_TO', 'dst': dst, 'directed': True, 'methods': ['agent:step3'],
                          'attrs': {'quote': k.get('quote'), 'detail': k.get('detail'), 'year': k.get('year'),
                                    'confidence': k.get('confidence'), 'section': r.get('section')}, 'provenance': [prov]})
    with open(out, 'w', encoding='utf-8') as fo:
        for e in edges:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    n['s_canh'] = len(edges)


def merge(base, parts, out, n):
    edges, idx = [], {}
    for l in open(base, encoding='utf-8'):
        e = json.loads(l)
        idx[(e['src'], e['rel'], e['dst'])] = len(edges); edges.append(e)
    for f in parts:
        if not Path(f).exists():
            continue
        for l in open(f, encoding='utf-8'):
            e = json.loads(l)
            key = (e['src'], e['rel'], e['dst'])
            if key in idx:
                x = edges[idx[key]]
                have = {(p.get('page'), p.get('text')) for p in x['provenance']}
                add = [p for p in e['provenance'] if (p.get('page'), p.get('text')) not in have]
                x['provenance'] += add
                n['them_bang_chung:' + e['rel']] += len(add)
            else:
                idx[key] = len(edges); edges.append(e)
                n['canh_moi:' + e['rel']] += 1
    with open(out, 'w', encoding='utf-8') as fo:
        for e in edges:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    n['canh_tong'] = len(edges)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch-dir', default=str(L / 'step3_batches_recall2'))
    ap.add_argument('--results-dir', default=str(L / 'step3_results_recall2'))
    ap.add_argument('--corpus', default=str(L / 'corpus_core_v1'))
    ap.add_argument('--step1', default=str(L / 'core1b' / 'step1_edges.jsonl'))
    ap.add_argument('--base', default=str(L / 'step3_edges_core1_full2_collab_pr2.jsonl'))
    ap.add_argument('--out', default=str(L / 'step3_edges_core1_full2_collab_pr2_r2.jsonl'))
    ap.add_argument('--stage', default=str(L / 'stage_recall2'))
    ap.add_argument('--prefix', default='r2_', help='batch id prefix (r2_ gated round; r2u_ the ungated tier)')
    a = ap.parse_args()
    global PFX
    PFX = a.prefix
    out = Path(a.out)
    assert out.resolve() != Path(a.base).resolve()
    n = collections.Counter()
    # n
    S = stage_n(a.batch_dir, a.results_dir, a.corpus, a.step1, Path(a.stage))
    import step3_agents as S3
    import step3_postprocess as PP
    raw_n, pp_n = out.with_name(out.stem + '_n_collect.jsonl'), out.with_name(out.stem + '_n_pp.jsonl')
    S3.collect(S, out=raw_n)
    PP.run(raw_n, pp_n, 8, False, False, True, True, B=S, g6_hub=None)
    # c
    out_c = out.with_name(out.stem + '_c.jsonl')
    if list(Path(a.batch_dir).glob(f'lo_{PFX}c*.json')):
        subprocess.run([sys.executable, str(ROOT / 'intl' / 'collab_collect.py'), '--batch-dir', a.batch_dir, '--results-dir', a.results_dir,
                        '--batch-glob', f'lo_{PFX}c*.json', '--out', str(out_c), '--report', str(out.with_name(out.stem + '_c_stats.json')),
                        '--samples', str(out.with_name(out.stem + '_c_samples.json')), '--no-sim'], check=True)
    # s
    out_s = out.with_name(out.stem + '_s.jsonl')
    collect_s(a.batch_dir, a.results_dir, out_s, n)
    merge(a.base, [pp_n, out_c, out_s], out, n)
    print(dict(sorted(n.items())), '→', out)


if __name__ == '__main__':
    main()
