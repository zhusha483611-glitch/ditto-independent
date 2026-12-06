#!/usr/bin/env python3
"""Execute production sticky-repair SQL against real SQLite.

These checks cover database ordering and savepoint behavior. The MFC command
handler and its C++ exception dispatch still need Windows integration coverage.
"""

from pathlib import Path
import re
import sqlite3


ROOT = Path(__file__).resolve().parents[1]
INVALID = -2147483647
SOURCE = (ROOT / "src/DatabaseUtilities.cpp").read_text(encoding="utf-8")
BODY = SOURCE.split("void ReOrderStickyClips(", 1)[1].split("\nBOOL ValidDB", 1)[0]


def sql_literal(name):
    match = re.search(r"const LPCTSTR " + name + r"\s*=\s*(.*?);", BODY, re.S)
    assert match, f"production {name} exists"
    return "".join(re.findall(r'_T\("([^"\\]*)"\)', match.group(1)))


def statement(prefix):
    matches = re.findall(r'db\.execDML\(_T\("([^"\\]*)"\)\)', BODY)
    return next(sql for sql in matches if sql.startswith(prefix))


GLOBAL_SQL = sql_literal("globalSql")
GROUP_SQL = sql_literal("groupSql")
SAVEPOINT = statement("SAVEPOINT")
RELEASE = statement("RELEASE")
ROLLBACK = statement("ROLLBACK")


def database():
    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE Main (
        lID INTEGER PRIMARY KEY, lParentID INTEGER, bIsGroup INTEGER,
        stickyClipOrder REAL, stickyClipGroupOrder REAL,
        clipOrder REAL, clipGroupOrder REAL)""")
    # Root and nested/leaf groups, equal keys, zero, and an orphan parent.
    rows = [
        (1, -1, 0, 100, INVALID, 100, 100),
        (2, 10, 0, 50, 7, 90, 90),
        (3, 10, 0, INVALID, 7, 80, 80),
        (4, 11, 0, INVALID, 0, 70, 70),
        (5, 11, 0, INVALID, -4, 60, 60),
        (6, 12, 0, INVALID, 42, 50, 50),
        (7, 99, 0, INVALID, 8, 40, 40),
        (8, -1, 0, 0, INVALID, 30, 30),
        (9, -1, 0, 0, INVALID, 30, 30),
        (10, -1, 1, 0, INVALID, 20, 20),
        (11, 10, 1, -2, 7, 10, 100),
        (12, -1, 1, -2, INVALID, 5, 5),
    ]
    db.executemany("INSERT INTO Main VALUES (?,?,?,?,?,?,?)", rows)
    db.commit()
    return db


def repair(db, parent=-1):
    db.execute(SAVEPOINT)
    try:
        if parent < 0:
            db.execute(GLOBAL_SQL)
        db.execute(GROUP_SQL % (parent, parent))
        db.execute(RELEASE)
    except sqlite3.DatabaseError:
        db.execute(ROLLBACK)
        db.execute(RELEASE)
        raise


def snapshot(db):
    return db.execute("SELECT * FROM Main ORDER BY lID").fetchall()


def global_ids(db):
    return [row[0] for row in db.execute("""SELECT lID FROM Main
        ORDER BY stickyClipOrder DESC, bIsGroup ASC, clipOrder DESC, lID DESC""")]


def group_ids(db, parent):
    return [row[0] for row in db.execute("""SELECT lID FROM Main WHERE lParentID=?
        ORDER BY stickyClipGroupOrder DESC, bIsGroup ASC, clipGroupOrder DESC, lID DESC""", (parent,))]


def index_checks():
    index_body = SOURCE.split("static void EnsureListSortIndexes(", 1)[1].split("\nBOOL ValidDB", 1)[0]
    success = index_body.split("\n\tcatch", 1)[0]
    index_sql = re.findall(r'db\.execDML\(_T\("([^"\\]*)"\)\)', success)
    assert len(index_sql) == 9, "savepoint, four creates, three drops, release"
    def ensure_indexes(db):
        try:
            for sql in index_sql:
                db.execute(sql)
        except sqlite3.DatabaseError:
            rollback = re.search(r'db\.execDML\(_T\("(ROLLBACK[^"\\]*)"\)\)', index_body).group(1)
            db.execute(rollback)
            db.execute(index_sql[-1])
            raise

    def assert_indexes(db):
        expected = {"Main_TopLevelParentID_V2", "Main_TopLevel_V2", "Main_InGroup2_V2", "Main_NoGroup_V2"}
        actual = {row[1] for row in db.execute("PRAGMA index_list(Main)")}
        assert expected <= actual
        assert not ({"Main_TopLevelParentID", "Main_TopLevel", "Main_InGroup2"} & actual)
        for name in expected:
            keys = [row for row in db.execute("PRAGMA index_xinfo(" + name + ")") if row[5]]
            assert keys[-1][2:4] == ("lID", 1), "unique ID is explicitly descending"
        queries = [
            "SELECT lID FROM Main ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC",
            "SELECT lID FROM Main WHERE lParentID=-1 ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC",
            "SELECT lID FROM Main WHERE lParentID=10 ORDER BY stickyClipGroupOrder DESC,bIsGroup ASC,clipGroupOrder DESC,lID DESC",
            "SELECT lID FROM Main WHERE bIsGroup=0 ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC",
        ]
        for query in queries:
            plan = " ".join(row[3] for row in db.execute("EXPLAIN QUERY PLAN " + query))
            assert "_V2" in plan, plan
            assert "TEMP B-TREE" not in plan, plan
        schema = db.execute("PRAGMA schema_version").fetchone()
        ensure_indexes(db)
        assert db.execute("PRAGMA schema_version").fetchone() == schema, "reopen does not rebuild indexes"

    # New databases directly get complete deterministic-order indexes.
    db = database()
    ensure_indexes(db)
    assert_indexes(db)
    # A failed replacement leaves the previous indexes intact.
    db = database()
    db.execute("CREATE INDEX Main_TopLevel ON Main(stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC)")
    db.execute("CREATE TABLE Main_TopLevel_V2(block INTEGER)")
    old_schema = db.execute("SELECT type,name,sql FROM sqlite_master ORDER BY name").fetchall()
    try:
        ensure_indexes(db)
    except sqlite3.DatabaseError:
        pass
    else:
        raise AssertionError("injected index-name conflict must fail")
    assert db.execute("SELECT type,name,sql FROM sqlite_master ORDER BY name").fetchall() == old_schema

    # Explicit migration, legacy-key normalization, and backup behavior are
    # exercised through production C++ bodies in test_sort_migration.py.

def main():
    db = database()
    before_global = global_ids(db)
    parents = (10, 11, 12, 99)
    before_groups = {parent: group_ids(db, parent) for parent in parents}
    inactive = db.execute("SELECT lID FROM Main WHERE stickyClipOrder=?", (INVALID,)).fetchall()
    repair(db)
    assert global_ids(db) == before_global, "root and grouped clips keep global order"
    assert {parent: group_ids(db, parent) for parent in parents} == before_groups
    assert db.execute("SELECT lID FROM Main WHERE stickyClipOrder=?", (INVALID,)).fetchall() == inactive
    assert db.execute("SELECT stickyClipOrder FROM Main WHERE lID=10").fetchone()[0] > 0, "zero-key group remains sticky"
    assert db.execute("SELECT stickyClipGroupOrder FROM Main WHERE lID=6").fetchone()[0] == 1, "leaf group is repaired"
    assert db.execute("SELECT stickyClipGroupOrder FROM Main WHERE lID=7").fetchone()[0] == 1, "orphan parent is repaired"
    once = snapshot(db)
    repair(db)
    assert snapshot(db) == once, "repair is idempotent"

    db = database()
    untouched = db.execute("SELECT * FROM Main WHERE lParentID NOT IN (10,11) ORDER BY lID").fetchall()
    old_global = db.execute("SELECT lID,stickyClipOrder FROM Main ORDER BY lID").fetchall()
    repair(db, 10)
    assert db.execute("SELECT * FROM Main WHERE lParentID NOT IN (10,11) ORDER BY lID").fetchall() == untouched
    assert db.execute("SELECT lID,stickyClipOrder FROM Main ORDER BY lID").fetchall() == old_global
    assert db.execute("SELECT stickyClipGroupOrder FROM Main WHERE lID=4").fetchone()[0] == 2, "nested leaf repaired"

    # A failing second UPDATE must undo the successful global UPDATE too.
    db = database()
    before = snapshot(db)
    db.execute("""CREATE TRIGGER fail_group_repair BEFORE UPDATE OF stickyClipGroupOrder ON Main
        BEGIN SELECT RAISE(ABORT, 'injected group failure'); END""")
    try:
        repair(db)
    except sqlite3.DatabaseError:
        pass
    else:
        raise AssertionError("injected group update must fail")
    assert snapshot(db) == before, "failed repair rolls back both domains"
    db.execute("DROP TRIGGER fail_group_repair")

    # SAVEPOINT must preserve a caller-owned transaction.
    db.execute("BEGIN")
    db.execute("UPDATE Main SET clipOrder=200 WHERE lID=1")
    repair(db)
    assert db.in_transaction, "repair does not commit caller transaction"
    db.rollback()
    assert snapshot(db) == before

    db = sqlite3.connect(":memory:")
    db.execute("""CREATE TABLE Main (lID INTEGER PRIMARY KEY, lParentID INTEGER,
        bIsGroup INTEGER, stickyClipOrder REAL, stickyClipGroupOrder REAL,
        clipOrder REAL, clipGroupOrder REAL)""")
    repair(db)
    assert snapshot(db) == [], "empty database is supported"

    script = (ROOT / "src/DittoChaiScript.cpp").read_text(encoding="utf-8")
    top = script.split("void CDittoChaiScript::SetMakeTopSticky()", 1)[1].split("}", 1)[0]
    assert "AddToDbStickyEnum::MAKE_TOP_STICKY" in top
    assert "MAKE_LAST_STICKY" not in top
    index_checks()
    print("sticky repair/index migration production SQL checks passed (SQLite " + sqlite3.sqlite_version + ")")


if __name__ == "__main__":
    main()
