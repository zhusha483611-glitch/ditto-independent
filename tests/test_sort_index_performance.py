#!/usr/bin/env python3
"""Correctness/query-plan gate and non-SLA read/write evidence for sort indexes."""
from pathlib import Path
import json
import re
import sqlite3
import statistics
import time

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'src/DatabaseUtilities.cpp').read_text(encoding='utf-8')
BODY = SOURCE.split('static void EnsureListSortIndexes(', 1)[1].split('\n// This marker', 1)[0]
INDEXES = re.findall(r'db\.execDML\(_T\("(CREATE INDEX[^"\\]*)"\)\)', BODY)
assert len(INDEXES) == 4


def timed(fn, rounds=3):
    results = []
    for _ in range(rounds):
        start = time.perf_counter(); fn(); results.append((time.perf_counter()-start)*1000)
    return round(statistics.median(results), 3)


def fixture(count, with_no_group):
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE Main(lID INTEGER PRIMARY KEY,lParentID INTEGER,bIsGroup INTEGER,lDontAutoDelete INTEGER,stickyClipOrder REAL,clipOrder REAL,stickyClipGroupOrder REAL,clipGroupOrder REAL)')
    db.executemany('INSERT INTO Main VALUES(?,?,?,?,?,?,?,?)',
                   ((i, -1, int(i % 100 == 0), int(i % 2 == 0), -2147483647, i, -2147483647, i) for i in range(1,count+1)))
    db.execute('CREATE INDEX Main_IsGroup ON Main(bIsGroup DESC)')
    for sql in INDEXES:
        if with_no_group or 'Main_NoGroup_V2' not in sql: db.execute(sql)
    db.commit()
    return db


def main():
    measurements = []
    queries = {
        'all': 'SELECT lID FROM Main WHERE bIsGroup=0 ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC',
        'favorites': 'SELECT lID FROM Main WHERE bIsGroup=0 AND lDontAutoDelete>0 ORDER BY stickyClipOrder DESC,bIsGroup ASC,clipOrder DESC,lID DESC',
    }
    for count in (10000, 100000):
        before, after = fixture(count, False), fixture(count, True)
        entry = {'rows': count, 'views': {}}
        for view, sql in queries.items():
            expected = before.execute(sql).fetchall()
            assert after.execute(sql).fetchall() == expected, 'new index cannot alter identity/order'
            plan = ' '.join(row[3] for row in after.execute('EXPLAIN QUERY PLAN '+sql+' LIMIT 40'))
            assert 'Main_NoGroup_V2' in plan, plan
            assert 'TEMP B-TREE' not in plan, plan
            first = sql+' LIMIT 40'
            deep = sql+f' LIMIT 40 OFFSET {len(expected)-40}'
            entry['views'][view] = {
                'first_before_ms': timed(lambda: before.execute(first).fetchall()),
                'first_after_ms': timed(lambda: after.execute(first).fetchall()),
                'deep_after_ms': timed(lambda: after.execute(deep).fetchall()),
                'query_plan': plan,
            }
        def writes(db):
            db.executemany('INSERT INTO Main VALUES(?,?,?,?,?,?,?,?)',
                           ((i,-1,0,1,-2147483647,i,-2147483647,i) for i in range(count+1,count+2001)))
            db.rollback()
        entry['insert_2000_before_ms'] = timed(lambda: writes(before))
        entry['insert_2000_after_ms'] = timed(lambda: writes(after))
        measurements.append(entry)
    print(json.dumps({'sqlite': sqlite3.sqlite_version, 'note':'Linux synthetic timings, not Windows UI SLA', 'measurements': measurements}, indent=2))


if __name__ == '__main__':
    main()
