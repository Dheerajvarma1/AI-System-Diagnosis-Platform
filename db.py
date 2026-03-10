import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class DbConfig:
    path: str = "logs.db"


class Database:
    """
    Small SQLite wrapper that:
    - Initializes schema
    - Enables WAL for safe concurrent readers/writers (observer/agent/api)
    - Provides helpers for inserts/queries used by Observer/Agent/API
    """

    def __init__(self, config: DbConfig):
        self.path = config.path
        self._lock = threading.Lock()
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterable[sqlite3.Connection]:
        # check_same_thread=False: we use a new connection per call and guard writes with a lock
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  ts_utc TEXT NOT NULL,
                  source TEXT NOT NULL,
                  severity TEXT NOT NULL,
                  event_type TEXT NOT NULL,
                  raw_text TEXT NOT NULL,

                  -- Windows Event Log context (optional)
                  win_log_name TEXT,
                  win_record_number INTEGER,

                  inserted_at_utc TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_events_win_unique
                ON events(win_log_name, win_record_number)
                WHERE win_log_name IS NOT NULL AND win_record_number IS NOT NULL;
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_events_ts
                ON events(ts_utc);
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS system_metrics (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  ts_utc TEXT NOT NULL,
                  cpu_percent REAL NOT NULL,
                  memory_percent REAL NOT NULL,
                  memory_available_gb REAL NOT NULL,
                  disk_usage_percent REAL NOT NULL,
                  disk_free_gb REAL NOT NULL,
                  active_processes INTEGER NOT NULL,
                  top_processes_json TEXT NOT NULL,
                  inserted_at_utc TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_metrics_ts
                ON system_metrics(ts_utc);
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS diagnoses (
                  id INTEGER PRIMARY KEY AUTOINCREMENT,
                  ts_utc TEXT NOT NULL,
                  incident_summary TEXT NOT NULL,
                  root_cause TEXT NOT NULL,
                  causal_chain_json TEXT NOT NULL,
                  evidence_json TEXT NOT NULL,
                  data_source TEXT NOT NULL,
                  severity TEXT NOT NULL,
                  recommended_action TEXT NOT NULL,
                  confidence REAL NOT NULL,
                  needs_more_data INTEGER NOT NULL,
                  reasoning_trace_json TEXT NOT NULL,
                  inserted_at_utc TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_diagnoses_ts
                ON diagnoses(ts_utc);
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS kv_state (
                  key TEXT PRIMARY KEY,
                  value TEXT NOT NULL,
                  updated_at_utc TEXT NOT NULL
                );
                """
            )

            conn.commit()

    def kv_get(self, key: str) -> Optional[str]:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT value FROM kv_state WHERE key = ?", (key,))
            row = cur.fetchone()
            return None if row is None else str(row["value"])

    def kv_set(self, key: str, value: str) -> None:
        with self._lock:
            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO kv_state(key, value, updated_at_utc)
                    VALUES(?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at_utc=excluded.updated_at_utc
                    """,
                    (key, value, utc_now_iso()),
                )
                conn.commit()

    def insert_event(
        self,
        *,
        ts_utc: str,
        source: str,
        severity: str,
        event_type: str,
        raw_text: str,
        win_log_name: Optional[str] = None,
        win_record_number: Optional[int] = None,
    ) -> None:
        with self._lock:
            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT OR IGNORE INTO events(
                      ts_utc, source, severity, event_type, raw_text,
                      win_log_name, win_record_number,
                      inserted_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ts_utc,
                        source,
                        severity,
                        event_type,
                        raw_text,
                        win_log_name,
                        win_record_number,
                        utc_now_iso(),
                    ),
                )
                conn.commit()

    def insert_metrics(
        self,
        *,
        ts_utc: str,
        cpu_percent: float,
        memory_percent: float,
        memory_available_gb: float,
        disk_usage_percent: float,
        disk_free_gb: float,
        active_processes: int,
        top_processes: List[Dict[str, Any]],
    ) -> None:
        with self._lock:
            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO system_metrics(
                      ts_utc, cpu_percent, memory_percent, memory_available_gb,
                      disk_usage_percent, disk_free_gb, active_processes,
                      top_processes_json, inserted_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ts_utc,
                        float(cpu_percent),
                        float(memory_percent),
                        float(memory_available_gb),
                        float(disk_usage_percent),
                        float(disk_free_gb),
                        int(active_processes),
                        json.dumps(top_processes, ensure_ascii=False),
                        utc_now_iso(),
                    ),
                )
                conn.commit()

    def insert_diagnosis(self, diagnosis: Dict[str, Any]) -> None:
        with self._lock:
            with self.connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO diagnoses(
                      ts_utc, incident_summary, root_cause, causal_chain_json, evidence_json,
                      data_source, severity, recommended_action, confidence, needs_more_data,
                      reasoning_trace_json, inserted_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        diagnosis["ts_utc"],
                        diagnosis["incident_summary"],
                        diagnosis["root_cause"],
                        json.dumps(diagnosis["causal_chain"], ensure_ascii=False),
                        json.dumps(diagnosis["evidence"], ensure_ascii=False),
                        diagnosis["data_source"],
                        diagnosis["severity"],
                        diagnosis["recommended_action"],
                        float(diagnosis["confidence"]),
                        1 if bool(diagnosis["needs_more_data"]) else 0,
                        json.dumps(diagnosis.get("reasoning_trace", []), ensure_ascii=False),
                        utc_now_iso(),
                    ),
                )
                conn.commit()

    def fetch_events(self, since_ts_utc: str, limit: int = 200) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ts_utc, source, severity, event_type, raw_text, win_log_name, win_record_number
                FROM events
                WHERE ts_utc >= ?
                ORDER BY ts_utc ASC
                LIMIT ?
                """,
                (since_ts_utc, limit),
            )
            return [dict(r) for r in cur.fetchall()]

    def fetch_metrics(self, since_ts_utc: str, limit: int = 200) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ts_utc, cpu_percent, memory_percent, memory_available_gb,
                       disk_usage_percent, disk_free_gb, active_processes, top_processes_json
                FROM system_metrics
                WHERE ts_utc >= ?
                ORDER BY ts_utc ASC
                LIMIT ?
                """,
                (since_ts_utc, limit),
            )
            rows = [dict(r) for r in cur.fetchall()]
            for r in rows:
                try:
                    r["top_processes"] = json.loads(r.get("top_processes_json") or "[]")
                except Exception:
                    r["top_processes"] = []
            return rows

    def fetch_latest_diagnosis(self) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ts_utc, incident_summary, root_cause, causal_chain_json, evidence_json,
                       data_source, severity, recommended_action, confidence, needs_more_data,
                       reasoning_trace_json
                FROM diagnoses
                ORDER BY ts_utc DESC
                LIMIT 1
                """
            )
            row = cur.fetchone()
            if not row:
                return None
            d = dict(row)
            d["causal_chain"] = json.loads(d.get("causal_chain_json") or "[]")
            d["evidence"] = json.loads(d.get("evidence_json") or "[]")
            d["needs_more_data"] = bool(d.get("needs_more_data"))
            d["reasoning_trace"] = json.loads(d.get("reasoning_trace_json") or "[]")
            # keep schema compatibility
            return {
                "ts_utc": d["ts_utc"],
                "incident_summary": d["incident_summary"],
                "root_cause": d["root_cause"],
                "causal_chain": d["causal_chain"],
                "evidence": d["evidence"],
                "data_source": d["data_source"],
                "severity": d["severity"],
                "recommended_action": d["recommended_action"],
                "confidence": float(d["confidence"]),
                "needs_more_data": bool(d["needs_more_data"]),
                "reasoning_trace": d["reasoning_trace"],
            }

