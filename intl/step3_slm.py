"""Step 3 with a small language model (≤ 9B parameters, default an 8B model served by Ollama on the rented GPU): the same job as the
agents of intl/step3_agents.py – read one candidate sentence, decide the relation of each entity pair – with the SAME batch input
(step3_batches/lo_<id>.json) and the SAME result layout (kq_<id>.json: {sid, a, b, rel, src, dst, detail, year, quote, confidence,
note}), so `intl/step3_agents.py collect` and `intl/eval_run.py` read it unchanged.

The relation definitions are read from intl/AGENT_PROMPT.md (one source for agents and model). Every model answer goes through the
same hard checks as the agent results: relation in the closed set, src / dst = the pair, quote verbatim in the sentence, the section
kind's allowed relations, endpoint types. A failed check turns the answer into NONE (kept with the reason in note, never dropped
silently).

Commands
  check   [--model] [--base-url]       tunnel up, model pulled, one test call answers
  prepare --split dev|test|test2|gold   candidate items (--candidates, default candidates_v2.jsonl) of the gold sentences (key page + normalised text) → step3_batches_slm/
          [--per-batch 25]                lo_slm_<split>_NN.json (gold sentences are kept OUT of the normal step-3 batches, so the
                                          model is measured on sentences it never saw in prompts / examples)
  run     --batches DIR [--out DIR]       call the model (default out step3_results_slm/<model>) per sentence; cache per (model, prompt md5, sid, page, text) in
          [--model qwen3:8b]              <out>/cache.jsonl so an interrupted run resumes; writes <out>/kq_<id>.json
          [--base-url URL] [--limit N]    (default LLM_BASE_URL or http://127.0.0.1:11435/v1 – the SSH tunnel to the GPU machine)
  score   [--model M | --results DIR]     sentence-level P / R / F1 per relation against data/intl/gold (v2 files), written to
                                          reports/intl/slm/<time>_<model>.json; recall_trich_xuat counts only gold edges whose two
                                          endpoints are a candidate pair of the sentence, recall_do_phu counts every gold edge

  compare [--split test2] [--per-relation]  latest score of every model side by side (ranked by F1)

Run on the GPU machine only (shared server rule: no LLM on the server); the server only sends HTTP requests through the tunnel.
"""
import argparse
import collections
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
LOC = D / 'loc'
GOLD = D / 'gold'
PROMPT_MD = ROOT / 'intl' / 'AGENT_PROMPT.md'
REPORT = ROOT / 'reports' / 'intl' / 'slm'

RELS = ('INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO', 'WROTE_FOR', 'FOUNDED_LABEL')
KIND_ONLY = {'EARLY': {'INSPIRED_BY'}, 'BUSINESS': {'FOUNDED_LABEL', 'LABEL_DISPUTE'}}   # section kind → allowed relations
KIND_NOT = {'DISPUTE': {'INSPIRED_BY'}}
# endpoint types (candidate pair types: ARTIST | GROUP | LABEL)
TYPE_OK = {
    'INSPIRED_BY': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
    'PRODUCED': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
    'WROTE_FOR': ({'ARTIST', 'GROUP'}, {'ARTIST', 'GROUP'}),
    'LABEL_DISPUTE': ({'ARTIST', 'GROUP'}, {'LABEL'}),
    'FOUNDED_LABEL': ({'ARTIST', 'GROUP'}, {'LABEL'}),
    'LEFT_GROUP_SOLO': ({'ARTIST'}, {'GROUP'}),
}
SPLIT_FILES = {'dev': 'dev_gold_v2.json', 'test': 'test_gold_v2.json', 'test2': 'test2_gold.json'}


def norm(t):
    return re.sub(r'\s+', ' ', (t or '').replace('’', "'").replace('“', '"').replace('”', '"')).strip().lower()


def jl(p):
    with open(p, encoding='utf-8') as f:
        return [json.loads(l) for l in f if l.strip()]


# ---------------------------------------------------------------- prompt
def relation_block():
    """the relation definitions of AGENT_PROMPT.md (from 'rel (src → dst):' up to 'Identity:') – shared with the agents"""
    md = PROMPT_MD.read_text(encoding='utf-8')
    a, b = md.index('rel (src → dst):'), md.index('Identity:')
    return md[a:b].strip()


SYSTEM = """You label relations between music entities in ONE English Wikipedia sentence. Judge only from the sentence (and its
context lines); never use outside knowledge. Pronouns (he / she / they / the band) and "the singer" usually mean the page subject.

{rels}

Answer with ONE JSON object and nothing else:
{{"results": [{{"a": "<copy>", "b": "<copy>", "rel": "INSPIRED_BY|PRODUCED|LABEL_DISPUTE|LEFT_GROUP_SOLO|WROTE_FOR|FOUNDED_LABEL|NONE",
"src": "<a or b, null for NONE>", "dst": "<a or b, null for NONE>", "detail": "<short or null>", "year": <4-digit year or null>,
"quote": "<verbatim words from the sentence, ≤ 200 chars, null for NONE>", "confidence": "high|medium|low", "note": "<short>"}}]}}
One object per pair, in the given order, a / b copied unchanged."""


def prompt_md5():
    return hashlib.md5(SYSTEM.format(rels=relation_block()).encode()).hexdigest()[:10]


def user_msg(item):
    pairs = [{'a': p['a'], 'b': p['b'], 'name_a': p['name_a'], 'name_b': p['name_b'], 'type_a': p['type_a'], 'type_b': p['type_b']}
             for p in item['pairs']]
    return json.dumps({'page_subject': item.get('title'), 'section': item.get('section'), 'kind': item.get('kind'),
                       'context_before': item.get('context_before'), 'sentence': item['text'],
                       'context_after': item.get('context_after'), 'pairs': pairs}, ensure_ascii=False)


# ---------------------------------------------------------------- model call
def chat(base, model, system, user, timeout=180, tries=3):
    body = {'model': model, 'temperature': 0, 'response_format': {'type': 'json_object'},
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user + '\n/no_think'}]}
    req = urllib.request.Request(base.rstrip('/') + '/chat/completions', json.dumps(body).encode(), {'Content-Type': 'application/json'})
    for k in range(tries):
        try:
            out = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
            return out['choices'][0]['message']['content']
        except Exception as e:   # tunnel hiccup / model loading: retry with back-off, then give up on this sentence
            err = e
            time.sleep(5 * (k + 1))
    raise RuntimeError(f'model call failed: {err}')


def parse(txt):
    txt = re.sub(r'<think>.*?</think>', '', txt or '', flags=re.S).strip()
    m = re.search(r'\{.*\}', txt, re.S)
    if not m:
        return []
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    r = d.get('results', d if isinstance(d, list) else [])
    return r if isinstance(r, list) else []


# ---------------------------------------------------------------- hard checks (same rules as the agent results)
def check(item, pair, ans):
    """→ result row in the kq_ layout; a failed check gives rel NONE with the reason in note"""
    row = {'sid': item['sid'], 'a': pair['a'], 'b': pair['b'], 'rel': 'NONE', 'src': None, 'dst': None, 'detail': None,
           'year': None, 'quote': None, 'confidence': 'high', 'note': ''}
    if not ans:
        row.update(confidence='low', note='slm: no answer for this pair')
        return row
    rel = str(ans.get('rel') or 'NONE').upper()
    if rel == 'NONE':
        row['note'] = 'slm: ' + str(ans.get('note') or '')[:200]
        return row
    why = None
    src, dst = ans.get('src'), ans.get('dst')
    types = {pair['a']: pair['type_a'], pair['b']: pair['type_b']}
    quote = (ans.get('quote') or '').strip().strip('"')
    if rel not in RELS:
        why = f'relation {rel} not in the closed set'
    elif {src, dst} != {pair['a'], pair['b']}:
        why = 'src / dst are not the pair'
    elif item.get('kind') in KIND_ONLY and rel not in KIND_ONLY[item['kind']]:
        why = f'{rel} not read in {item["kind"]} sections'
    elif rel in KIND_NOT.get(item.get('kind'), ()):
        why = f'{rel} not read in {item["kind"]} sections'
    elif types[src] not in TYPE_OK[rel][0] or types[dst] not in TYPE_OK[rel][1]:
        why = f'endpoint types {types[src]} → {types[dst]} do not fit {rel}'
    elif not quote or norm(quote) not in norm(item['text']):
        why = 'quote is not verbatim in the sentence'
    if why:
        row.update(note=f'slm rejected ({why}): {rel} {src}→{dst}', confidence='low')
        return row
    y = ans.get('year')
    y = int(y) if isinstance(y, (int, str)) and re.fullmatch(r'\d{4}', str(y)) else None
    conf = str(ans.get('confidence') or 'medium').lower()
    row.update(rel=rel, src=src, dst=dst, detail=(ans.get('detail') or None), year=y, quote=quote[:200],
               confidence=conf if conf in ('high', 'medium', 'low') else 'medium', note='slm: ' + str(ans.get('note') or '')[:200])
    return row


# ---------------------------------------------------------------- commands
def gold_keys(split):
    names = SPLIT_FILES if split == 'gold' else {split: SPLIT_FILES[split]}
    keys = {}
    for s, f in names.items():
        for g in json.load(open(GOLD / f, encoding='utf-8')):
            keys[(g['page'], norm(g['text']))] = s
    return keys


def prepare(split, per_batch, cand='candidates_v2.jsonl'):
    keys = gold_keys(split)
    items = [c for c in jl(LOC / cand) if (c['page'], norm(c['text'])) in keys]
    out = LOC / 'step3_batches_slm'
    out.mkdir(exist_ok=True)
    n = 0
    for k in range(0, len(items), per_batch):
        n += 1
        p = out / f'lo_slm_{split}_{n:02d}.json'
        p.write_text(json.dumps(items[k:k + per_batch], ensure_ascii=False, indent=1), encoding='utf-8')
    found = collections.Counter(keys[(c['page'], norm(c['text']))] for c in items)
    print(f'{len(items)} candidate sentences of {len(keys)} gold sentences ({dict(found)}), {sum(len(c["pairs"]) for c in items)} pairs'
          f' → {n} batches in {out}')


def run(batches, out, model, base, limit=None):
    out.mkdir(parents=True, exist_ok=True)
    system = SYSTEM.format(rels=relation_block())
    pm = prompt_md5()
    cache_f = out / 'cache.jsonl'
    cache = {}
    if cache_f.exists():
        for r in jl(cache_f):
            cache[r['key']] = r['raw']
    done = 0
    t0 = time.time()
    with open(cache_f, 'a', encoding='utf-8') as cf:
        for bf in sorted(Path(batches).glob('lo_*.json')):
            rows = []
            for item in json.load(open(bf, encoding='utf-8')):
                key = hashlib.md5(f'{model}|{pm}|{item["sid"]}|{item["page"]}|{item["text"]}'.encode()).hexdigest()
                if key not in cache:
                    if limit is not None and done >= limit:
                        print('limit reached'); return
                    raw = chat(base, model, system, user_msg(item))
                    cache[key] = raw
                    cf.write(json.dumps({'key': key, 'model': model, 'prompt': pm, 'sid': item['sid'], 'page': item['page'], 'raw': raw},
                                        ensure_ascii=False) + '\n'); cf.flush()
                    done += 1
                answers = {(a.get('a'), a.get('b')): a for a in parse(cache[key]) if isinstance(a, dict)}
                for p in item['pairs']:
                    ans = answers.get((p['a'], p['b'])) or answers.get((p['b'], p['a']))
                    rows.append(check(item, p, ans))
            (out / ('kq_' + bf.stem.split('_', 1)[1] + '.json')).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
            print(f'{bf.name}: {len(rows)} pairs, {done} new calls, {time.time() - t0:.0f} s', flush=True)
    meta = {'model': model, 'prompt_md5': pm, 'base_url': base, 'batches': str(batches), 'thoi_gian': dt.datetime.now().isoformat()}
    (out / 'run_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')


def score(results, split, min_conf='medium'):
    keep = {'high'} if min_conf == 'high' else {'high', 'medium'}
    gold = {}
    for s, f in (SPLIT_FILES.items() if split == 'gold' else [(split, SPLIT_FILES[split])]):
        for g in json.load(open(GOLD / f, encoding='utf-8')):
            gold[(g['page'], norm(g['text']))] = (s, g)
    # batch items give (page, text) and the candidate pairs of every sid
    item_of = {}
    for bf in sorted((LOC / 'step3_batches_slm').glob('lo_slm_*.json')):
        for it in json.load(open(bf, encoding='utf-8')):
            item_of[(bf.stem.split('_', 1)[1], it['sid'])] = it
    pred = collections.defaultdict(set)
    for kf in sorted(Path(results).glob('kq_*.json')):
        bid = kf.stem.split('_', 1)[1]
        for r in json.load(open(kf, encoding='utf-8')):
            it = item_of.get((bid, r['sid']))
            if not it or r['rel'] == 'NONE' or r['confidence'] not in keep:
                continue
            k = (it['page'], norm(it['text']))
            if k in gold:
                pred[k].add((r['src'], r['rel'], r['dst']))
    pairs_of = collections.defaultdict(set)
    for it in item_of.values():
        pairs_of[(it['page'], norm(it['text']))] |= {frozenset((p['a'], p['b'])) for p in it['pairs']}
    C = collections.defaultdict(lambda: collections.Counter())
    for k, (s, g) in gold.items():
        gset = {(e['src'], e['rel'], e['dst']) for e in g.get('edges', []) if e['rel'] in RELS}
        p = pred.get(k, set())
        for rel in RELS + ('ALL',):
            gs = {e for e in gset if rel in ('ALL', e[1])}
            ps = {e for e in p if rel in ('ALL', e[1])}
            c = C[(s, rel)]
            c['tp'] += len(gs & ps); c['fp'] += len(ps - gs); c['fn_do_phu'] += len(gs - ps)
            c['gold_trong_cap'] += sum(1 for e in gs if frozenset((e[0], e[2])) in pairs_of.get(k, ()))
            c['gold'] += len(gs)
    out = {}
    for (s, rel), c in sorted(C.items()):
        P = c['tp'] / (c['tp'] + c['fp']) if c['tp'] + c['fp'] else None
        Rx = c['tp'] / c['gold_trong_cap'] if c['gold_trong_cap'] else None
        Rd = c['tp'] / c['gold'] if c['gold'] else None
        f1 = lambda p, r: 2 * p * r / (p + r) if p and r else None
        out.setdefault(s, {})[rel] = dict(c, P=P, recall_trich_xuat=Rx, recall_do_phu=Rd, F1_trich_xuat=f1(P, Rx), F1_do_phu=f1(P, Rd))
    meta = json.loads((Path(results) / 'run_meta.json').read_text()) if (Path(results) / 'run_meta.json').exists() else {}
    REPORT.mkdir(parents=True, exist_ok=True)
    t = dt.datetime.now().strftime('%Y%m%d_%H%M')
    f = REPORT / f'{t}_{re.sub(r"[^A-Za-z0-9]+", "_", meta.get("model", "slm"))}.json'
    f.write_text(json.dumps({'_meta': {**meta, 'split': split, 'min_conf': min_conf, 'results': str(results)}, 'scores': out},
                            ensure_ascii=False, indent=1), encoding='utf-8')
    fm = lambda x: '–' if x is None else f'{x:.3f}'
    for s, rels in out.items():
        a = rels['ALL']
        print(f'{s:6} P {fm(a["P"])}  R_trich_xuat {fm(a["recall_trich_xuat"])}  R_do_phu {fm(a["recall_do_phu"])}  (tp {a["tp"]} fp {a["fp"]} gold {a["gold"]})')
    print('→', f)


def check(model, base):
    """endpoint reachable, model pulled, one tiny JSON call answers (run before a measurement)"""
    root = base.rstrip('/').removesuffix('/v1')
    tags = json.loads(urllib.request.urlopen(root + '/api/tags', timeout=20).read())
    have = [m['name'] for m in tags.get('models', [])]
    print('models on the GPU machine:', have)
    if not any(h == model or h.startswith(model + ':') for h in have):
        sys.exit(f'{model} is not pulled – on the GPU machine: ollama pull {model}')
    t0 = time.time()
    raw = chat(base, model, 'Answer with JSON only.', '{"say": "ok"} – return {"results": []}', timeout=300)
    print(f'test call ok in {time.time() - t0:.1f} s:', raw[:80])


def model_dir(model):
    return LOC / 'step3_results_slm' / re.sub(r'[^A-Za-z0-9.]+', '_', model)


def compare(split, rels):
    """latest score file of every model → one table (ALL + each relation) for the chosen split"""
    latest = {}
    for f in sorted(REPORT.glob('*.json')):
        d = json.loads(f.read_text(encoding='utf-8'))
        if d['_meta'].get('split') in (split, 'gold') and split in d['scores']:
            latest[d['_meta'].get('model', f.stem)] = d['scores'][split]
    if not latest:
        sys.exit(f'no score file for split {split} in {REPORT} – run score first')
    fm = lambda x: '   –  ' if x is None else f'{x:6.3f}'
    for rel in ('ALL',) + (RELS if rels else ()):
        print(f'\n[{split}] {rel}')
        print(f'{"model":32} {"P":>6} {"R_tx":>6} {"R_dp":>6} {"F1_tx":>6}  tp/fp/gold')
        for m, sc in sorted(latest.items(), key=lambda kv: -((kv[1].get(rel) or {}).get('F1_trich_xuat') or 0)):
            r = sc.get(rel)
            if r:
                print(f'{m[:32]:32} {fm(r["P"])} {fm(r["recall_trich_xuat"])} {fm(r["recall_do_phu"])} {fm(r["F1_trich_xuat"])}  '
                      f'{r["tp"]}/{r["fp"]}/{r["gold"]}')


def main():
    ap = argparse.ArgumentParser(description='step 3 with a small language model (≤ 9B) – same batches / results as the agents')
    sp = ap.add_subparsers(dest='cmd', required=True)
    a = sp.add_parser('prepare'); a.add_argument('--split', default='gold', choices=('dev', 'test', 'test2', 'gold'))
    a.add_argument('--per-batch', type=int, default=25)
    a.add_argument('--candidates', default='candidates_v2.jsonl', help='candidate file in data/intl/loc (default the current v2)')
    b = sp.add_parser('run'); b.add_argument('--batches', default=str(LOC / 'step3_batches_slm'))
    b.add_argument('--out', help='default step3_results_slm/<model> (one folder per model, so models never overwrite each other)')
    b.add_argument('--model', default=os.environ.get('SLM_MODEL', 'qwen3:8b'))
    b.add_argument('--base-url', default=os.environ.get('LLM_BASE_URL', 'http://127.0.0.1:11435/v1'))
    b.add_argument('--limit', type=int)
    c = sp.add_parser('score'); c.add_argument('--results', help='results folder (or give --model)')
    c.add_argument('--model', default=os.environ.get('SLM_MODEL', 'qwen3:8b'))
    c.add_argument('--split', default='gold', choices=('dev', 'test', 'test2', 'gold'))
    c.add_argument('--min-conf', default='medium', choices=('medium', 'high'))
    m = sp.add_parser('compare'); m.add_argument('--split', default='test2', choices=('dev', 'test', 'test2'))
    m.add_argument('--per-relation', action='store_true')
    k = sp.add_parser('check'); k.add_argument('--model', default=os.environ.get('SLM_MODEL', 'qwen3:8b'))
    k.add_argument('--base-url', default=os.environ.get('LLM_BASE_URL', 'http://127.0.0.1:11435/v1'))
    x = ap.parse_args()
    if x.cmd == 'compare':
        compare(x.split, x.per_relation)
    elif x.cmd == 'check':
        check(x.model, x.base_url)
    elif x.cmd == 'prepare':
        prepare(x.split, x.per_batch, x.candidates)
    elif x.cmd == 'run':
        run(Path(x.batches), Path(x.out) if x.out else model_dir(x.model), x.model, x.base_url, x.limit)
    else:
        score(x.results or str(model_dir(x.model)), x.split, x.min_conf)


if __name__ == '__main__':
    main()
