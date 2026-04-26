"""
TERRA-CORE System Health Monitor
Reads Raspberry Pi vitals (CPU temp, RAM, disk, network) using
built-in Linux interfaces — no external dependencies required.
"""

import os
import shutil
import socket
import logging

logger = logging.getLogger(__name__)


def get_cpu_temperature():
    """Read CPU temperature from sysfs thermal zone.

    Returns:
        float or None: Temperature in °C, or None if unavailable.
    """
    thermal_path = '/sys/class/thermal/thermal_zone0/temp'
    try:
        if os.path.exists(thermal_path):
            with open(thermal_path, 'r') as f:
                return float(f.read().strip()) / 1000.0
    except Exception as e:
        logger.debug("Cannot read CPU temp: %s", e)
    return None


def get_ram_usage_percent():
    """Read RAM usage from /proc/meminfo.

    Returns:
        float or None: RAM usage percentage (0-100), or None if unavailable.
    """
    try:
        with open('/proc/meminfo', 'r') as f:
            lines = f.readlines()

        mem_info = {}
        for line in lines:
            parts = line.split()
            if len(parts) >= 2:
                mem_info[parts[0].rstrip(':')] = int(parts[1])

        total = mem_info.get('MemTotal', 0)
        available = mem_info.get('MemAvailable', 0)

        if total > 0:
            return ((total - available) / total) * 100.0
    except Exception as e:
        logger.debug("Cannot read RAM info: %s", e)
    return None


def get_disk_usage_percent(path='/'):
    """Get disk usage percentage for the given mount point.

    Args:
        path: Filesystem path to check (default: root).

    Returns:
        float: Disk usage percentage (0-100).
    """
    try:
        usage = shutil.disk_usage(path)
        return (usage.used / usage.total) * 100.0
    except Exception as e:
        logger.debug("Cannot read disk usage: %s", e)
        return 0.0


def check_internet(host="8.8.8.8", port=53, timeout=2):
    """Check internet connectivity by attempting a TCP connection.

    Args:
        host: IP address to connect to (default: Google DNS).
        port: Port number (default: 53/DNS).
        timeout: Connection timeout in seconds.

    Returns:
        bool: True if internet is reachable.
    """
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.close()
        return True
    except (socket.timeout, socket.error, OSError):
        return False


def get_system_status_string():
    """Get a formatted one-line system status string for display.

    Returns:
        str: Formatted status like 'CPU: 52°C | RAM: 68% | Disk: 45% | 🟢 Online'
    """
    parts = []

    cpu_temp = get_cpu_temperature()
    if cpu_temp is not None:
        temp_color = "🔴" if cpu_temp > 75 else "🟡" if cpu_temp > 60 else ""
        parts.append(f"CPU: {cpu_temp:.0f}°C {temp_color}")
    else:
        parts.append("CPU: N/A")

    ram = get_ram_usage_percent()
    if ram is not None:
        parts.append(f"RAM: {ram:.0f}%")
    else:
        parts.append("RAM: N/A")

    disk = get_disk_usage_percent()
    parts.append(f"Disk: {disk:.0f}%")

    online = check_internet()
    parts.append("🟢 Online" if online else "🔴 Offline")

    return "  |  ".join(parts)
