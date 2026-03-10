# AI System Diagnosis Platform
### Autonomous Live Windows System Monitoring & Diagnosis

---

## Overview

The **AI System Diagnosis Platform (Option A)** is a Python-based autonomous system monitoring and diagnostic tool. It integrates directly with **Windows Event Logs** and real-time hardware metrics to provide live health analysis of the operating system.

The system is purpose-built to observe live anomalies, applying heuristic severity checks and leveraging an external **LLM-based Agent** for deep causal reasoning, root cause analysis, and actionable mitigation strategies.

---

## System Specifications

| Parameter | Value |
|:---|:---|
| Primary OS Target | Windows 10/11 |
| Monitoring Frequency | Metrics: 5s / Events: 2s |
| Agent Analysis Window | 60 seconds (lookback) |
| API Framework | FastAPI (uvicorn) |
| Language | Python 3.8+ |
| Backend Storage | SQLite (WAL mode) |

---

## Diagnosis Calculation Pipeline

> [!IMPORTANT]
> Diagnostics are calculated iteratively, combining hard-coded metrics thresholds with dynamically generated LLM summaries. 

**Step 1: Metrics & Logs Ingestion**
```
Metrics = psutil (CPU %, Memory %, Disk %, Active PIDs)
Events = win32evtlog (System & Application logs)
```

**Step 2: Heuristic Pre-Filtering**
```
if CPU > 85% -> Trigger WARNING event
if System Event Severity == ERROR -> Trigger HIGH severity floor
```
> The diagnostic agent evaluates system stress based on predefined severity floors before spending API tokens for deep reasoning.

**Step 3: Temporal Windowing (Agent Context)**
```
lookback_s = 60
context = fetch_data(now - lookback_s, now)
```

**Step 4: LLM Root Cause Diagnosis (OpenRouter)**
```
System State -> LLM System Prompt -> JSON Structured Output
Includes: Causal Chain, Severity, Confidence, Recommended Action
```

### Supported Severity Levels

| State | Condition | Priority | Action |
|:-------|:----------|:---------|:------------|
| LOW    | No anomalies  | Minor | Continue monitoring |
| MEDIUM | Memory spikes/Warnings | Moderate | Check background services |
| HIGH   | High CPU/Disk full | Urgent | Review LLM recommendation |
| CRITICAL | System crash/Severe Error | Immediate | Execute mitigation strategy |

> [!WARNING]
> **Heuristic-only Mode**: If the `OPENROUTER_API_KEY` is not provided in the environment variables, the system will fall back to heuristic-only mode. It will log the severity but will not generate intelligent reasoning or causal chains.

---

## Sample Output

The system provides a live, high-fidelity terminal dashboard. The example below shows a high-severity incident under multi-resource stress.

```text
================================================================================
  SYSTEM DIAGNOSIS PLATFORM | LIVE MONITORING
================================================================================
  Status: ACTIVE | API: http://127.0.0.1:8000 | 2026-03-10 17:00:00
--------------------------------------------------------------------------------

[ SYSTEM METRICS ]
  Health Score: 78 / 100
  
  Breakdown:
  - CPU Health:    75% [WARNING]
  - Memory Health: 60% [CRITICAL]
  - Disk Health:  100% [OPTIMAL]

  CPU Usage (60s trend):
  100% |          _
   80% |        _/ \_
   60% |      _/     \_
   40% | ____/         \___
   20% |/
    0% +------------------------------------------------------------

  Memory Usage (60s trend):
  100% |
   80% |            /-------
   60% |         __/
   40% | -------/
   20% |
    0% +------------------------------------------------------------

--------------------------------------------------------------------------------
[ AI DIAGNOSIS: ACTIVE INCIDENT ]
--------------------------------------------------------------------------------
  Severity: HIGH | Confidence: 89%
  
  Summary: 
  System resource exhaustion detected. High memory pressure combined with 
  CPU spikes indicating secondary paging stress.
  
  Root Cause: 
  chrome.exe consuming ~8.5GB RAM; system-wide memory > 92%.
  
  Evidence:
  - Memory usage: 92.4% (Threshold: 85%)
  - CPU Spikes: 82%
  - chrome.exe RSS: 8,500 MB
  - VS Code RSS: 1,200 MB
  
  Causal Chain:
  [1] Multiple high-resource browser tabs opened.
  [2] Physical RAM exhausted (> 90%).
  [3] Significant disk SWAP activity initiated (CPU overhead).
  
  Recommended Action:
  Restart chrome.exe or close high-resource tabs.
--------------------------------------------------------------------------------
```

---

## System Architecture

### Component Overview

```mermaid
graph TB
    subgraph INPUT["Metric Collector (Observer.py)"]
        METRICS["psutil — CPU/Mem/Disk + Top 5 Procs"]
        WINLOGS["win32evtlog — System/App Events"]
        METRICS -->|5s Interval| DB
        WINLOGS -->|2s Interval| DB
    end

    subgraph STORAGE["SQLite Storage (db.py)"]
        DB["SQLite Storage\n(WAL Enabled)"]
        DB --> TABLE1["system_metrics"]
        DB --> TABLE2["events"]
        DB --> TABLE3["diagnoses"]
        DB --> TABLE4["kv_state"]
    end

    subgraph ADAPTIVE["Window Analysis Engine & AI Agent (Agent.py)"]
        POLL["10s Diagnosis Loop"] --> DB
        DB --> CONTEXT["Temporal Context Window (60s)"]
        CONTEXT --> CORR["Multi-Signal Correlation Engine"]
        CORR --> EVAL{"Condition Met?"}
        
        EVAL -->|"Yes"| SM["Incident State Machine\n(DETECTED -> ACTIVE -> MITIGATED)"]
        EVAL -->|"No"| NO_ACTION["Transition to RESOLVED"]
        
        SM --> LLM["OpenRouter LLM Request\n(Structured JSON)"]
        LLM -->|"Insert Diagnosis + Evidence"| DB
        NO_ACTION --> DB
    end

    subgraph OUTPUT["Terminal Dashboard + REST API (Api.py & main.py)"]
        DB --> API["FastAPI Server\n(http://127.0.0.1:8000)"]
        DB --> CLI["Live Dashboard Engine\n(Health & State Visualization)"]
    end
```

### Simple Flow

```mermaid
flowchart TD
    START(["Start platform (main.py)"])
    
    START --> OBS["LogObserver"]
    START --> AGENT["DiagnosisAgent"]
    START --> SERVER["FastAPI Server"]

    OBS -->|"Poll psutil & EventLogs"| WRITE{"Save to DB"}
    WRITE -->|"Insert"| DB[(logs.db)]

    AGENT -->|"Fetch last 60s"| DB
    AGENT --> LOGIC{"Resource Stress?"}
    
    LOGIC -->|"Yes"| STATE["State Lifecycle (ACTIVE)"]
    LOGIC -->|"No"| SLEEP["State Lifecycle (RESOLVED)"]
    
    STATE --> LLM["Query LLM API"]
    LLM -->|"Extract Context"| DB_INSERT["Save Diagnosis to DB"]
    
    DB_INSERT --> DB
    SLEEP --> SLEEP1["Sleep 10s"]
    SLEEP1 --> AGENT

    SERVER -->|"GET /api/diagnosis/latest"| DB
    SERVER --> CLI(["Console Dashboard Output"])
```

### Design Principles

> [!TIP]
> **Design Philosophy**
> 1. **Robust Concurrency**: All components (Observer, Agent, API) read/write concurrently to `logs.db` utilizing SQLite `WAL` mode.
> 2. **Separation of concerns**: `Observer.py` handles parsing logic; `Agent.py` handles AI analysis.
> 3. **Non-blocking UX**: The Live CLI dashboard refreshes asynchronously from the heavy LLM API loops.

---

## Installation

**1. Clone the repository**
```bash
# (Assuming internal repo access)
git clone <repository_url>
```

**2. Create and activate environment**
```bash
conda create -n diagnosis_env python=3.10
conda activate diagnosis_env
pip install -r requirements.txt
```

> [!NOTE]
> Ensure you have Python 3.8+ installed before proceeding.

**3. Configure Environment Variables**
Copy the `.env.example` file to `.env`:
```bash
cp .env.example .env
```
Fill in your `OPENROUTER_API_KEY` or OpenAI-compatible endpoint.

**4. Run**
```bash
python main.py
```

---

## Controls

### Application Flags
| Flag/Key | Action |
|:----|:-------|
| `--stress-test`    | Run a simulated 30s comprehensive stress test at startup |
| `Ctrl+C` | Gracefully shut down the Observer, Agent, API, and CLI |

---

## Features

### Core AIOps Capabilities
- **Real-time system monitoring**: Continuous sampling of active processes, top 5 memory/cpu culprits, and system totals.
- **AI-driven anomaly diagnosis**: LLM-based reasoning correlates system stress (e.g., Memory > 90%) with Event Logs to hypothesize a root cause.
- **Incident lifecycle tracking**: Automatically toggles between ACTIVE and RESOLVED states based on active system stress.
- **Root cause inference & Evidence**: Diagnoses are transparent, explicitly citing the top 5 memory processes, running trends, and triggering events.
- **REST API integration**: Out-of-the-box endpoints for downstream monitoring visualization, including an `/incidents` endpoint for external dashboard ingestion.

### Bonus Features
- **Reflection-Based Agent**: The LLM output forces JSON tracing parameters (`causal_chain`, `confidence`, `needs_more_data`) to prevent AI hallucinations.
- **Rich Dashboard UI**: A terminal-based dynamic UI displaying real-time Health Scores, ASCII memory trend graphs, and color-coded severity indicators.
- **Pre-configured Stress Testing**: Built-in script simulating a severe CPU and memory anomaly to showcase the AI diagnosis capability.

---

## Response Logging

All actions are persistently tracked directly within the `logs.db` SQLite file. 

| Table | Description |
|:-------|:------------|
| `system_metrics` | Raw time-series performance data at 5s intervals |
| `events` | Deduped Windows OS anomalies |
| `diagnoses` | The Agent's LLM reasoning, including root-cause extraction |
| `kv_state` | Pointer state keeping track of the last read Windows EventLog index |

---

## Project Structure

> [!CAUTION]
> **Windows Dependency**: This engine is designed to run specifically on a Windows Host. Attempting to initialize the `win32evtlog` module on a Unix-based system will fail.

```
Option A/
├── main.py                   # Application loop, Dashboard UI initialization
├── Observer.py               # Windows EventLog and psutil metrics ingestion polling
├── Agent.py                  # AI heuristic parsing and LLM API reasoning loop
├── Api.py                    # FastAPI server for external interrogation
├── db.py                     # Wrapper for SQLite initialization and concurrency
├── StressTest.py             # Synthetic simulation script for bug generation
├── requirements.txt          # Python dependencies
└── README.md                 # This file
```

---

## Potential System Questions

**What happens if the LLM provider experiences downtime?**
The `DiagnosisAgent` will gracefully downgrade its response to an empty heuristic trace and output the base severity level, continuously retrying on the next loop.

**How would you calibrate for a different operating system?**
Replace the usage of `win32evtlog` in `Observer.py` with the appropriate system equivalent (e.g. reading `/var/log/syslog` on Linux) and maintain the current SQLite data ingestion schema. The AI logic in `Agent.py` requires no alterations.

---

## Dependencies

```
fastapi
uvicorn
psutil
pydantic
openai
python-dotenv
rich
pywin32 
```
