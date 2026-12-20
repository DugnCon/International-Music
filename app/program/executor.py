from app.nlu import relation_meaning as RM
from . import tools as TOOLS
from . import schema as SCHEMA

class ProgramError(ValueError):
    pass

def _check_value(style, v):
    if style == 'node_id':
        return v in SCHEMA.LD['node']
    if style == 'loai':
        return v in SCHEMA.TYPE or v == 'NGHE_SI'
    if style == 'nghe':
        return v in SCHEMA.JOB
    if style == 'y_nghia':
        return v in RM.MEANING
    if style == 'chieu':
        return v in ('>', '<', None)
    if style == 'thuoc_tinh':
        return v in SCHEMA.ATTRIBUTE
    if style == 'khoa':
        if v in SCHEMA.ATTRIBUTE:
            return True
        p = str(v).split(':')
        if p[0] == 'lan':
            q = str(v).split(':', 4)
            return len(q) == 5 and q[1] in RM.MEANING and (q[2] in ('>', '<', '')) and (q[3] in ('', 'doat')) and (q[4] in SCHEMA.LD['node'])
        return len(p) in (2, 3, 4) and p[0] == 'so' and (p[1] in RM.MEANING) and (len(p) == 2 or p[2] in ('>', '<')) and (len(p) < 4 or p[3] in SCHEMA.TYPE)
    if style == 'phep':
        return v in ('=', 'chua', '<', '>', '<=', '>=', 'co')
    if style == 'thu_tu':
        return v in ('max', 'min')
    if style == 'ids':
        return isinstance(v, list) and 0 < len(v) <= 300 and all((x in SCHEMA.LD['node'] for x in v))
    if style == 'int':
        return isinstance(v, int) and 1 <= v <= 100
    if style == 'nam':
        return isinstance(v, int) and 1000 <= v <= 2100
    return True

def validate(ct):
    if not isinstance(ct, list) or not ct or len(ct) > 12:
        raise ProgramError('chương trình rỗng hoặc quá dài')
    for i, b in enumerate(ct):
        if not isinstance(b, dict) or b.get('op') not in TOOLS.NUM:
            raise ProgramError(f'bước {i}: phép không có trong sổ')
        cc = TOOLS.NUM[b['op']]
        into = b.get('vao')
        if into is None:
            into = list(range(i - cc['vao'], i))
        if len(into) != cc['vao'] or any((not isinstance(j, int) or j < 0 or j >= i for j in into)):
            raise ProgramError(f'bước {i}: đầu vào không hợp lệ')
        b['vao'] = into
        for t, (style, required, _) in cc['tham_so'].items():
            if t not in b or b[t] is None:
                if required:
                    raise ProgramError(f'bước {i}: thiếu {t}')
                continue
            if not _check_value(style, b[t]):
                raise ProgramError(f'bước {i}: {t}={b[t]!r} không thuộc lược đồ')
        extra = set(b) - set(cc['tham_so']) - {'op', 'vao'}
        if extra:
            raise ProgramError(f'bước {i}: tham số lạ {sorted(extra)}')
    return ct

def run(ct):
    validate(ct)
    kq = []
    for b in ct:
        cc = TOOLS.NUM[b['op']]
        args = {TOOLS.PARAM_NAMES.get(t, t): b[t] for t in cc['tham_so'] if t in b and b[t] is not None}
        into = [kq[j] for j in b['vao']]
        if any((v.get('kieu') != 'tap' for v in into)):
            raise ProgramError(f'{b['op']}: đầu vào phải là tập')
        kq.append(cc['ham'](*into, **args))
    return (kq[-1], kq)
