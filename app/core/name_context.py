import re
ND = None
NAME = {}
GENDER = {}

def init(detector, nodes):
    global ND
    ND = detector
    for i, n in nodes.items():
        NAME[i] = (re.sub('\\s*\\(.*\\)$', '', n['name']), n['type'], n.get('st') or [])
        cat = ' | '.join(n.get('cat') or [])
        GENDER[i] = 'nu' if re.search('(?:^|\\| )Nữ ', cat) else 'nam' if re.search('(?:^|\\| )Nam ', cat) else None
    try:
        import json as _j
        from pathlib import Path as _P
        for i, g in _j.loads((_P(__file__).parent.parent / 'data' / 'gioi_tinh.json').read_text()).items():
            if not GENDER.get(i):
                GENDER[i] = g.get('gioi') if isinstance(g, dict) else g
    except Exception:
        pass
