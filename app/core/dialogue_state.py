from app.core import dialogue as DLG
D = DLG.D

def fetch(st):
    return st.setdefault('ts', {'luot': 0, 'chu_the': [], 'quan_he': None, 'rang_buoc': {}, 'dap_an': [], 'so_dap': 0, 'cau_doc_lap': None, 'lich': []})

def _name(i):
    return DLG.orig(D['node'][i]['name']) if i in D['node'] else str(i)
TURN_COUNT_SEND = 2

def state_lines(st, n_sentence=TURN_COUNT_SEND):
    ts = fetch(st)
    if not ts['luot']:
        return ''
    text_line = []
    if ts['chu_the']:
        text_line.append('Đang nói về: ' + ', '.join((_name(i) for i in ts['chu_the'])))
    sentence = [x['cau_doc_lap'] for x in ts['lich'][-n_sentence:] if x.get('cau_doc_lap')]
    if sentence:
        text_line.append('Các câu người dùng đã hỏi (theo thứ tự): ' + ' | '.join(sentence))
    if ts['dap_an']:
        text_line.append(f'Câu trả lời vừa rồi nêu {ts['so_dap']} mục, đầu tiên: ' + ', '.join((_name(i) for i in ts['dap_an'][:5])))
    return 'TRẠNG THÁI HỘI THOẠI:\n' + '\n'.join(('- ' + d for d in text_line))
TURN_COUNT_KEEP = 3

def trim_state(st):
    hs = st.get('history') or []
    st['history'] = hs[-TURN_COUNT_KEEP:]
    ts = fetch(st)
    ts['lich'] = ts['lich'][-TURN_COUNT_KEEP:]
    child = set()
    for h in st['history']:
        child.update(h.get('ids') or [])
        child.update(h.get('hoi_ids') or [])
        child.update(h.get('dap_an') or [])
    for x in ts['lich']:
        child.update(x.get('chu_the') or [])
    child.update(ts.get('dap_an') or [])
    if st.get('focus'):
        st['focus'] = [i for i in st['focus'] if i in child][:10]
    nc = st.get('nc')
    if nc:
        nc['chong'] = [c for c in nc.get('chong', []) if c.get('id') in child or c.get('luot', 0) > nc.get('luot', 0) - TURN_COUNT_KEEP]
        nc['hoi_dau'] = [i for i in nc.get('hoi_dau', []) if i in child]
        nc['nhom'] = [i for i in nc.get('nhom', []) if i in child]
    return st
