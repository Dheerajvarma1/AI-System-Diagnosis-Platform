import time
import threading
import signal
import sys
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
import os
from dotenv import load_dotenv

load_dotenv()

console = Console()

class SystemDiagnosisApp:
    def __init__(self):
        self.observer = None
        self.agent = None
        self.api_server = None
        self.running = False
        self.db = None
        self.setup_signal_handlers()
        
    def setup_signal_handlers(self):
        """Setup graceful shutdown handlers"""
        def signal_handler(signum, frame):
            console.print("\n[yellow]Received shutdown signal, stopping gracefully...[/yellow]")
            self.stop()
            sys.exit(0)
            
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
    def initialize_components(self):
        """Initialize all system components"""
        try:
            from Observer import LogObserver
            from Agent import DiagnosisAgent
            from db import Database, DbConfig
            
            console.print("[green]Initializing system components...[/green]")
            
            db_path = os.getenv("DATABASE_PATH", "logs.db")
            self.db = Database(DbConfig(path=db_path))
            
            # Initialize observer (Windows Event Logs + psutil metrics)
            self.observer = LogObserver(db_path=db_path)
            
            # Initialize agent (unified db.py based agent)
            self.agent = DiagnosisAgent(db_path=db_path)
            
            console.print("[green]All components initialized successfully[/green]")
            
        except Exception as e:
            console.print(f"[red]Failed to initialize components: {e}[/red]")
            raise
            
    def start_monitoring(self):
        """Start the monitoring processes"""
        try:
            # Start observer
            self.observer.start_monitoring()
            
            # Start agent diagnosis loop
            self.agent.start_diagnosis_loop(interval_seconds=10)
            
            console.print("[green]Monitoring and diagnosis started[/green]")
            
        except Exception as e:
            console.print(f"[red]Failed to start monitoring: {e}[/red]")
            raise
            
    def start_api_server(self):
        """Start the API server in a separate thread"""
        try:
            def run_api():
                import uvicorn
                host = os.getenv('API_HOST', '127.0.0.1')
                port = int(os.getenv('API_PORT', 8000))
                uvicorn.run("Api:app", host=host, port=port, log_level="warning")
            
            api_thread = threading.Thread(target=run_api, daemon=True)
            api_thread.start()
            
            console.print(f"[green]API server starting on http://{os.getenv('API_HOST', '127.0.0.1')}:{os.getenv('API_PORT', 8000)}[/green]")
            
            # Give API server time to start
            time.sleep(2)
            
        except Exception as e:
            console.print(f"[red]Failed to start API server: {e}[/red]")
            raise
            
    def display_status_dashboard(self):
        """Display a live status dashboard"""
        def update_dashboard():
            while self.running:
                try:
                    # Clear console and show simple status
                    console.clear()
                    
                    # Header
                    console.print(Panel(
                        f"[bold blue]🤖 AI System Diagnosis Platform (Fixed Version)[/bold blue]\n"
                        f"[green]{time.strftime('%Y-%m-%d %H:%M:%S')}[/green]\n"
                        f"API: [green]http://127.0.0.1:8000[/green]",
                        title="Live Status"
                    ))
                    
                    # System Status
                    if self.observer:
                        # Pull from DB directly (single source of truth)
                        from datetime import datetime, timedelta, timezone
                        since = (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat(timespec="seconds")
                        events = self.db.fetch_events(since, limit=200) if self.db else []
                        metrics = self.db.fetch_metrics(since, limit=50) if self.db else []
                        
                        status_text = f"""
📊 System Status:
• Recent Events: {len(events)}
• Metric Readings: {len(metrics)}
"""
                        if metrics:
                            latest = metrics[-1]
                            mem = latest.get('memory_percent', 0)
                            cpu = latest.get('cpu_percent', 0)
                            disk = latest.get('disk_usage_percent', 0)
                            
                            # Better Health breakdown logic
                            cpu_h = 100 - (10 if cpu > 70 else 0) - (15 if cpu > 90 else 0)
                            mem_h = 100 - (10 if mem > 85 else 0) - (15 if mem > 95 else 0)
                            disk_h = 100 - (10 if disk > 80 else 0) - (15 if disk > 95 else 0)
                            health = int((cpu_h + mem_h + disk_h) / 3)
                            
                            status_text += f"""
[bold]Health Score: {health} / 100[/bold]

[dim]Breakdown[/dim]
• CPU Health: {cpu_h}
• Memory Health: {mem_h}
• Disk Health: {disk_h}

[bold]Current Usage[/bold]
• CPU: {cpu:.1f}%
• Memory: {mem:.1f}%
• Disk: {disk:.1f}%
• Active Processes: {latest.get('active_processes', 0)}
"""
                            # ASCII Graph for CPU and Memory trend
                            if len(metrics) > 0:
                                pts = metrics[-12:]
                                
                                status_text += "\n[bold cyan]CPU (last 60s)[/bold cyan]\n"
                                for m in pts:
                                    val = m.get('cpu_percent', 0)
                                    bar = "█" * int(val / 5)
                                    status_text += f" {val:4.0f}% ┤ {bar}\n"

                                status_text += "\n[bold cyan]Memory (last 60s)[/bold cyan]\n"
                                for m in pts:
                                    val = m.get('memory_percent', 0)
                                    bar = "█" * int(val / 5) # 1 block per 5%
                                    status_text += f" {val:4.0f}% ┤ {bar}\n"
                                    
                        console.print(Panel(status_text.strip(), title="⚙️ System Metrics"))
                    
                    # Latest Diagnosis
                    diagnosis = None
                    if self.agent and self.agent.latest_diagnosis:
                        diagnosis = self.agent.latest_diagnosis
                    elif self.db:
                        diagnosis = self.db.fetch_latest_diagnosis()
                        
                    if diagnosis:
                        
                        severity_colors = {
                            "LOW": "green",
                            "MEDIUM": "yellow",
                            "HIGH": "red", 
                            "CRITICAL": "bold red"
                        }
                        sev = diagnosis.get("severity", "LOW")
                        severity_color = severity_colors.get(sev, "white")
                        
                        inc_status = diagnosis.get("incident_status", "RESOLVED")
                        if inc_status == "RESOLVED": inc_color = "green"
                        elif inc_status == "MITIGATED": inc_color = "cyan"
                        elif inc_status == "DETECTED": inc_color = "yellow"
                        else: inc_color = "red"
                        
                        t = Text()
                        t.append("Incident Lifecycle: ", style="bold")
                        t.append(f"{inc_status}\n", style=f"bold {inc_color}")
                        
                        severity_icon = "🔴" if sev in ("HIGH", "CRITICAL") else ("🟡" if sev == "MEDIUM" else "🟢")
                        t.append("Severity: ", style="bold")
                        t.append(f"{severity_icon} {sev}\n", style=f"bold {severity_color}")
                        
                        t.append("Root Cause: ", style="bold")
                        t.append(f"{diagnosis.get('root_cause', 'N/A')}\n\n")
                        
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
                                 
                        triggers = diagnosis.get('detection_trigger', [])
                        if triggers:
                            t.append("\nDetection Trigger:\n", style="bold")
                            for trig in triggers:
                                t.append(f"• {trig}\n", style="yellow")
                                
                        console.print(Panel(t, title="🧠 AI Analysis", border_style=severity_color))
                    
                    console.print("\n[dim]Press Ctrl+C to stop | Analysis every 10 seconds[/dim]")
                    
                    time.sleep(5)  # Update every 5 seconds
                    
                except KeyboardInterrupt:
                    break
                except Exception as e:
                    console.print(f"[red]Display error: {e}[/red]")
                    time.sleep(1)
        
        try:
            update_dashboard()
        except KeyboardInterrupt:
            pass
            
    def run_demo_stress_test(self):
        """Run a demonstration stress test"""
        try:
            from StressTest import StressTest
            
            console.print("[yellow]Running demonstration stress test...[/yellow]")
            
            stress = StressTest()
            
            # Run a short comprehensive test
            stress.comprehensive_stress_test(duration_seconds=30)
            
            console.print("[green]Stress test completed. Check AI diagnosis for results.[/green]")
            
        except Exception as e:
            console.print(f"[red]Stress test error: {e}[/red]")
            
    def start(self, run_stress_test: bool = False):
        """Start the complete system"""
        try:
            console.print("[bold green]🚀 Starting AI System Diagnosis Platform (Fixed Version)[/bold green]")
            
            # Initialize components
            self.initialize_components()
            
            # Start monitoring
            self.start_monitoring()
            
            # Start API server
            self.start_api_server()
            
            self.running = True
            
            console.print("[bold green]✅ System started successfully![/bold green]")
            console.print("[blue]Dashboard is running below...[/blue]")
            
            # Run stress test after a short delay if requested
            if run_stress_test:
                threading.Timer(15.0, self.run_demo_stress_test).start()
            
            # Display dashboard
            self.display_status_dashboard()
            
        except KeyboardInterrupt:
            console.print("\n[yellow]Received keyboard interrupt...[/yellow]")
        except Exception as e:
            console.print(f"[red]Startup error: {e}[/red]")
        finally:
            self.stop()
            
    def stop(self):
        """Stop all components gracefully"""
        self.running = False
        
        console.print("[yellow]Stopping system components...[/yellow]")
        
        try:
            if self.observer:
                self.observer.stop_monitoring()
                
            if self.agent:
                self.agent.stop_diagnosis_loop()
                
            console.print("[green]All components stopped successfully[/green]")
            
        except Exception as e:
            console.print(f"[red]Error during shutdown: {e}[/red]")

def main():
    """Main entry point"""
    console.print(Panel(
        "[bold blue]🤖 AI System Diagnosis Platform (Fixed Version)[/bold blue]\n\n"
        "Autonomous system monitoring and diagnosis using AI\n"
        "Option A: Live Windows system monitoring (Fixed API Issues)\n"
        "Note: Unified DB schema + reflection-based agent",
        title="Welcome",
        border_style="blue"
    ))
    
    # Check for required environment variables
    if not os.getenv('OPENROUTER_API_KEY'):
        console.print("[yellow]⚠️ OPENROUTER_API_KEY not found. Agent will run in heuristic-only mode.[/yellow]")
    
    # Parse command line arguments
    run_stress = "--stress-test" in sys.argv
    
    # Create and start the application
    app = SystemDiagnosisApp()
    
    try:
        app.start(run_stress_test=run_stress)
    except Exception as e:
        console.print(f"[red]Fatal error: {e}[/red]")
        sys.exit(1)

if __name__ == "__main__":
    main()
