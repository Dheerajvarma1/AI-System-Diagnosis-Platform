import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

from db import Database, DbConfig

load_dotenv()

app = FastAPI(
    title="System Diagnosis API",
    description="REST API for AI-powered system diagnosis and monitoring (Option A: own machine)",
    version="2.0.0",
)


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


DB_PATH = os.getenv("DATABASE_PATH", "logs.db")
db = Database(DbConfig(path=DB_PATH))


class DiagnosisResponse(BaseModel):
    ts_utc: str
    incident_summary: str
    root_cause: str
    causal_chain: List[str]
    evidence: List[str]
    data_source: str
    severity: str
    recommended_action: str
    confidence: float
    needs_more_data: bool
    reasoning_trace: List[Dict[str, Any]] = Field(default_factory=list)


class SystemMetrics(BaseModel):
    ts_utc: str
    cpu_percent: float
    memory_percent: float
    memory_available_gb: float
    disk_usage_percent: float
    disk_free_gb: float
    active_processes: int
    top_processes: List[Dict[str, Any]] = Field(default_factory=list)


class EventData(BaseModel):
    ts_utc: str
    source: str
    severity: str
    event_type: str
    raw_text: str
    win_log_name: Optional[str] = None
    win_record_number: Optional[int] = None


class HealthResponse(BaseModel):
    status: str
    db_path: str
    total_events: int
    total_metrics: int
    total_diagnoses: int
    latest_diagnosis: Optional[Dict[str, Any]] = None
    ts_utc: str


class IncidentResponse(BaseModel):
    time: str
    severity: str
    summary: str


@app.get("/", response_model=Dict[str, Any])
async def root() -> Dict[str, Any]:
    return {
        "message": "System Diagnosis API",
        "version": app.version,
        "db_path": DB_PATH,
        "endpoints": {
            "health": "/health",
            "latest_diagnosis": "/diagnosis/latest",
            "incidents": "/incidents",
            "diagnoses": "/diagnoses",
            "events": "/events",
            "metrics": "/metrics",
            "stats": "/stats",
            "stress_test": "/stress-test",
        },
    }


@app.get("/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    try:
        with db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM events")
            total_events = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM system_metrics")
            total_metrics = int(cur.fetchone()[0])
            cur.execute("SELECT COUNT(*) FROM diagnoses")
            total_diagnoses = int(cur.fetchone()[0])

        latest = db.fetch_latest_diagnosis()
        lite = None
        if latest:
            lite = {
                "ts_utc": latest["ts_utc"],
                "severity": latest["severity"],
                "confidence": latest["confidence"],
                "incident_summary": latest["incident_summary"],
                "root_cause": latest["root_cause"],
            }

        return HealthResponse(
            status="healthy",
            db_path=DB_PATH,
            total_events=total_events,
            total_metrics=total_metrics,
            total_diagnoses=total_diagnoses,
            latest_diagnosis=lite,
            ts_utc=_now_utc_iso(),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Health check failed: {e}")


@app.get("/diagnosis/latest", response_model=DiagnosisResponse)
async def get_latest_diagnosis() -> DiagnosisResponse:
    d = db.fetch_latest_diagnosis()
    if not d:
        raise HTTPException(status_code=404, detail="No diagnosis found yet")
    return DiagnosisResponse(**d)


@app.get("/incidents", response_model=List[IncidentResponse])
async def get_incidents_api(limit: int = 10) -> List[IncidentResponse]:
    try:
        with db.connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ts_utc, severity, incident_summary FROM diagnoses ORDER BY ts_utc DESC LIMIT ?", (int(limit),))
            rows = cur.fetchall()
        return [
            IncidentResponse(
                time=r[0].split("T")[1][:8] if "T" in r[0] else r[0][-8:],
                severity=r[1],
                summary=r[2]
            ) for r in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get incidents: {e}")


@app.get("/diagnoses", response_model=List[DiagnosisResponse])
async def get_diagnoses(limit: int = 10, severity: Optional[str] = None) -> List[DiagnosisResponse]:
    try:
        sev = severity.upper() if severity else None
        with db.connect() as conn:
            cur = conn.cursor()
            q = (
                "SELECT ts_utc, incident_summary, root_cause, causal_chain_json, evidence_json, data_source, "
                "severity, recommended_action, confidence, needs_more_data, reasoning_trace_json "
                "FROM diagnoses "
            )
            params: List[Any] = []
            if sev:
                q += "WHERE severity = ? "
                params.append(sev)
            q += "ORDER BY ts_utc DESC LIMIT ?"
            params.append(int(limit))
            cur.execute(q, params)
            rows = cur.fetchall()

        out: List[DiagnosisResponse] = []
        for r in rows:
            out.append(
                DiagnosisResponse(
                    ts_utc=r[0],
                    incident_summary=r[1],
                    root_cause=r[2],
                    causal_chain=__import__("json").loads(r[3] or "[]"),
                    evidence=__import__("json").loads(r[4] or "[]"),
                    data_source=r[5],
                    severity=r[6],
                    recommended_action=r[7],
                    confidence=float(r[8]),
                    needs_more_data=bool(r[9]),
                    reasoning_trace=__import__("json").loads(r[10] or "[]"),
                )
            )
        return out
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get diagnoses: {e}")


@app.get("/events", response_model=List[EventData])
async def get_events(limit: int = 100, severity: Optional[str] = None, source: Optional[str] = None) -> List[EventData]:
    try:
        with db.connect() as conn:
            cur = conn.cursor()
            q = (
                "SELECT ts_utc, source, severity, event_type, raw_text, win_log_name, win_record_number "
                "FROM events WHERE 1=1 "
            )
            params: List[Any] = []
            if severity:
                q += "AND severity = ? "
                params.append(severity.upper())
            if source:
                q += "AND source LIKE ? "
                params.append(f"%{source}%")
            q += "ORDER BY ts_utc DESC LIMIT ?"
            params.append(int(limit))
            cur.execute(q, params)
            rows = cur.fetchall()

        return [
            EventData(
                ts_utc=r[0],
                source=r[1],
                severity=r[2],
                event_type=r[3],
                raw_text=r[4],
                win_log_name=r[5],
                win_record_number=r[6],
            )
            for r in rows
        ]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get events: {e}")


@app.get("/metrics", response_model=List[SystemMetrics])
async def get_metrics(limit: int = 50) -> List[SystemMetrics]:
    try:
        with db.connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT ts_utc, cpu_percent, memory_percent, memory_available_gb, disk_usage_percent, "
                "disk_free_gb, active_processes, top_processes_json "
                "FROM system_metrics ORDER BY ts_utc DESC LIMIT ?",
                (int(limit),),
            )
            rows = cur.fetchall()

        out: List[SystemMetrics] = []
        for r in rows:
            top = __import__("json").loads(r[7] or "[]")
            out.append(
                SystemMetrics(
                    ts_utc=r[0],
                    cpu_percent=float(r[1]),
                    memory_percent=float(r[2]),
                    memory_available_gb=float(r[3]),
                    disk_usage_percent=float(r[4]),
                    disk_free_gb=float(r[5]),
                    active_processes=int(r[6]),
                    top_processes=top,
                )
            )
        return out
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get metrics: {e}")


@app.get("/stats", response_model=Dict[str, Any])
async def get_stats() -> Dict[str, Any]:
    try:
        with db.connect() as conn:
            cur = conn.cursor()

            cur.execute("SELECT severity, COUNT(*) FROM events GROUP BY severity")
            events_by_sev = {k: int(v) for k, v in cur.fetchall()}

            cur.execute("SELECT severity, COUNT(*) FROM diagnoses GROUP BY severity")
            diagnoses_by_sev = {k: int(v) for k, v in cur.fetchall()}

            cur.execute(
                "SELECT AVG(cpu_percent), AVG(memory_percent), AVG(disk_usage_percent), "
                "MAX(cpu_percent), MAX(memory_percent), MAX(disk_usage_percent) "
                "FROM system_metrics WHERE ts_utc >= ?",
                ((datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds"),),
            )
            row = cur.fetchone()
            metrics_last_hour = {
                "avg_cpu": float(row[0] or 0.0),
                "avg_memory": float(row[1] or 0.0),
                "avg_disk": float(row[2] or 0.0),
                "max_cpu": float(row[3] or 0.0),
                "max_memory": float(row[4] or 0.0),
                "max_disk": float(row[5] or 0.0),
            }

        return {
            "events": {"by_severity": events_by_sev, "total": sum(events_by_sev.values())},
            "diagnoses": {"by_severity": diagnoses_by_sev, "total": sum(diagnoses_by_sev.values())},
            "metrics_last_hour": metrics_last_hour,
            "ts_utc": _now_utc_iso(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get stats: {e}")


@app.post("/stress-test", response_model=Dict[str, Any])
async def trigger_stress_test(background_tasks: BackgroundTasks, test_type: str = "memory", duration: int = 30) -> Dict[str, Any]:
    def run_stress_test() -> None:
        import StressTest

        stress = StressTest.StressTest()
        if test_type == "memory":
            stress.memory_stress_test(duration_mb=500, duration_seconds=duration)
        elif test_type == "cpu":
            stress.cpu_stress_test(duration_seconds=duration, intensity=80)
        elif test_type == "disk":
            stress.disk_stress_test(duration_seconds=duration)
        else:
            stress.comprehensive_stress_test(duration_seconds=duration)

    background_tasks.add_task(run_stress_test)
    return {"status": "initiated", "test_type": test_type, "duration": duration, "ts_utc": _now_utc_iso()}


@app.post("/diagnosis/trigger", response_model=Dict[str, Any])
async def trigger_manual_diagnosis() -> Dict[str, Any]:
    """
    This API is intentionally lightweight: diagnosis is normally produced by the running agent.
    For manual triggering, the recommended flow is to run `python main.py` and let the loop run.
    """
    return {
        "message": "Manual trigger is handled by the running agent loop. Start `python main.py` to generate diagnoses every 10s.",
        "ts_utc": _now_utc_iso(),
    }


def run_server() -> None:
    import uvicorn

    host = os.getenv("API_HOST", "127.0.0.1")
    port = int(os.getenv("API_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server()

