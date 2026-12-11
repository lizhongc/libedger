"""Make libedger.a from the combined archive, with only the libedger.h names global.

A static archive cannot hide symbols the way a shared library's version script does, so the
bundled R, BLAS and LAPACK names (dgemm_, Rf_error, ...) would clash with a caller's own.
This links every member into one relocatable object (ld -r), keeps only the public names
global (objcopy --keep-global-symbols; the others become local) and archives that object.

    python merge_archive.py LD OBJCOPY AR in.a libedger.sym out.a
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ld, objcopy, ar, archive, keep, out = sys.argv[1:7]
with tempfile.TemporaryDirectory() as tmp:
    obj = Path(tmp) / "libedger.o"
    subprocess.run([ld, "-r", "-o", str(obj), "--whole-archive", archive, "--no-whole-archive"], check=True)
    subprocess.run([objcopy, "--keep-global-symbols=" + keep, str(obj)], check=True)
    Path(out).unlink(missing_ok=True)
    subprocess.run([ar, "rcs", out, str(obj)], check=True)
