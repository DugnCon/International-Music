import hashlib
import json
import os
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

OLLAMA = os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434/api/embed')
MODEL = os.environ.get('VEC_MODEL', 'bge-m3')
FOLDER = os.environ.get('VEC_CACHE', '/workspace/vec_cache')
DIRECTION = 1024
os.makedirs(FOLDER, exist_ok=True)
F_VEC, F_KEY = os.path.join(FOLDER, 'vec.f16'), os.path.join(FOLDER, 'khoa.txt')
_KEY = threading.Lock()
_COUNT = {'k': {}, 'M': np.zeros((0, DIRECTION), dtype=np.float16)}
_SENTENCE = {}


def _load():
    if os.path.exists(F_KEY):
        ks = open(F_KEY).read().split()
        M = np.fromfile(F_VEC, dtype=np.float16).reshape(-1, DIRECTION)
        n = min(len(ks), len(M))
        _COUNT['k'] = {h: j for j, h in enumerate(ks[:n])}
        _COUNT['M'] = M[:n]


def _stick(t):
    return hashlib.sha1(t.encode()).hexdigest()


def _those(texts):
    body = json.dumps({'model': MODEL, 'input': list(texts), 'keep_alive': -1}).encode()
    out = json.loads(urllib.request.urlopen(urllib.request.Request(OLLAMA, body, {'Content-Type': 'application/json'}), timeout=60).read())['embeddings']
    A = np.asarray(out, dtype=np.float32)
    return A / np.maximum(np.linalg.norm(A, axis=1, keepdims=True), 1e-9)


def vectors(texts, max_=None, save=True):
    stick = [_stick(t) for t in texts]
    missing = [h for h in dict.fromkeys(stick) if h not in _COUNT['k']]
    if max_ is not None:
        missing = missing[:max_]
    if missing:
        chars = dict(zip(stick, texts))
        A = _those([chars[h] for h in missing]).astype(np.float16)
        with _KEY:
            if save:
                with open(F_VEC, 'ab') as f:
                    f.write(A.tobytes())
                with open(F_KEY, 'a') as f:
                    f.write('\n'.join(missing) + '\n')
            n0 = len(_COUNT['M'])
            _COUNT['M'] = np.concatenate([_COUNT['M'], A])
            for j, h in enumerate(missing):
                _COUNT['k'][h] = n0 + j
    return [_COUNT['M'][_COUNT['k'][h]].astype(np.float32) if h in _COUNT['k'] else None for h in stick]


def query_vector(q):
    if q not in _SENTENCE:
        if len(_SENTENCE) > 5000:
            _SENTENCE.clear()
        _SENTENCE[q] = _those([q])[0]
    return _SENTENCE[q]


def score(q, passages, max_=None):
    v = query_vector(q)
    return [None if x is None else float(v @ x) for x in vectors(passages, max_)]


def intent(q, phrasings):
    v = query_vector(q)
    out = {}
    for k, cs in phrasings.items():
        vs = [x for x in vectors(cs) if x is not None]
        if vs:
            out[k] = float(max(v @ x for x in vs))
    return out


class H(BaseHTTPRequestHandler):
    def _lookup(self, d, code=200):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._lookup({'ok': True, 'so_vec': len(_COUNT['k'])})

    def do_POST(self):
        try:
            d = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            if self.path == '/score':
                self._lookup({'scores': score(d['q'], d.get('passages') or [], d.get('toi_da'))})
            elif self.path == '/intent':
                self._lookup({'scores': intent(d['q'], d.get('phrasings') or {})})
            else:
                self._lookup({'loi': 'không có đường dẫn'}, 404)
        except Exception as ex:
            self._lookup({'loi': str(ex)[:300]}, 500)

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    _load()
    ThreadingHTTPServer(('127.0.0.1', int(os.environ.get('VEC_PORT', '17081'))), H).serve_forever()
