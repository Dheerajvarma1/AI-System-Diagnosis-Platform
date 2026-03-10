import json
import os
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from db import Database, DbConfig, utc_now_iso

load_dotenv()

console = Console()


def _parse_iso(ts: str) -> datetime:
    # stored as UTC ISO with timezone, produced by utc_now_iso()
    return datetime.fromisoformat(ts)


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


@dataclass
class AgentConfig:
    db_path: str = "logs.db"
    # Incident windowing
    incident_gap_s: int = 20  # max gap between events to be considered same incident
    lookback_s: int = 120  # baseline context window
    reflect_multiplier: int = 3  # extend context when reflecting
    max_events: int = 80
    max_metrics: int = 80
    output_path: str = "Output.json"
    data_source: str = "own-machine"

    # LLM
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "microsoft/wizardlm-2-8x22b"
    request_timeout_s: int = 30


class DiagnosisAgent:
    """
    Agent requirements:
    - Window related events into incidents
    - Hypothesize using an LLM
    - Reflect and gather more context when confidence < 0.6
    - Output structured diagnosis every 10 seconds
    - Display live reasoning in terminal
    - Store outputs in SQLite (via db.py schema)
    """

    def __init__(self, db_path: str = "logs.db"):
        self.cfg = AgentConfig(
            db_path=db_path,
            incident_gap_s=int(os.getenv("INCIDENT_GAP_SECONDS", "20")),
            lookback_s=int(os.getenv("LOG_WINDOW_SIZE", os.getenv("LOOKBACK_SECONDS", "120"))),
            reflect_multiplier=int(os.getenv("REFLECT_MULTIPLIER", "3")),
            max_events=int(os.getenv("AGENT_MAX_EVENTS", "80")),
            max_metrics=int(os.getenv("AGENT_MAX_METRICS", "80")),
            output_path=os.getenv("OUTPUT_PATH", "Output.json"),
            data_source=os.getenv("DATA_SOURCE", "own-machine"),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
            openrouter_base_url=os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
            openrouter_model=os.getenv("OPENROUTER_MODEL", "microsoft/wizardlm-2-8x22b"),
            request_timeout_s=int(os.getenv("OPENROUTER_TIMEOUT", "30")),
        )

        self.db = Database(DbConfig(path=self.cfg.db_path))
        self.running = False
        self.latest_diagnosis: Optional[Dict[str, Any]] = None
        self._thread: Optional[threading.Thread] = None
        self.incident_status = "RESOLVED"

        if not self.cfg.openrouter_api_key:
            console.print("[yellow]OPENROUTER_API_KEY not set. Agent will run in heuristic-only mode.[/yellow]")

    # ----------------------------
    # Windowing / incident grouping
    # ----------------------------
    def _fetch_context(self, lookback_s: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        since = _iso(_now_utc() - timedelta(seconds=lookback_s))
        events = self.db.fetch_events(since, limit=self.cfg.max_events)
        metrics = self.db.fetch_metrics(since, limit=self.cfg.max_metrics)
        return events, metrics

    def _incident_windows(self, events: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
        if not events:
            return []
        # events are ASC by ts_utc in db.fetch_events
        windows: List[List[Dict[str, Any]]] = [[events[0]]]
        for ev in events[1:]:
            prev = windows[-1][-1]
            gap = (_parse_iso(ev["ts_utc"]) - _parse_iso(prev["ts_utc"])).total_seconds()
            if gap <= self.cfg.incident_gap_s:
                windows[-1].append(ev)
            else:
                windows.append([ev])
        return windows

    def _pick_active_incident(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        windows = self._incident_windows(events)
        if not windows:
            return []
        # choose last window (most recent incident)
        return windows[-1]

    # ----------------------------
    # Diagnosis building blocks
    # ----------------------------
    def _base_diagnosis(self) -> Dict[str, Any]:
        return {
            "ts_utc": utc_now_iso(),
            "incident_status": self.incident_status,
            "health_score": 100,
            "health_status": "Stable",
            "incident_summary": "Monitoring active — no incident detected",
            "root_cause": "No abnormal signals in the current window",
            "causal_chain": ["No correlated error/warning burst detected in recent data"],
            "evidence": [],
            "detection_trigger": [],
            "data_source": self.cfg.data_source,
            "severity": "LOW",
            "recommended_action": "Continue monitoring",
            "confidence": 0.75,
            "needs_more_data": False,
            "reasoning_trace": [],
        }

    def _heuristic_signals(self, metrics: List[Dict[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "severity_floor": "LOW",
            "notes": [],
            "evidence": [],
            "detection_trigger": [],
            "health_score": 100,
            "health_status": "Stable"
        }
        if not metrics:
            return out
            
        latest = metrics[-1]  # ASC order

        cpu = float(latest.get("cpu_percent") or 0.0)
        mem = float(latest.get("memory_percent") or 0.0)
        disk = float(latest.get("disk_usage_percent") or 0.0)
        top = latest.get("top_processes") or []
        active = latest.get("active_processes", 0)

        # Health Score Breakdown
        cpu_h = 100 - (10 if cpu > 70 else 0) - (15 if cpu > 90 else 0)
        mem_h = 100 - (10 if mem > 85 else 0) - (15 if mem > 95 else 0)
        disk_h = 100 - (10 if disk > 80 else 0) - (15 if disk > 95 else 0)
        
        score = int((cpu_h + mem_h + disk_h) / 3)
        out["health_score"] = score
        out["health_score_breakdown"] = {"cpu": cpu_h, "memory": mem_h, "disk": disk_h}
        out["health_status"] = "Stable" if score >= 90 else "Warning" if score >= 75 else "Critical"

        # Detailed Evidence Section
        out["evidence"].append(f"Memory: {mem:.1f}%")
        out["evidence"].append(f"CPU: {cpu:.1f}%")
        out["evidence"].append(f"Disk: {disk:.1f}%")
        out["evidence"].append(f"Active Processes: {active}")
        out["evidence"].append(f"Time Window: 60s")

        if top:
            out["evidence"].append("")
            out["evidence"].append("Top Memory Processes:")
            for i, p in enumerate(top[:5], 1):
                out["evidence"].append(f"{i}. {p.get('name','?')} — {float(p.get('rss_mb') or 0.0):.0f}MB")

        # Trend Detection
        if len(metrics) >= 4:
            pts = metrics[-4:]
            trend_str = " → ".join(f"{m.get('memory_percent', 0):.0f}%" for m in pts)
            out["detection_trigger"].append(f"Memory Trend (last {len(pts)*5}s): {trend_str}")
            
            # Check for steady increase
            if all(float(pts[i].get('memory_percent') or 0) < float(pts[i+1].get('memory_percent') or 0) for i in range(len(pts)-1)):
                if float(pts[-1].get('memory_percent') or 0) - float(pts[0].get('memory_percent') or 0) > 2.0:
                    out["detection_trigger"].append("Memory steadily increasing over last 20s → possible memory leak.")

        # Multi-Signal Severity Floors & Detection Triggers
        if mem > 92 or cpu > 95 or disk > 90:
            out["severity_floor"] = "HIGH"
        elif mem > 85 or cpu > 80:
            out["severity_floor"] = "MEDIUM"

        # Multi-Signal Correlation & Summaries
        if mem > 90 and cpu > 70:
            out["correlated_summary"] = "High system resource usage detected"
            out["correlated_cause"] = "System resource exhaustion (Memory + CPU pressure)"
        elif cpu > 90:
            out["correlated_summary"] = "CPU overload detected"
            out["correlated_cause"] = "Multiple processes consuming high CPU"
        elif mem > 85:
            out["correlated_summary"] = "System memory pressure detected"
            out["correlated_cause"] = f"{top[0].get('name', 'Unknown')} process consuming excessive RAM" if top else "High memory usage"
        elif disk > 90:
            out["correlated_summary"] = "Disk utilization critically high"
            out["correlated_cause"] = "Disk saturation / Low available storage"

        if mem > 85:
            out["detection_trigger"].append(f"Memory exceeded {mem:.0f}% threshold")
        if cpu > 80:
            out["detection_trigger"].append(f"CPU exceeded {cpu:.0f}% threshold")
        if disk > 90:
            out["detection_trigger"].append(f"Disk exceeded {disk:.0f}% threshold")
            
        if top and mem >= 85:
             out["detection_trigger"].append(f"{top[0].get('name','?')} process using {float(top[0].get('rss_mb') or 0.0):.0f}MB RAM")

        return out

    def _llm_system_prompt(self) -> str:
        return (
            "You are a senior site reliability engineer. "
            "You correlate Windows Event Logs + system metrics to diagnose incidents. "
            "Return ONLY valid JSON matching this schema:\n"
            "{"
            '"incident_summary": str, "root_cause": str, "causal_chain": [str], '
            '"evidence": [str], "data_source": str, "severity": "LOW|MEDIUM|HIGH|CRITICAL", '
            '"recommended_action": str, "confidence": float, "needs_more_data": bool'
            "}\n"
            "Rules: be concise, cite exact log/metric evidence, and set confidence realistically."
        )

    def _llm_user_context(
        self,
        *,
        incident_events: List[Dict[str, Any]],
        all_events: List[Dict[str, Any]],
        metrics: List[Dict[str, Any]],
        lookback_s: int,
    ) -> str:
        def fmt_ev(e: Dict[str, Any]) -> str:
            return f"[{e['ts_utc']}] {e['severity']} {e['event_type']} {e['source']}: {e['raw_text']}"

        def fmt_m(m: Dict[str, Any]) -> str:
            return f"[{m['ts_utc']}] CPU={m['cpu_percent']:.1f}% MEM={m['memory_percent']:.1f}% DISK={m['disk_usage_percent']:.1f}% procs={m['active_processes']}"

        inc = "\n".join(fmt_ev(e) for e in incident_events[-30:]) if incident_events else "(none)"
        evs = "\n".join(fmt_ev(e) for e in all_events[-30:]) if all_events else "(none)"
        mets = "\n".join(fmt_m(m) for m in metrics[-12:]) if metrics else "(none)"

        return (
            f"Data source: {self.cfg.data_source}\n"
            f"Lookback window: last {lookback_s} seconds\n\n"
            "INCIDENT WINDOW EVENTS (most recent clustered burst):\n"
            f"{inc}\n\n"
            "ALL RECENT EVENTS (for context):\n"
            f"{evs}\n\n"
            "RECENT METRICS (for correlation):\n"
            f"{mets}\n"
        )

    def _call_openrouter(self, system_prompt: str, user_content: str) -> Tuple[Optional[Dict[str, Any]], str]:
        if not self.cfg.openrouter_api_key:
            return None, "llm_disabled_no_api_key"

        url = f"{self.cfg.openrouter_base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.cfg.openrouter_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.cfg.openrouter_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "temperature": 0.2,
            "max_tokens": 900,
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=self.cfg.request_timeout_s)
            if resp.status_code != 200:
                return None, f"openrouter_http_{resp.status_code}:{resp.text[:200]}"
            content = resp.json()["choices"][0]["message"]["content"]
            # Try parse JSON (model sometimes wraps in markdown; strip)
            txt = content.strip()
            if txt.startswith("```"):
                txt = txt.strip("`").strip()
                # best-effort: remove leading 'json' line
                if txt.lower().startswith("json"):
                    txt = "\n".join(txt.splitlines()[1:]).strip()
            parsed = json.loads(txt)
            return parsed, "ok"
        except Exception as e:
            return None, f"openrouter_error:{type(e).__name__}:{e}"

    def _normalize_llm(self, d: Dict[str, Any]) -> Dict[str, Any]:
        # Ensure required keys exist + types sane
        out = {
            "incident_summary": str(d.get("incident_summary", "")).strip()[:200] or "Incident detected",
            "root_cause": str(d.get("root_cause", "")).strip()[:400] or "Unknown",
            "causal_chain": [str(x)[:220] for x in (d.get("causal_chain") or [])][:8],
            "evidence": [str(x)[:260] for x in (d.get("evidence") or [])][:20], # allowed more evidence items
            "data_source": str(d.get("data_source", self.cfg.data_source)),
            "severity": str(d.get("severity", "LOW")).upper(),
            "recommended_action": str(d.get("recommended_action", "")).strip()[:400] or "Continue monitoring",
            "confidence": float(d.get("confidence", 0.5)),
            "needs_more_data": bool(d.get("needs_more_data", False)),
        }
        if out["severity"] not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
            out["severity"] = "LOW"
        out["confidence"] = float(_clamp(out["confidence"], 0.0, 1.0))
        return out

    def _max_severity(self, a: str, b: str) -> str:
        order = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
        return a if order.get(a, 0) >= order.get(b, 0) else b

    # ----------------------------
    # Main cycle (hypothesize + reflect)
    # ----------------------------
    def run_analysis_cycle(self) -> Dict[str, Any]:
        reasoning: List[Dict[str, Any]] = []

        # Initial fetch + incident selection
        events, metrics = self._fetch_context(self.cfg.lookback_s)
        incident = self._pick_active_incident(events)

        heur = self._heuristic_signals(metrics)
        reasoning.append(
            {
                "step": "windowing",
                "lookback_s": self.cfg.lookback_s,
                "events": len(events),
                "incident_events": len(incident),
                "metrics": len(metrics),
                "severity_floor": heur.get("severity_floor"),
                "detection_trigger": heur.get("detection_trigger"),
            }
        )

        diagnosis = self._base_diagnosis()
        
        # Determine incident lifecycle
        is_active = bool(incident) or heur.get("severity_floor", "LOW") != "LOW"
        
        if is_active:
            if self.incident_status in ["RESOLVED", "MITIGATED"]:
                self.incident_status = "DETECTED"
            else:
                self.incident_status = "ACTIVE"
        else:
            if self.incident_status == "DETECTED" or self.incident_status == "ACTIVE":
                self.incident_status = "MITIGATED"
            else:
                self.incident_status = "RESOLVED"
        
        diagnosis["incident_status"] = self.incident_status
        diagnosis["health_score"] = heur.get("health_score", 100)
        diagnosis["health_status"] = heur.get("health_status", "Stable")
        diagnosis["detection_trigger"] = heur.get("detection_trigger", [])
        
        # Override evidence entirely with our detailed metrics + top 5
        diagnosis["evidence"] = heur.get("evidence", [])
        
        # Keep breakdown for terminal display
        if "health_score_breakdown" in heur:
            diagnosis["health_score_breakdown"] = heur["health_score_breakdown"]

        # If nothing interesting, keep low-noise output
        if not incident and not events and not metrics:
            diagnosis["confidence"] = 0.2
            diagnosis["needs_more_data"] = True
            diagnosis["reasoning_trace"] = reasoning
            return diagnosis

        # LLM hypothesis (attempt)
        user_context = self._llm_user_context(
            incident_events=incident,
            all_events=events,
            metrics=metrics,
            lookback_s=self.cfg.lookback_s,
        )
        llm_out, llm_status = self._call_openrouter(self._llm_system_prompt(), user_context)
        reasoning.append({"step": "hypothesize", "llm_status": llm_status})

        if llm_out:
            norm = self._normalize_llm(llm_out)
            # update non-evidence fields to preserve our detailed heuristic evidence
            evidence_preserve = diagnosis["evidence"]
            diagnosis.update(norm)
            diagnosis["evidence"] = evidence_preserve
        else:
            # Fallback: derive a basic diagnosis from heuristics + incident content
            sev = str(heur.get("severity_floor", "LOW"))
            diagnosis["severity"] = sev
            if sev in {"MEDIUM", "HIGH", "CRITICAL"}:
                diagnosis["incident_summary"] = heur.get("correlated_summary", "Resource pressure detected (metrics)")
                diagnosis["root_cause"] = heur.get("correlated_cause", "System resource pressure (see evidence)")
                diagnosis["recommended_action"] = "Inspect top processes, reduce load, and capture a dump if persistent"
                diagnosis["confidence"] = 0.65
                diagnosis["causal_chain"] = [
                    f"Metrics triggered {sev} severity",
                    heur.get("correlated_cause", "System resource exhaustion"),
                    "Heuristics activated (LLM unreachable)"
                ]
            else:
                diagnosis["incident_summary"] = "No clear incident; minor signals only"
                diagnosis["root_cause"] = "Insufficient corroborating logs/metrics in this window"
                diagnosis["recommended_action"] = "Continue monitoring; run stress test to validate correlations"
                diagnosis["confidence"] = 0.55
                diagnosis["needs_more_data"] = True

        # Enforce confidence/reflect requirement
        if float(diagnosis.get("confidence", 0.0)) < 0.6:
            diagnosis["needs_more_data"] = True
            reflect_lookback = self.cfg.lookback_s * self.cfg.reflect_multiplier
            events2, metrics2 = self._fetch_context(reflect_lookback)
            incident2 = self._pick_active_incident(events2)
            reasoning.append(
                {
                    "step": "reflect_fetch_more_context",
                    "reflect_lookback_s": reflect_lookback,
                    "events": len(events2),
                    "incident_events": len(incident2),
                    "metrics": len(metrics2),
                }
            )

            user_context2 = self._llm_user_context(
                incident_events=incident2,
                all_events=events2,
                metrics=metrics2,
                lookback_s=reflect_lookback,
            )
            llm_out2, llm_status2 = self._call_openrouter(
                self._llm_system_prompt(), user_context2 + "\n\nPlease refine diagnosis with the added context."
            )
            reasoning.append({"step": "reflect_hypothesize", "llm_status": llm_status2})
            if llm_out2:
                norm2 = self._normalize_llm(llm_out2)
                diagnosis.update(norm2)
            # After reflection, flip needs_more_data based on confidence rule
            diagnosis["needs_more_data"] = float(diagnosis.get("confidence", 0.0)) < 0.6

        # Merge severity floors from heuristics (never understate severe metrics)
        diagnosis["severity"] = self._max_severity(str(diagnosis.get("severity", "LOW")), str(heur.get("severity_floor", "LOW")))

        # If resolved, enforce severity consistency
        if diagnosis["incident_status"] == "RESOLVED":
            diagnosis["severity"] = "LOW"
            diagnosis["root_cause"] = "System operating normally. No active pressure."

        # Attach evidence from incident events (exact lines)
        if incident:
            diagnosis["evidence"].append("")
            diagnosis["evidence"].append("Recent Event Logs:")
            for e in incident[-5:]:
                diagnosis["evidence"].append(f"[{e['ts_utc']}] {e['severity']} {e['event_type']} {e['source']}")

        diagnosis["ts_utc"] = utc_now_iso()
        diagnosis["data_source"] = self.cfg.data_source
        diagnosis["reasoning_trace"] = reasoning
        return diagnosis

    # ----------------------------
    # Persistence + display
    # ----------------------------
    def _write_output_json(self, diagnosis: Dict[str, Any]) -> None:
        try:
            with open(self.cfg.output_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "incident_summary": diagnosis["incident_summary"],
                        "root_cause": diagnosis["root_cause"],
                        "causal_chain": diagnosis["causal_chain"],
                        "evidence": diagnosis["evidence"],
                        "data_source": diagnosis["data_source"],
                        "severity": diagnosis["severity"],
                        "recommended_action": diagnosis["recommended_action"],
                        "confidence": diagnosis["confidence"],
                        "needs_more_data": diagnosis["needs_more_data"],
                        "ts_utc": diagnosis["ts_utc"],
                        "reasoning_trace": diagnosis.get("reasoning_trace", []),
                    },
                    f,
                    ensure_ascii=False,
                    indent=2,
                )
        except Exception as e:
            console.print(f"[red]Failed writing Output.json: {e}[/red]")

    def _render_terminal(self, diagnosis: Dict[str, Any]) -> None:
        sev = diagnosis.get("severity", "LOW")
        sev_colors = {"LOW": "green", "MEDIUM": "yellow", "HIGH": "red", "CRITICAL": "bold red"}
        color = sev_colors.get(sev, "white")

        inc_status = diagnosis.get('incident_status', 'RESOLVED')
        if inc_status == "RESOLVED": inc_color = "green"
        elif inc_status == "MITIGATED": inc_color = "cyan"
        elif inc_status == "DETECTED": inc_color = "yellow"
        else: inc_color = "red"

        t = Text()
        t.append("Incident Lifecycle: ", style="bold")
        t.append(f"{inc_status}\n", style=f"bold {inc_color}")
        t.append("Severity: ", style="bold")
        t.append(f"{sev}\n", style=f"bold {color}")
        t.append("Root Cause: ", style="bold")
        t.append(f"{diagnosis.get('root_cause','')}\n\n")
        
        t.append("Evidence:\n", style="bold")
        for ev in diagnosis.get('evidence', []):
            if ev.startswith("Top Memory Processes:") or ev.startswith("Recent Event Logs:"):
                t.append(f"{ev}\n", style="bold cyan")
            elif " — " in ev or (len(ev) > 0 and ev[0].isdigit() and ". " in ev[:4]):
                t.append(f"  {ev}\n", style="dim")
            elif ev:
                t.append(f"• {ev}\n")
            else:
                 t.append("\n")
                 
        t.append("\nConfidence: ", style="bold")
        t.append(f"{float(diagnosis.get('confidence',0.0)):.2f}", style="green" if float(diagnosis.get("confidence", 0.0)) >= 0.7 else "yellow" if float(diagnosis.get("confidence", 0.0)) >= 0.6 else "red")
        
        triggers = diagnosis.get('detection_trigger', [])
        if triggers:
            t.append("\nDetection Trigger:\n", style="bold")
            for trig in triggers:
                t.append(f"• {trig}\n", style="yellow")

        rt = diagnosis.get("reasoning_trace") or []
        if rt:
            t.append("\nReasoning trace:\n", style="bold")
            for step in rt[-4:]:
                t.append(f"- {step.get('step')}: {json.dumps(step, ensure_ascii=False)[:220]}\n", style="dim")

        console.print(Panel(t, title=f"🤖 Diagnosis @ {diagnosis.get('ts_utc')}", border_style=color))

    def run_and_persist_once(self) -> Dict[str, Any]:
        diagnosis = self.run_analysis_cycle()
        self.latest_diagnosis = diagnosis

        # Store in DB using unified schema
        self.db.insert_diagnosis(diagnosis)
        self._write_output_json(diagnosis)
        self._render_terminal(diagnosis)
        return diagnosis

    def start_diagnosis_loop(self, interval_seconds: int = 10) -> None:
        self.running = True

        def loop() -> None:
            while self.running:
                try:
                    self.run_and_persist_once()
                except Exception as e:
                    console.print(f"[red]Agent cycle error: {type(e).__name__}: {e}[/red]")
                time.sleep(interval_seconds)

        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()
        console.print("[green]Diagnosis agent started[/green]")

    def stop_diagnosis_loop(self) -> None:
        self.running = False
        console.print("[yellow]Diagnosis agent stopping...[/yellow]")

