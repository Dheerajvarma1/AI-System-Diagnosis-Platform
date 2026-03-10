import time
import threading
import signal
import sys
from rich.console import Console
from rich.panel import Panel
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
                            status_text += f"""
• CPU: {latest.get('cpu_percent', 0):.1f}%
• Memory: {latest.get('memory_percent', 0):.1f}%
• Disk: {latest.get('disk_usage_percent', 0):.1f}%
• Active Processes: {latest.get('active_processes', 0)}
"""
                        
                        console.print(Panel(status_text.strip(), title="�️ System Metrics"))
                    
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
                            "HIGH": "orange3", 
                            "CRITICAL": "red"
                        }
                        severity_color = severity_colors.get(diagnosis.get("severity", "LOW"), "white")
                        
                        diagnosis_text = f"""
🧠 AI Diagnosis:
Severity: [{severity_color}]{diagnosis.get('severity', 'UNKNOWN')}[/{severity_color}]
Summary: {diagnosis.get('incident_summary', 'N/A')}
Root Cause: {diagnosis.get('root_cause', 'N/A')}
Confidence: {diagnosis.get('confidence', 0):.2f}
Action: {diagnosis.get('recommended_action', 'N/A')}
"""
                        
                        console.print(Panel(diagnosis_text.strip(), title="� AI Analysis"))
                    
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
