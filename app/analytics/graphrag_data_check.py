import csv
import json
import os
import re
import sys
import collections as C


def main():
    ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.chdir(ROOT)
    SNA = json.load(open('app/data/sna.json'))
    VV = SNA['phien_ban']
    D = f'data/clean/{VV}'
    N = {r['node_id']: r for r in csv.DictReader(open(f'{D}/nodes_{VV}.csv'))}
    E = [json.loads(l) for l in open(f'{D}/edges_{VV}.jsonl')]
    BC = json.load(open('app/data/bao_cao_cong_dong.json'))
    CD = {k: v['cong_dong'] for k, v in SNA['node'].items()}
    REL_VI = {'SANG_TAC': 'sáng tác cho', 'SONG_CA': 'song ca', 'THAY_TRO': 'thầy–trò/HLV–thí sinh', 'HOP_TAC': 'hợp tác', 'THANH_VIEN': 'thành viên nhóm', 'NGUOI_THAN': 'người thân', 'TRUC_THUOC': 'trực thuộc'}
    err, ok = ([], 0)

    def chk(cond, msg):
        nonlocal ok
        if cond:
            ok += 1
        else:
            err.append(msg)

    def nm(i):
        return N[i]['name']

    def has(line, s):
        return re.search('(?<![\\d.,])' + re.escape(s), line) is not None

    def split_items(line, sep):
        body = line.split(': ', 1)[-1].rstrip('.')
        return [x.strip() for x in body.split(sep) if x.strip()]
    sys.path.insert(0, 'analysis')
    sys.path.insert(0, 'src')
    _argv = sys.argv
    sys.argv = [sys.argv[0], VV]
    import sna_v17 as S
    import networkx as nx
    sys.argv = _argv
    G = S.build('nguoi')
    PR = nx.pagerank(G, weight='weight', alpha=0.85)
    RANK = {k: i + 1 for i, k in enumerate(sorted(PR, key=lambda x: -PR[x]))}
    REL_ALL_IN = C.Counter((e['rel'] for e in E if CD.get(e['src']) is not None and CD.get(e['src']) == CD.get(e['dst'])))
    TOTAL_IN = sum(REL_ALL_IN.values())
    NAME2ID = C.defaultdict(set)
    for k, r in N.items():
        NAME2ID[r['name']].add(k)
    for b in BC['bao_cao']:
        c = b['id']
        mem = {k for k, v in CD.items() if v == c}
        sub = G.subgraph(mem)
        l0 = b['su_kien'][0]
        chk(has(l0, f'{len(mem)} người/nhóm'), f'#{c} số node: file {len(mem)} | {l0[:60]}')
        chk(has(l0, f'{sub.number_of_edges()} cặp'), f'#{c} số cặp: file {sub.number_of_edges()} | {l0[:90]}')
        chk(has(l0, f'mật độ {round(nx.density(sub), 4)}'), f'#{c} mật độ: file {round(nx.density(sub), 4)} | {l0[:90]}')
        cc = nx.core_number(sub) if sub.number_of_edges() else {k: 0 for k in mem}
        km = max(cc.values()) if cc else 0
        chk(has(l0, f'k-core trong cụm {km}'), f'#{c} k-core cụm: file {km} | {l0[:120]}')
        core = {k for k, v in cc.items() if v == km}
        line = next((x for x in b['su_kien'] if x.startswith('Hạt nhân')), None)
        if km >= 2 and len(core) > 1:
            chk(line is not None and has(line, f'{len(core)} người'), f'#{c} số hạt nhân: file {len(core)} | {line}')
            for n_ in re.findall('([^,:]+?)(?:,|\\.$)', (line or '').split(': ', 1)[-1]):
                n_ = n_.strip()
                if n_ and n_ != '…':
                    chk(bool(NAME2ID[n_] & core), f"#{c} hạt nhân '{n_}' không thuộc k-core {km} của cụm")
        else:
            chk(line is None, f'#{c} có dòng Hạt nhân nhưng k-core cụm = {km}')
        inside = [e for e in E if CD.get(e['src']) == c and CD.get(e['dst']) == c]
        rc = C.Counter((e['rel'] for e in inside))
        line = next((x for x in b['su_kien'] if x.startswith('Loại quan hệ bên trong cụm')), '')
        for rel, k in rc.most_common(6):
            if rel in REL_VI:
                chk(has(line, f'{k} cạnh {REL_VI[rel]}'), f'#{c} {rel}: file {k} | {line[:120]}')
        line = next((x for x in b['su_kien'] if x.startswith('ĐẶC TRƯNG')), '')
        total = sum(rc.values())
        for m in re.finditer('(\\S[^;:]*?) chiếm (\\d+)% cạnh trong cụm, gấp ([\\d.]+) lần', line):
            rel = next((r for r, v in REL_VI.items() if v == m.group(1).strip()), None)
            if rel:
                pct = round(100 * rc[rel] / total)
                gap = round(rc[rel] / total / (REL_ALL_IN[rel] / TOTAL_IN), 1)
                chk(pct == int(m.group(2)) and abs(gap - float(m.group(3))) < 0.051, f'#{c} đặc trưng {rel}: file {pct}%, gấp {gap} | ghi {m.group(2)}%, {m.group(3)}')
        line = next((x for x in b['su_kien'] if x.startswith('Trung tâm nhất')), '')
        for it in re.finditer('(?:: |\\), )(.+?) \\(#(\\d+), ', line):
            ids = NAME2ID[it.group(1).strip()] & mem
            chk(ids and RANK.get(next(iter(ids))) == int(it.group(2)), f'#{c} hạng {it.group(1)}: file {ids and RANK.get(next(iter(ids)))} | ghi {it.group(2)}')
        onto = C.defaultdict(set)
        for e in inside:
            if e['rel'] == 'SANG_TAC':
                onto[e['src']].add(e['dst'])
        line = next((x for x in b['su_kien'] if x.startswith('Nhạc sĩ viết cho nhiều')), '')
        for item in split_items(line, '; '):
            m = re.match('(.+?) \\((\\d+) người', item)
            if not m:
                chk(False, f'#{c} không đọc được mục nhạc sĩ: {item}')
                continue
            who = [k for k in onto if nm(k) == m.group(1).strip()]
            chk(who and len(onto[who[0]]) == int(m.group(2)), f'#{c} nhạc sĩ {m.group(1)}: file {who and len(onto[who[0]])} | ghi {m.group(2)}')
        repl = C.defaultdict(set)
        for e in E:
            if e['rel'] == 'THAY_TRO' and CD.get(e['src']) == c:
                repl[e['src']].add(e['dst'])
        line = next((x for x in b['su_kien'] if x.startswith('HLV/thầy')), '')
        for item in split_items(line, '), '):
            m = re.match('(.+?) \\((\\d+) học trò', item)
            if not m:
                chk(False, f'#{c} không đọc được mục HLV: {item}')
                continue
            who = [k for k in repl if nm(k) == m.group(1).strip()]
            chk(who and len(repl[who[0]]) == int(m.group(2)), f'#{c} HLV {m.group(1)}: file {who and len(repl[who[0]])} | ghi {m.group(2)}')
        line = next((x for x in b['su_kien'] if x.startswith('Cặp cộng tác')), '')
        for m in re.finditer('(?:: |; )(.+?) – (.+?) \\([^()]*?, (\\d+) lần\\)', line):
            A, B_ = (NAME2ID[m.group(1).strip()] & mem, NAME2ID[m.group(2).strip()] & mem)
            es = [e for e in inside if e['rel'] in ('SONG_CA', 'HOP_TAC', 'SANG_TAC') and {e['src'], e['dst']} & A and {e['src'], e['dst']} & B_]
            w = len(es) + sum((len([x for x in str((e.get('attrs') or {}).get('bai') or '').split(',') if x != '']) if (e.get('attrs') or {}).get('bai') else 0 for e in es))
            chk(w == int(m.group(3)), f'#{c} cặp {m.group(1)}–{m.group(2)}: file {w} | ghi {m.group(3)}')
        gen = C.Counter()
        for e in E:
            if e['rel'] == 'THUOC_DONG_NHAC' and CD.get(e['src']) == c:
                gen[nm(e['dst'])] += 1
        line = next((x for x in b['su_kien'] if x.startswith('Dòng nhạc')), '')
        for m in re.finditer('([^,:(]+?) \\((\\d+) người\\)', line.split(':', 1)[-1]):
            chk(gen.get(m.group(1).strip()) == int(m.group(2)), f'#{c} dòng nhạc {m.group(1)}: file {gen.get(m.group(1).strip())} | ghi {m.group(2)}')
        st = C.Counter()
        for k in mem:
            if N[k]['type'] == 'NHOM_NHAC':
                st['nhóm nhạc/ban nhạc'] += 1
            for x in (N[k]['subtypes'] or '').split('|'):
                st[{'CA_SI': 'ca sĩ', 'NHAC_SI': 'nhạc sĩ', 'NHA_SAN_XUAT': 'nhà sản xuất', 'NGHE_SI': 'nghệ sĩ', 'THI_SINH': 'thí sinh', 'RAPPER': 'rapper'}.get(x, '')] += 1
        line = next((x for x in b['su_kien'] if x.startswith('Thành phần nghề')), '')
        for m in re.finditer('(\\d+) (ca sĩ|nhạc sĩ|nhà sản xuất|nghệ sĩ|nhóm nhạc/ban nhạc|thí sinh|rapper)', line):
            chk(st[m.group(2)] == int(m.group(1)), f'#{c} nghề {m.group(2)}: file {st[m.group(2)]} | ghi {m.group(1)}')
        for typ, rels, pre in (('CUOC_THI', {'THAM_GIA_CUOC_THI', 'THAY_TRO'}, 'Cuộc thi'), ('CONG_TY', {'TRUC_THUOC', 'THUOC_HANG_DIA', 'CONG_TAC_TAI'}, 'Công ty'), ('GIAI_THUONG', {'DOAT_GIAI'}, 'Giải thưởng')):
            cnt = C.defaultdict(set)
            for e in E:
                if e['rel'] in rels and CD.get(e['src']) == c and (N.get(e['dst'], {}).get('type') == typ):
                    cnt[nm(e['dst'])].add(e['src'])
            line = next((x for x in b['su_kien'] if x.startswith(pre)), '')
            for m in re.finditer('(?:: |, )(.+?) \\((\\d+) thành viên\\)', line):
                chk(len(cnt.get(m.group(1).strip(), ())) == int(m.group(2)), f'#{c} {pre} {m.group(1)}: file {len(cnt.get(m.group(1).strip(), ()))} | ghi {m.group(2)}')
        cross = C.Counter()
        concat = C.defaultdict(set)
        for e in E:
            cs_, cd_ = (CD.get(e['src']), CD.get(e['dst']))
            if cs_ is None or cd_ is None or cs_ == cd_:
                continue
            if cs_ == c:
                cross[cd_] += 1
                concat[e['src']].add(cd_)
            elif cd_ == c:
                cross[cs_] += 1
                concat[e['dst']].add(cs_)
        line = next((x for x in b['su_kien'] if x.startswith('Liên kết nhiều nhất')), '')
        for m in re.finditer('#(\\d+) «[^»]*» \\((\\d+) cạnh\\)', line):
            chk(cross[int(m.group(1))] == int(m.group(2)), f'#{c} liên kết sang #{m.group(1)}: file {cross[int(m.group(1))]} | ghi {m.group(2)}')
        line = next((x for x in b['su_kien'] if x.startswith('Người làm cầu nối')), '')
        for m in re.finditer('(?:: |, )(.+?) \\(nối (\\d+) cụm\\)', line):
            ids = NAME2ID[m.group(1).strip()] & mem
            chk(ids and len(concat[next(iter(ids))]) == int(m.group(2)), f'#{c} cầu nối {m.group(1)}: file {ids and len(concat[next(iter(ids))])} | ghi {m.group(2)}')
    for x in BC.get('lien_cum', []):
        m = re.match('Cụm #(\\d+) .*? ↔ cụm #(\\d+) .*?: (\\d+) cạnh nối; người nối nhiều nhất: (.*)\\.$', x)
        a, b2, k = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        cross = [e for e in E if {CD.get(e['src']), CD.get(e['dst'])} == {a, b2}]
        chk(len(cross) == k, f'liên cụm #{a}-#{b2}: file {len(cross)} | ghi {k}')
        per = C.Counter()
        for e in cross:
            per[nm(e['src'])] += 1
            per[nm(e['dst'])] += 1
        for mm in re.finditer('(.+?) \\((\\d+) cạnh\\)(?:, |$)', m.group(4)):
            chk(per.get(mm.group(1)) == int(mm.group(2)), f'liên cụm #{a}-#{b2} {mm.group(1)}: file {per.get(mm.group(1))} | ghi {mm.group(2)}')
    sys.path.insert(0, '.')
    _argv = sys.argv
    sys.argv = [sys.argv[0]]
    from app.analytics import claim_checker as CLAIM
    from app.analytics import community_report as CREP
    sys.argv = _argv
    CREP.TITLE.update({x['id']: x['tieu_de'] for x in BC['bao_cao']})
    for b in BC['bao_cao']:
        if b.get('via') != 'llm':
            continue
        c = b['id']
        s_, t_ = (CLAIM.wrong_numbers(b['tom_tat'], b['su_kien']), CLAIM.wrong_names(b['tom_tat'], b['su_kien']))
        chk(not s_, f'#{c} SLM ghi số không có trong dữ kiện: {s_}')
        chk(not t_, f'#{c} SLM ghi tên không có trong dữ kiện: {t_}')
        rc = C.Counter((e['rel'] for e in E if CD.get(e['src']) == c and CD.get(e['dst']) == c))
        cross = C.Counter()
        for e in E:
            cs_, cd_ = (CD.get(e['src']), CD.get(e['dst']))
            if cs_ is not None and cd_ is not None and (cs_ != cd_) and (c in (cs_, cd_)):
                cross[cd_ if cs_ == c else cs_] += 1
        hx = [CREP.TITLE[d] for d, _ in cross.most_common(3)]
        y = CREP.wrong_claim(b['tom_tat'], b['su_kien'], dict(rc), b['tieu_de'], hx, b.get('hat_nhan_ten') or [])
        chk(not y, f'#{c} tóm tắt SLM vi phạm: {y}')
    out = [f'# Kiểm tra số liệu GraphRAG (tính lại độc lập từ {D})', '', f'- Phép kiểm đạt: **{ok}**', f'- Lỗi: **{len(err)}**', ''] + [f'- {x}' for x in err]
    open(f'reports/{VV}/kiem_du_lieu_graphrag.md', 'w').write('\n'.join(out) + '\n')
    print(f'đạt {ok}, lỗi {len(err)}')
    for x in err[:40]:
        print(' ', x)


if __name__ == "__main__":
    main()
