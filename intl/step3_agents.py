"""Step 3 (as src/llm_edges.py for Nhạc Việt): sentences the step-2 patterns did not catch, read by agents (intl/AGENT_PROMPT.md).

prepare: candidates.jsonl minus gold sentences (data/intl/gold, key page + text – they must not leak into extraction) minus sentences
         where step 2 already produced an edge (key page + text) → data/intl/<loc|raw>/step3_batches/lo_XX.json (75 sentences each).
         Existing batches / results are never deleted: a later full run writes lo_rK_XX, a delta run lo_dNN.
collect: data/intl/<loc|raw>/step3_results/kq_<id>.json paired with step3_batches/lo_<id>.json (sid + pair checked)
         (one object per pair) → step3_edges.jsonl (step-edge layout; confidence low
         dropped; LABEL_DISPUTE member → band; second-pass review decisions applied; evidence text kept in provenance so
         intl/eval_run.py can match gold sentences)

Run: python3 intl/step3_agents.py prepare|collect [--khong-loc] [--delta]
     --delta (after a corpus rebuild): only pairs never read before (key page + text + pair) → new batches lo_dNN, results kq_dNN
     prepare: step 2 removes only the PAIRS it caught (the sentence still goes to the agents with its other pairs);
              --step2-whole-sentence = old rule (drop the whole sentence); --candidates FILE, --corpus DIR, --out-dir DIR (a new dir;
              batch names stay unique against step3_batches; move them there before collect)
     collect: second-pass review per (page, sentence) evidence; --review-edge-level = old rule; --out FILE (default step3_edges.jsonl)
     --reread-new-rels (prepare): relation-aware 'already read' (read_pairs_rel: a batch was read for the relation generations its
              hints / decisions show, or its items' prompt_rels) → pairs read before a relation existed whose hint names it are queued
              again with reread_for (+ --delta: never-read pairs too). --step2-suffix _v2 reads step2_edges_v2.jsonl. New batch items
              carry prompt_rels.
     collect --postprocess (QA fix 1): raw output → <out stem>_collect.jsonl, then intl/step3_postprocess.py → --out (reproduces the
              hand-made step3_edges_v3b / v3c by rule; see that file).
     collect: a reread_for pair keeps only those relations from its re-read; --performer-guard (OPT-IN since QA fix 1, default
              off until it passes a 20-sample gate) drops WROTE_FOR / PRODUCED when
              the sentence shows src performing on the same work (step2_patterns.writer_performs: featuring src, src's record
              featuring dst, duet with src, src wrote and sang, src appeared on dst's record, joint record); dropped rows go to
              <out stem>_performer_guard.json
     --reread-new-entities (GĐ 31, opt-in): prepare --delta --reread-new-entities [--selected FILE] [--per-batch 65] [--out-dir DIR]
              re-reads the approved evidences (delta_gap.resolve_selected: the sentence gained a linked entity x after the pair's latest
              reading) with ALL current candidate pairs of the sentence → data/intl/loc/step3_batches_reread/lo_rrNN.json;
              collect --reread-new-entities [--base FILE] [--out FILE] [--postprocess] [--results-dir DIR] collects
              step3_results_reread/kq_rrNN.json and writes base with every answered (pair, sentence) verdict REPLACED by the re-read
              (default base step3_edges_core1_full2_collab_pr2.jsonl, out <base stem>_rr.jsonl; base and old results untouched)
"""
import collections
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / 'data' / 'intl'
RELS = {'INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO', 'WROTE_FOR', 'FOUNDED_LABEL'}   # + WROTE_FOR / FOUNDED_LABEL 17/12
# kind BUSINESS (build_corpus 17/12: business / ventures / record-label sections): only these two relations are read / kept
BUSINESS_RELS = {'FOUNDED_LABEL', 'LABEL_DISPUTE'}


def batch_id(f):
    """lo_07.json / kq_07.json → '07'; lo_d03 → 'd03'; lo_r2_05 → 'r2_05' (a result belongs to the batch with the same id)"""
    return f.stem.split('_', 1)[1]


def pairs_of(r):
    return {frozenset((p['a'], p['b'])) for p in r['pairs']}


def sent_text(p, sents):
    """(page, text) of a provenance entry: its own text, else the sentence at its sid in the CURRENT corpus only when the page agrees
    (sids are line numbers and drift when the corpus is rebuilt)"""
    if p.get('text'):
        return p.get('page'), p['text']
    i = p.get('sid')
    if isinstance(i, int) and 0 <= i < len(sents) and sents[i]['page'] == p.get('page'):
        return p.get('page'), sents[i]['text']
    return None


def read_pairs(B):
    """(page, text, {a, b}) of every pair already read (any batch with a result) – stable across corpus rebuilds."""
    done = set()
    for kf in (B / 'step3_results').glob('kq_*.json'):
        lf = B / 'step3_batches' / f'lo_{batch_id(kf)}.json'
        if lf.exists():
            for r in json.load(open(lf, encoding='utf-8')):
                done |= {(r['page'], r['text'], frozenset((p['a'], p['b']))) for p in r['pairs']}
    return done


# Relations were added to the reader prompt over time; a pair read before a relation existed was never judged for it. Generations in
# order of addition (append a new tuple when AGENT_PROMPT.md gets a new relation). New batches record the prompt's relation set in
# every item ('prompt_rels'); for older batches it is inferred: the newest generation any hint of the batch or any decision of its
# result belongs to, plus every earlier generation (round-1 lo_01–60: hints and decisions only of the first four → read for those).
REL_GENERATIONS = [('INSPIRED_BY', 'PRODUCED', 'LABEL_DISPUTE', 'LEFT_GROUP_SOLO'), ('WROTE_FOR', 'FOUNDED_LABEL')]


def batch_rels(batch, result):
    explicit = {h for r in batch for h in r.get('prompt_rels') or []}
    if explicit:
        return explicit
    used = {h for r in batch for p in r['pairs'] for h in p.get('hint') or []} | {k.get('rel') for k in result}
    gen = max([i for i, g in enumerate(REL_GENERATIONS) if used & set(g)] or [0])
    return {h for g in REL_GENERATIONS[:gen + 1] for h in g}


def read_pairs_rel(B):
    """(page, text, {a, b}) → relations the pair was read FOR (union over the batches that read it): relation-aware 'already read'.
    A pair re-read for some relations only (reread_for) counts as read for those."""
    done = collections.defaultdict(set)
    for kf in (B / 'step3_results').glob('kq_*.json'):
        lf = B / 'step3_batches' / f'lo_{batch_id(kf)}.json'
        if lf.exists():
            batch = json.load(open(lf, encoding='utf-8'))
            rels = batch_rels(batch, json.load(open(kf, encoding='utf-8')))
            for r in batch:
                for p in r['pairs']:
                    done[(r['page'], r['text'], frozenset((p['a'], p['b'])))] |= set(p.get('reread_for') or rels)
    return done


def step2_caught(B, sents, per_pair=True, suffix=''):
    """what step 2 already caught, from step2_edges provenance: (page, text, {src, dst}) per pair (default), or (page, text) per
    sentence (per_pair=False, the old rule that dropped the whole sentence – web_check_trich_sot 17/12: 258 sentences / 749 pairs
    were never read because step 2 caught ONE other pair in them)"""
    done, n_drift = set(), 0
    for l in open(B / f'step2_edges{suffix}.jsonl', encoding='utf-8'):
        e = json.loads(l)
        for p in e.get('provenance') or []:
            k = sent_text(p, sents)
            if k:
                done.add((*k, frozenset((e['src'], e['dst']))) if per_pair else k)
            else:
                n_drift += 1
    return done, n_drift


def prepare(B, delta=False, per_pair=True, cand=None, out=None, corpus=None, reread=False, step2_suffix='', d_start=None):
    """reread=True (--reread-new-rels): relation-aware selection – a pair already read is queued again when its hint names a relation
    it was never read for (round 1 read before WROTE_FOR / FOUNDED_LABEL existed); the hint is cut to those relations and the pair
    carries reread_for (collect keeps only those relations from the re-read, the earlier decision stands for the others). Without
    --delta only such re-reads are written; with --delta never-read pairs are added as well."""
    gold = set()
    if not delta and not reread:   # first run kept gold sentences apart (read later as lo_60); delta runs read them like any other sentence
        for f in (D / 'gold').glob('*_todo.json'):
            gold |= {(x['page'], x['text']) for x in json.load(open(f, encoding='utf-8'))}
    sents = [json.loads(l) for l in open(Path(corpus or B / 'corpus') / 'sentences.jsonl', encoding='utf-8')]
    done, n_drift = step2_caught(B, sents, per_pair, step2_suffix)
    seen = read_pairs(B) if delta and not reread else set()
    seen_rel = read_pairs_rel(B) if reread else {}
    rows = [json.loads(l) for l in open(cand or B / 'candidates.jsonl', encoding='utf-8')]
    keep, n = [], collections.Counter()
    for r in rows:
        if (r['page'], r['text']) in gold:
            continue
        if not per_pair and (r['page'], r['text']) in done:
            continue
        ps = []
        for p in r['pairs']:
            k = (r['page'], r['text'], frozenset((p['a'], p['b'])))
            if r.get('kind') == 'BUSINESS':   # filter_candidates already restricts the hints; older candidate files are cut here
                p = {**p, 'hint': [h for h in p.get('hint') or [] if h in BUSINESS_RELS]}
                if not p['hint']:
                    n['business_bo_goi_y_khac'] += 1; continue
            if per_pair and k in done:
                n['cap_buoc2_da_bat'] += 1
            elif reread:
                was = seen_rel.get(k)
                new = sorted(set(p.get('hint') or []) - (was or set()))
                if was is None:
                    if delta:
                        ps.append(p); n['cap_chua_doc'] += 1
                    else:
                        n['cap_chua_doc_bo_qua'] += 1
                elif new:
                    ps.append({**p, 'hint': new, 'reread_for': new, 'read_before_for': sorted(was)})
                    n['cap_doc_lai'] += 1
                    for h in new:
                        n['cap_doc_lai:' + h] += 1
                else:
                    n['cap_da_doc'] += 1
            elif k in seen:
                n['cap_da_doc'] += 1
            else:
                ps.append(p)
        r['pairs'] = ps
        if r['pairs']:
            keep.append({**r, 'prompt_rels': sorted(RELS)})
    std = B / 'step3_batches'
    outd = Path(out) if out else std
    outd.mkdir(parents=True, exist_ok=True)
    # existing batches / results are never deleted (lo_60 = gold sentences, lo_dNN = deltas, their kq_* results): a new full run gets
    # a new prefix lo_rK_XX so collect never pairs an old result with a new batch of the same name. Numbers are taken over the standard
    # dir AND --out dir, so a delta written elsewhere can later be moved into step3_batches without a name clash.
    old = list(std.glob('lo_*.json')) + (list(outd.glob('lo_*.json')) if outd != std else [])
    if delta or reread:
        k0 = 1 + max([int(m.group(1)) for f in old for m in [re.fullmatch(r'lo_d(\d+)', f.stem)] if m] or [0])
        k0 = max(k0, d_start or 0)   # --d-start N: skip numbers used by batches kept elsewhere (tmp/reread lo_d81–d86)
        name = lambda i: f'lo_d{k0 + i:02d}.json'
    elif not old:
        name = lambda i: f'lo_{i + 1:02d}.json'
    else:
        run = 1 + max([int(m.group(1)) for f in old for m in [re.fullmatch(r'lo_r(\d+)_\d+', f.stem)] if m] or [1])
        name = lambda i: f'lo_r{run}_{i + 1:02d}.json'
    for i in range(0, len(keep), 75):
        f = outd / name(i // 75)
        assert not f.exists(), f   # never overwrite a batch
        f.write_text(json.dumps(keep[i:i + 75], ensure_ascii=False, indent=0), encoding='utf-8')
    by_rel = {rel: (len({(r['page'], r['text']) for r in keep if any(rel in p['hint'] for p in r['pairs'])}),
                    sum(rel in p['hint'] for r in keep for p in r['pairs'])) for rel in sorted({h for r in keep for p in r['pairs'] for h in p['hint']})}
    print('theo gợi ý (câu, cặp):', by_rel)
    print('mục ứng viên', len(rows), '| đã đọc (cặp)', len(seen) or len(seen_rel), dict(n), '| còn', len({(r['page'], r['text']) for r in keep}), 'câu,',
          len(keep), 'mục,', sum(len(r['pairs']) for r in keep), 'cặp,', -(-len(keep) // 75), 'lô →', (outd / name(0)) if keep else '-',
          '| provenance step2 lệch sid (bỏ qua)', n_drift)


# ---- --reread-new-entities (GĐ 31): re-read old pairs whose sentence gained a linked entity after they were read ------------------
# prepare --delta --reread-new-entities: the approved selection (delta_gap.resolve_selected) → one item per sentence carrying ALL current
# candidate pairs of the sentence (core1b candidate files: the old pair a–b AND the pairs with the new entity x), so the reader can move
# the relation (Adele–Taylor Swift and Adele–Max Martin together) → data/intl/loc/step3_batches_reread/lo_rrNN.json (same layout as
# every batch + 'reread_new_entities' on the item). collect --reread-new-entities --base FILE: collects step3_results_reread/kq_rrNN.json
# through a symlink stage (corpus_core_v1, core1b step1, the reread dirs) and REPLACES, for every (pair, sentence) the reader answered,
# the old step-3 verdicts of the base file (relations of the item's prompt_rels only) by the re-read ones. Old batches / results and
# the base file are never written.
RR_BATCHES = D / 'loc' / 'step3_batches_reread'
RR_RESULTS = D / 'loc' / 'step3_results_reread'
RR_STAGE = D / 'loc' / 'stage_reread'
RR_PER_BATCH = 65


def prepare_reread_new_entities(B, out=None, sel_file=None, version=None, per_batch=RR_PER_BATCH):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import delta_gap as DG
    sel, miss, qname = DG.resolve_selected(sel_file or DG.SELECTED, version or DG.V)
    assert not miss, f'{len(miss)} approved evidences are not gap evidences of the graph: {miss[:3]}'
    cand = collections.defaultdict(list)   # (page, text) → candidate rows (split items included), file order
    for f in DG.CAND_FILES:
        for l in open(Path(DG.B) / 'core1b' / f, encoding='utf-8'):
            r = json.loads(l)
            cand[(r['page'], r['text'])].append(r)
    old_items = {}   # (lo, page, text) → old batch items (the pair's latest reading)
    for d in DG.BATCH_DIRS:
        for lf in (Path(DG.B) / d).glob('lo_*.json'):
            for r in json.load(open(lf, encoding='utf-8')):
                old_items.setdefault((batch_id(lf), r['page'], r['text']), []).append(r)
    by_sent, n = {}, collections.Counter()
    for s in sel:
        p, e = s['prov'], s['edge']
        a, b = (x[3:] if x.startswith('en:') else x for x in (e['src'], e['dst']))
        k = (p['page'], p['text'])
        x = by_sent.setdefault(k, {'old_pairs': [], 'new': set(), 'ly_do': set(), 'old_lo': set(), 'edges': []})
        x['old_pairs'].append(sorted((a, b))); x['new'] |= set(s['new']); x['ly_do'] |= set(s['ly_do']); x['old_lo'].add(s['lo'])
        x['edges'].append(f"{qname.get(a, a)} {e['rel']} {qname.get(b, b)}")
    items = []
    for k, x in by_sent.items():
        rows = cand.get(k) or []
        if not rows:
            n['cau_khong_con_ung_vien'] += 1
        olds = [r for lo in sorted(x['old_lo']) for r in old_items.get((lo, *k), [])]
        if not rows and not olds:
            raise SystemExit(f'no candidate row nor old item for {k}')
        base = dict((rows or olds)[0])
        base.pop('item', None)
        pairs, idx = [], {}

        def add(pp, src):
            pk = frozenset((pp['a'], pp['b']))
            hint = [h for h in pp.get('hint') or [] if h in RELS]
            if base.get('kind') == 'BUSINESS':
                hint = [h for h in hint if h in BUSINESS_RELS]
            if pk in idx:
                q_ = pairs[idx[pk]]
                q_['hint'] = sorted(set(q_['hint']) | set(hint)); return
            idx[pk] = len(pairs)
            pairs.append({kk: vv for kk, vv in pp.items() if kk not in ('hint', 'kw_family', 'recall_check', 'reread_for', 'read_before_for')}
                         | {'hint': hint})
            n['cap:' + src] += 1
        for r in rows:
            for pp in r['pairs']:
                add(pp, 'ung_vien')
        for op in x['old_pairs']:   # the old pair must be there even if no current candidate file holds it
            if frozenset(op) not in idx:
                for lo in sorted(x['old_lo']):
                    for r in old_items.get((lo, *k), []):
                        for pp in r['pairs']:
                            if frozenset((pp['a'], pp['b'])) == frozenset(op):
                                add(pp, 'cap_cu_tu_lo_cu')
            if frozenset(op) not in idx:
                n['cap_cu_khong_tim_thay'] += 1
        for nx in x['new']:
            if not any(nx in pk and pk & set(sum(x['old_pairs'], [])) for pk in idx):
                n['thuc_the_moi_khong_co_cap_voi_a_b'] += 1
        for pp in pairs:
            pp['reread_old_pair'] = sorted((pp['a'], pp['b'])) in x['old_pairs']
        items.append({**base, 'pairs': pairs, 'prompt_rels': sorted(RELS),
                      'reread_new_entities': {'new': sorted(x['new']), 'new_names': [qname.get(z, z) for z in sorted(x['new'])],
                                              'old_pairs': x['old_pairs'], 'old_lo': sorted(x['old_lo']), 'ly_do': sorted(x['ly_do']),
                                              'old_edges': x['edges']}})
    items.sort(key=lambda r: (r['page'], r['sid']))
    outd = Path(out) if out else RR_BATCHES
    outd.mkdir(parents=True, exist_ok=True)
    # batches of about per_batch selected EVIDENCES (old pairs) each, a sentence never split, sizes balanced
    tot = sum(len(r['reread_new_entities']['old_pairs']) for r in items)
    nb = max(1, -(-tot // per_batch))
    chunks, cum = [[] for _ in range(nb)], 0
    for r in items:
        chunks[min(nb - 1, cum * nb // tot)].append(r)
        cum += len(r['reread_new_entities']['old_pairs'])
    written = []
    for i, ch in enumerate(c for c in chunks if c):
        f = outd / f'lo_rr{i + 1:02d}.json'
        assert not f.exists(), f   # never overwrite a batch
        f.write_text(json.dumps(ch, ensure_ascii=False, indent=0), encoding='utf-8')
        written.append(f)
    print('đọc lại theo thực thể mới: bằng chứng', len(sel), '| cạnh', len({(s['edge']['src'], s['edge']['rel'], s['edge']['dst']) for s in sel}),
          '| câu', len(items), '| cặp', sum(len(r['pairs']) for r in items), dict(n), '|', len(written), 'lô →', [str(f) for f in written])
    return written


def _stage_reread(B, results=None):
    """symlink view in the fixed collect layout (corpus/, step1_edges.jsonl, step3_batches/, step3_results/) over the reread dirs;
    results = another result dir (e.g. pr_normalise output); the link is re-pointed when it differs"""
    RR_STAGE.mkdir(parents=True, exist_ok=True)
    for name, tgt in (('corpus', D / 'loc' / 'corpus_core_v1'), ('step1_edges.jsonl', D / 'loc' / 'core1b' / 'step1_edges.jsonl'),
                      ('step3_batches', RR_BATCHES), ('step3_results', Path(results).resolve() if results else RR_RESULTS)):
        l = RR_STAGE / name
        if l.is_symlink() and Path(os.readlink(l)) != tgt:
            l.unlink()
        if not l.exists() and not l.is_symlink():
            l.symlink_to(tgt)
    return RR_STAGE


def merge_reread(base, rr, out, stage=RR_STAGE):
    """base step-3 file + re-read edges → out. For each (page, text, {a, b}) the reader answered in a lo_rr batch (any row, NONE
    included) the base evidence of that sentence on edges between a and b (either direction; a LABEL_DISPUTE moved from a member to its
    band counts as the member's) whose relation is in the item's prompt_rels is removed (edge dropped when no evidence is left), then the
    re-read edges are added (evidence appended to an existing edge with the same src / rel / dst)."""
    groups_of = collections.defaultdict(set)
    for l in open(stage / 'step1_edges.jsonl', encoding='utf-8'):
        e = json.loads(l)
        if e['rel'] == 'MEMBER_OF':
            groups_of[e['src']].add(e['dst'])
    answered, n = {}, collections.Counter()   # (page, text, {a, b}) → prompt_rels
    for kf in sorted((stage / 'step3_results').glob('kq_rr*.json')):
        lf = stage / 'step3_batches' / f'lo_{batch_id(kf)}.json'
        batch = json.load(open(lf, encoding='utf-8'))
        by_sid = {r['sid']: r for r in batch}
        got = {(k.get('sid'), frozenset((k.get('a'), k.get('b')))) for k in json.load(open(kf, encoding='utf-8'))}
        for r in batch:
            for p in r['pairs']:
                pk = frozenset((p['a'], p['b']))
                if (r['sid'], pk) in got:
                    answered[(r['page'], r['text'], pk)] = set(r.get('prompt_rels') or RELS)
                else:
                    n['cap_khong_co_tra_loi_giu_cu'] += 1
        n['lo_da_doc'] += 1
    def hit(e, p):
        k = (p.get('page'), p.get('text'))
        for pk in ({e['src'], e['dst']},) + tuple({m, e['dst']} for m in groups_of if e['rel'] == 'LABEL_DISPUTE' and e['src'] in groups_of[m]):
            rels = answered.get((*k, frozenset(pk)))
            if rels and e['rel'] in rels:
                return True
        return False
    edges, idx = [], {}
    for l in open(base, encoding='utf-8'):
        e = json.loads(l)
        keep = [p for p in e['provenance'] if not hit(e, p)]
        if len(keep) < len(e['provenance']):
            n['bang_chung_cu_bi_thay:' + e['rel']] += len(e['provenance']) - len(keep)
            if not keep:
                n['canh_cu_het_bang_chung:' + e['rel']] += 1; continue
            e['provenance'] = keep
        idx[(e['src'], e['rel'], e['dst'])] = len(edges); edges.append(e)
    for l in open(rr, encoding='utf-8'):
        e = json.loads(l)
        key = (e['src'], e['rel'], e['dst'])
        if key in idx:
            x = edges[idx[key]]
            have = {(p.get('page'), p.get('text')) for p in x['provenance']}
            add = [p for p in e['provenance'] if (p.get('page'), p.get('text')) not in have]
            x['provenance'] += add
            n['doc_lai_them_bang_chung:' + e['rel']] += len(add)
        else:
            idx[key] = len(edges); edges.append(e)
            n['doc_lai_canh_moi:' + e['rel']] += 1
    with open(out, 'w', encoding='utf-8') as fo:
        for e in edges:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    print('gộp đọc lại:', dict(sorted(n.items())), '| cặp đã trả lời', len(answered), '| cạnh', len(edges), '→', out)


def review_sentences(B, R):
    """key src|rel|dst → (page qid, sentence text) the second-pass reviewer judged: review_step3.json (items with i, page_title, text)
    joined with review_step3_result.json (i → decision, same order as the keys file); a key whose decision / reason differs from the
    result row (later manual overrides, e.g. verify_3) gets no sentence → applied to the whole edge"""
    V = ROOT / 'reports' / 'intl' / 'verify'
    try:
        items = {x['i']: x for x in json.load(open(V / 'review_step3.json', encoding='utf-8'))}
        res = json.load(open(V / 'review_step3_result.json', encoding='utf-8'))
    except FileNotFoundError:
        return {}
    qid = {a['title']: a['qid'] for a in json.load(open(B / 'corpus' / 'artists.json', encoding='utf-8'))}
    out = {}
    for r, (key, v) in zip(res, R.items()):
        it = items.get(r['i'])
        if it and r.get('quyet_dinh') == v.get('quyet_dinh') and r.get('ly_do') == v.get('ly_do') and it.get('page_title') in qid:
            out[key] = (qid[it['page_title']], it['text'])
    return out


# capitalised words that may stand right before a bare surname without forming another person's name
_NOT_GIVEN = {'The', 'A', 'An', 'And', 'But', 'By', 'With', 'For', 'From', 'Featuring', 'Feat', 'In', 'On', 'Of', 'At', 'As', 'To',
              'When', 'While', 'After', 'Before', 'Both', 'Then', 'Mr', 'Mrs', 'Ms', 'Dr', 'Sir', 'Dame', 'Lord'}


def names_rx(names, text=None, others=()):
    """regex alternation of entity names: full name without disambiguator + a person's surname (≥ 4 letters).
    QA fix 1 (namesakes): with `text` / `others` the bare surname is used only when it is unique in the sentence – no other entity of
    the sentence (`others`: names of the sentence's other pair members) has that surname, and the text has no "<Given> <Surname>"
    other than this entity's own name ("Janet Jackson featuring …" must not count as Michael Jackson)."""
    alts = set()
    other_last = {re.sub(r'\s*\(.*\)$', '', o or '').strip().split()[-1] for o in others if (o or '').strip()}
    for nm in names:
        b = re.sub(r'\s*\(.*\)$', '', nm or '').strip()
        if len(b) >= 2:
            alts.add(re.escape(b))
            w = b.split()
            if len(w) >= 2 and len(w[-1]) >= 4 and w[-1][0].isupper():
                if text is not None:
                    if w[-1] in other_last:
                        continue
                    own = {x for n2 in names for x in re.sub(r'\s*\(.*\)$', '', n2 or '').split()}
                    pre = re.findall(r"([A-Z][\w.'-]*)\s+" + re.escape(w[-1]) + r'(?!\w)', text)
                    if any(g not in own and g not in _NOT_GIVEN for g in pre):
                        continue
                alts.add(re.escape(w[-1]))
    return '|'.join(r'(?<!\w)' + x + r'(?!\w)' for x in sorted(alts, key=len, reverse=True))


DISPUTE_SUBJECT = os.environ.get('S3_DISPUTE_SUBJECT', '1') != '0'
# leading adverbials stripped before reading the clause subject (as build_graph F21)
LEAD_RX = re.compile(r'(?i)^(?:(?:in|by|during|after|before|on|at|as|since|from|following|according to|while|when|although)\b[^,;]{0,90},\s*(?:\d{4},\s*)?'
                     r'|(?:however|also|additionally|later|eventually|subsequently|then|meanwhile|furthermore|moreover)\b,?\s*)+')


def dispute_subject_is_person(text, names, dst_names=()):
    """the clause that names the label (else the whole sentence) starts, after leading adverbials, with the person: a name form
    (parts may be written together or hyphenated: "Lu Han" ~ "Luhan"; surname of >= 4 letters) or he / she"""
    parts = [c for c in re.split(r';|(?<=[.!?])\s+', text) if c.strip()]
    dn = [re.sub(r'\s*\(.*\)$', '', x).strip() for x in dst_names if x]
    c = next((c for c in parts if any(x and x in c for x in dn)), text).strip()
    c0 = LEAD_RX.sub('', c)
    alts = set()
    for nm in names:
        b = re.sub(r'\s*\(.*\)$', '', nm or '').strip()
        if not b:
            continue
        w = b.split()
        alts.add(r'[\s-]?'.join(map(re.escape, w)))
        if len(w) >= 2 and len(w[-1]) >= 4:
            alts.add(re.escape(w[-1]))
    return any(re.match(r'(?i)(?:' + a + r")(?:'s?)?(?!\w)", c0) for a in alts) or bool(re.match(r'(?i)(?:he|she)\b', c0))


def collect(B, edge_level=False, out=None, performer_guard=False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from step2_patterns import writer_performs
    ename = {e['qid']: e['name'] for e in map(json.loads, open(B / 'corpus' / 'entities.jsonl', encoding='utf-8'))}
    groups_of = collections.defaultdict(set)
    for l in open(B / 'step1_edges.jsonl', encoding='utf-8'):
        e = json.loads(l)
        if e['rel'] == 'MEMBER_OF':
            groups_of[e['src']].add(e['dst'])
    gname = {e['qid']: e['name'] for e in map(json.loads, open(B / 'corpus' / 'entities.jsonl', encoding='utf-8')) if e['type'] == 'GROUP'}
    edges, seen, n = [], {}, collections.Counter()
    ex_guard = []
    for f in sorted((B / 'step3_results').glob('kq_*.json')):
        # a result belongs to the batch with the same id; sids are line numbers of the corpus that batch was made from → resolved
        # inside that batch only, and checked: the pair (a, b) must be a pair of that sentence
        lf = B / 'step3_batches' / f'lo_{batch_id(f)}.json'
        if not lf.exists():
            n['bo_kq_khong_co_lo:' + f.name] += 1; continue
        batch = json.load(open(lf, encoding='utf-8'))
        # a long sentence may be split into several items with the same sid (filter_candidates --split) → one row with all its pairs
        sents = {}
        for r in batch:
            x = sents.setdefault(r['sid'], {**r, 'pairs': []})
            x['pairs'] = x['pairs'] + r['pairs']
        for k in json.load(open(f, encoding='utf-8')):
            n['cap'] += 1
            if k.get('rel') not in RELS or not k.get('src') or not k.get('dst') or k['src'] == k['dst']:
                continue
            if k.get('confidence') == 'low':
                n['bo_low'] += 1; continue
            pair = frozenset((k.get('a') or k['src'], k.get('b') or k['dst']))
            s = sents.get(k.get('sid'))
            if not s or pair not in pairs_of(s):
                c = [r for r in batch if pair in pairs_of(r)]
                q = re.sub(r'\W+', ' ', (k.get('quote') or '')).strip().lower()[:60]
                if len(c) > 1 and q:
                    c = [r for r in c if q in re.sub(r'\W+', ' ', r['text']).lower()]
                if len(c) != 1:
                    n['bo_khong_khop_cau_trong_lo'] += 1; continue
                s = c[0]; n['sua_sid_theo_cap'] += 1
            pp = next((p for p in s['pairs'] if frozenset((p['a'], p['b'])) == pair), {})
            if pp.get('reread_for') and k['rel'] not in pp['reread_for']:
                # a re-read for the relations added after the first reading: the first decision stands for the other relations
                n['bo_doc_lai_quan_he_da_doc:' + k['rel']] += 1; continue
            if performer_guard and k['rel'] in ('WROTE_FOR', 'PRODUCED'):
                # audit_edges_s123f E3: src performs on the same work (featuring src, duet with src, src's record with dst as guest)
                T_ = s.get('text') or ''
                sent_names = {ename.get(x) or nm for p_ in s['pairs'] for x, nm in ((p_.get('a'), p_.get('name_a')), (p_.get('b'), p_.get('name_b')))
                              if x not in (k['src'], k['dst'])}
                S_ = names_rx([ename.get(k['src']), pp.get('name_a') if pp.get('a') == k['src'] else pp.get('name_b') if pp.get('b') == k['src'] else None]
                              + [ename.get(g) for g in groups_of.get(k['src'], ())], T_, sent_names | {ename.get(k['dst'])})
                D_ = names_rx([ename.get(k['dst']), pp.get('name_a') if pp.get('a') == k['dst'] else pp.get('name_b') if pp.get('b') == k['dst'] else None],
                              T_, sent_names | {ename.get(k['src'])})
                why = S_ and D_ and writer_performs(s.get('text') or '', S_, D_, r'\b(?:[Hh]is|[Hh]er|[Tt]heir|[Hh]e|[Ss]he|[Tt]hey)\b' if k['src'] == s.get('page') else None)
                if why:
                    n['bo_nguoi_viet_trinh_dien:' + k['rel'] + ':' + why] += 1
                    ex_guard.append({'src': ename.get(k['src']), 'rel': k['rel'], 'dst': ename.get(k['dst']), 'luat': why, 'page': s.get('page'),
                                     'sid': s.get('sid'), 'lo': batch_id(f), 'cau': s.get('text')})   # every drop (gate sample)
                    continue
            if s.get('kind') == 'BUSINESS' and k['rel'] not in BUSINESS_RELS:
                n['bo_business_quan_he_khac'] += 1; continue   # a BUSINESS sentence gives only FOUNDED_LABEL / LABEL_DISPUTE
            if k['rel'] == 'LABEL_DISPUTE':
                # a member named in a dispute of their band (Courtney Love / Hole – UMG, Jared Leto / Thirty Seconds to Mars – EMI) → the band
                g = [x for x in groups_of.get(k['src'], ()) if x == s.get('page') or gname.get(x, '#').split(' (')[0] in (s.get('text') or '')]
                if len(g) == 1 and DISPUTE_SUBJECT and s.get('page') == k['src'] and dispute_subject_is_person(
                        s.get('text') or '', [ename.get(k['src']), pp.get('name_a') if pp.get('a') == k['src'] else pp.get('name_b')],
                        [ename.get(k['dst']), pp.get('name_b') if pp.get('b') == k['dst'] else pp.get('name_a')]):
                    # gate_core1_step3 (Lu Han → SM): on the member's OWN page, a clause whose subject is that person ("Luhan filed a
                    # lawsuit against SM … and left Exo") is the person's dispute; the band name later in the sentence does not make it
                    # the band's. Off: S3_DISPUTE_SUBJECT=0
                    n['tranh_chap_giu_nguoi_chu_ngu'] += 1; g = []
                if len(g) == 1:
                    k = {**k, 'src': g[0]}; n['tranh_chap_thanh_vien_sang_nhom'] += 1
            if k['rel'] == 'PRODUCED' and k['dst'] in groups_of.get(k['src'], ()):
                n['bo_thanh_vien_san_xuat_nhom_minh'] += 1; continue
            if k['rel'] == 'WROTE_FOR' and k['dst'] in groups_of.get(k['src'], ()):   # a member writing for their own band (as step 1)
                n['bo_thanh_vien_viet_cho_nhom_minh'] += 1; continue
            key = (k['src'], k['rel'], k['dst'])
            prov = {'page': s.get('page'), 'sid': s['sid'], 'text': s.get('text'), 'lo': batch_id(f), 'quote': k.get('quote'),
                    'confidence': k.get('confidence')}
            if key in seen:
                if (prov['page'], prov['text']) not in {(p['page'], p['text']) for p in edges[seen[key]]['provenance']}:
                    edges[seen[key]]['provenance'].append(prov)
                continue
            seen[key] = len(edges)
            edges.append({'src': k['src'], 'rel': k['rel'], 'dst': k['dst'], 'directed': True, 'methods': ['agent:step3'],
                          'attrs': {'quote': k.get('quote'), 'detail': k.get('detail'), 'year': k.get('year'), 'confidence': k.get('confidence'),
                                    'section': s.get('section')}, 'provenance': [prov]})
    # second-pass review (reports/intl/verify/review_step3_keys.json, key src|rel|dst → giu / bo / dao_chieu). The reviewer judged ONE
    # sentence of the edge (review_step3.json) → by default a decision applies to that (page, sentence) evidence only: "bo" removes that
    # evidence and the edge goes only when no evidence is left; "dao_chieu" moves that evidence to the reversed edge. A key whose
    # sentence is unknown (manual verify_3 overrides) or not among the edge's evidence is applied to the whole edge as before.
    # edge_level=True restores the old rule (one decision for the whole edge).
    rv = ROOT / 'reports' / 'intl' / 'verify' / 'review_step3_keys.json'
    if rv.exists() and B.name == 'loc':
        R = json.load(open(rv, encoding='utf-8'))
        S = {} if edge_level else review_sentences(B, R)
        kept = []
        for e in edges:
            key = f"{e['src']}|{e['rel']}|{e['dst']}"
            d = R.get(key, {}).get('quyet_dinh')
            if not d:
                kept.append(e); continue
            sk = S.get(key)
            hit = [p for p in e['provenance'] if sk and (p.get('page'), p.get('text')) == sk]
            if not hit:   # whole edge (old rule)
                n['ra_lan_2_ca_canh' if not sk or edge_level else 'ra_lan_2_khong_khop_cau'] += 1
                if d == 'bo':
                    n['bo_ra_lan_2'] += 1; continue
                if d == 'dao_chieu':
                    e['src'], e['dst'] = e['dst'], e['src']
                e['attrs']['ra_lan_2'] = d
                kept.append(e); continue
            rest = [p for p in e['provenance'] if p not in hit]
            if d == 'giu':
                e['attrs']['ra_lan_2'] = d; kept.append(e); continue
            if d == 'dao_chieu':
                kept.append({**e, 'src': e['dst'], 'dst': e['src'], 'attrs': {**e['attrs'], 'ra_lan_2': d, 'quote': hit[0].get('quote')},
                             'provenance': hit})
            if rest:
                n['bo_mot_cau_giu_canh' if d == 'bo' else 'dao_mot_cau_giu_canh'] += 1
                e['provenance'] = rest
                e['attrs'] = {**e['attrs'], 'ra_lan_2': d + '_mot_cau', 'quote': rest[0].get('quote'), 'confidence': rest[0].get('confidence')}
                kept.append(e)
            elif d == 'bo':
                n['bo_ra_lan_2'] += 1
        # dao_chieu can turn an edge into the key of another one (A→B reversed while B→A was also read) → merge them
        edges, idx = [], {}
        for e in kept:
            key = (e['src'], e['rel'], e['dst'])
            if key in idx:
                x = edges[idx[key]]
                have = {(p.get('page'), p.get('text')) for p in x['provenance']}
                x['provenance'] += [p for p in e['provenance'] if (p.get('page'), p.get('text')) not in have]
                for kk, vv in e['attrs'].items():
                    if x['attrs'].get(kk) is None:
                        x['attrs'][kk] = vv
                n['gop_trung_sau_ra_lan_2'] += 1; continue
            idx[key] = len(edges); edges.append(e)
    with open(Path(out) if out else B / 'step3_edges.jsonl', 'w', encoding='utf-8') as fo:
        for e in edges:
            fo.write(json.dumps(e, ensure_ascii=False) + '\n')
    print(dict(n), '| cạnh', len(edges), dict(collections.Counter(e['rel'] for e in edges)))
    if ex_guard:
        gp = Path(out or B / 'step3_edges.jsonl')
        (gp.parent / (gp.stem + '_performer_guard.json')).write_text(json.dumps(ex_guard, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    B = D / ('raw' if '--khong-loc' in sys.argv else 'loc')
    arg = lambda k: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else None
    if sys.argv[1] == 'prepare' and '--reread-new-entities' in sys.argv:
        assert '--delta' in sys.argv, 'use: prepare --delta --reread-new-entities'
        prepare_reread_new_entities(B, out=arg('--out-dir'), sel_file=arg('--selected'), version=arg('--version'),
                                    per_batch=int(arg('--per-batch') or RR_PER_BATCH))
    elif sys.argv[1] == 'collect' and '--reread-new-entities' in sys.argv:
        # collect the kq_rr results (stage view), optionally post-process (no old review verdicts: a re-read replaces them), then merge
        # into --base with replacement → --out (default <base stem>_rr.jsonl). The base file is never written.
        base = Path(arg('--base') or D / 'loc' / 'step3_edges_core1_full2_collab_pr2.jsonl')
        out = Path(arg('--out') or base.with_name(base.stem + '_rr.jsonl'))
        assert out.resolve() != base.resolve(), 'out must differ from base'
        S = _stage_reread(B, arg('--results-dir'))
        raw = out.with_name(out.stem + '_collect.jsonl')
        collect(S, out=raw, performer_guard='--performer-guard' in sys.argv)
        rr = raw
        if '--postprocess' in sys.argv:
            import step3_postprocess as PP
            rr = out.with_name(out.stem + '_pp.jsonl')
            PP.run(raw, rr, int(arg('--hub-min') or 8), False, False, '--no-list-hub' not in sys.argv, '--no-notes' not in sys.argv, B=S,
                   g6_hub=False if '--no-g6-hub' in sys.argv else None)
        merge_reread(base, rr, out, S)
    elif sys.argv[1] == 'prepare':
        prepare(B, delta='--delta' in sys.argv, per_pair='--step2-whole-sentence' not in sys.argv, cand=arg('--candidates'),
                out=arg('--out-dir'), corpus=arg('--corpus'), reread='--reread-new-rels' in sys.argv,
                step2_suffix=arg('--step2-suffix') or '', d_start=int(arg('--d-start')) if arg('--d-start') else None)
    else:
        out = Path(arg('--out')) if arg('--out') else B / 'step3_edges.jsonl'
        if '--postprocess' in sys.argv:
            # QA fix 1: raw collect → <stem>_collect.jsonl, then intl/step3_postprocess.py (review per (page, sid), restore rule,
            # hub list sentences, note-derived relations) → --out. Pass-specific switches: --no-review / --no-restore / --no-list-hub
            # / --no-notes / --hub-min N go through.
            raw = out.with_name(out.stem + '_collect.jsonl')
            collect(B, edge_level='--review-edge-level' in sys.argv, out=raw, performer_guard='--performer-guard' in sys.argv)
            import step3_postprocess as PP
            PP.run(raw, out, int(arg('--hub-min') or 8), '--no-review' not in sys.argv, '--no-restore' not in sys.argv,
                   '--no-list-hub' not in sys.argv, '--no-notes' not in sys.argv, B=B,
                   g6_hub=False if '--no-g6-hub' in sys.argv else None)
        else:
            collect(B, edge_level='--review-edge-level' in sys.argv, out=out, performer_guard='--performer-guard' in sys.argv)
