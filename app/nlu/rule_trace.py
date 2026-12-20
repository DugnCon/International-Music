import contextvars
import json
import time
from pathlib import Path

_HITS = contextvars.ContextVar('rule_hits', default=None)
LOG = Path(__file__).resolve().parents[2] / 'logs'


def start():
    return _HITS.set([])


def hit(code, slot=None, y=None, note=None):
    lst = _HITS.get()
    if lst is None:
        return
    if any(h['ma'] == code and h['o'] == slot and h['y'] == y for h in lst):
        return
    lst.append({'ma': code, 'o': slot, 'y': y, 'ghi': note})


def hits():
    return list(_HITS.get() or [])


def codes():
    return sorted({h['ma'] for h in hits()})


def slot_conflicts(rows=None):
    by = {}
    for h in rows if rows is not None else hits():
        if h.get('o') and h.get('y') is not None:
            by.setdefault((h['y'], h['o']), [])
            if h['ma'] not in by[(h['y'], h['o'])]:
                by[(h['y'], h['o'])].append(h['ma'])
    return [{'y': y, 'o': o, 'luat': c} for (y, o), c in by.items() if len(c) >= 2]


def save_conflict(q, frame, conflicts):
    try:
        LOG.mkdir(exist_ok=True)
        with open(LOG / 'frame_conflict.jsonl', 'a') as f:
            f.write(json.dumps({'t': time.time(), 'q': q, 'xung_dot': conflicts, 'khung': frame}, ensure_ascii=False, default=str) + '\n')
    except Exception:
        pass
