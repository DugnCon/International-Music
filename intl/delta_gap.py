"""Usage: ~/miniconda3/bin/python3 intl/delta_gap.py  (measure only, no LLM; GĐ 30 task B). """
"""Task B: step-3 evidence whose sentence gained linked entities after the batch that last read the pair.

Library use (GĐ 31, step3_agents.py prepare --delta --reread-new-entities): gap_evidence() → one row per (edge, evidence) whose sentence
gained a person / group after the latest batch that read the pair; resolve_selected() maps the approved re-read list onto those rows.
Running this file as a script keeps the GĐ 30 measurement output (stats, delta_gap_hits.json, sample of 20)."""
from pathlib import Path
import json, glob, os, collections, csv, random, re, sys
B=str(Path(__file__).resolve().parents[1]) + '/data/intl/loc/'
V='intl_loc_core_pr2'
G=fstr(Path(__file__).resolve().parents[1]) + '/data/clean/{V}/'
BATCH_DIRS=('step3_batches','step3_batches_core1','step3_batches_pr','step3_batches_collab')
CAND_FILES=('candidates_core1.jsonl','candidates_collab.jsonl','candidates_core1_f16.jsonl','candidates_pr_reread.jsonl')


def load(version=V):
    """batch history per sentence, current entity set per sentence, node names / types of the graph `version`"""
    g=fstr(Path(__file__).resolve().parents[1]) + '/data/clean/{version}/'
    files={}
    for d in BATCH_DIRS:
        for f in glob.glob(B+d+'/lo_*.json'):
            files[os.path.basename(f)[3:-5]]=f
    order=sorted(files, key=lambda k:(os.path.getmtime(files[k]),k))
    rank={k:i for i,k in enumerate(order)}
    # per sentence: list of (rank, lo, pairs)
    sent=collections.defaultdict(list)
    for k in order:
        for it in json.load(open(files[k])):
            ps=[(p['a'],p['b']) for p in it['pairs']]
            sent[(it['page'],it['text'])].append((rank[k],k,ps))
    # current entity set per sentence: union of the current candidate files
    now=collections.defaultdict(set)
    for f in CAND_FILES:
        for l in open(B+'core1b/'+f):
            r=json.loads(l)
            for p in r['pairs']:
                now[(r['page'],r['text'])] |= {p['a'],p['b']}
    nodes={r['node_id']:r for r in csv.DictReader(open(g+f'nodes_{version}.csv'))}
    qtype={r['qid']:r['type'] for r in nodes.values() if r['qid']}
    qname={r['qid']:r['name'] for r in nodes.values() if r['qid']}
    return sent, now, qtype, qname, g


q=lambda nid: nid[3:] if nid.startswith('en:') else nid


def gap_evidence(version=V, stats=None):
    """one row per graph edge with step-3 evidence: (edge, [(provenance, new entity qids, latest batch id that read the pair)], n_ok)"""
    sent, now, qtype, qname, g = load(version)
    stats = collections.Counter() if stats is None else stats
    out = []
    for l in open(g+f'edges_{version}.jsonl'):
        e=json.loads(l)
        ev=[p for p in e['provenance'] if p.get('lo') and p.get('step')==3]
        if not ev: continue
        stats['canh_step3']+=1
        s,d=q(e['src']),q(e['dst']); pair={s,d}
        bad_ev=[]; n_ok=0
        for p in ev:
            key=(p['page'],p['text'])
            recs=sent.get(key)
            if not recs: stats['ev_khong_thay_lo']+=1; continue
            # latest batch in which THIS pair was read on this sentence
            rr=[r for r in recs if any(set(x)==pair for x in r[2])]
            if not rr: stats['ev_cap_khong_trong_lo']+=1; continue
            last=max(rr)[0]
            known=set().union(*[set(a for x in r[2] for a in x) for r in recs if r[0]<=last])
            cur=now.get(key,set())
            new={x for x in cur-known-pair if qtype.get(x) in ('NGUOI','NHOM_NHAC')}
            if new: bad_ev.append((p,sorted(new),max(rr)[1]))
            else: n_ok+=1
        out.append((e, bad_ev, n_ok))
    return out, qname


# ---- re-read selection (GĐ 30 proposal, approved 18/12; GĐ 31) -------------------------------------------------------------------
# The approved list reports/intl/verify/delta_gap_reread_selected.json (455 evidences / 449 edges; rule: x in a possessive / contributor
# chain with a / b, or x not just another item of the same list as a / b) is the selection of record: the script that labelled it was not
# kept, and a re-implementation of the list test did not reproduce it (GĐ 31), so the list is resolved, not re-derived.
SELECTED=str(Path(__file__).resolve().parents[1]) + '/reports/intl/verify/delta_gap_reread_selected.json'


def resolve_selected(path=SELECTED, version=V):
    """approved list (src / rel / dst names + text) → [{edge, prov, lo, new (qids), ly_do}] on gap_evidence(); also the keys not found
    (an entry that is no longer a gap evidence of `version`)"""
    rows, qname = gap_evidence(version)
    ev = {}
    for e, bad_ev, n_ok in rows:
        for p, new, lo in bad_ev:
            ev[(qname.get(q(e['src']), q(e['src'])), e['rel'], qname.get(q(e['dst']), q(e['dst'])), p['text'])] = (e, p, new, lo)
    sel, miss = [], []
    for x in json.load(open(path)):
        k = (x['src'], x['rel'], x['dst'], x['text'])
        if k not in ev:
            miss.append(k); continue
        e, p, new, lo = ev[k]
        sel.append({'edge': e, 'prov': p, 'lo': lo, 'new': new, 'ly_do': x.get('ly_do') or []})
    return sel, miss, qname


if __name__ == '__main__':
    stats=collections.Counter(); hits=[]
    rows, qname = gap_evidence(V, stats)
    for e, bad_ev, n_ok in rows:
        if bad_ev:
            s,d=q(e['src']),q(e['dst'])
            stats['canh_co_cau_them_thuc_the']+=1
            stats['rel:'+e['rel']]+=1
            if n_ok==0: stats['canh_moi_bang_chung_deu_them']+=1
            hits.append({'src':qname.get(s,s),'rel':e['rel'],'dst':qname.get(d,d),'n_ev':len([p for p in e['provenance'] if p.get('lo') and p.get('step')==3]),'n_ev_ok':n_ok,
                         'ev':[{'lo':lo,'page':qname.get(p['page'],p['page']),'text':p['text'],'new':[qname.get(x,x) for x in nw],'conf':p.get('confidence')} for p,nw,lo in bad_ev]})
    for k,v in sorted(stats.items()): print(k,v)
    json.dump(hits,open(str(Path(__file__).resolve().parents[1]) + '/reports/intl/verify/delta_gap_hits.json','w'),ensure_ascii=False,indent=0)
    only=[h for h in hits if h['n_ev_ok']==0]
    rnd=random.Random(20261218); S=rnd.sample(only,20)
    for i,h in enumerate(S,1):
        print(f"\n#{i} {h['src']} -{h['rel']}-> {h['dst']}  (ev {h['n_ev']})")
        for x in h['ev']: print(f"   [{x['lo']}/{x['conf']}] new={x['new']} | {x['text'][:330]}")
