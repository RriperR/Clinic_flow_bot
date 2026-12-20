"""Sample the local container cgroup. Memory excludes reclaimable inactive file cache."""

import time
from pathlib import Path

root = Path("/sys/fs/cgroup")


def counters(name):
    return dict(line.split() for line in (root / name).read_text().splitlines())


while True:
    used = int((root / "memory.current").read_text()) - int(counters("memory.stat")["inactive_file"])
    print(int(time.time() * 1000), used, counters("cpu.stat")["usage_usec"], flush=True)
    time.sleep(0.25)
