#!/usr/bin/env python3
"""Exercise the production connection guard against concurrent SQLite writes."""

from pathlib import Path
import ctypes.util
import os
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
header = (ROOT / "src/sqlite/CppSQLite3.h").read_text(encoding="utf-8")
start = header.index("\tclass ScopedLock\n")
end = header.index("\n\t};", start) + len("\n\t};")
guard = header[start:end]

source = r'''
#include "sqlite3mc_amalgamation.h"
#include <chrono>
#include <future>
#include <stdexcept>
#include <thread>

class CppSQLite3DB
{
public:
    explicit CppSQLite3DB(sqlite3* db) : mpDB(db) {}
GUARD
private:
    void checkDB() { if (!mpDB) throw std::runtime_error("closed"); }
    sqlite3* mpDB;
};

static void Exec(sqlite3* db, const char* sql)
{
    if (sqlite3_exec(db, sql, nullptr, nullptr, nullptr) != SQLITE_OK)
        throw std::runtime_error(sqlite3_errmsg(db));
}

int main()
{
    sqlite3* db = nullptr;
    if (sqlite3_open_v2(":memory:", &db,
        SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE | SQLITE_OPEN_FULLMUTEX,
        nullptr) != SQLITE_OK || !sqlite3_db_mutex(db)) return 1;
    CppSQLite3DB connection(db);
    Exec(db, "CREATE TABLE items(id INTEGER PRIMARY KEY)");
    std::promise<void> attempting;
    std::future<void> attempted = attempting.get_future();
    std::future<void> writer;
    {
        CppSQLite3DB::ScopedLock lock(connection);
        // Recursive use must work, including SQLite API calls under the guard.
        CppSQLite3DB::ScopedLock nested(connection);
        Exec(db, "SAVEPOINT move; INSERT INTO items VALUES(1)");
        writer = std::async(std::launch::async, [&] {
            attempting.set_value();
            Exec(db, "INSERT INTO items VALUES(99)");
        });
        attempted.get();
        if (writer.wait_for(std::chrono::milliseconds(30)) !=
            std::future_status::timeout) return 2;
        Exec(db, "ROLLBACK TO move; RELEASE move");
    }
    writer.get();
    sqlite3_stmt* statement = nullptr;
    sqlite3_prepare_v2(db, "SELECT id FROM items", -1, &statement, nullptr);
    if (sqlite3_step(statement) != SQLITE_ROW ||
        sqlite3_column_int(statement, 0) != 99 ||
        sqlite3_step(statement) != SQLITE_DONE) return 3;
    sqlite3_finalize(statement);
    try {
        CppSQLite3DB::ScopedLock lock(connection);
        throw std::runtime_error("injected failure");
    } catch (const std::runtime_error&) {}
    // A different thread can acquire the mutex after exception unwinding.
    auto released = std::async(std::launch::async, [&] {
        int result = sqlite3_mutex_try(sqlite3_db_mutex(db));
        if (result == SQLITE_OK) sqlite3_mutex_leave(sqlite3_db_mutex(db));
        return result;
    });
    if (released.get() != SQLITE_OK) return 4;
    sqlite3_close(db);
}
'''.replace("GUARD", guard)

with tempfile.TemporaryDirectory(prefix="ditto-connection-lock-") as directory:
    cpp = Path(directory) / "test.cpp"
    executable = Path(directory) / "test"
    cpp.write_text(source, encoding="utf-8")
    library = ctypes.util.find_library("sqlite3")
    if not library:
        raise RuntimeError("SQLite runtime library is required")
    subprocess.run(
        [os.environ.get("CXX", "g++"), "-std=c++17", "-Wall", "-Wextra", "-Werror",
         "-pthread", "-I", str(ROOT / "src/sqlite"), str(cpp),
         "-l:" + library, "-o", str(executable)], check=True,
    )
    subprocess.run([str(executable)], check=True, timeout=15)

print("production SQLite connection lock: concurrent rollback isolation passed")
