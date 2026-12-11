"""Every vendored file is byte-identical to its VENDORED.sha256 entry (as copied from edger).

    python check_manifest.py
"""
import hashlib
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
bad = n = 0
for line in (root / "VENDORED.sha256").read_text().splitlines():
    if line and not line.startswith("#"):
        f = line.split("\t")
        if f[1] != "block":
            n += 1
            if hashlib.sha256((root / f[0]).read_bytes()).hexdigest() != f[7]:
                print("changed:", f[0])
                bad += 1
print(f"{n} vendored files, {bad} changed")
sys.exit(bad != 0)
