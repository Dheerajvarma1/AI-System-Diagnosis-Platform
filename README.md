# AI-Powered System Diagnosis Agent

An autonomous agentic AI that reads raw system logs, figures out connections between events, and writes diagnoses like a senior engineer would — without being told what to look for.

## 🎯 Project Overview

This system demonstrates how an AI agent can observe, analyze, and reason for common OS-level issues such as memory spikes, CPU overload, disk anomalies, or general system slowdowns. The AI correlates different signals from logs and system metrics, understands their relationships, and provides actionable recommendations.

## 🏗️ Architecture

### Core Components

1. **Observer.py** - Log Ingestion + Database Storage
   - Streams Windows Event Logs using pywin32
   - Captures live system metrics via psutil every 5 seconds
   - Stores events and metrics in SQLite database
   - Implements temporal windowing for incident grouping

2. **Agent.py** - Reasoning Agent
   - Uses OpenRouter LLM for root cause analysis
   - Forms hypotheses from windowed events
   - Reflects and gathers more context when confidence < 0.6
   - Outputs structured diagnosis every 10 seconds

3. **Api.py** - FastAPI Backend
   - RESTful API for accessing diagnoses and system data
   - Live endpoints for latest diagnosis, events, and metrics
   - Stress test triggering functionality
   - System health monitoring

4. **StressTest.py** - System Stress Testing
   - Memory allocation stress tests
   - CPU intensive computation tests
   - Disk I/O stress tests
   - Process spawning tests
   - Comprehensive multi-stressor tests

## 🛠️ Tech Stack

- **Python 3.8+** - Core language
- **FastAPI** - REST API framework
- **SQLite** - Local database for events and metrics
- **psutil** - System metrics collection
- **pywin32** - Windows Event Log access
- **LangChain + OpenAI** - LLM integration via OpenRouter
- **Rich** - Beautiful terminal output
- **Uvicorn** - ASGI server

## 📋 Data Source Choice: Option A - Own Machine

I chose **Option A** (using my own Windows machine) for several strategic reasons:

1. **Real-time Correlations**: Live system metrics and event logs from the same machine create genuine, meaningful correlations that demonstrate the AI's ability to connect related events.

2. **Controlled Stress Testing**: Ability to create specific system conditions (memory pressure, CPU spikes, disk I/O) to test the AI's diagnostic capabilities under known scenarios.

3. **Immediate Feedback Loop**: Real-time monitoring allows for immediate validation of the AI's diagnoses against actual system conditions.

4. **Practical Demonstration**: Shows how the system would work in a real production environment where it monitors actual system health.

## 🚀 Quick Start

### Prerequisites

- Python 3.8 or higher
- Windows operating system
- OpenRouter API key (get one at https://openrouter.ai/)

### Installation

1. **Clone the repository**
```bash
git clone <repository-url>
cd "Cerrado Consulting Services"
```

2. **Install dependencies**
```bash
pip install -r requirements.txt
```

3. **Set up environment variables**
```bash
cp .env.example .env
```

Edit `.env` and add your OpenRouter API key:
```
OPENROUTER_API_KEY=your_actual_api_key_here
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=microsoft/wizardlm-2-8x22b
```

4. **Run the complete system**
```bash
python main.py
```

### Running Individual Components

**Observer only:**
```bash
python Observer.py
```

**API Server only:**
```bash
python Api.py
```

**Stress Test only:**
```bash
python StressTest.py
```

## 📊 API Endpoints

### Core Endpoints

- `GET /` - API information and endpoints list
- `GET /health` - System health status
- `GET /diagnosis/latest` - Latest AI diagnosis
- `GET /diagnoses` - Historical diagnoses
- `GET /events` - Recent system events
- `GET /metrics` - Recent system metrics
- `GET /stats` - Comprehensive system statistics

### Action Endpoints

- `POST /stress-test` - Trigger system stress test
- `POST /diagnosis/trigger` - Manually trigger diagnosis

### Example API Usage

```bash
# Get latest diagnosis
curl http://localhost:8000/diagnosis/latest

# Trigger memory stress test
curl -X POST "http://localhost:8000/stress-test?test_type=memory&duration=30"

# Get system health
curl http://localhost:8000/health
```

## 🧪 Stress Testing

The system includes comprehensive stress testing capabilities:

### Available Tests

1. **Memory Stress Test**
   - Allocates specified memory amount
   - Creates memory pressure scenarios
   - Tests out-of-memory detection

2. **CPU Stress Test**
   - CPU-intensive computations
   - Configurable intensity levels
   - Tests high CPU detection

3. **Disk Stress Test**
   - File creation and I/O operations
   - Tests disk space exhaustion
   - Monitors I/O performance

4. **Process Stress Test**
   - Spawns multiple processes
   - Tests process management limits
   - Monitors process-related events

5. **Comprehensive Test**
   - Combines multiple stressors
   - Simulates realistic system overload
   - Tests correlation capabilities

### Triggering Stress Tests

**Via API:**
```bash
# Memory stress test
curl -X POST "http://localhost:8000/stress-test?test_type=memory&duration=30"

# CPU stress test
curl -X POST "http://localhost:8000/stress-test?test_type=cpu&duration=30"

# Comprehensive test
curl -X POST "http://localhost:8000/stress-test?test_type=comprehensive&duration=60"
```

**Via Code:**
```python
from StressTest import StressTest

stress = StressTest()
stress.memory_stress_test(duration_mb=500, duration_seconds=30)
```

## 📈 Diagnosis Output Schema

The AI agent produces structured diagnoses in the following format:

```json
{
  "incident_summary": "One line — what happened",
  "root_cause": "Agent's concluded root cause",
  "causal_chain": [
    "Event A was observed at 02:03",
    "Which likely caused Event B at 02:04",
    "Resulting in Event C at 02:05"
  ],
  "evidence": ["Exact log lines or metrics that support the diagnosis"],
  "data_source": "own-machine",
  "severity": "LOW | MEDIUM | HIGH | CRITICAL",
  "recommended_action": "What should be done right now",
  "confidence": 0.85,
  "needs_more_data": false
}
```

## 🧠 AI Reasoning Process

### 1. Event Ingestion
- Windows Event Logs streamed in real-time
- System metrics collected every 5 seconds
- All data stored with timestamps for correlation

### 2. Temporal Windowing
- Events grouped into 60-second windows
- Related events correlated based on timing
- Patterns identified across multiple windows

### 3. Hypothesis Formation
- LLM analyzes events and metrics together
- Forms root cause theories
- Builds causal chains of events

### 4. Confidence Assessment
- Confidence scores calculated based on:
  - Data quality and completeness
  - Pattern strength and consistency
  - Cross-validation between event types

### 5. Reflection Loop
- If confidence < 0.6, gathers more context
- Extends analysis window
- Re-evaluates with additional data

### 6. Structured Output
- Produces standardized diagnosis format
- Includes actionable recommendations
- Stores for historical analysis

## 🔧 Configuration

### Environment Variables

```bash
# OpenRouter API Configuration
OPENROUTER_API_KEY=your_api_key
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=microsoft/wizardlm-2-8x22b

# Database Configuration
DATABASE_PATH=logs.db

# API Configuration
API_HOST=127.0.0.1
API_PORT=8000

# System Monitoring Configuration
METRICS_INTERVAL=5  # seconds
LOG_WINDOW_SIZE=60  # seconds for grouping events
```

### Database Schema

The system uses SQLite with three main tables:

1. **events** - Log events with timestamps, sources, severity
2. **system_metrics** - CPU, memory, disk, process metrics
3. **diagnoses** - AI-generated diagnoses with full context

## 🎯 Demonstration Scenarios

### Scenario 1: Memory Leak Detection
1. Start monitoring
2. Run memory stress test
3. AI detects rising memory usage
4. Correlates with system slowdown events
5. Diagnoses memory leak with confidence > 0.8

### Scenario 2: CPU Spike Analysis
1. System running normally
2. CPU-intensive process starts
3. AI detects high CPU usage
4. Correlates with performance events
5. Identifies runaway process as root cause

### Scenario 3: Disk Space Exhaustion
1. Disk usage gradually increases
2. Multiple disk I/O warnings appear
3. AI correlates disk events with space metrics
4. Predicts imminent disk full condition
5. Recommends cleanup actions

## 📊 Performance Characteristics

### System Resource Usage
- **Memory**: ~50MB baseline + database storage
- **CPU**: <5% during normal monitoring
- **Disk**: SQLite database grows ~1MB/hour
- **Network**: Minimal (only for LLM API calls)

### Response Times
- **Event Ingestion**: <100ms per event
- **Metric Collection**: <50ms per cycle
- **AI Diagnosis**: 2-5 seconds (LLM dependent)
- **API Response**: <200ms for cached data

## 🐛 Troubleshooting

### Common Issues

1. **OpenRouter API Errors**
   - Check API key in `.env` file
   - Verify OpenRouter account credits
   - Confirm model availability

2. **Windows Event Log Access**
   - Run as Administrator for full event access
   - Check Windows Event Log service status
   - Verify pywin32 installation

3. **Database Lock Issues**
   - Ensure only one instance running
   - Check file permissions on database
   - Restart services if needed

4. **High Memory Usage**
   - Monitor database size
   - Implement data retention policies
   - Restart service periodically

### Debug Mode

Enable debug logging by setting:
```bash
export LOG_LEVEL=DEBUG
```

## 🔮 Future Enhancements

### Planned Features
1. **Multi-Platform Support** - Linux and macOS monitoring
2. **Advanced Correlation** - Machine learning for pattern recognition
3. **Predictive Analytics** - Forecast potential issues
4. **Automated Remediation** - Self-healing capabilities
5. **Dashboard UI** - Web-based monitoring interface

### Integration Opportunities
1. **SIEM Systems** - Forward events to security platforms
2. **Monitoring Tools** - Integrate with existing monitoring
3. **Alerting Systems** - Send notifications for critical issues
4. **ITSM Platforms** - Create tickets automatically

## 📄 License

This project is submitted as part of an AI internship assignment. Please refer to the assignment guidelines for usage permissions.

## 🤝 Contributing

This is a demonstration project for evaluation purposes. For questions or feedback regarding the AI agent's capabilities and design decisions, please refer to the assignment evaluation criteria.

## 📞 Support

For technical questions about this implementation:
1. Check the troubleshooting section above
2. Review the API documentation at `/docs` endpoint
3. Examine the log files for detailed error information

---

**Note**: This system demonstrates practical AI applications in system monitoring and diagnosis. The stress testing capabilities allow for controlled validation of the AI's diagnostic accuracy under known conditions.
