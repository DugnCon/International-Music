from app import domain as DOM
"""Danh từ chỉ loại nút: một nguồn dữ liệu duy nhất (app/data/danh_tu_loai.json) cho mọi chỗ ánh xạ danh từ -> loại."""
import json
import re
from pathlib import Path

_FILE = Path(__file__).resolve().parents[1] / 'data' / 'danh_tu_loai.json'
_RAW = json.loads(_FILE.read_text(encoding='utf-8'))
_LOAI = {t: list(ws) for t, ws in _RAW['loai'].items()}
if DOM.INTL:   # lớp phủ danh từ của đồ thị quốc tế: 'them' cộng vào, 'bo' bỏ khỏi (VN đọc nguyên 'loai')
    for t, ws in ((_RAW.get('loai_intl') or {}).get('them') or {}).items():
        _LOAI.setdefault(t, []).extend(ws)
    for t, ws in ((_RAW.get('loai_intl') or {}).get('bo') or {}).items():
        _LOAI[t] = [w for w in _LOAI.get(t, []) if w not in set(ws)]
LEX = {t: sorted(dict.fromkeys(ws), key=len, reverse=True) for t, ws in _LOAI.items()}


def nouns(*types):
    """Danh từ của các loại, dài trước (để 'bài hát' thắng 'bài')."""
    return sorted(dict.fromkeys(w for t in types for w in LEX.get(t, ())), key=len, reverse=True)


def pat(*types, sp=r'\s+'):
    """Mẫu regex (không nhóm bắt) khớp mọi danh từ của các loại; khoảng trắng -> sp."""
    return '(?:' + '|'.join(re.escape(w).replace(r'\ ', ' ').replace(' ', sp) for w in nouns(*types)) + ')'


def type_of(word):
    w = re.sub(r'\s+', ' ', (word or '').strip().lower())
    return next((t for t, ws in LEX.items() if w in ws), None)
