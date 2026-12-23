# ADR 0001: Storage & Concurrency Architecture

## Status
Accepted (v1.1 MVP)

## Context
The application needs to support single-process operations across GUI, CLI, and MCP interfaces, with potential future extensions to multi-worker concurrency.

## Decision
1. **Atomic JSON (v1.1)**: We use JSON files for project state (`ClipProject`), written atomically via temporary files and `os.replace`.
2. **Project-Level Locking**: A simple file-lock context manager (`.lock` files using `O_CREAT | O_EXCL` with stale check & cleanup) ensures safe access across concurrent local processes (GUI / CLI / MCP).
3. **SQLite WAL (Future)**: SQLite WAL is documented as an optional future ledger if multi-worker distributed concurrency becomes necessary, keeping the primary MVP simple and inspectable as JSON.
