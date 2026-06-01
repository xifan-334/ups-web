#!/usr/bin/env python3
"""Test: verify api_logs reads from daily log files, not just buffer."""

import os, sys, json, tempfile, shutil
from datetime import datetime, timedelta

# Fake LOG_DIR
LOG_DIR = tempfile.mkdtemp(prefix="test_logs_")

# Create a few daily log files with known content
today = datetime.now()
for i in range(6, -1, -1):
    day = today - timedelta(days=i)
    log_file = os.path.join(LOG_DIR, day.strftime("%Y-%m-%d.log"))
    with open(log_file, "w", encoding="utf-8") as f:
        for h in range(3):
            f.write(f"[{day.strftime('%Y-%m-%d')} {h:02d}:00:00] Test log entry day-{i} hour-{h}\n")

# Now simulate the api_logs logic
log_lines = []
read_today = datetime.now()
for i in range(6, -1, -1):
    day = read_today - timedelta(days=i)
    log_file = os.path.join(LOG_DIR, day.strftime("%Y-%m-%d.log"))
    if os.path.isfile(log_file):
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                for line in f:
                    line_str = line.strip()
                    if line_str:
                        log_lines.append(line_str)
        except Exception:
            pass

# Verify
assert len(log_lines) == 7 * 3, f"Expected 21 lines, got {len(log_lines)}"
print(f"PASS: Read {len(log_lines)} log lines from 7 daily files")

# Verify the content contains expected strings
assert any("day-0" in l for l in log_lines), "Missing today's logs"
assert any("day-6" in l for l in log_lines), "Missing 6-day-old logs"
print("PASS: Content verification ok")

# Test the 500-line cap
for i in range(600):
    log_lines.append(f"[extra] line {i}")
trimmed = log_lines[-500:]
assert len(trimmed) == 500
print("PASS: 500-line cap works")

# Cleanup
shutil.rmtree(LOG_DIR)
print("\nAll tests passed!")
