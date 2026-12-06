#!/usr/bin/env python3
"""Execute production list ordering/position SQL against real SQLite rows.

The tiny C++ adapter only exposes ListQueryBuilder.h strings; SQLite executes
them unchanged. This is database behavior coverage, not MFC integration.
"""
from pathlib import Path
import sqlite3
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
INVALID = -2147483647


def main():
    filters = ["1", "Main.lParentID = -1", "Main.lParentID = 10",
               "Main.bIsGroup = 0 AND Main.lDontAutoDelete > 0",
               "Main.mText LIKE '%needle%' AND Main.bIsGroup = 0",
               "EXISTS (SELECT 1 FROM Data WHERE Data.lParentID=Main.lID)", ""]
    # Fractional values must remain REAL; equal keys need a unique ID order.
    rows = [
        (1, -1, 0, INVALID, INVALID, 100.25, 1.25, 0, "needle alpha"),
        (2, -1, 0, INVALID, INVALID, 100.25, 1.25, 1, "needle beta"),
        (3, -1, 0, INVALID, INVALID, 100.125, 2.5, 0, "gamma"),
        (4, -1, 1, INVALID, INVALID, 500, 500, 0, "group"),
        (5, 10, 0, 2.5, 0.5, 50, 1.5, 1, "needle child"),
        (6, 10, 0, 2.5, 0.5, 50, 1.5, 1, "child tie"),
        (7, 10, 0, 0, -0.5, 400, 200, 0, "child zero"),
        (8, 10, 1, INVALID, INVALID, 100, 700, 0, "nested group"),
        (9, -1, 0, -2.5, INVALID, 1, -1, 1, "negative sticky"),
        (10, -1, 0, None, None, None, None, 0, "null legacy key"),
        (11, -1, None, 0, 0, 1.000000000001, 1.000000000001, 0, "null legacy type"),
        (12, 10, 0, INVALID, INVALID, 9007199254740992, -0.000000000001, 0, "large key"),
    ]
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE Main(lID INTEGER PRIMARY KEY, lParentID INTEGER, "
                       "bIsGroup INTEGER, stickyClipOrder REAL, stickyClipGroupOrder REAL, "
                       "clipOrder REAL, clipGroupOrder REAL, lDontAutoDelete INTEGER, mText TEXT)")
    connection.executemany("INSERT INTO Main VALUES(?,?,?,?,?,?,?,?,?)", rows)
    connection.executescript("CREATE TABLE Data(lParentID INTEGER);INSERT INTO Data VALUES(1),(3),(5),(10)")
    statements = []
    for group in (False, True):
        for filter_sql in filters:
            for target in list(range(1, 13)) + [99]:
                statements.append((group, filter_sql, target))
    program = '#include "ListQueryBuilder.h"\n#include <iostream>\nint main() {\n'
    program += 'std::wcout << ListQuery::MainSortSql() << L"\\n" << ListQuery::GroupSortSql() << L"\\n";\n'
    for group, filter_sql, target in statements:
        program += ('std::wcout << ListQuery::BuildGoToRankSql(L"' + filter_sql + '", ' +
                    str(target) + ', ' + str(group).lower() + ') << L"\\n";\n')
    program += '}\n'
    with tempfile.TemporaryDirectory(prefix="ditto-sort-query-") as temp:
        source, binary = Path(temp) / "queries.cpp", Path(temp) / "queries"
        source.write_text(program)
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                        "-I", str(ROOT / "src"), str(source), "-o", str(binary)], check=True)
        sql = subprocess.check_output([str(binary)], text=True).splitlines()
    assert len(sql) == len(statements) + 2
    assert "lID DESC" in sql[0] and "lID DESC" in sql[1]
    checked = 0
    for query, (group, filter_sql, target) in zip(sql[2:], statements):
        predicate = filter_sql or "0"
        ids = [row[0] for row in connection.execute(
            "SELECT Main.lID FROM Main WHERE " + predicate + " ORDER BY " + sql[int(group)])]
        rank = connection.execute(query).fetchall()
        if target in ids:
            assert rank == [(ids.index(target),)], (group, filter_sql, target, ids, rank)
            assert ids[rank[0][0]] == target
        else:
            assert rank == [], (filter_sql, target, rank)
        # LIMIT/OFFSET pages must compose into exactly the same identity order.
        paged = []
        for offset in range(0, len(ids), 2):
            paged += [row[0] for row in connection.execute(
                "SELECT Main.lID FROM Main WHERE " + predicate + " ORDER BY " +
                sql[int(group)] + " LIMIT 2 OFFSET " + str(offset))]
        assert paged == ids
        checked += 1
    assert [row[0] for row in connection.execute(
        "SELECT Main.lID FROM Main WHERE lID IN (1,2) ORDER BY " + sql[0])] == [2, 1]
    print(f"production SQLite sorting and identity-position checks passed ({checked} cases)")


if __name__ == "__main__":
    main()
