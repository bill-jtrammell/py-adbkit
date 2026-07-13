"""Core ADB connection and device management."""
import subprocess
import os
import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Device:
    serial: str
    state: str = "unknown"
    model: str = ""
    android_version: str = ""
    build_id: str = ""
    product: str = ""
    ip: Optional[str] = None

    @property
    def is_online(self) -> bool:
        return self.state == "device"


class ADB:
    def __init__(self, adb_path: str = "adb", host: Optional[str] = None, port: int = 5555):
        self.adb_path = adb_path
        self.host = host
        self.port = port
        self._connected_device: Optional[Device] = None

    def _run(self, args: list[str], timeout: int = 30, check: bool = False) -> subprocess.CompletedProcess:
        cmd = [self.adb_path] + args
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=check)

    def _run_device(self, serial: str, args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
        return self._run(["-s", serial] + args, timeout=timeout)

    def version(self) -> str:
        r = self._run(["version"])
        return r.stdout.strip().split("\n")[0] if r.returncode == 0 else "unknown"

    def start_server(self) -> bool:
        r = self._run(["start-server"])
        return r.returncode == 0

    def kill_server(self) -> bool:
        r = self._run(["kill-server"])
        return r.returncode == 0

    def devices(self) -> list[Device]:
        r = self._run(["devices", "-l"])
        result = []
        if r.returncode != 0:
            return result
        for line in r.stdout.strip().split("\n")[1:]:
            parts = line.split()
            if len(parts) >= 2:
                serial = parts[0]
                state = parts[1]
                dev = Device(serial=serial, state=state)
                for p in parts[2:]:
                    if ":" in p:
                        k, v = p.split(":", 1)
                        if k == "model":
                            dev.model = v
                        elif k == "product":
                            dev.product = v
                result.append(dev)
        return result

    def connect(self, host: str, port: int = 5555) -> Device:
        r = self._run(["connect", f"{host}:{port}"])
        self.host = host
        self.port = port
        serial = f"{host}:{port}"
        dev = Device(serial=serial, state="device", ip=host)
        if "connected" in r.stdout.lower():
            dev = self.get_device_props(dev)
            self._connected_device = dev
        return dev

    def disconnect(self, host: Optional[str] = None) -> bool:
        args = ["disconnect"]
        if host:
            args.append(host)
        r = self._run(args)
        return r.returncode == 0

    def usb(self, serial: str) -> bool:
        r = self._run(["usb", serial])
        return r.returncode == 0

    def tcpip(self, serial: str, port: int = 5555) -> bool:
        r = self._run_device(serial, ["tcpip", str(port)])
        return r.returncode == 0

    def get_device_props(self, dev: Device) -> Device:
        serial = dev.serial
        dev.model = self._shell(serial, "getprop ro.product.model").strip()
        dev.android_version = self._shell(serial, "getprop ro.build.version.release").strip()
        dev.build_id = self._shell(serial, "getprop ro.build.display.id").strip()
        dev.product = self._shell(serial, "getprop ro.product.device").strip()
        return dev

    def get_prop(self, serial: str, prop: str) -> str:
        return self._shell(serial, f"getprop {prop}").strip()

    def _shell(self, serial: str, command: str, timeout: int = 15) -> str:
        r = self._run_device(serial, ["shell", command], timeout=timeout)
        return r.stdout if r.returncode == 0 else ""

    def shell(self, serial: str, command: str, timeout: int = 15) -> tuple[int, str, str]:
        r = self._run_device(serial, ["shell", command], timeout=timeout)
        return r.returncode, r.stdout, r.stderr

    def push(self, serial: str, local: str, remote: str) -> bool:
        r = self._run_device(serial, ["push", local, remote])
        return r.returncode == 0

    def pull(self, serial: str, remote: str, local: str) -> bool:
        r = self._run_device(serial, ["pull", remote, local])
        return r.returncode == 0

    def install(self, serial: str, apk: str, flags: list[str] | None = None) -> bool:
        args = ["install"]
        if flags:
            args.extend(flags)
        args.append(apk)
        r = self._run_device(serial, args, timeout=120)
        return r.returncode == 0

    def uninstall(self, serial: str, package: str, keep_data: bool = False) -> bool:
        args = ["uninstall"]
        if keep_data:
            args.append("-k")
        args.append(package)
        r = self._run_device(serial, args)
        return r.returncode == 0

    def reboot(self, serial: str, bootloader: bool = False) -> bool:
        args = ["reboot"]
        if bootloader:
            args.append("bootloader")
        r = self._run_device(serial, args)
        return r.returncode == 0

    def backup(self, serial: str, output: str, packages: list[str] | None = None, apk: bool = True, shared: bool = True) -> bool:
        args = ["backup", "-f", output, "-apk" if apk else "-noapk"]
        if shared:
            args.append("-shared")
        if packages:
            args.extend(packages)
        else:
            args.append("-all")
        r = self._run_device(serial, args, timeout=300)
        return r.returncode == 0

    def sideload(self, serial: str, zip_path: str) -> bool:
        r = self._run_device(serial, ["sideload", zip_path])
        return r.returncode == 0

    def logcat(self, serial: str, dump: str = "", filters: list[str] | None = None, max_lines: int = 100) -> list[str]:
        args = ["logcat"]
        if dump:
            args.extend(["-d", dump])
        else:
            args.append("-d")
        if filters:
            args.extend(filters)
        args.extend(["-t", str(max_lines)])
        r = self._run_device(serial, args, timeout=10)
        return r.stdout.strip().split("\n") if r.returncode == 0 else []

    def screen_record(self, serial: str, remote_path: str = "/sdcard/recording.mp4", time_limit: int = 30) -> bool:
        cmd = f"screenrecord --time-limit {time_limit} {remote_path}"
        r = self._run_device(serial, ["shell", cmd], timeout=time_limit + 10)
        return r.returncode == 0

    def screenshot(self, serial: str, remote_path: str = "/sdcard/screenshot.png") -> bytes | None:
        self._shell(serial, f"screencap -p {remote_path}")
        import tempfile
        import os
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            local = f.name
        try:
            self.pull(serial, remote_path, local)
            self._shell(serial, f"rm {remote_path}")
            with open(local, "rb") as f:
                return f.read()
        finally:
            try:
                os.unlink(local)
            except OSError:
                pass

    def forward(self, serial: str, local_port: int, remote_port: int) -> bool:
        r = self._run(["forward", f"tcp:{local_port}", f"tcp:{remote_port}"])
        return r.returncode == 0

    def reverse(self, serial: str, remote_port: int, local_port: int) -> bool:
        r = self._run(["reverse", f"tcp:{remote_port}", f"tcp:{local_port}"])
        return r.returncode == 0

    def bugreport(self, serial: str, output: str) -> bool:
        r = self._run_device(serial, ["bugreport", output], timeout=300)
        return r.returncode == 0

    def root(self, serial: str) -> tuple[bool, str]:
        r = self._run_device(serial, ["root"])
        return r.returncode == 0, r.stdout.strip()

    def remount(self, serial: str) -> tuple[bool, str]:
        r = self._run_device(serial, ["remount"])
        return r.returncode == 0, r.stdout.strip()

    def wait_for_device(self, serial: str, timeout: int = 60) -> bool:
        r = self._run_device(serial, ["wait-for-device"], timeout=timeout)
        return r.returncode == 0

    def get_serialno(self, serial: str) -> str:
        r = self._run_device(serial, ["get-serialno"])
        return r.stdout.strip() if r.returncode == 0 else ""

    def get_state(self, serial: str) -> str:
        r = self._run_device(serial, ["get-state"])
        return r.stdout.strip() if r.returncode == 0 else "unknown"

    def emu(self, port: int, command: str) -> bool:
        r = self._run(["emu", f"{port}", command])
        return r.returncode == 0

    def battery(self, serial: str) -> dict:
        output = self._shell(serial, "dumpsys battery")
        info = {}
        for line in output.split("\n"):
            line = line.strip()
            if ": " in line:
                k, v = line.split(": ", 1)
                info[k.strip()] = v.strip()
        return info

    def packages(self, serial: str, third_party: bool = False) -> list[str]:
        flag = "-3" if third_party else ""
        output = self._shell(serial, f"pm list packages {flag}")
        return [line.replace("package:", "").strip() for line in output.split("\n") if line.startswith("package:")]

    def process_list(self, serial: str) -> list[dict]:
        output = self._shell(serial, "ps -A")
        processes = []
        for line in output.strip().split("\n")[1:]:
            parts = line.split(None, 10)
            if len(parts) >= 9:
                processes.append({
                    "user": parts[0],
                    "pid": parts[1],
                    "ppid": parts[2],
                    "vsize": parts[3],
                    "rss": parts[4],
                    "name": parts[-1],
                })
        return processes

    def file_exists(self, serial: str, path: str) -> bool:
        output = self._shell(serial, f"test -f {path} && echo YES || echo NO")
        return "YES" in output

    def mkdir(self, serial: str, path: str, recursive: bool = True) -> bool:
        flag = "-p" if recursive else ""
        self._shell(serial, f"mkdir {flag} {path}")
        return True

    def chmod(self, serial: str, mode: str, path: str) -> bool:
        self._shell(serial, f"chmod {mode} {path}")
        return True

    def ls(self, serial: str, path: str = "/sdcard/", long: bool = False) -> list[str]:
        flag = "-la" if long else ""
        output = self._shell(serial, f"ls {flag} {path}")
        return [l for l in output.strip().split("\n") if l and not l.startswith("total")]

    def whoami(self, serial: str) -> str:
        return self._shell(serial, "whoami").strip()

    def df(self, serial: str) -> list[dict]:
        output = self._shell(serial, "df -h")
        mounts = []
        for line in output.strip().split("\n")[1:]:
            parts = line.split()
            if len(parts) >= 6:
                mounts.append({
                    "filesystem": parts[0],
                    "size": parts[1],
                    "used": parts[2],
                    "avail": parts[3],
                    "use_pct": parts[4],
                    "mount": parts[5],
                })
        return mounts
