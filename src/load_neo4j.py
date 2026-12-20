import os
import argparse
import collections as C
import csv
import json

from common import neo4j_driver, version_paths


def main(reset, version):
    _, nodes_path, edges_path = version_paths(version)
    drv = neo4j_driver()
    nodes = list(csv.DictReader(open(nodes_path)))
    edges = [json.loads(l) for l in open(edges_path)]
    with drv.session() as s:
        if reset:
            s.run("MATCH (n) CALL (n) { DETACH DELETE n } IN TRANSACTIONS OF 5000 ROWS").consume()
        s.run("CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.node_id IS UNIQUE").consume()
        tt_path = os.path.join(os.path.dirname(nodes_path), f"thuoc_tinh_{version}.json")
        TT = json.load(open(tt_path)) if os.path.exists(tt_path) else {}
        by = C.defaultdict(list)
        for n in nodes:
            by[n["type"]].append(
                {
                    "node_id": n["node_id"],
                    "props": {
                        "name": n["name"],
                        "type": n["type"],
                        "node_group": n["node_group"],
                        "subtypes": [x for x in n["subtypes"].split("|") if x],
                        "has_page": n["has_page"] == "1",
                        "page_id": int(n["page_id"]) if n["page_id"] else None,
                        "url": n["url"] or None,
                        "aliases": [x for x in n["aliases"].split("|") if x],
                        "degree_v2": int(n["degree"]),
                        "version": version,
                        **{f"tt_{k}": v for k, v in TT.get(n["node_id"], {}).items() if k != "_khac"},
                        **({"tt_khac": json.dumps(TT[n["node_id"]]["_khac"], ensure_ascii=False)} if TT.get(n["node_id"], {}).get("_khac") else {}),
                    },
                }
            )
        for rate, rows in by.items():
            for i in range(0, len(rows), 2000):
                s.run(
                    f"UNWIND $rows AS r MERGE (n:Entity {{node_id: r.node_id}}) SET n:{rate}, n += r.props",
                    rows=rows[i : i + 2000],
                ).consume()
        er = C.defaultdict(list)
        review = []
        for e in edges:
            ev = next((p["evidence"] for p in e["provenance"] if p.get("evidence")), None)
            props = {
                "version": version,
                "group": e["group"],
                "methods": e["methods"],
                "nam_trong_cau": e.get("nam_trong_cau", e.get("year")),
                "directed": e["directed"],
                "n_evidence": len(e["provenance"]),
                "evidence": ev,
                "provenance_json": json.dumps(e["provenance"], ensure_ascii=False)[:6000],
            }
            props.update(
                {
                    k: v
                    for k, v in e["attrs"].items()
                    if isinstance(v, (str, int, float, bool))
                    or (isinstance(v, list) and all(isinstance(x, (str, int, float)) for x in v))
                }
            )
            if isinstance(e["attrs"].get("lan"), list):
                props["lan_json"] = json.dumps(e["attrs"]["lan"], ensure_ascii=False)[:4000]
            rel = e["rel"]
            if rel == "SANG_TAC" and "SANG_TAC_TIET_MUC" in (e["attrs"].get("loai_cu") or []):
                rel = "SANG_TAC_TIET_MUC"
            status = e["attrs"].get("trang_thai_duyet") or ("cho_duyet" if e["attrs"].get("chap_nhan") is False else "chap_nhan")
            if status != "chap_nhan":
                review.append({"id": f'{e["src"]}|{rel}|{e["dst"]}', "src": e["src"], "dst": e["dst"], "rel_goc": rel, "trang_thai_duyet": status,
                               "ly_do": e["attrs"].get("ly_do") or "", "nguon": e["attrs"].get("nguon") or "", "nguoi_duyet": e["attrs"].get("nguoi_duyet") or "",
                               "ngay": e["attrs"].get("ngay") or "", "props_json": json.dumps(props, ensure_ascii=False, default=str)[:8000]})
                continue
            er[rel].append({"src": e["src"], "dst": e["dst"], "props": props})
        if review:
            s.run("UNWIND $rows AS r MERGE (x:XetDuyetCanh {id: r.id}) SET x += r", rows=review).consume()
        for rel, rows in er.items():
            for i in range(0, len(rows), 2000):
                s.run(
                    f"UNWIND $rows AS r MATCH (a:Entity {{node_id: r.src}}), (b:Entity {{node_id: r.dst}}) "
                    f"MERGE (a)-[x:{rel}]->(b) SET x += r.props",
                    rows=rows[i : i + 2000],
                ).consume()
        n = s.run("MATCH (n:Entity) RETURN count(n) AS c").single()["c"]
        m = s.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
        g = s.run("MATCH ()-[r]->() RETURN r.group AS g, count(*) AS c ORDER BY c DESC").data()
        print(f"Neo4j: {n} node, {m} cạnh (file: {len(nodes)} node, {len(edges)} cạnh); theo nhóm: {g}")
    drv.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--version", default="v11")
    args = ap.parse_args()
    main(args.reset, args.version)
