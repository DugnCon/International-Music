"""Switch the intl QA app (8768, Neo4j bolt 7690) to a new international graph version – rerunnable, takes --version.

Two phases, so the live app is only down for the swap itself:

  prepare  : load data/clean/<V> into a STAGING Neo4j (bolt 7691, own home, binaries of ~/neo4j_intl), run the whole app-data chain
             against it in a shadow copy of the app code (nothing of the live app copy is written), check the result and dump the
             prepared database.  Outputs → data/intl/app_stage_<V>/ {app_data/, reports_intl_app/, neo4j_dump/neo4j.dump, logs/,
             timings.json, checks.json, duplicate_names.json}.
             chain = intl/load_intl.py --reset → intl/prepare_app_graph.py → intl/app_attributes.py (--data / --ent / --infobox from
             data/clean/<V>/inputs_<V>.json) → intl/attr_labels.py → intl/network_props.py (sampled small-world, SNA_SW_SOURCES)
             → analysis/explore_intl.py → scripts/sinh_du_lieu_intl.py.
  switch   : back up what the live app reads (app data files + reports/intl_app + an offline dump of the 7690 database) into
             <app>/backups/switch_<ts>/, load the staged dump into 7690, put the staged files in place, restart 8768
             (same env as /tmp/restart8768.sh + TRUY=1), verify node / edge counts.
  rollback : --backup <dir>: load that dump into 7690, put the backed-up files back, restart 8768.

The shadow copy gets three small patches the originals do not have yet (load_intl → staging port; app_attributes --infobox, so the
infobox of the corpus the graph was built from is used; sna_v17 SNA_SW_SOURCES / SNA_SW_REP sampled path lengths – exact all-pairs
on the 16k-node graph takes hours).  Never touches 8765 / 7687 / 7689.  No Wikipedia / Wikidata API call, no LLM.

  python3 intl/app_switch.py prepare --version intl_loc_core_final
  python3 intl/app_switch.py switch  --version intl_loc_core_final
  python3 intl/app_switch.py rollback --backup <app>/backups/switch_<ts>
"""
import argparse
import csv
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

MAIN = Path(os.environ.get('INTL_MAIN', Path(__file__).resolve().parents[1]))
APP = Path(os.environ.get('INTL_APP', Path(__file__).resolve().parents[1]))
LIVE_HOME = Path.home() / 'neo4j_intl'
JAVA = '/usr/lib/jvm/java-17-openjdk-amd64'
LIVE_BOLT = 7690
# INTL_STAGE_BOLT / INTL_STAGE_HTTP: a second staging instance (own --stage-home) so two versions can be prepared at once
STAGE_BOLT = int(os.environ.get('INTL_STAGE_BOLT', 7691))
STAGE_HTTP = int(os.environ.get('INTL_STAGE_HTTP', 7479))
assert STAGE_BOLT not in (7687, 7689, 7690) and STAGE_HTTP not in (7474, 7477)
FORBIDDEN = {7687, 7689, 8765}
APP_FILES = ['thuoc_tinh.json', 'gioi_tinh.json', 'nhan_vi_intl.json', 'sna.json', 'vai_tro_nut.csv', 'bao_cao_cong_dong.json',
             'thong_ke.json', 'cau_mau_intl.json', 'phrasing_intl.json', 'kham_pha_intl.json']
RESTART_ENV = {'PORT': '8768', 'PORT_TAG': 'intl-8768', 'APP_DOMAIN': 'intl', 'LLM_MODEL': 'hf.co/nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB:Q4_K_M',
               'LLM_BASE_URL': 'http://127.0.0.1:11435/v1', 'LLM_TIMEOUT': '90', 'VEC': '1', 'VEC_REMOTE': 'http://127.0.0.1:11437',
               'NEO4J_URI': f'bolt://127.0.0.1:{LIVE_BOLT}', 'NEO4J_USER': 'neo4j', 'CACH_NOI_CHE_LOAI': '1', 'HOI_THOAI_TU_NHIEN': '1',
               'TRUY': '1', 'no_proxy': '127.0.0.1,localhost,::1', 'NO_PROXY': '127.0.0.1,localhost,::1'}


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def port_open(p):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', p)) == 0


def wait_port(p, up=True, secs=180):
    for _ in range(secs):
        if port_open(p) == up:
            return True
        time.sleep(1)
    raise SystemExit(f'port {p} not {"up" if up else "down"} after {secs}s')


def neo(home, cmd):
    env = {**os.environ, 'NEO4J_HOME': str(home), 'NEO4J_CONF': str(home / 'conf'), 'JAVA_HOME': JAVA}
    return subprocess.run([str(home / 'bin' / 'neo4j')] + cmd, env=env, check=True, capture_output=True, text=True).stdout


def admin(home, args):
    env = {**os.environ, 'NEO4J_HOME': str(home), 'NEO4J_CONF': str(home / 'conf'), 'JAVA_HOME': JAVA}
    r = subprocess.run([str(home / 'bin' / 'neo4j-admin')] + args, env=env, capture_output=True, text=True)
    print(r.stdout[-2000:], r.stderr[-2000:])
    if r.returncode:
        raise SystemExit(f'neo4j-admin {args[:3]} failed ({r.returncode})')


# ---------------------------------------------------------------- staging Neo4j
def ensure_stage(home):
    home = Path(home)
    if not (home / 'conf' / 'neo4j.conf').exists():
        log('create staging Neo4j', home)
        for d in ('conf', 'data', 'logs', 'run', 'import', 'plugins'):
            (home / d).mkdir(parents=True, exist_ok=True)
        for d in ('bin', 'lib', 'licenses'):
            if not (home / d).exists():
                (home / d).symlink_to(LIVE_HOME / d)
        conf = (LIVE_HOME / 'conf' / 'neo4j.conf').read_text()
        conf = conf.replace(f'127.0.0.1:{LIVE_BOLT}', f'127.0.0.1:{STAGE_BOLT}').replace('127.0.0.1:7477', f'127.0.0.1:{STAGE_HTTP}')
        conf = re.sub(r'(?m)^server\.memory\.heap\.initial_size=.*$', 'server.memory.heap.initial_size=768m', conf)
        conf = re.sub(r'(?m)^server\.memory\.heap\.max_size=.*$', 'server.memory.heap.max_size=1g', conf)
        conf = re.sub(r'(?m)^server\.memory\.pagecache\.size=.*$', 'server.memory.pagecache.size=512m', conf)
        assert f':{STAGE_BOLT}' in conf and f':{LIVE_BOLT}' not in conf
        (home / 'conf' / 'neo4j.conf').write_text(conf)
        for f in (LIVE_HOME / 'conf').glob('*.xml'):
            shutil.copy(f, home / 'conf')
        shutil.copy(LIVE_HOME / 'conf' / 'neo4j-admin.conf', home / 'conf') if (LIVE_HOME / 'conf' / 'neo4j-admin.conf').exists() else None
        (home / '.pw').write_text('stage-' + secrets.token_hex(8))
        os.chmod(home / '.pw', 0o600)
        admin(home, ['dbms', 'set-initial-password', (home / '.pw').read_text().strip()])
    if not port_open(STAGE_BOLT):
        log(neo(home, ['start']).strip().splitlines()[-1])
        wait_port(STAGE_BOLT)
        time.sleep(5)
    return home


# ---------------------------------------------------------------- shadow copy of the app code
def patch(path, pairs):
    s = path.read_text()
    for a, b in pairs:
        if a not in s:
            raise SystemExit(f'patch anchor not found in {path}: {a[:60]!r}')
        s = s.replace(a, b, 1)
    path.write_text(s)


SNA_HELPER = '''
# SNA_SW_SOURCES=k → path lengths / distance histogram from k random BFS sources instead of all pairs (shadow-copy patch)
_SW_K = int(os.environ.get("SNA_SW_SOURCES", "0") or 0)


def _apl(g):
    if not _SW_K or g.number_of_nodes() <= _SW_K:
        return nx.average_shortest_path_length(g)
    rng = random.Random(7); tot = cnt = 0
    for s in rng.sample(list(g), _SW_K):
        for _, d in nx.single_source_shortest_path_length(g, s).items():
            if d:
                tot += d; cnt += 1
    return tot / cnt


def _pairs(g):
    if not _SW_K or g.number_of_nodes() <= _SW_K:
        yield from nx.all_pairs_shortest_path_length(g)
        return
    rng = random.Random(7)
    for s in rng.sample(list(g), _SW_K):
        yield s, nx.single_source_shortest_path_length(g, s)


def small_world('''


def build_shadow(root, V, stage_home):
    if root.exists():
        shutil.rmtree(root)
    (root / 'data' / 'clean').mkdir(parents=True)
    (root / 'reports').mkdir()
    subprocess.run(['rsync', '-a', '--exclude', 'data/chi_muc*', '--exclude', 'data/doan_van*', '--exclude', '__pycache__',
                    '--exclude', '*.bak*', str(APP / 'app'), str(APP / 'src'), str(APP / 'analysis'), str(APP / 'intl'),
                    str(APP / 'scripts'), str(root)], check=True)
    for f in ('chi_muc', 'chi_muc_intl', 'doan_van.jsonl', 'doan_van_intl.jsonl'):
        if (APP / 'app' / 'data' / f).exists():
            (root / 'app' / 'data' / f).symlink_to(APP / 'app' / 'data' / f)
    (root / 'data' / 'clean' / V).symlink_to(MAIN / 'data' / 'clean' / V)
    pw = (stage_home / '.pw').read_text().strip()
    (root / '.env').write_text(f'NEO4J_USER=neo4j\nNEO4J_PASSWORD={pw}\nNEO4J_URI=bolt://127.0.0.1:{STAGE_BOLT}\n')
    os.chmod(root / '.env', 0o600)
    patch(root / 'intl' / 'load_intl.py', [
        ("HOME = Path.home() / 'neo4j_intl'", f"HOME = Path({str(stage_home)!r})  # shadow patch: staging"),
        ("os.environ.get('INTL_NEO4J_URI', 'bolt://127.0.0.1:7690')", f"'bolt://127.0.0.1:{STAGE_BOLT}'"),
        ("endswith(':7690')", f"endswith(':{STAGE_BOLT}')")])
    patch(root / 'intl' / 'app_attributes.py', [
        ("    a = ap.parse_args()\n    load_env", "    ap.add_argument('--infobox', default=None)\n    a = ap.parse_args()\n    load_env"),
        ("    ibf = data / 'loc' / 'corpus' / 'infobox.jsonl'", "    ibf = Path(a.infobox) if a.infobox else data / 'loc' / 'corpus' / 'infobox.jsonl'")])
    patch(root / 'analysis' / 'sna_v17.py', [
        ('\ndef small_world(', SNA_HELPER),
        ('def small_world(G, name, rep=5):', "def small_world(G, name, rep=int(os.environ.get('SNA_SW_REP', '5'))):"),
        ('    L = nx.average_shortest_path_length(lcc)', '    L = _apl(lcc)'),
        ('    for s, dd in nx.all_pairs_shortest_path_length(lcc):', '    for s, dd in _pairs(lcc):'),
        ('Lr.append(nx.average_shortest_path_length(R))', 'Lr.append(_apl(R))'),
        ('Ld.append(nx.average_shortest_path_length(Dl))', 'Ld.append(_apl(Dl))')])


# F24 (core_final+): TACH_NHOM_SOLO carries the leave year as nam_roi / den_nam / year_goc, no longer as `year`; the app reads it only
# from `nam` (relation_catalog NAM_CANH, info_tiers P_EDGE) and prepare_app_graph copies only year → nam. General rule, intl graph only,
# idempotent (never overwrites an existing nam). THANH_VIEN keeps trang_thai / tu_nam / den_nam as loaded (checked in checks()).
F24_STEPS = [
    ('TACH_NHOM_SOLO.nam', "MATCH ()-[e:TACH_NHOM_SOLO]->() WHERE e.nam IS NULL "
                           "WITH e, coalesce(toInteger(e.nam_roi), toInteger(e.den_nam), toInteger(e.year_goc)) AS y WHERE y IS NOT NULL "
                           "SET e.nam = y RETURN count(e) AS n"),
]


def f24_step(uri, pw, logs, timings):
    from neo4j import GraphDatabase
    t = time.time()
    d = GraphDatabase.driver(uri, auth=('neo4j', pw))
    with d.session() as s, open(logs / f'{len(timings) + 1:02d}_f24_edge_years.log', 'w') as f:
        for name, cy in F24_STEPS:
            n = s.run(cy).single()['n']
            f.write(f'{name}: {n}\n')
            log('  ', name, n)
    d.close()
    timings['f24_edge_years'] = round(time.time() - t, 1)


def step(name, args, cwd, env, logs, timings):
    log('▶', name, ' '.join(args))
    t = time.time()
    with open(logs / f'{len(timings) + 1:02d}_{name}.log', 'w') as f:
        r = subprocess.run([sys.executable] + args, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)
    timings[name] = round(time.time() - t, 1)
    log('  ', name, f'{timings[name]} s', 'OK' if r.returncode == 0 else f'FAILED rc={r.returncode}')
    if r.returncode:
        raise SystemExit(f'step {name} failed, see {logs}')


# ---------------------------------------------------------------- checks
def checks(V, uri, pw, app_data):
    sys.path.insert(0, str(APP / 'src'))
    from neo4j import GraphDatabase
    folder = MAIN / 'data' / 'clean' / V
    nodes = list(csv.DictReader(open(folder / f'nodes_{V}.csv', encoding='utf-8')))
    n_edges = sum(1 for _ in open(folder / f'edges_{V}.jsonl', encoding='utf-8'))
    ids = {r['node_id'] for r in nodes}
    out = {'file_nodes': len(nodes), 'file_edges': n_edges}
    d = GraphDatabase.driver(uri, auth=('neo4j', pw))
    with d.session() as s:
        q = lambda c: s.run(c).data()
        out['neo4j_nodes'] = q('MATCH (n:Entity) RETURN count(n) AS n')[0]['n']
        out['neo4j_edges'] = q("MATCH (:Entity)-[r]->(:Entity) WHERE type(r) <> 'THUOC_CONG_DONG' RETURN count(r) AS n")[0]['n']
        out['thanh_vien'] = q('MATCH ()-[e:THANH_VIEN]->() RETURN count(e) AS n, count(e.trang_thai) AS trang_thai, '
                              'count(e.tu_nam) AS tu_nam, count(e.den_nam) AS den_nam')[0]
        out['tach_nhom_solo'] = q('MATCH ()-[e:TACH_NHOM_SOLO]->() RETURN count(e) AS n, count(e.trang_thai) AS trang_thai, '
                                  'count(e.nam_roi) AS nam_roi, count(e.den_nam) AS den_nam, count(e.nam) AS nam')[0]
        out['bai'] = q("MATCH ()-[e]->() WHERE type(e) IN ['SANG_TAC','SAN_XUAT_CHO','HOP_TAC'] RETURN type(e) AS t, count(e) AS n, "
                       'count(e.bai) AS bai, count(e.detail) AS detail')
        out['pagerank_nodes'] = q('MATCH (n:Entity) WHERE n.pagerank IS NOT NULL RETURN count(n) AS n')[0]['n']
        out['cong_dong'] = q('MATCH (c:CongDong) RETURN count(c) AS n')[0]['n']
        out['tt_nodes'] = q('MATCH (n:Entity) WHERE n.tt_qid IS NOT NULL RETURN count(n) AS n')[0]['n']
        out['gioi_tinh_nodes'] = q('MATCH (n:Entity) WHERE n.gioi_tinh IS NOT NULL RETURN count(n) AS n')[0]['n']
    d.close()
    rx = re.compile(r'"((?:en:Q\d+|genre:[^"]+|label:[^"]+|lbl:[^"]+|ext:[^"]+))"')
    miss = {}
    for f in APP_FILES:
        p = app_data / f
        if not p.exists():
            continue
        if f.endswith('.csv'):
            refs = {r['node_id'] for r in csv.DictReader(open(p, encoding='utf-8'))}
        elif f in ('thuoc_tinh.json', 'gioi_tinh.json'):
            refs = set(json.load(open(p, encoding='utf-8')))
        else:
            refs = set(rx.findall(p.read_text(encoding='utf-8')))
        miss[f] = {'refs': len(refs), 'missing': sorted(refs - ids)[:20], 'n_missing': len(refs - ids)}
    out['ids_in_app_files'] = miss
    out['counts_ok'] = out['neo4j_nodes'] == len(nodes) and out['neo4j_edges'] == n_edges
    out['ids_ok'] = all(v['n_missing'] == 0 for v in miss.values())
    return out


# ---------------------------------------------------------------- phases
def prepare(a):
    V = a.version
    stage = Path(a.stage_dir or MAIN / 'data' / 'intl' / f'app_stage_{V}')
    logs = stage / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    home = ensure_stage(Path(a.stage_home))
    root = stage / 'root'
    build_shadow(root, V, home)
    man = json.load(open(MAIN / 'data' / 'clean' / V / f'inputs_{V}.json', encoding='utf-8'))
    _cd = man['files']['corpus_dir']
    data_dir, corpus = Path(man['data_dir']), Path(_cd['path'] if isinstance(_cd, dict) else _cd)
    pw = (home / '.pw').read_text().strip()
    env = {k: v for k, v in os.environ.items() if not k.startswith(('NEO4J_', 'LLM_'))}
    env.update({'NEO4J_URI': f'bolt://127.0.0.1:{STAGE_BOLT}', 'NEO4J_USER': 'neo4j', 'NEO4J_PASSWORD': pw, 'APP_DOMAIN': 'intl',
                'LLM_BASE_URL': '', 'SNA_SW_SOURCES': str(a.sw_sources), 'SNA_SW_REP': str(a.sw_rep), 'PYTHONUNBUFFERED': '1'})
    T = {}
    t0 = time.time()
    if not a.skip_load:
        step('load', ['intl/load_intl.py', '--version', V, '--reset'], root, env, logs, T)
    step('prepare_app_graph', ['intl/prepare_app_graph.py'], root, env, logs, T)
    f24_step(f'bolt://127.0.0.1:{STAGE_BOLT}', pw, logs, T)
    step('app_attributes', ['intl/app_attributes.py', '--data', str(data_dir), '--ent', str(data_dir / 'expand' / 'cache.sqlite'),
                            '--infobox', str(corpus / 'infobox.jsonl')], root, env, logs, T)
    step('attr_labels', ['intl/attr_labels.py'], root, env, logs, T)
    step('network_props', ['intl/network_props.py', '--ban', 'intl_app'], root, env, logs, T)
    step('explore_intl', ['analysis/explore_intl.py'], root, env, logs, T)
    step('sinh_du_lieu_intl', ['scripts/sinh_du_lieu_intl.py'], root, env, logs, T)
    T['total_chain'] = round(time.time() - t0, 1)
    out = stage / 'app_data'
    out.mkdir(exist_ok=True)
    for f in APP_FILES:
        shutil.copy2(root / 'app' / 'data' / f, out / f)
    if (stage / 'reports_intl_app').exists():
        shutil.rmtree(stage / 'reports_intl_app')
    shutil.copytree(root / 'reports' / 'intl_app', stage / 'reports_intl_app')
    ck = checks(V, f'bolt://127.0.0.1:{STAGE_BOLT}', pw, out)
    (stage / 'checks.json').write_text(json.dumps(ck, ensure_ascii=False, indent=1))
    log('checks:', json.dumps({k: ck[k] for k in ('neo4j_nodes', 'neo4j_edges', 'counts_ok', 'ids_ok')}))
    # dump the prepared database (Community edition: offline)
    t = time.time()
    neo(home, ['stop'])
    wait_port(STAGE_BOLT, up=False)
    (stage / 'neo4j_dump').mkdir(exist_ok=True)
    for f in (stage / 'neo4j_dump').glob('*.dump'):
        f.unlink()
    admin(home, ['database', 'dump', 'neo4j', f'--to-path={stage / "neo4j_dump"}'])
    T['dump'] = round(time.time() - t, 1)
    if a.keep_stage_running:
        neo(home, ['start'])
    (stage / 'timings.json').write_text(json.dumps(T, indent=1))
    (stage / 'VERSION').write_text(V + '\n')
    log('timings', T)
    if not (ck['counts_ok'] and ck['ids_ok']):
        raise SystemExit('checks failed – do not switch (see checks.json)')


def restart_app():
    P = subprocess.run(['bash', '-c', "ss -ltnp | grep 127.0.0.1:8768 | grep -o 'pid=[0-9]*' | cut -d= -f2"], capture_output=True, text=True).stdout.split()
    for p in P:
        subprocess.run(['kill', p])
    if P:
        wait_port(8768, up=False, secs=60)
    pw = next(l.split('=', 1)[1] for l in (APP / '.env').read_text().splitlines() if l.startswith('NEO4J_PASSWORD='))
    env = {**{k: v for k, v in os.environ.items() if not k.startswith(('NEO4J_', 'LLM_', 'SNA_'))}, **RESTART_ENV, 'NEO4J_PASSWORD': pw}
    lf = open(APP / 'logs' / 'server_8768.log', 'a')
    subprocess.Popen(['setsid', 'nohup', sys.executable, 'app/server.py'], cwd=APP, env=env, stdout=lf, stderr=subprocess.STDOUT,
                     stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(180):
        try:
            import urllib.request
            urllib.request.urlopen('http://127.0.0.1:8768/api/status', timeout=3).read()
            log('8768 up')
            return
        except Exception:
            time.sleep(2)
    raise SystemExit('8768 did not come up, see logs/server_8768.log')


def stop_app():
    P = subprocess.run(['bash', '-c', "ss -ltnp | grep 127.0.0.1:8768 | grep -o 'pid=[0-9]*' | cut -d= -f2"], capture_output=True, text=True).stdout.split()
    for p in P:
        subprocess.run(['kill', p])
    if P:
        wait_port(8768, up=False, secs=60)


def live_swap(dump_dir, files_dir, reports_dir):
    stop_app()
    neo(LIVE_HOME, ['stop'])
    wait_port(LIVE_BOLT, up=False)
    admin(LIVE_HOME, ['database', 'load', 'neo4j', f'--from-path={dump_dir}', '--overwrite-destination=true'])
    neo(LIVE_HOME, ['start'])
    wait_port(LIVE_BOLT)
    time.sleep(8)
    for f in APP_FILES:
        if (files_dir / f).exists():
            shutil.copy2(files_dir / f, APP / 'app' / 'data' / f)
    if reports_dir and reports_dir.exists():
        if (APP / 'reports' / 'intl_app').exists():
            shutil.rmtree(APP / 'reports' / 'intl_app')
        shutil.copytree(reports_dir, APP / 'reports' / 'intl_app')


def switch(a):
    V = a.version
    stage = Path(a.stage_dir or MAIN / 'data' / 'intl' / f'app_stage_{V}')
    if (stage / 'VERSION').read_text().strip() != V or not list((stage / 'neo4j_dump').glob('neo4j.dump')):
        raise SystemExit(f'no prepared stage for {V} in {stage} – run prepare first')
    ts = time.strftime('%Y%m%d_%H%M%S')
    bk = APP / 'backups' / f'switch_{ts}'
    (bk / 'app_data').mkdir(parents=True)
    for f in APP_FILES:
        if (APP / 'app' / 'data' / f).exists():
            shutil.copy2(APP / 'app' / 'data' / f, bk / 'app_data' / f)
    if (APP / 'reports' / 'intl_app').exists():
        shutil.copytree(APP / 'reports' / 'intl_app', bk / 'reports_intl_app')
    t = time.time()
    stop_app()
    neo(LIVE_HOME, ['stop'])
    wait_port(LIVE_BOLT, up=False)
    (bk / 'neo4j_dump').mkdir()
    admin(LIVE_HOME, ['database', 'dump', 'neo4j', f'--to-path={bk / "neo4j_dump"}'])
    if not (bk / 'neo4j_dump' / 'neo4j.dump').stat().st_size:
        raise SystemExit('backup dump is empty – abort (7690 is stopped; start it with ~/neo4j_intl/run.sh start)')
    (bk / 'RESTORE.txt').write_text(f'python3 {MAIN}/intl/app_switch.py rollback --backup {bk}\n')
    log('backup →', bk, f'{time.time() - t:.0f}s')
    live_swap(stage / 'neo4j_dump', stage / 'app_data', stage / 'reports_intl_app')
    pw = next(l.split('=', 1)[1] for l in (APP / '.env').read_text().splitlines() if l.startswith('NEO4J_PASSWORD='))
    ck = checks(V, f'bolt://127.0.0.1:{LIVE_BOLT}', pw, APP / 'app' / 'data')
    (bk / 'checks_after_switch.json').write_text(json.dumps(ck, ensure_ascii=False, indent=1))
    log('live checks:', {k: ck[k] for k in ('neo4j_nodes', 'neo4j_edges', 'counts_ok', 'ids_ok')})
    restart_app()
    log('switch done in', f'{time.time() - t:.0f}s; rollback: python3 intl/app_switch.py rollback --backup', bk)


def rollback(a):
    bk = Path(a.backup)
    live_swap(bk / 'neo4j_dump', bk / 'app_data', bk / 'reports_intl_app')
    restart_app()
    log('rolled back to', bk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('phase', choices=['prepare', 'switch', 'rollback'])
    ap.add_argument('--version')
    ap.add_argument('--stage-dir')
    ap.add_argument('--stage-home', default=str(Path.home() / 'neo4j_intl_stage'))
    ap.add_argument('--sw-sources', type=int, default=300)
    ap.add_argument('--sw-rep', type=int, default=2)
    ap.add_argument('--skip-load', action='store_true')
    ap.add_argument('--keep-stage-running', action='store_true')
    ap.add_argument('--backup')
    a = ap.parse_args()
    assert not FORBIDDEN & {LIVE_BOLT, STAGE_BOLT}
    {'prepare': prepare, 'switch': switch, 'rollback': rollback}[a.phase](a)


if __name__ == '__main__':
    main()
