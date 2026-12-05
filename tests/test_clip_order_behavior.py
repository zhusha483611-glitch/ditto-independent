#!/usr/bin/env python3
"""Execute the frozen WP4 SQL projection and verify documented move outcomes.

This portable check binds frozen SQL templates to their current CClip method
source and executes them against the independent SQLite fixture. It also compiles
and calls the exact extracted CClip::MoveUp/MoveDown bodies with a fixture-seeded
FakeDB adapter. That adapter substitutes for the production database boundary;
real MFC/SQLite integration and Windows integration steps remain separate.
Only successful query paths are comparable here; production SQLite exception
handling is not tested, and unexpected adapter exceptions fail the harness.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "tests/fixtures/refactor/clip-order.sql"
SOURCE_PATH = ROOT / "src/Clip.cpp"
INVALID_STICKY = -2147483647


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def read_query_templates(fixture: str) -> dict[str, str]:
    lines = fixture.splitlines()
    templates: dict[str, str] = {}
    index = 0
    while index < len(lines):
        marker = re.fullmatch(r"-- @query (\S+)", lines[index])
        if not marker:
            index += 1
            continue
        fragments: list[str] = []
        index += 1
        while index < len(lines) and lines[index].startswith("-- |"):
            fragments.append(lines[index][4:])
            index += 1
        templates[marker.group(1)] = "".join(fragments).replace(r"\s", " ")
    require(len(templates) == 26, f"expected 26 frozen SQL templates, got {len(templates)}")
    return templates


def function_body(source: str, method: str) -> str:
    signature = re.search(r"\bCClip::" + re.escape(method) + r"\s*\(", source)
    require(signature is not None, f"CClip::{method} definition exists")
    assert signature is not None
    opening = source.find("{", signature.end())
    require(opening >= 0, f"CClip::{method} body opens")

    depth = 0
    state = "code"
    quote = ""
    index = opening
    while index < len(source):
        char = source[index]
        next_two = source[index:index + 2]
        if state == "line_comment":
            if char == "\n":
                state = "code"
        elif state == "block_comment":
            if next_two == "*/":
                state = "code"
                index += 1
        elif state == "string":
            if char == "\\":
                index += 1
            elif char == quote:
                state = "code"
        else:
            if next_two == "//":
                state = "line_comment"
                index += 1
            elif next_two == "/*":
                state = "block_comment"
                index += 1
            elif char in ('"', "'"):
                state = "string"
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return source[opening:index + 1]
        index += 1
    raise AssertionError(f"CClip::{method} body is not closed")


def compact(value: str) -> str:
    return re.sub(r"\s+", "", value)


def check_templates_match_source(source: str, templates: dict[str, str]) -> None:
    bodies: dict[str, str] = {}
    for name, template in templates.items():
        method = name.split(".", 1)[0]
        if method not in bodies:
            body = function_body(source, method)
            raw_literals = re.findall(r'"(?:\\.|[^"\\])*"', body)
            decoded: list[str] = []
            for literal in raw_literals:
                try:
                    decoded.append(ast.literal_eval(literal))
                except (SyntaxError, ValueError) as error:
                    raise AssertionError(f"could not decode C++ literal in CClip::{method}: {error}") from error
            bodies[method] = compact("".join(decoded))
        require(
            compact(template) in bodies[method],
            f"frozen SQL template {name} still occurs in CClip::{method}",
        )


def execute_statement_after(lines: list[str], marker_index: int, connection: sqlite3.Connection) -> list[tuple]:
    statement = ""
    results: list[tuple] = []
    for line in lines[marker_index + 1:]:
        if line.startswith("-- @"):
            break
        if line.lstrip().startswith("--") or not line.strip():
            continue
        statement += line + "\n"
        if sqlite3.complete_statement(statement):
            cursor = connection.execute(statement)
            if cursor.description:
                results.append(cursor.fetchone())
            statement = ""
    require(not statement.strip(), "fixture statement after marker ends with semicolon")
    return results


def check_seed_sequences_and_getters(fixture: str) -> None:
    lines = fixture.splitlines()
    connection = sqlite3.connect(":memory:")
    connection.executescript(fixture)

    sequence_markers = 0
    getter_markers = 0
    for index, line in enumerate(lines):
        sequence = re.fullmatch(r"-- @sequence (\S+) [^:]+: (.*)", line)
        if sequence:
            sequence_markers += 1
            rows = execute_statement_after(lines, index, connection)
            require(len(rows) == 1, f"sequence {sequence.group(1)} emits one row")
            actual = rows[0][1] or ""
            require(actual == sequence.group(2), f"sequence {sequence.group(1)}: {actual}")
        getter = re.fullmatch(r"-- @getter (.*)", line)
        if getter:
            getter_markers += 1
            expected = dict(
                (name, int(value))
                for name, value in re.findall(r"([A-Za-z0-9_.]+)=(-?\d+)", getter.group(1))
            )
            results = execute_statement_after(lines, index, connection)
            actual = {str(row[0]): int(row[1]) for row in results}
            require(actual == expected, f"getter results: expected {expected}, got {actual}")

    require(sequence_markers == 4, f"expected four seed sequences, got {sequence_markers}")
    require(getter_markers == 4, f"expected four getter groups, got {getter_markers}")
    connection.close()


def move_cases(fixture: str) -> list[dict[str, str]]:
    cases: list[dict[str, str]] = []
    pattern = re.compile(
        r"-- @move (MoveUp|MoveDown) (\S+) target=(\d+) order=(-?\d+(?:\.\d+)?)"
        r" -> (\w+)=(-?\d+(?:\.\d+)?) ids=([\d,]+)"
    )
    for line in fixture.splitlines():
        match = pattern.fullmatch(line)
        if match:
            cases.append(
                {
                    "method": match.group(1),
                    "list": match.group(2),
                    "target": match.group(3),
                    "initial": match.group(4),
                    "field": match.group(5),
                    "expected_order": match.group(6),
                    "ids": match.group(7),
                }
            )
    require(len(cases) == 8, f"expected eight move cases, got {len(cases)}")
    return cases


def query_parameters(template: str, parent: int | None, order: float) -> tuple[str, tuple]:
    parameters: list[float | int] = []

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "%d":
            require(parent is not None, "group SQL requires parent ID")
            parameters.append(parent)
        else:
            parameters.append(order)
        return "?"

    return re.sub(r"%[df]", replace, template), tuple(parameters)


def run_template(
    connection: sqlite3.Connection,
    templates: dict[str, str],
    name: str,
    parent: int | None,
    order: float,
) -> tuple | None:
    sql, parameters = query_parameters(templates[name], parent, order)
    cursor = connection.execute(sql, parameters)
    return cursor.fetchone()


def order_column(list_name: str) -> str:
    return {
        "root_nonsticky": "clipOrder",
        "root_sticky": "stickyClipOrder",
        "group10_nonsticky": "clipGroupOrder",
        "group10_sticky": "stickyClipGroupOrder",
    }[list_name]


def query_list_name(list_name: str) -> str:
    return list_name.replace("group10_", "group_")


def sequence_for(connection: sqlite3.Connection, list_name: str) -> str:
    parent = 10 if list_name.startswith("group10_") else None
    sticky_column = "stickyClipGroupOrder" if parent is not None else "stickyClipOrder"
    order = order_column(list_name)
    sticky_test = "<>" if list_name.endswith("_sticky") else "="
    where = f"{sticky_column} {sticky_test} {INVALID_STICKY}"
    if parent is not None:
        where = f"lParentID = {parent} AND {where}"
    rows = connection.execute(f"SELECT lID FROM Main WHERE {where} ORDER BY {order} DESC").fetchall()
    return ",".join(str(row[0]) for row in rows)


def check_move_cases(fixture: str, templates: dict[str, str], source: str) -> None:
    cases = move_cases(fixture)
    for case in cases:
        method = case["method"]
        list_name = case["list"]
        target_id = int(case["target"])
        current_order = float(case["initial"])
        expected_order = float(case["expected_order"])
        parent = 10 if list_name.startswith("group10_") else None
        column = order_column(list_name)
        body = function_body(source, method)
        compact_body = compact(body)
        if method == "MoveUp":
            formula_candidates = (
                "orderAbove+(orderTwoAbove-orderAbove)/2.0",
                "orderAbove+1",
            )
        else:
            formula_candidates = (
                "orderBelow+(orderTwoBelow-orderBelow)/2.0",
                "orderBelow-1",
            )
        for formula in formula_candidates:
            require(formula in compact_body, f"{method} contains its frozen order formula {formula}")

        connection = sqlite3.connect(":memory:")
        connection.executescript(fixture)
        query_list = query_list_name(list_name)
        first = run_template(connection, templates, f"{method}.{query_list}.first", parent, current_order)
        require(first is not None, f"{method} {list_name} finds a first neighbor for {target_id}")
        first_order = float(first[1])
        second = run_template(connection, templates, f"{method}.{query_list}.second", parent, first_order)
        if second is None:
            calculated_order = first_order + (1 if method == "MoveUp" else -1)
        else:
            second_order = float(second[1])
            calculated_order = first_order + (second_order - first_order) / 2.0
        require(
            abs(calculated_order - expected_order) < 1e-9,
            f"{method} {list_name} target {target_id}: expected order {expected_order}, got {calculated_order}",
        )
        connection.execute(f"UPDATE Main SET {column} = ? WHERE lID = ?", (calculated_order, target_id))
        connection.commit()
        actual_ids = sequence_for(connection, list_name)
        require(actual_ids == case["ids"], f"{method} {list_name} ID sequence: {actual_ids}")
        connection.close()


def check_no_neighbor_boundaries(fixture: str, templates: dict[str, str]) -> None:
    for list_name in ("root_nonsticky", "root_sticky", "group10_nonsticky", "group10_sticky"):
        parent = 10 if list_name.startswith("group10_") else None
        column = order_column(list_name)
        connection = sqlite3.connect(":memory:")
        connection.executescript(fixture)
        sticky_column = "stickyClipGroupOrder" if parent is not None else "stickyClipOrder"
        sticky_test = "<>" if list_name.endswith("_sticky") else "="
        where = f"{sticky_column} {sticky_test} {INVALID_STICKY}"
        if parent is not None:
            where = f"lParentID = {parent} AND {where}"
        minimum, maximum = connection.execute(
            f"SELECT MIN({column}), MAX({column}) FROM Main WHERE {where}"
        ).fetchone()
        require(minimum is not None and maximum is not None, f"fixture includes {list_name}")
        query_list = query_list_name(list_name)
        up = run_template(connection, templates, f"MoveUp.{query_list}.first", parent, float(maximum))
        down = run_template(connection, templates, f"MoveDown.{query_list}.first", parent, float(minimum))
        require(up is None, f"MoveUp {list_name} top boundary has no neighbor")
        require(down is None, f"MoveDown {list_name} bottom boundary has no neighbor")
        connection.close()


def read_seed_rows(fixture: str) -> list[tuple[int, ...]]:
    seed = re.search(r"INSERT INTO Main \([^;]+?\) VALUES(.*?);", fixture, re.DOTALL)
    require(seed is not None, "fixture seed insert exists")
    assert seed is not None
    rows = [
        tuple(int(value) for value in row)
        for row in re.findall(
            r"\(\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,"
            r"\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)",
            seed.group(1),
        )
    ]
    require(len(rows) == 22, f"expected 22 fixture seed rows, got {len(rows)}")
    return rows


def cpp_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def extracted_move_harness(fixture: str, source: str) -> str:
    seed_rows = read_seed_rows(fixture)
    cases = move_cases(fixture)
    rows_cpp = ",\n".join(
        "    Row{%d, %d, %d, %d, %d, %d, %d}"
        % row
        for row in seed_rows
    )
    cases_cpp = ",\n".join(
        "    MoveCase{%s, %s, %d, %s, %s, %s, std::vector<int>{%s}}"
        % (
            cpp_string(case["method"]),
            cpp_string(case["list"]),
            int(case["target"]),
            case["initial"],
            cpp_string(case["field"]),
            case["expected_order"],
            ",".join(case["ids"].split(",")),
        )
        for case in cases
    )
    move_up = function_body(source, "MoveUp")
    move_down = function_body(source, "MoveDown")
    template = r'''#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

#define _T(value) value
#define INVALID_STICKY (-(2147483647))
// Adapter failures must never masquerade as successful no-neighbor paths.
// Production CppSQLite3 exception handling is outside this success-path harness.
#define CATCH_SQLITE_EXCEPTION catch (...) { std::cerr << "unexpected FakeDB exception\n"; throw; }

struct Row {
    int id;
    int parentId;
    int isGroup;
    double clipOrder;
    double clipGroupOrder;
    double stickyClipOrder;
    double stickyClipGroupOrder;
};

static double Field(const Row& row, const std::string& column) {
    if (column == "clipOrder") return row.clipOrder;
    if (column == "clipGroupOrder") return row.clipGroupOrder;
    if (column == "stickyClipOrder") return row.stickyClipOrder;
    if (column == "stickyClipGroupOrder") return row.stickyClipGroupOrder;
    std::cerr << "unknown fixture field " << column << '\n';
    std::exit(2);
}
static double& MutableField(Row& row, const std::string& column) {
    if (column == "clipOrder") return row.clipOrder;
    if (column == "clipGroupOrder") return row.clipGroupOrder;
    if (column == "stickyClipOrder") return row.stickyClipOrder;
    if (column == "stickyClipGroupOrder") return row.stickyClipGroupOrder;
    std::cerr << "unknown mutable fixture field " << column << '\n';
    std::exit(2);
}

struct CppSQLite3Query {
    bool hasRow = false;
    int id = 0;
    double value = 0;
    bool eof() const { return !hasRow; }
    int getIntField(const char*) const { return id; }
    double getFloatField(const char*) const { return value; }
};

class FakeDB {
public:
    std::vector<Row> rows;

    template <typename... Args>
    CppSQLite3Query execQueryEx(const char* query, Args... args) const {
        const std::vector<double> parameters{static_cast<double>(args)...};
        const std::string sql(query);
        const std::string selectPrefix = "SELECT lID, ";
        const size_t selectAt = sql.find(selectPrefix);
        const size_t fromAt = sql.find(" FROM Main", selectAt);
        if (selectAt == std::string::npos || fromAt == std::string::npos) {
            std::cerr << "unrecognized extracted query: " << sql << '\n';
            std::exit(2);
        }
        const std::string orderColumn = sql.substr(selectAt + selectPrefix.size(),
                                                   fromAt - selectAt - selectPrefix.size());
        const bool hasParent = sql.find("lParentID = %d") != std::string::npos;
        const int parent = hasParent ? static_cast<int>(parameters.at(0)) : 0;
        const double threshold = parameters.at(hasParent ? 1 : 0);
        const std::string stickyColumn = sql.find("stickyClipGroupOrder") != std::string::npos
            ? "stickyClipGroupOrder" : "stickyClipOrder";
        const std::string notSticky = stickyColumn + " <> ";
        const std::string equalSticky = stickyColumn + " == ";
        const std::string singleEqualSticky = stickyColumn + " = ";
        const bool requireSticky = sql.find(notSticky) != std::string::npos;
        const bool requireNonSticky = sql.find(equalSticky) != std::string::npos ||
                                      sql.find(singleEqualSticky) != std::string::npos;
        const std::string greater = orderColumn + " > %f";
        const std::string less = orderColumn + " < %f";
        const bool findGreater = sql.find(greater) != std::string::npos;
        const bool findLess = sql.find(less) != std::string::npos;
        if ((!findGreater && !findLess) || (requireSticky && requireNonSticky)) {
            std::cerr << "unsupported extracted query predicate: " << sql << '\n';
            std::exit(2);
        }
        std::vector<const Row*> matches;
        for (const Row& row : rows) {
            if (hasParent && row.parentId != parent) continue;
            const double sticky = Field(row, stickyColumn);
            if (requireSticky && sticky == INVALID_STICKY) continue;
            if (requireNonSticky && sticky != INVALID_STICKY) continue;
            const double order = Field(row, orderColumn);
            if (findGreater && !(order > threshold)) continue;
            if (findLess && !(order < threshold)) continue;
            matches.push_back(&row);
        }
        const bool ascending = sql.find("ORDER BY " + orderColumn + " ASC") != std::string::npos;
        std::stable_sort(matches.begin(), matches.end(), [&](const Row* left, const Row* right) {
            if (Field(*left, orderColumn) == Field(*right, orderColumn)) return left->id < right->id;
            return ascending ? Field(*left, orderColumn) < Field(*right, orderColumn)
                             : Field(*left, orderColumn) > Field(*right, orderColumn);
        });
        CppSQLite3Query result;
        if (!matches.empty()) {
            result.hasRow = true;
            result.id = matches.front()->id;
            result.value = Field(*matches.front(), orderColumn);
        }
        return result;
    }
};

struct App { FakeDB m_db; };
App theApp;
const char* StrF(const char*, ...) { return ""; }
void Log(const char*) {}

class CClip {
public:
    int m_id = 0;
    double m_clipOrder = INVALID_STICKY;
    double m_clipGroupOrder = INVALID_STICKY;
    double m_stickyClipOrder = INVALID_STICKY;
    double m_stickyClipGroupOrder = INVALID_STICKY;
    void MoveUp(int parentId);
    void MoveDown(int parentId);
};

static std::vector<Row> SeedRows() {
    return {
__SEED_ROWS__
    };
}

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-variable"
__MOVE_UP__

__MOVE_DOWN__
#pragma GCC diagnostic pop

struct MoveCase {
    const char* method;
    const char* list;
    int target;
    double initial;
    const char* field;
    double expectedOrder;
    std::vector<int> expectedIds;
};

static const MoveCase kCases[] = {
__MOVE_CASES__
};

static double& ClipField(CClip& clip, const std::string& name) {
    if (name == "clipOrder") return clip.m_clipOrder;
    if (name == "clipGroupOrder") return clip.m_clipGroupOrder;
    if (name == "stickyClipOrder") return clip.m_stickyClipOrder;
    if (name == "stickyClipGroupOrder") return clip.m_stickyClipGroupOrder;
    std::cerr << "unknown clip field " << name << '\n';
    std::exit(2);
}

static Row* FindRow(int id) {
    for (Row& row : theApp.m_db.rows) if (row.id == id) return &row;
    return nullptr;
}

static CClip LoadClip(int id) {
    Row* row = FindRow(id);
    if (!row) { std::cerr << "missing fixture clip " << id << '\n'; std::exit(2); }
    CClip clip;
    clip.m_id = row->id;
    clip.m_clipOrder = row->clipOrder;
    clip.m_clipGroupOrder = row->clipGroupOrder;
    clip.m_stickyClipOrder = row->stickyClipOrder;
    clip.m_stickyClipGroupOrder = row->stickyClipGroupOrder;
    return clip;
}

static std::vector<int> OrderedIds(const std::string& list) {
    const bool group = list.find("group10_") == 0;
    const bool sticky = list.find("_sticky") != std::string::npos;
    const std::string orderColumn =
        list == "root_nonsticky" ? "clipOrder" :
        list == "root_sticky" ? "stickyClipOrder" :
        list == "group10_nonsticky" ? "clipGroupOrder" : "stickyClipGroupOrder";
    const std::string stickyColumn = group ? "stickyClipGroupOrder" : "stickyClipOrder";
    std::vector<const Row*> selected;
    for (const Row& row : theApp.m_db.rows) {
        if (group && row.parentId != 10) continue;
        const double stickyOrder = Field(row, stickyColumn);
        if (sticky ? stickyOrder == INVALID_STICKY : stickyOrder != INVALID_STICKY) continue;
        selected.push_back(&row);
    }
    std::stable_sort(selected.begin(), selected.end(), [&](const Row* left, const Row* right) {
        if (Field(*left, orderColumn) == Field(*right, orderColumn)) return left->id < right->id;
        return Field(*left, orderColumn) > Field(*right, orderColumn);
    });
    std::vector<int> ids;
    for (const Row* row : selected) ids.push_back(row->id);
    return ids;
}

static void Check(bool condition, const std::string& label) {
    if (!condition) { std::cerr << "FAIL: " << label << '\n'; std::exit(1); }
}

static void TestDocumentedMoves() {
    for (const MoveCase& item : kCases) {
        theApp.m_db.rows = SeedRows();
        CClip clip = LoadClip(item.target);
        const std::string field(item.field);
        Check(std::abs(ClipField(clip, field) - item.initial) < 1e-9,
              std::string(item.method) + " target initial order " + item.list);
        const int parent = std::string(item.list).find("group10_") == 0 ? 10 : -1;
        if (std::string(item.method) == "MoveUp") clip.MoveUp(parent);
        else clip.MoveDown(parent);
        Check(std::abs(ClipField(clip, field) - item.expectedOrder) < 1e-9,
              std::string(item.method) + " extracted method order " + item.list);
        Row* target = FindRow(item.target);
        Check(target != nullptr, "move target row still exists");
        MutableField(*target, field) = ClipField(clip, field);
        Check(OrderedIds(item.list) == item.expectedIds,
              std::string(item.method) + " extracted method IDs " + item.list);
    }
}

static void TestTopBottomBoundaries() {
    for (const char* listName : {"root_nonsticky", "root_sticky", "group10_nonsticky", "group10_sticky"}) {
        theApp.m_db.rows = SeedRows();
        const std::string list(listName);
        const std::vector<int> ids = OrderedIds(list);
        Check(!ids.empty(), "boundary list populated " + list);
        const int parent = list.find("group10_") == 0 ? 10 : -1;
        CClip top = LoadClip(ids.front());
        const std::string field = list == "root_nonsticky" ? "clipOrder" :
            list == "root_sticky" ? "stickyClipOrder" :
            list == "group10_nonsticky" ? "clipGroupOrder" : "stickyClipGroupOrder";
        const double topBefore = ClipField(top, field);
        top.MoveUp(parent);
        Check(ClipField(top, field) == topBefore, "top boundary unchanged " + list);
        CClip bottom = LoadClip(ids.back());
        const double bottomBefore = ClipField(bottom, field);
        bottom.MoveDown(parent);
        Check(ClipField(bottom, field) == bottomBefore, "bottom boundary unchanged " + list);
    }
}

static void TestEmptyAndSingleItem() {
    for (const char* listName : {"root_nonsticky", "root_sticky", "group10_nonsticky", "group10_sticky"}) {
        const std::string list(listName);
        const int parent = list.find("group10_") == 0 ? 10 : -1;
        const std::string field = list == "root_nonsticky" ? "clipOrder" :
            list == "root_sticky" ? "stickyClipOrder" :
            list == "group10_nonsticky" ? "clipGroupOrder" : "stickyClipGroupOrder";
        theApp.m_db.rows.clear();
        CClip empty;
        ClipField(empty, field) = 50;
        const double emptyBefore = ClipField(empty, field);
        empty.MoveUp(parent);
        empty.MoveDown(parent);
        Check(ClipField(empty, field) == emptyBefore, "empty list unchanged " + list);

        Row single{900, parent, 0, 10, 10, INVALID_STICKY, INVALID_STICKY};
        if (list.find("_sticky") != std::string::npos) {
            if (parent > -1) single.stickyClipGroupOrder = 7;
            else single.stickyClipOrder = 7;
        }
        theApp.m_db.rows = {single};
        CClip one = LoadClip(900);
        const double oneBefore = ClipField(one, field);
        one.MoveUp(parent);
        one.MoveDown(parent);
        Check(ClipField(one, field) == oneBefore, "single item unchanged " + list);
    }
}

static void TestCrossGroupIsolation() {
    theApp.m_db.rows = SeedRows();
    Row* otherGroup = FindRow(41);
    Check(otherGroup != nullptr, "cross-group fixture row exists");
    otherGroup->clipGroupOrder = 65;
    CClip clip = LoadClip(23);
    clip.MoveUp(10);
    Check(std::abs(clip.m_clipGroupOrder - 70.0) < 1e-9,
          "parent-20 row is ignored by extracted parent-10 MoveUp query");
}

int main() {
    TestDocumentedMoves();
    TestTopBottomBoundaries();
    TestEmptyAndSingleItem();
    TestCrossGroupIsolation();
    std::cout << "extracted CClip MoveUp/MoveDown tests passed (FakeDB boundary)\n";
    return 0;
}
'''
    return (
        template.replace("__SEED_ROWS__", rows_cpp)
        .replace("__MOVE_UP__", "void CClip::MoveUp(int parentId) " + move_up)
        .replace("__MOVE_DOWN__", "void CClip::MoveDown(int parentId) " + move_down)
        .replace("__MOVE_CASES__", cases_cpp)
    )


def check_extracted_move_methods(fixture: str, source: str) -> None:
    windows = os.name == "nt"
    compiler = shutil.which("cl" if windows else "g++")
    require(compiler is not None, "cl (Windows) or g++ (Linux) is available for exact extracted CClip method harness")
    assert compiler is not None
    with tempfile.TemporaryDirectory(prefix="ditto-clip-order-methods-") as temp_dir:
        temp = Path(temp_dir)
        harness = temp / "clip_order_methods.cpp"
        binary = temp / ("clip_order_methods.exe" if windows else "clip_order_methods")
        harness.write_text(extracted_move_harness(fixture, source), encoding="utf-8")
        command = ([compiler, "/nologo", "/std:c++17", "/EHsc", "/W4", "/utf-8",
                    str(harness), "/Fe:" + str(binary)] if windows else
                   [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
                    str(harness), "-o", str(binary)])
        compile_result = subprocess.run(
            command,
            cwd=temp,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        require(compile_result.returncode == 0,
                "compile extracted CClip methods: " + compile_result.stdout)
        run_result = subprocess.run(
            [str(binary)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        require(run_result.returncode == 0, "run extracted CClip methods: " + run_result.stdout)
        require("extracted CClip MoveUp/MoveDown tests passed" in run_result.stdout,
                "extracted method harness emitted success")


def main() -> None:
    fixture = FIXTURE_PATH.read_text(encoding="utf-8")
    source = SOURCE_PATH.read_text(encoding="utf-8")
    templates = read_query_templates(fixture)
    check_templates_match_source(source, templates)
    check_seed_sequences_and_getters(fixture)
    check_move_cases(fixture, templates, source)
    check_no_neighbor_boundaries(fixture, templates)
    check_extracted_move_methods(fixture, source)
    print("clip order fixture projection and extracted CClip methods passed (FakeDB is an adapter, not MFC/SQLite integration)")


if __name__ == "__main__":
    main()
