"""Higher-level command helpers."""
import json
from typing import Optional


class Shell:
    def __init__(self, adb, serial: str):
        self.adb = adb
        self.serial = serial

    def run(self, cmd: str, timeout: int = 15) -> tuple[int, str, str]:
        return self.adb.shell(self.serial, cmd, timeout)

    def run_ok(self, cmd: str, timeout: int = 15) -> str:
        _, stdout, _ = self.adb.shell(self.serial, cmd, timeout)
        return stdout.strip()

    def su(self, cmd: str, timeout: int = 15) -> tuple[int, str, str]:
        return self.adb.shell(self.serial, f"su -c '{cmd}'", timeout)

    def su_ok(self, cmd: str, timeout: int = 15) -> str:
        _, stdout, _ = self.su(cmd, timeout)
        return stdout.strip()

    def dumpsys(self, service: str) -> str:
        return self.run_ok(f"dumpsys {service}")

    def settings_get(self, namespace: str, key: str) -> str:
        return self.run_ok(f"settings get {namespace} {key}")

    def settings_put(self, namespace: str, key: str, value: str) -> bool:
        code, _, _ = self.run(f"settings put {namespace} {key} {value}")
        return code == 0

    def am_start(self, activity: str, extras: dict | None = None) -> bool:
        cmd = f"am start -n {activity}"
        if extras:
            for k, v in extras.items():
                cmd += f" --es {k} '{v}'"
        code, _, _ = self.run(cmd)
        return code == 0

    def am_broadcast(self, action: str, extras: dict | None = None) -> bool:
        cmd = f"am broadcast -a {action}"
        if extras:
            for k, v in extras.items():
                cmd += f" --es {k} '{v}'"
        code, _, _ = self.run(cmd)
        return code == 0

    def am_force_stop(self, package: str) -> bool:
        code, _, _ = self.run(f"am force-stop {package}")
        return code == 0

    def pm_clear(self, package: str) -> bool:
        code, _, _ = self.run(f"pm clear {package}")
        return code == 0

    def input_text(self, text: str) -> bool:
        escaped = text.replace(" ", "%s").replace("&", "\\&")
        code, _, _ = self.run(f"input text '{escaped}'")
        return code == 0

    def input_keyevent(self, keycode: str | int) -> bool:
        code, _, _ = self.run(f"input keyevent {keycode}")
        return code == 0

    def input_tap(self, x: int, y: int) -> bool:
        code, _, _ = self.run(f"input tap {x} {y}")
        return code == 0

    def input_swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> bool:
        code, _, _ = self.run(f"input swipe {x1} {y1} {x2} {y2} {duration_ms}")
        return code == 0

    def service_call(self, service: str, code: int, *args) -> str:
        cmd = f"service call {service} {code}"
        for a in args:
            cmd += f" s16 {a}"
        return self.run_ok(cmd)

    def getprop(self, prop: str) -> str:
        return self.run_ok(f"getprop {prop}")

    def setprop(self, prop: str, value: str) -> bool:
        code, _, _ = self.run(f"setprop {prop} {value}")
        return code == 0

    def netstat(self) -> list[dict]:
        output = self.run_ok("netstat -tlnp")
        entries = []
        for line in output.strip().split("\n")[2:]:
            parts = line.split()
            if len(parts) >= 4:
                entries.append({
                    "proto": parts[0],
                    "recv": parts[1],
                    "send": parts[2],
                    "local": parts[3],
                    "state": parts[4] if len(parts) > 4 else "",
                })
        return entries

    def ip_addr(self) -> str:
        return self.run_ok("ip addr show")

    def ping(self, host: str, count: int = 4) -> bool:
        output = self.run_ok(f"ping -c {count} {host}", timeout=count * 3 + 5)
        return "0% packet loss" in output

    def top(self, n: int = 10) -> list[dict]:
        output = self.run_ok(f"top -n 1 -b | head -{n + 7}")
        procs = []
        for line in output.strip().split("\n"):
            parts = line.split(None, 10)
            if len(parts) >= 11 and parts[0].isdigit():
                procs.append({
                    "pid": parts[0],
                    "user": parts[1],
                    "cpu": parts[2],
                    "mem": parts[3],
                    "name": parts[10],
                })
        return procs

    def sqlite_query(self, db_path: str, query: str) -> str:
        return self.run_ok(f"sqlite3 '{db_path}' \"{query}\"")

    def download_file(self, url: str, local_path: str) -> bool:
        code, _, _ = self.run(f"curl -o {local_path} '{url}'", timeout=120)
        if code != 0:
            code, _, _ = self.run(f"wget -O {local_path} '{url}'", timeout=120)
        return code == 0


class Push:
    def __init__(self, adb, serial: str):
        self.adb = adb
        self.serial = serial

    def file(self, local: str, remote: str) -> bool:
        return self.adb.push(self.serial, local, remote)

    def dir(self, local_dir: str, remote_dir: str) -> int:
        import os
        count = 0
        for root, _, files in os.walk(local_dir):
            for f in files:
                local = os.path.join(root, f)
                rel = os.path.relpath(local, local_dir)
                remote = f"{remote_dir}/{rel}"
                self.adb._shell(self.serial, f"mkdir -p '{os.path.dirname(remote)}'")
                if self.adb.push(self.serial, local, remote):
                    count += 1
        return count


class Pull:
    def __init__(self, adb, serial: str):
        self.adb = adb
        self.serial = serial

    def file(self, remote: str, local: str) -> bool:
        return self.adb.pull(self.serial, remote, local)

    def dir(self, remote_dir: str, local_dir: str) -> int:
        import os
        os.makedirs(local_dir, exist_ok=True)
        output = self.adb._shell(self.serial, f"find '{remote_dir}' -type f")
        count = 0
        for remote in output.strip().split("\n"):
            if not remote.strip():
                continue
            rel = os.path.relpath(remote, remote_dir)
            local = os.path.join(local_dir, rel)
            os.makedirs(os.path.dirname(local), exist_ok=True)
            if self.adb.pull(self.serial, remote, local):
                count += 1
        return count


class Logcat:
    def __init__(self, adb, serial: str):
        self.adb = adb
        self.serial = serial

    def dump(self, max_lines: int = 500) -> list[str]:
        return self.adb.logcat(self.serial, max_lines=max_lines)

    def by_tag(self, tag: str, max_lines: int = 200) -> list[str]:
        return self.adb.logcat(self.serial, filters=[f"{tag}:*"], max_lines=max_lines)

    def by_level(self, level: str = "E", max_lines: int = 200) -> list[str]:
        return self.adb.logcat(self.serial, filters=[f"*:{level}"], max_lines=max_lines)

    def crash(self, max_lines: int = 200) -> list[str]:
        return self.adb.logcat(self.serial, dump="crash", max_lines=max_lines)

    def events(self, max_lines: int = 200) -> list[str]:
        return self.adb.logcat(self.serial, dump="events", max_lines=max_lines)

    def kernel(self, max_lines: int = 200) -> list[str]:
        return self.adb.logcat(self.serial, dump="kernel", max_lines=max_lines)

    def clear(self) -> bool:
        code, _, _ = self.adb.shell(self.serial, "logcat -c")
        return code == 0
