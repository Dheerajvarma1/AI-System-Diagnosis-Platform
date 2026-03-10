import os
import time
import threading
import random
import tempfile
from typing import Optional
from rich.console import Console

console = Console()

class StressTest:
    def __init__(self):
        self.running = False
        self.test_thread = None
        
    def memory_stress_test(self, duration_mb: int = 500, duration_seconds: int = 30):
        """Allocate memory to stress test the system"""
        console.print(f"[yellow]Starting memory stress test: {duration_mb}MB for {duration_seconds}s[/yellow]")
        
        def allocate_memory():
            try:
                # Allocate memory in chunks
                memory_blocks = []
                chunk_size = 10 * 1024 * 1024  # 10MB chunks
                chunks_needed = duration_mb // 10
                
                for i in range(chunks_needed):
                    if not self.running:
                        break
                    memory_blocks.append(bytearray(chunk_size))
                    if i % 10 == 0:
                        console.print(f"[cyan]Allocated {i * 10}MB...[/cyan]")
                    time.sleep(0.1)
                
                console.print(f"[green]Memory allocation complete: {len(memory_blocks) * 10}MB[/green]")
                
                # Hold memory for specified duration
                time.sleep(duration_seconds)
                
                # Clean up
                memory_blocks.clear()
                console.print("[green]Memory stress test completed[/green]")
                
            except MemoryError:
                console.print("[red]MemoryError: System ran out of memory during stress test[/red]")
            except Exception as e:
                console.print(f"[red]Memory stress test error: {e}[/red]")
        
        self.running = True
        self.test_thread = threading.Thread(target=allocate_memory, daemon=True)
        self.test_thread.start()
        
    def cpu_stress_test(self, duration_seconds: int = 30, intensity: float = 80):
        """CPU intensive computation to stress test the system"""
        console.print(f"[yellow]Starting CPU stress test: {intensity}% intensity for {duration_seconds}s[/yellow]")
        
        def cpu_load():
            try:
                end_time = time.time() + duration_seconds
                iterations_per_second = intensity * 100000  # Adjust based on CPU speed
                
                while time.time() < end_time and self.running:
                    # Perform CPU-intensive calculations
                    start = time.time()
                    count = 0
                    
                    while time.time() - start < 0.1:  # Run for 100ms
                        count += 1
                        _ = (i * i for i in range(1000))  # CPU-intensive operation
                    
                    # Sleep to maintain target intensity
                    time.sleep(0.1 * (1 - intensity / 100))
                
                console.print("[green]CPU stress test completed[/green]")
                
            except Exception as e:
                console.print(f"[red]CPU stress test error: {e}[/red]")
        
        self.running = True
        self.test_thread = threading.Thread(target=cpu_load, daemon=True)
        self.test_thread.start()
        
    def disk_stress_test(self, duration_seconds: int = 30, file_size_mb: int = 100):
        """Disk I/O stress test"""
        console.print(f"[yellow]Starting disk stress test: {file_size_mb}MB files for {duration_seconds}s[/yellow]")
        
        def disk_io():
            try:
                temp_dir = tempfile.gettempdir()
                end_time = time.time() + duration_seconds
                created_files = []
                
                while time.time() < end_time and self.running:
                    # Create temporary file
                    file_path = os.path.join(temp_dir, f"stress_test_{int(time.time())}_{random.randint(1000, 9999)}.tmp")
                    
                    try:
                        # Write data
                        with open(file_path, 'wb') as f:
                            data = os.urandom(1024 * 1024)  # 1MB of random data
                            for _ in range(file_size_mb):
                                f.write(data)
                        
                        created_files.append(file_path)
                        console.print(f"[cyan]Created {file_size_mb}MB file: {os.path.basename(file_path)}[/cyan]")
                        
                        # Read data back
                        with open(file_path, 'rb') as f:
                            while f.read(1024 * 1024):
                                pass
                        
                        time.sleep(1)
                        
                    except Exception as e:
                        console.print(f"[red]File operation error: {e}[/red]")
                
                # Cleanup
                for file_path in created_files:
                    try:
                        os.remove(file_path)
                    except:
                        pass
                
                console.print("[green]Disk stress test completed[/green]")
                
            except Exception as e:
                console.print(f"[red]Disk stress test error: {e}[/red]")
        
        self.running = True
        self.test_thread = threading.Thread(target=disk_io, daemon=True)
        self.test_thread.start()
        
    def process_stress_test(self, duration_seconds: int = 30, process_count: int = 20):
        """Create multiple processes to stress test process management"""
        console.print(f"[yellow]Starting process stress test: {process_count} processes for {duration_seconds}s[/yellow]")
        
        def process_spawn():
            try:
                import subprocess
                processes = []
                
                # Spawn multiple processes
                for i in range(process_count):
                    if not self.running:
                        break
                    
                    # Create processes that do simple work
                    proc = subprocess.Popen([
                        'python', '-c', 
                        f'import time; time.sleep({duration_seconds}); print("Process {i} completed")'
                    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    
                    processes.append(proc)
                    console.print(f"[cyan]Started process {i+1}/{process_count}[/cyan]")
                    time.sleep(0.1)
                
                # Wait for completion
                for i, proc in enumerate(processes):
                    try:
                        proc.wait(timeout=duration_seconds + 5)
                        console.print(f"[green]Process {i+1} completed[/green]")
                    except subprocess.TimeoutExpired:
                        proc.terminate()
                        console.print(f"[yellow]Process {i+1} terminated[/yellow]")
                
                console.print("[green]Process stress test completed[/green]")
                
            except Exception as e:
                console.print(f"[red]Process stress test error: {e}[/red]")
        
        self.running = True
        self.test_thread = threading.Thread(target=process_spawn, daemon=True)
        self.test_thread.start()
        
    def comprehensive_stress_test(self, duration_seconds: int = 60):
        """Run a comprehensive stress test combining multiple stressors"""
        console.print(f"[yellow]Starting comprehensive stress test for {duration_seconds}s[/yellow]")
        
        def comprehensive_load():
            try:
                end_time = time.time() + duration_seconds
                
                # Start memory stress
                memory_thread = threading.Thread(
                    target=self.memory_stress_test, 
                    args=(200, duration_seconds), 
                    daemon=True
                )
                memory_thread.start()
                time.sleep(2)
                
                # Start CPU stress
                cpu_thread = threading.Thread(
                    target=self.cpu_stress_test, 
                    args=(duration_seconds - 2, 60), 
                    daemon=True
                )
                cpu_thread.start()
                time.sleep(2)
                
                # Start disk stress
                disk_thread = threading.Thread(
                    target=self.disk_stress_test, 
                    args=(duration_seconds - 4, 50), 
                    daemon=True
                )
                disk_thread.start()
                
                # Wait for all to complete
                memory_thread.join()
                cpu_thread.join()
                disk_thread.join()
                
                console.print("[green]Comprehensive stress test completed[/green]")
                
            except Exception as e:
                console.print(f"[red]Comprehensive stress test error: {e}[/red]")
        
        self.running = True
        self.test_thread = threading.Thread(target=comprehensive_load, daemon=True)
        self.test_thread.start()
        
    def stop_stress_test(self):
        """Stop the current stress test"""
        self.running = False
        console.print("[yellow]Stopping stress test...[/yellow]")
        
        if self.test_thread and self.test_thread.is_alive():
            self.test_thread.join(timeout=5)
            
        console.print("[green]Stress test stopped[/green]")
        
    def get_stress_test_status(self) -> dict:
        """Get current stress test status"""
        return {
            "running": self.running,
            "thread_alive": self.test_thread.is_alive() if self.test_thread else False
        }

# Example usage and testing functions
def run_quick_stress_test():
    """Run a quick stress test for demonstration"""
    stress = StressTest()
    
    console.print("[bold blue]Starting quick stress test demonstration...[/bold blue]")
    
    # Run a short comprehensive test
    stress.comprehensive_stress_test(duration_seconds=30)
    
    # Wait for completion
    time.sleep(35)
    
    console.print("[bold green]Stress test demonstration completed![/bold green]")

if __name__ == "__main__":
    run_quick_stress_test()
