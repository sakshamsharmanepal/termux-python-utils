#!/usr/bin/env python3
"""Environment diagnostic utility for Termux, Linux, macOS, and Windows."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import socket
import sys
from pathlib import Path
from typing import Any

DEFAULT_TOOLS = [
    "python",
    "python3",
    "pip",
    "git",
    "curl",
    "ssh",
    "tmux",
    "vim",
    "nano",
    "nmap",
    "ollama",
    "adb",
    "termux-info",
]

DEFAULT_PACKAGES = [
    "requests",
    "httpx",
    "numpy",
    "torch",
    "fastapi",
    "flask",
    "rich",
    "scapy",
    "cryptography",
    "psutil",
]

SENSITIVE_KEYWORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS", "AUTH", "API")


def is_termux() -> bool:
    prefix = os.environ.get("PREFIX", "")
    return "com.termux" in prefix or Path("/data/data/com.termux/files/usr").exists()


def is_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid and geteuid() == 0)


def get_disk_info(path_str: str) -> dict[str, Any]:
    target = Path(path_str).expanduser()
    check_path = target if target.exists() else Path.home()
    try:
        usage = shutil.disk_usage(check_path)
        gib = 1024 ** 3
        used_pct = round((usage.used / usage.total) * 100, 1) if usage.total else 0.0
        return {
            "path": str(check_path),
            "total_gb": round(usage.total / gib, 2),
            "used_gb": round(usage.used / gib, 2),
            "free_gb": round(usage.free / gib, 2),
            "used_percent": used_pct,
        }
    except OSError as exc:
        return {"path": str(check_path), "error": str(exc)}


def check_tools(tools: list[str]) -> dict[str, str | None]:
    return {tool: shutil.which(tool) for tool in tools}


def check_packages(packages: list[str]) -> dict[str, bool]:
    return {pkg: importlib.util.find_spec(pkg) is not None for pkg in packages}


def check_network(host: str = "1.1.1.1", port: int = 53, timeout: float = 2.0) -> dict[str, Any]:
    result: dict[str, Any] = {
        "hostname": socket.gethostname(),
        "dns_reachability": False,
        "target": f"{host}:{port}",
    }
    try:
        with socket.create_connection((host, port), timeout=timeout):
            result["dns_reachability"] = True
    except OSError as exc:
        result["error"] = str(exc)
    return result


def get_env_summary() -> dict[str, Any]:
    interesting_vars = [
        "SHELL",
        "TERM",
        "LANG",
        "PATH",
        "HOME",
        "PREFIX",
        "VIRTUAL_ENV",
        "CONDA_DEFAULT_ENV",
        "HTTP_PROXY",
        "HTTPS_PROXY",
    ]
    values: dict[str, str | None] = {}
    for var in interesting_vars:
        val = os.environ.get(var)
        if val and any(k in var.upper() for k in SENSITIVE_KEYWORDS):
            values[var] = "<REDACTED>"
        else:
            values[var] = val
    return values


def collect_report(tools: list[str], packages: list[str], disk_path: str) -> dict[str, Any]:
    return {
        "system": {
            "os": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "processor": platform.processor() or "unknown",
            "cpu_count": os.cpu_count(),
            "is_termux": is_termux(),
            "is_root": is_root(),
            "cwd": str(Path.cwd()),
        },
        "python": {
            "version": sys.version.split()[0],
            "implementation": platform.python_implementation(),
            "executable": sys.executable,
            "in_venv": sys.prefix != getattr(sys, "base_prefix", sys.prefix),
        },
        "disk": get_disk_info(disk_path),
        "network": check_network(),
        "tools": check_tools(tools),
        "packages": check_packages(packages),
        "env": get_env_summary(),
    }


def print_human_report(report: dict[str, Any]) -> None:
    sys_info = report["system"]
    py_info = report["python"]
    disk = report["disk"]
    net = report["network"]

    print("=== SYSTEM ===")
    print(f"OS / Arch   : {sys_info['os']} {sys_info['release']} ({sys_info['machine']})")
    print(f"CPU Cores   : {sys_info['cpu_count']} | Termux: {sys_info['is_termux']} | Root: {sys_info['is_root']}")
    print(f"Working Dir : {sys_info['cwd']}")

    print("\n=== PYTHON ===")
    print(f"Version     : {py_info['version']} ({py_info['implementation']})")
    print(f"Executable  : {py_info['executable']}")
    print(f"Virtual Env : {py_info['in_venv']}")

    print("\n=== DISK ===")
    if "error" in disk:
        print(f"Path {disk['path']}: error ({disk['error']})")
    else:
        print(
            f"Path {disk['path']}: {disk['free_gb']} GB free / "
            f"{disk['total_gb']} GB total ({disk['used_percent']}% used)"
        )

    print("\n=== NETWORK ===")
    status = "OK" if net["dns_reachability"] else f"FAIL ({net.get('error', 'unreachable')})"
    print(f"Host {net['hostname']} -> {net['target']}: {status}")

    print("\n=== CLI TOOLS ===")
    for tool, path in report["tools"].items():
        state = path if path else "MISSING"
        print(f"  {tool:<14}: {state}")

    print("\n=== PYTHON PACKAGES ===")
    for pkg, installed in report["packages"].items():
        state = "installed" if installed else "not installed"
        print(f"  {pkg:<15}: {state}")

    print("\n=== ENVIRONMENT VARIABLES ===")
    for key, val in report["env"].items():
        display_val = val if val is not None else "<not set>"
        if key == "PATH" and val:
            entries = val.split(os.pathsep)
            print(f"  PATH ({len(entries)} entries): {os.pathsep.join(entries[:4])}{' ...' if len(entries) > 4 else ''}")
        else:
            print(f"  {key:<18}: {display_val}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check local system, Python, tool, and package status.")
    parser.add_argument("--json", action="store_true", help="Output full report as JSON")
    parser.add_argument("--disk-path", default=".", help="Directory path to check disk space on")
    parser.add_argument(
        "--tools",
        nargs="*",
        default=DEFAULT_TOOLS,
        help="CLI tools to check (space-separated)",
    )
    parser.add_argument(
        "--packages",
        nargs="*",
        default=DEFAULT_PACKAGES,
        help="Python packages to check (space-separated)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = collect_report(args.tools, args.packages, args.disk_path)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_human_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
