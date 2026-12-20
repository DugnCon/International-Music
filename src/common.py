import os
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "viwiki.sqlite"
CLEAN = ROOT / "data" / "clean"
WIKI_URL = "https://vi.wikipedia.org/wiki/"
PEOPLE = {"NGUOI", "NHOM_NHAC"}
UNDIRECTED = {"SONG_CA", "VO_CHONG", "ANH_CHI_EM", "CONG_TAC_NGHE_THUAT"}


def load_env(path=ROOT / ".env"):
    if not Path(path).exists():
        return
    for line in Path(path).read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.strip().split("=", 1)
            os.environ.setdefault(key, value)


def neo4j_driver():
    from neo4j import GraphDatabase

    load_env()
    return GraphDatabase.driver(os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"]))


def norm_title(title):
    title = unicodedata.normalize("NFC", title.replace("_", " ")).strip()
    return title[:1].upper() + title[1:] if title else title


def short_name(name):
    return re.sub(r"\s*\(.*?\)\s*$", "", name).strip()


def version_paths(version):
    folder = CLEAN / version
    if not folder.exists() and (CLEAN.parent / "luu_tru" / version).exists():
        folder = CLEAN.parent / "luu_tru" / version
    return folder, folder / f"nodes_{version}.csv", folder / f"edges_{version}.jsonl"


class LazyTitles:

    def __init__(self, db):
        self.db = db
        self.rows = {}

    def row(self, title):
        if title not in self.rows:
            r = self.db.execute("SELECT page_id, redirect_to FROM pages WHERE ns=0 AND title=?", (title,)).fetchone()
            self.rows[title] = (r[0], norm_title(r[1]) if r[1] else None) if r else None
        return self.rows[title]

    def redirect_of(self, title):
        r = self.row(title)
        return r[1] if r else None

    def resolve(self, title):
        t = norm_title(title.split("#")[0])
        for _ in range(4):
            r = self.row(t)
            if not r:
                return None
            if not r[1]:
                return r[0]
            t = r[1]
        return None
