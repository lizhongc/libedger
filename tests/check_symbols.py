"""libedger.a: global defined symbols = the libedger.h names exactly; no Python symbols.

    python check_symbols.py NM libedger.a libedger.h
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from make_header import symbols  # noqa: E402

nm, archive, header = sys.argv[1:4]
out = subprocess.run([nm, "-g", archive], check=True, capture_output=True, text=True).stdout
defined, undefined = set(), set()
for line in out.splitlines():
    f = line.split()
    if len(f) == 3 and f[1] not in "Uwv":
        defined.add(f[2])
    elif len(f) == 2 and f[0] == "U":
        undefined.add(f[1])
want = set(symbols(Path(header).read_text()))
fail = False
for name in sorted(defined - want):
    print("extra global:", name)
    fail = True
for name in sorted(want - defined):
    print("missing:", name)
    fail = True
for name in sorted(n for n in undefined if n.startswith(("Py", "_Py", "PyArray"))):
    print("Python symbol:", name)
    fail = True
print(f"{len(defined)} global symbols; {len(undefined)} undefined: {' '.join(sorted(undefined))}")
sys.exit(fail)
