import subprocess
import platform
import os
import shutil
from typing import Optional

class OSInteract:
    def __init__(self):
        self.os_name = platform.system()  # Windows, Linux, Darwin
        self.os_version = platform.version()
        self.architecture = platform.machine()

    # ─── Core Command Runner ───────────────────────────────────────
    def run(self, command: str, shell: bool = True, timeout: int = 30) -> dict:
        """Any command run karo, output wapas lo"""
        try:
            result = subprocess.run(
                command,
                shell=shell,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            return {
                "success": result.returncode == 0,
                "output": result.stdout.strip(),
                "error": result.stderr.strip(),
                "code": result.returncode
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "output": "", "error": "Timeout!", "code": -1}
        except Exception as e:
            return {"success": False, "output": "", "error": str(e), "code": -1}

    # ─── Battery Info ──────────────────────────────────────────────
    def battery(self) -> dict:
        if self.os_name == "Windows":
            res = self.run("powershell -c \"Get-WmiObject Win32_Battery | Select-Object EstimatedChargeRemaining,BatteryStatus,EstimatedRunTime\"")
        elif self.os_name == "Linux":
            res = self.run("upower -i $(upower -e | grep BAT)")
        elif self.os_name == "Darwin":  # MacOS
            res = self.run("system_profiler SPPowerDataType")
        return res

    # ─── System Info ───────────────────────────────────────────────
    def sysinfo(self) -> dict:
        return {
            "os": self.os_name,
            "version": self.os_version,
            "arch": self.architecture,
            "cpu": platform.processor(),
            "hostname": platform.node(),
            "user": os.getlogin()
        }

    # ─── RAM Info ──────────────────────────────────────────────────
    def ram(self) -> dict:
        if self.os_name == "Windows":
            return self.run("powershell -c \"Get-WmiObject Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory\"")
        else:
            return self.run("free -h")

    # ─── Disk Info ─────────────────────────────────────────────────
    def disk(self) -> dict:
        if self.os_name == "Windows":
            return self.run("powershell -c \"Get-PSDrive -PSProvider FileSystem\"")
        else:
            return self.run("df -h")

    # ─── Running Processes ─────────────────────────────────────────
    def processes(self, limit: int = 10) -> dict:
        if self.os_name == "Windows":
            return self.run(f"powershell -c \"Get-Process | Sort-Object CPU -Descending | Select-Object -First {limit} Name,CPU,WorkingSet\"")
        else:
            return self.run(f"ps aux --sort=-%cpu | head -{limit+1}")

    # ─── Network Info ──────────────────────────────────────────────
    def network(self) -> dict:
        if self.os_name == "Windows":
            return self.run("ipconfig /all")
        else:
            return self.run("ip a")

    # ─── File Operations ───────────────────────────────────────────
    def list_dir(self, path: str = ".") -> dict:
        return self.run(f"dir {path}" if self.os_name == "Windows" else f"ls -la {path}")

    def find_file(self, name: str, path: str = "/") -> dict:
        if self.os_name == "Windows":
            return self.run(f"dir /s /b \"{name}\"")
        else:
            return self.run(f"find {path} -name '{name}' 2>/dev/null")

    # ─── Install Software ──────────────────────────────────────────
    def install(self, package: str) -> dict:
        if self.os_name == "Windows":
            if shutil.which("winget"):
                return self.run(f"winget install {package}")
            elif shutil.which("choco"):
                return self.run(f"choco install {package} -y")
        elif self.os_name == "Linux":
            if shutil.which("apt"):
                return self.run(f"sudo apt install {package} -y")
            elif shutil.which("dnf"):
                return self.run(f"sudo dnf install {package} -y")
        elif self.os_name == "Darwin":
            return self.run(f"brew install {package}")
        return {"success": False, "error": "Package manager nahi mila"}

    # ─── Shutdown / Restart ────────────────────────────────────────
    def shutdown(self, delay: int = 0) -> dict:
        if self.os_name == "Windows":
            return self.run(f"shutdown /s /t {delay}")
        else:
            return self.run(f"sudo shutdown -h +{delay//60}")

    def restart(self) -> dict:
        if self.os_name == "Windows":
            return self.run("shutdown /r /t 0")
        else:
            return self.run("sudo reboot")


# ─── Usage ────────────────────────────────────────────────────────
os_tool = OSInteract()

print("=== System Info ===")
print(os_tool.sysinfo())

print("\n=== Battery ===")
print(os_tool.battery()["output"])

print("\n=== RAM ===")
print(os_tool.ram()["output"])

print("\n=== Top Processes ===")
print(os_tool.processes(5)["output"])

print("\n=== Custom Command ===")
print(os_tool.run("echo Hello from OS!")["output"])