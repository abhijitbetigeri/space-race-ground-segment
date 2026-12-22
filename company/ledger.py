"""Durable record of money promised, orders sent and what the world answered.

Three tables:
  commitments  money set aside for a mission before any of it is spent
  orders       one row per action batch, written BEFORE the batch is sent
  notes        decisions and refusals, each with a plain-language reason
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS commitments (
  name TEXT PRIMARY KEY, amount REAL NOT NULL, spent REAL NOT NULL DEFAULT 0,
  state TEXT NOT NULL CHECK (state IN ('open','closed')), reason TEXT, tick INTEGER);
CREATE TABLE IF NOT EXISTS orders (
  key TEXT PRIMARY KEY, planner TEXT NOT NULL, commitment TEXT, reason TEXT NOT NULL,
  cost REAL NOT NULL, actions TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('sending','sent','done','failed','unresolved')),
  seq0 INTEGER NOT NULL, tick INTEGER NOT NULL, receipts TEXT, attempts INTEGER NOT NULL DEFAULT 0,
  updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tick INTEGER, planner TEXT, verdict TEXT, reason TEXT, at REAL);
CREATE TABLE IF NOT EXISTS world (
  tick INTEGER, node TEXT, risk REAL, debris REAL, PRIMARY KEY (tick, node));
"""


class Ledger:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.db.commit()

    # -- small key/value state
    def get(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return default if r is None else json.loads(r["v"])

    def set(self, k, v):
        with self.db:
            self.db.execute("INSERT INTO kv VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    # -- commitments
    def commit(self, name, amount, reason, tick):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO commitments (name, amount, state, reason, tick) VALUES (?,?, 'open', ?, ?)",
                            (name, float(amount), reason, tick))

    def close(self, name):
        with self.db:
            self.db.execute("UPDATE commitments SET state='closed' WHERE name=?", (name,))

    def commitment(self, name):
        r = self.db.execute("SELECT * FROM commitments WHERE name=?", (name,)).fetchone()
        return dict(r) if r else None

    def reserved(self, excluding=None) -> float:
        """Money promised to open commitments and not yet spent."""
        r = self.db.execute("SELECT COALESCE(SUM(MAX(amount - spent, 0)), 0) AS x FROM commitments "
                            "WHERE state='open' AND name IS NOT ?", (excluding,)).fetchone()
        return float(r["x"])

    # -- orders
    def order(self, key):
        r = self.db.execute("SELECT * FROM orders WHERE key=?", (key,)).fetchone()
        return dict(r) if r else None

    def open_order(self, key, planner, commitment, reason, cost, actions, seq0, tick):
        with self.db:
            self.db.execute(
                "INSERT INTO orders (key, planner, commitment, reason, cost, actions, state, seq0, tick, updated) "
                "VALUES (?,?,?,?,?,?, 'sending', ?, ?, ?)",
                (key, planner, commitment, reason, float(cost), json.dumps(actions), seq0, tick, time.time()))

    def update_order(self, key, state, receipts=None, bump=False):
        with self.db:
            self.db.execute("UPDATE orders SET state=?, receipts=COALESCE(?, receipts), attempts=attempts+?, updated=? WHERE key=?",
                            (state, None if receipts is None else json.dumps(receipts), int(bump), time.time(), key))

    def settle(self, key, state, receipts):
        """Close an order exactly once; its cost moves from promised to spent."""
        with self.db:
            row = self.db.execute("SELECT state, commitment, cost FROM orders WHERE key=?", (key,)).fetchone()
            if row is None or row["state"] in ("done", "failed"):
                return
            self.db.execute("UPDATE orders SET state=?, receipts=?, updated=? WHERE key=?",
                            (state, json.dumps(receipts), time.time(), key))
            if state == "done" and row["commitment"]:
                self.db.execute("UPDATE commitments SET spent = spent + ? WHERE name=?", (row["cost"], row["commitment"]))

    def unresolved(self):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM orders WHERE state IN ('sending','sent','unresolved') ORDER BY updated")]

    def note(self, tick, planner, verdict, reason):
        last = self.db.execute("SELECT planner, verdict, reason FROM notes WHERE planner=? ORDER BY id DESC LIMIT 1", (planner,)).fetchone()
        if last and last["verdict"] == verdict and last["reason"] == reason:
            return False
        with self.db:
            self.db.execute("INSERT INTO notes (tick, planner, verdict, reason, at) VALUES (?,?,?,?,?)",
                            (tick, planner, verdict, reason, time.time()))
        return True

    def world_sample(self, tick, rows):
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO world VALUES (?,?,?,?)", [(tick, n, r, d) for n, r, d in rows])

    def backup(self, path):
        dst = sqlite3.connect(path)
        try:
            self.db.backup(dst)
        finally:
            dst.close()
