import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import psutil
from dotenv import load_dotenv
from rich.console import Console

from db import Database, DbConfig, utc_now_iso

load_dotenv()

console = Console()


def _severity_from_event_type(event_type: int) -> str:
    # win32evtlog EventType constants (imported lazily in Windows reader)
    # 1=ERROR, 2=WARNING, 4=INFORMATION, 8=AUDIT_SUCCESS, 16=AUDIT_FAILURE
    if event_type == 1:
        return "ERROR"
    if event_type == 2:
        return "WARNING"
    return "INFO"


class LogObserver:
    """
    Option A (Windows):
    - Poll Windows Event Logs (System/Application) forward, deduped by (log_name, record_number)
    - Sample psutil metrics every METRICS_INTERVAL seconds
    - Store everything into SQLite
    """

    def __init__(self, db_path: str = "logs.db"):
        self.db = Database(DbConfig(path=db_path))
        self.metrics_interval_s = int(os.getenv("METRICS_INTERVAL", "5"))
        self.event_poll_interval_s = int(os.getenv("EVENTLOG_POLL_INTERVAL", "2"))
        self.disk_path = os.getenv("DISK_PATH", "C:\\")
        self.running = False
        self._threads: List[threading.Thread] = []

    def _read_windows_log_forward(self, log_name: str, max_events: int = 200) -> int:
        """
        Reads new events since last seen record number.
        Returns number of inserted events.
        """
        try:
            import win32evtlog  # type: ignore

            handle = win32evtlog.OpenEventLog(None, log_name)
            oldest = win32evtlog.GetOldestEventLogRecord(handle)
            total = win32evtlog.GetNumberOfEventLogRecords(handle)
            newest = oldest + total - 1

            state_key = f"winlog:{log_name}:last_record"
            last_seen_raw = self.db.kv_get(state_key)
            last_seen = int(last_seen_raw) if last_seen_raw else (oldest - 1)

            # if log rotated, clamp
            if last_seen < oldest - 1:
                last_seen = oldest - 1
            if last_seen > newest:
                last_seen = newest

            to_read = min(max_events, max(0, newest - last_seen))
            if to_read <= 0:
                win32evtlog.CloseEventLog(handle)
                return 0

            flags = win32evtlog.EVENTLOG_FORWARDS_READ | win32evtlog.EVENTLOG_SEQUENTIAL_READ

            inserted = 0
            record_ptr = last_seen + 1

            # ReadEventLog ignores explicit record numbers in sequential mode; we set offset to record_ptr
            events = win32evtlog.ReadEventLog(handle, flags, record_ptr)
            while events and inserted < to_read:
                for ev in events:
                    rec_no = int(getattr(ev, "RecordNumber", 0) or 0)
                    if rec_no <= last_seen:
                        continue

                    ts_utc = datetime.fromtimestamp(
                        int(ev.TimeGenerated.timestamp()), tz=timezone.utc
                    ).isoformat(timespec="seconds")
                    source = str(ev.SourceName or log_name)
                    severity = _severity_from_event_type(int(ev.EventType))
                    event_id = int(ev.EventID) & 0xFFFF

                    msg = ""
                    if ev.StringInserts:
                        try:
                            msg = " ".join([str(x) for x in ev.StringInserts if x is not None])
                        except Exception:
                            msg = str(ev.StringInserts)

                    raw = f"EventID={event_id} Record={rec_no} {msg}".strip()
                    self.db.insert_event(
                        ts_utc=ts_utc,
                        source=source,
                        severity=severity,
                        event_type=f"windows_event:{log_name}",
                        raw_text=raw,
                        win_log_name=log_name,
                        win_record_number=rec_no,
                    )
                    inserted += 1
                    last_seen = max(last_seen, rec_no)

                    if inserted >= to_read:
                        break

                if inserted >= to_read:
                    break
                events = win32evtlog.ReadEventLog(handle, flags, 0)

            win32evtlog.CloseEventLog(handle)
            self.db.kv_set(state_key, str(last_seen))
            return inserted

        except Exception as e:
            console.print(f"[red]Windows EventLog read failed ({log_name}): {e}[/red]")
            return 0

    def _top_processes(self, limit: int = 5) -> List[Dict[str, Any]]:
        procs: List[Dict[str, Any]] = []
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                mem = p.info.get("memory_info")
                rss = float(mem.rss) if mem else 0.0
                procs.append(
                    {
                        "pid": int(p.info["pid"]),
                        "name": str(p.info.get("name") or "unknown"),
                        "cpu_percent": float(p.info.get("cpu_percent") or 0.0),
                        "rss_mb": rss / (1024 * 1024),
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        procs.sort(key=lambda x: (x["rss_mb"], x["cpu_percent"]), reverse=True)
        return procs[:limit]

    def collect_system_metrics_once(self) -> None:
        cpu = psutil.cpu_percent(interval=0.5)
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(self.disk_path)
        ts_utc = utc_now_iso()

        top = self._top_processes(limit=5)
        self.db.insert_metrics(
            ts_utc=ts_utc,
            cpu_percent=cpu,
            memory_percent=float(vm.percent),
            memory_available_gb=float(vm.available) / (1024**3),
            disk_usage_percent=float(disk.percent),
            disk_free_gb=float(disk.free) / (1024**3),
            active_processes=len(psutil.pids()),
            top_processes=top,
        )

        # Turn abnormal conditions into events (these correlate strongly with metrics).
        if cpu >= 85:
            self.db.insert_event(
                ts_utc=ts_utc,
                source="system_monitor",
                severity="WARNING",
                event_type="cpu_high",
                raw_text=f"High CPU usage detected: {cpu:.1f}%",
            )
        if vm.percent >= 85:
            top_str = f" Top={top[0]['name']}({top[0]['rss_mb']:.0f}MB)" if top else ""
            self.db.insert_event(
                ts_utc=ts_utc,
                source="system_monitor",
                severity="WARNING",
                event_type="memory_high",
                raw_text=f"High memory usage detected: {vm.percent:.1f}%." + top_str,
            )
        if disk.percent >= 90:
            self.db.insert_event(
                ts_utc=ts_utc,
                source="system_monitor",
                severity="ERROR",
                event_type="disk_full",
                raw_text=f"Disk usage critical: {disk.percent:.1f}% used on {self.disk_path}",
            )

    def poll_event_logs_once(self) -> int:
        inserted = 0
        inserted += self._read_windows_log_forward("System", max_events=200)
        inserted += self._read_windows_log_forward("Application", max_events=200)
        return inserted

    def start_monitoring(self) -> None:
        self.running = True
        console.print("[green]Observer started (Windows Event Logs + psutil metrics)[/green]")

        def metrics_loop() -> None:
            while self.running:
                self.collect_system_metrics_once()
                time.sleep(self.metrics_interval_s)

        def event_loop() -> None:
            while self.running:
                self.poll_event_logs_once()
                time.sleep(self.event_poll_interval_s)

        self._threads = [
            threading.Thread(target=metrics_loop, daemon=True),
            threading.Thread(target=event_loop, daemon=True),
        ]
        for t in self._threads:
            t.start()

    def stop_monitoring(self) -> None:
        self.running = False
        console.print("[yellow]Observer stopping...[/yellow]")
