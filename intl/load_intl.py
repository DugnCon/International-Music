"""Load an international graph version (data/clean/<ver>) into the INTERNATIONAL Neo4j (~/neo4j_intl, bolt 7690) with src/load_neo4j.py.

Environment overrides the repo .env (src/common.load_env uses setdefault), so the repo .env is not touched. Refuses any port but 7690.
After loading, copies name_vi / qid from the nodes CSV to node properties (load_neo4j only also keeps them as tt_name_vi / tt_qid).

Run: python3 intl/load_intl.py --version intl_loc_v1 [--reset]
"""
import argparse
import csv
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home() / 'neo4j_intl'

# own machine: INTL_NEO4J_URI / INTL_NEO4J_USER / INTL_NEO4J_PASSWORD + INTL_ALLOW_ANY_PORT=1;
# shared server (default): bolt 7690 and the password file ~/neo4j_intl/.pw, any other port refused
os.environ['NEO4J_URI'] = os.environ.get('INTL_NEO4J_URI', 'bolt://127.0.0.1:7690')
os.environ['NEO4J_USER'] = os.environ.get('INTL_NEO4J_USER', 'neo4j')
os.environ['NEO4J_PASSWORD'] = os.environ.get('INTL_NEO4J_PASSWORD') or (HOME / '.pw').read_text().strip()
if not os.environ['NEO4J_URI'].endswith(':7690') and os.environ.get('INTL_ALLOW_ANY_PORT') != '1':
    sys.exit('refusing: international graph must go to bolt 7690 (set INTL_ALLOW_ANY_PORT=1 on your own Neo4j)')
sys.path.insert(0, str(ROOT / 'src'))
import load_neo4j  # noqa: E402
from common import neo4j_driver, version_paths  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--version', default='intl_loc_v1')
ap.add_argument('--reset', action='store_true')
a = ap.parse_args()
load_neo4j.main(a.reset, a.version)
_, nodes_path, _ = version_paths(a.version)
rows = [{'id': r['node_id'], 'vi': r.get('name_vi') or None, 'q': r.get('qid') or None} for r in csv.DictReader(open(nodes_path, encoding='utf-8'))]
drv = neo4j_driver()
with drv.session() as s:
    for i in range(0, len(rows), 5000):
        s.run('UNWIND $rows AS r MATCH (n:Entity {node_id: r.id}) SET n.name_vi = r.vi, n.qid = r.q', rows=rows[i:i + 5000]).consume()
    print('types:', s.run('MATCH (n:Entity) RETURN n.type AS t, count(*) AS c ORDER BY c DESC').data())
    print('rels :', s.run('MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS c ORDER BY c DESC').data())
drv.close()
