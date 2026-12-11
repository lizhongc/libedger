#!/usr/bin/env python3
"""Vendor the compiled sources libedger needs into src/.

Layout written (relative to the libedger folder):
  src/      edgeR kernels, limma weighted_lowess.c, verbatim R src/main
            excerpts (.c, and .inc files #included by rprim.c), and six
            generated private headers: rapi.h, rmath.h, nmath.h, linalg.h,
            helper.h, edger.h
  src/nmath/  R 4.6.1 nmath closure (distribution and special functions)
  src/fortran/  edgeR lowess.f/spline.f
  src/fortran/blas/, src/fortran/lapack/  Netlib BLAS/LAPACK closure (by upstream directory)
  src/fortran/linpack/  R's src/appl LINPACK QR and its drivers
  VENDORED.sha256  one manifest (tab separated) for everything written here

Rules (AIHelper/202610232311-pyedge-source-restructure-plan.md):
  - .c/.f bodies are upstream bytes; in C files only #include lines are
    rewritten (manifest: body sha256 = sha256 with #include lines removed,
    equal for copy and upstream);
  - headers are assembled from verbatim blocks of R 4.6.1, edgeR and limma
    headers, cut by anchors; each block is recorded with its source lines;
  - only libedger's own text comes from tools/templates/.
The nmath and BLAS/LAPACK subsets are computed by compiling candidates and
following symbols with nm. libedger's own C files (src/rprim.c, src/rshim.c)
are never touched. Moved here from edger (Pyedge project) on 2026-12-11; the
upstream sources (R and LAPACK tarballs, Bioconductor 3.24 edgeR and limma)
are still read from the Pyedge project.

Usage (needs gcc, gfortran and R 4.6.1's headers in /usr/share/R/include):
    python3 libedger/tools/vendor_sources.py --workdir <scratch dir>
"""

import argparse
import concurrent.futures as cf
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]        # the libedger folder
PROJECTS = PKG.parent.parent
PROJECT = PROJECTS / "20261014-Claude-Pyedge"      # where the upstream sources are kept
TASK = PROJECT / "AIHelper" / "202610232019-pyedge-verify"
TEMPLATES = PKG / "tools" / "templates"

BIOC = PROJECT / "Methods" / "bioc-3.24"      # Bioconductor 3.24 release sources (edgeR 5.0.0, limma 4.0.0)
EDGER_SRC = BIOC / "edgeR" / "src"
LIMMA_SRC = BIOC / "limma" / "src"
R_TARBALL = TASK / "sources" / "R-4.6.1.tar.gz"
LAPACK_TARBALL = TASK / "sources" / "lapack-3.12.1.tar.gz"
R_INCLUDE = Path("/usr/share/R/include")  # r-base-core 4.6.1, the build R uses

EDGER_C = ["glm.c", "ftest.c", "ql_glm.c", "ql_bin.c", "ql_weights.c", "binomial.c", "diffsplice.c",
           "coxreid.c", "compute_apl.c", "compute_cpm.c", "compute_nbdev.c", "add_prior_count.c",
           "pred_fc.c", "interpolator.c", "utils.c", "object.c", "locfit_lite.c", "sample_weights.c"]
EDGER_F = ["lowess.f", "spline.f"]
R_APPL_FILES = ["dqrls.f", "dqrdc2.f", "dqrsl.f", "dqrutl.f"]
OWN_C = ["rprim.c", "rshim.c"]

# edgeR kernels called only from Python: their prototypes go to edger.h
PY_ENTRY_POINTS = ["average_log_cpm", "calc_cpm_raw", "calc_cpm_log", "coxreid_disp_top_opt", "pred_fc_mat", "update_prior",
                   "compute_adjust_vec", "glm_ftest_mat", "bin_ql_fit_mat", "bin_ftest_mat", "fit_diff_splice_mat",
                   "locfit_by_col_mat", "sample_weights_nb", "sample_weights_binom"]
# nmath functions called by the R primitives in rprim.c
# (+ sinpi: src/nmath/cospi.c is R's fallback where the C library has no sinpi, e.g. macOS, glibc < 2.41)
NMATH_GLUE_ROOTS = ["Rf_pf", "Rf_trigamma", "Rf_lgammafn", "Rf_fmax2", "Rf_imax2", "Rf_imin2", "sinpi"]
# LAPACK routines called by the R primitives in rprim.c (dsyevr: R's La_rs, eigen(symmetric=TRUE))
LAPACK_GLUE_ROOTS = ["dsyevr_"]
# R API symbols implemented by src/rshim.c
RSHIM_SYMBOLS = {"R_chk_calloc", "R_chk_free", "Rf_error", "Rf_warning",
                 "R_NaN", "R_NaReal", "R_NaInt", "R_PosInf", "R_NegInf", "xerbla_",
                 "REAL", "INTEGER", "TYPEOF", "Rf_getAttrib", "Rf_install", "Rf_asLogical", "R_DimSymbol"}
LAPACK_NOOPT = {"dlamch.f", "slamch.f", "droundup_lwork.f", "sroundup_lwork.f", "dlaruv.f", "slaruv.f",
                "dla_wwaddw.f", "sla_wwaddw.f"}

# R's R_ext headers in rapi.h, whole files restricted to the functions named in the code: the core that
# nmath sees too, then the rest (hidden from nmath)
R_API_CORE = ["R_ext/libextern.h", "R_ext/Boolean.h", "R_ext/Arith.h", "R_ext/Print.h", "R_ext/Error.h", "R_ext/RS.h"]
R_API_REST = ["R_ext/Complex.h", "R_ext/Constants.h", "R_ext/Memory.h", "R_ext/Random.h", "R_ext/Utils.h",
              "R_ext/Rdynload.h"]
R_API_FILES = R_API_CORE + R_API_REST

# R src/main excerpts compiled as their own files: (file, upstream, [(start, end-or-None, kind)])
R_MAIN_FILES = {
    "arith_subset.c": ("src/main/arithmetic.c", [
        (r"^typedef union$", r"^double R_pow_di\(double x, int n\)$", "block")]),
    "sort_subset.c": ("src/main/sort.c", [
        (r"^static int rcmp\(double x, double y, bool nalast\)$", None, "block"),
        (r"^void rsort_with_index\(double \*x, int \*indx, int n\)$", None, "block"),
        (r"^#define psort_body", None, "macro"),
        (r"^static void rPsort2\(double \*x, R_xlen_t lo, R_xlen_t hi, R_xlen_t k\)$", None, "block"),
        (r"^void rPsort\(double \*x, int n, int k\)$", None, "block")]),
    "pretty_subset.c": ("src/appl/pretty.c", [
        (r"^attribute_hidden$", r"^double R_pretty\(double \*lo, double \*up, int \*ndiv, int min_n,$", "block")]),
    "engine_subset.c": ("src/main/engine.c", [
        (r"^void GEPretty\(double \*lo, double \*up, int \*ndiv\)$", None, "block")]),
}
# extra includes after R_EXCERPT_PROLOGUE for single excerpt files (GEPretty calls R_pretty, declared in Applic.h)
R_EXCERPT_EXTRA = {"engine_subset.c": "#define USE_BASE_R_SUPPORT  /* as R's src/include/Defn.h line 27 */\n"
                                     '#include "linalg.h"\n'}
# verbatim static excerpts #included by src/rprim.c
R_MAIN_INCLUDES = {
    "arith_math1.inc": [
        ("src/main/arithmetic.h", [
            (r"^static R_INLINE double R_log\(double x\) \{$", None, "block"),
            (r"^static R_INLINE double logbase\(double x, double base\)$", None, "block")]),
        ("src/main/arithmetic.c", [
            (r"^static double Rsqrt\(double x\)$", r"^static double Rlog1p\(double x\)$", "block")])],
    # stats::lowess (clowess and its helpers, all static)
    "stats_lowess.inc": [
        ("src/library/stats/src/lowess.c", [
            (r"^static R_INLINE double fsquare\(double x\)$", r"^void clowess\(double \*x, double \*y, int n,$", "block")])],
    "array_matprod.inc": [
        ("src/main/array.c", [
            (r"^static bool mayHaveNaNOrInf\(double \*x, R_xlen_t n\)$", None, "block"),
            (r"^static void internal_matprod\(double \*x, int nrx, int ncx,$", None, "block"),
            (r"^static void simple_matprod\(double \*x, int nrx, int ncx,$", None, "block")])],
}
R_EXCERPT_PROLOGUE = '#define EDGER_R_INTERNALS\n#include "rapi.h"\n#include "rmath.h"\n'

CFLAGS = ["-std=gnu23", "-O2", "-fPIC", "-fopenmp", "-DNDEBUG"]
FFLAGS = ["-O2", "-fPIC", "-frecursive"]
R_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*<(R\.h|Rinternals\.h|Rmath\.h|Rconfig\.h|config\.h|R_ext/[^>]+)>')


# ------------------------------------------------------------------ utilities

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256(path):
    return sha256_bytes(Path(path).read_bytes())


def body_sha256(text):
    """sha256 of a C source with every #include line removed."""
    keep = [l for l in text.splitlines(keepends=True) if not re.match(r"^\s*#\s*include\b", l)]
    return sha256_bytes("".join(keep).encode())


def run(cmd, cwd=None):
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit(f"command failed: {' '.join(map(str, cmd))}\n{res.stderr}")
    return res.stdout


def nm_symbols(obj):
    defined, undefined = set(), set()
    for line in run(["nm", "-P", str(obj)]).splitlines():
        parts = line.split()
        if len(parts) < 2:
            continue
        name, kind = parts[0], parts[1]
        if kind == "U":
            undefined.add(name)
        elif kind in "TDBRCWVGS" and kind.isupper():
            defined.add(name)
    return defined, undefined


def compile_all(sources, objdir, flags_for, jobs, strict=True):
    objdir.mkdir(parents=True, exist_ok=True)

    def one(src):
        obj = objdir / (src.name + ".o")
        compiler, flags = flags_for(src)
        res = subprocess.run([compiler, *flags, "-c", str(src), "-o", str(obj)], capture_output=True, text=True)
        if res.returncode != 0:
            if strict:
                sys.exit(f"compile failed: {src}\n{res.stderr}")
            return src, None
        return src, nm_symbols(obj)

    with cf.ThreadPoolExecutor(jobs) as ex:
        out = dict(ex.map(one, sources))
    return {s: v for s, v in out.items() if v is not None}


def closure(roots, pool):
    owner = {}
    for src, (defs, _) in pool.items():
        for s in defs:
            owner.setdefault(s, src)
    files, unresolved, todo, seen = set(), set(), list(roots), set()
    while todo:
        s = todo.pop()
        if s in seen:
            continue
        seen.add(s)
        src = owner.get(s)
        if src is None:
            unresolved.add(s)
            continue
        if src not in files:
            files.add(src)
            todo.extend(pool[src][1])
    return files, unresolved


def system_symbols():
    syms = set()
    for lib in ["libc.so.6", "libm.so.6", "libgomp.so.1", "libgfortran.so.5", "libgcc_s.so.1"]:
        path = run(["gcc", f"-print-file-name={lib}"]).strip()
        if not os.path.isabs(path):
            path = next((f"{d}/{lib}" for d in ["/lib/x86_64-linux-gnu", "/usr/lib/x86_64-linux-gnu"]
                         if os.path.exists(f"{d}/{lib}")), None)
        if path is None:
            sys.exit(f"cannot locate {lib}")
        for line in run(["nm", "-D", "-P", "--defined-only", path]).splitlines():
            syms.add(line.split()[0].split("@")[0])
    syms.update({"__stack_chk_fail", "_GLOBAL_OFFSET_TABLE_", "__dso_handle"})
    return syms


# ------------------------------------------------------------------ text extraction

def find_line(lines, regex, start=0):
    for i in range(start, len(lines)):
        if re.match(regex, lines[i].rstrip("\n")):
            return i
    sys.exit(f"anchor not found: {regex}")


def cut(lines, start_re, end_re=None, kind="block"):
    """Return (first, last) 0-based line indices of a verbatim block.

    kind 'block': from the start line to the first line starting with '}'
      (after end_re's line when given); 'macro': while lines end with '\\';
    'line': the start line only; 'until': from start to the line matching end_re;
    'ifblock': from a #if line to its matching #endif.
    """
    i0 = find_line(lines, start_re)
    if kind == "line":
        return i0, i0
    if kind == "macro":
        i1 = i0
        while lines[i1].rstrip("\n").endswith("\\"):
            i1 += 1
        return i0, i1
    if kind == "until":
        return i0, find_line(lines, end_re, i0)
    if kind == "ifblock":
        depth = 0
        for i in range(i0, len(lines)):
            s = lines[i].strip()
            if re.match(r"#\s*if", s):
                depth += 1
            elif re.match(r"#\s*endif", s):
                depth -= 1
                if depth == 0:
                    return i0, i
        sys.exit(f"unterminated #if at {start_re}")
    j = i0 if end_re is None else find_line(lines, end_re, i0)
    return i0, next(i for i in range(j, len(lines)) if lines[i].startswith("}"))


class Header:
    """A generated header assembled from labelled verbatim blocks."""

    def __init__(self, name, guard=None):
        self.name = name
        self.parts = []          # text pieces
        self.blocks = []         # manifest rows: (source label, lines, sha256 of block text)

    def own(self, text):
        self.parts.append(text if text.endswith("\n") else text + "\n")

    def block(self, label, lines, first, last, transform=None):
        text = "".join(lines[first:last + 1])
        if transform:
            text = transform(text)
        self.parts.append(f"/* ---- {label} lines {first + 1}-{last + 1} ---- */\n{text}")
        if not text.endswith("\n"):
            self.parts.append("\n")
        self.blocks.append((label, f"{first + 1}-{last + 1}", sha256_bytes("".join(lines[first:last + 1]).encode())))

    def text(self):
        return "".join(self.parts)


def strip_r_includes(text, replace=None):
    """Remove R-internal #include lines; `replace` maps a header name to replacement text."""
    out = []
    for l in text.splitlines(keepends=True):
        m = R_INCLUDE_RE.match(l)
        if m:
            rep = (replace or {}).get(m.group(1))
            if rep:
                out.append(rep if rep.endswith("\n") else rep + "\n")
            continue
        out.append(l)
    return "".join(out)


def decl_name(stmt):
    m = re.search(r"F77_(?:NAME|SUB)\s*\(\s*(\w+)\s*\)", stmt)
    if m:
        return m.group(1)
    m = re.search(r"\(\s*(\w+)\s*\)\s*\(", stmt)         # int (TYPEOF)(SEXP x)
    if m:
        return m.group(1)
    m = re.search(r"(\w+)\s*\(", stmt)
    return m.group(1) if m else None


def code_of_lines(lines):
    """Per line, the text left after removing /* */ and // comments (comment
    state carried across lines)."""
    out, incom = [], False
    for l in lines:
        code, i = [], 0
        while i < len(l):
            if incom:
                j = l.find("*/", i)
                if j < 0:
                    i = len(l)
                else:
                    incom, i = False, j + 2
            elif l.startswith("/*", i):
                incom, i = True, i + 2
            elif l.startswith("//", i):
                i = len(l)
            else:
                code.append(l[i])
                i += 1
        out.append("".join(code))
    return out


def filter_decls(text, keep):
    """Drop function declarations whose name is not in keep (with the whole
    comments directly above them) and '#define x Rf_x' remaps likewise.
    Everything else is kept verbatim. Comments are tracked properly, so text
    inside a comment is never taken for code."""
    lines = text.splitlines(keepends=True)
    code = code_of_lines(lines)
    # follow alias chains such as '#define dnorm dnorm4' + '#define dnorm4 Rf_dnorm4'
    alias = dict(re.findall(r"^\s*#\s*define\s+(\w+)\s+(\w+)\s*$", text, re.M))
    keep = set(keep)
    changed = True
    while changed:
        changed = False
        for x, y in alias.items():
            y = y[3:] if y.startswith("Rf_") else y
            if y in keep and x not in keep:
                keep.add(x)
                changed = True
    out, i = [], 0
    while i < len(lines):
        c = code[i].strip()
        m = re.match(r"#\s*define\s+(\w+)\s+Rf_(\w+)$", c)
        if m and m.group(1) == m.group(2):
            if m.group(1) in keep:
                out.append(lines[i])
            i += 1
            continue
        if not c or c.startswith("#") or c.endswith("{") or c.startswith("}") or c.startswith('extern "C"'):
            out.append(lines[i])
            i += 1
            continue
        j, stmt = i, code[i]
        # a declaration runs to its ';', also across #if lines inside its argument list
        while ";" not in code[j] and j + 1 < len(lines):
            j += 1
            stmt += code[j]
        name = decl_name(stmt) if "(" in stmt and "{" not in stmt and not stmt.lstrip().startswith("typedef struct") else None
        if name is not None and name not in keep:
            pp = [code[k].strip() for k in range(i, j + 1) if code[k].strip().startswith("#")]
            if sum(bool(re.match(r"#\s*if", x)) for x in pp) != sum(bool(re.match(r"#\s*endif", x)) for x in pp):
                sys.exit(f"declaration with unbalanced #if: {stmt[:80]!r}")
            # drop the pure-comment lines just above, but only whole comments
            popped = []
            while out and not code[i - 1 - len(popped)].strip() and out[-1].strip():
                popped.append(out.pop())
            txt = "".join(popped)
            if txt.count("/*") != txt.count("*/"):
                out.extend(reversed(popped))
        else:
            out.extend(lines[i:j + 1])
        i = j + 1
    return "".join(out)


# ------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--workdir", required=True, type=Path, help="scratch directory")
    ap.add_argument("--jobs", type=int, default=8)
    args = ap.parse_args()
    work = args.workdir.resolve()

    sums = dict(reversed(l.split()) for l in (TASK / "sources" / "SHA256SUMS").read_text().splitlines())
    for tb in (R_TARBALL, LAPACK_TARBALL):
        if sha256(tb) != sums[tb.name]:
            sys.exit(f"checksum mismatch for {tb}")

    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    with tarfile.open(R_TARBALL) as tf:
        tf.extractall(work, members=[m for m in tf.getmembers() if re.match(
            r"R-4\.6\.1/src/(nmath|appl|include/Defn\.h|library/stats/src/lowess\.c|"
            r"main/(arithmetic\.[ch]|sort\.c|array\.c|engine\.c))", m.name)],
            filter="data")
    with tarfile.open(LAPACK_TARBALL) as tf:
        tf.extractall(work, members=[m for m in tf.getmembers()
                                     if re.match(r"lapack-3\.12\.1/(BLAS/SRC|SRC|INSTALL)/", m.name)], filter="data")
    rsrc, lsrc = work / "R-4.6.1", work / "lapack-3.12.1"
    rinc = lambda p: (R_INCLUDE / p).read_text().splitlines(keepends=True)

    # ---- 1. closures, compiled against the original upstream headers -----------------
    cfgdir = work / "cfg"
    cfgdir.mkdir()
    (cfgdir / "config.h").write_text((TEMPLATES / "rapi_config.h.in").read_text())
    stage = work / "stage"
    stage.mkdir()
    for f in EDGER_C + EDGER_F + ["edgeR.h"]:
        shutil.copy2(EDGER_SRC / f, stage / f)
    for f in ["weighted_lowess.c", "limma.h"]:
        shutil.copy2(LIMMA_SRC / f, stage / f)
    for f in R_APPL_FILES:
        shutil.copy2(rsrc / "src" / "appl" / f, stage / f)
    # R src/main excerpts, staged against R's headers with the same Defn.h/arithmetic.h blocks
    defn0 = (rsrc / "src/include/Defn.h").read_text().splitlines(keepends=True)
    ar0 = (rsrc / "src/main/arithmetic.h").read_text().splitlines(keepends=True)
    stage_prologue = "#include <config.h>\n#include <R.h>\n#include <Rinternals.h>\n#include <Rmath.h>\n" \
        "#include <R_ext/Visibility.h>\n#define USE_BASE_R_SUPPORT\n#include <R_ext/Applic.h>\n" + "".join(
            "".join(L[a:b + 1]) for L, (a, b) in [
                (defn0, cut(defn0, r"^#ifndef NO_NLS$", None, "ifblock")),
                (defn0, cut(defn0, r"^#ifdef HAVE_LONG_DOUBLE$", None, "ifblock")),
                (defn0, cut(defn0, r"^void InitArithmetic\(void\);$", None, "line")),
                (ar0, cut(ar0, r"^double R_pow\(double x, double y\);$", None, "line")),
                (ar0, cut(ar0, r"^static R_INLINE double R_POW\(double x, double y\)", None, "block"))])
    for name, (upstream, specs) in R_MAIN_FILES.items():
        L = (rsrc / upstream).read_text().splitlines(keepends=True)
        (stage / name).write_text(stage_prologue + "".join("".join(L[a:b + 1]) + "\n"
                                                           for a, b in (cut(L, x, y, k) for x, y, k in specs)))
    inc = ["-I", str(R_INCLUDE), "-I", str(cfgdir), "-I", str(stage)]
    fixed = compile_all([stage / f for f in EDGER_C + EDGER_F + ["weighted_lowess.c"] + R_APPL_FILES + list(R_MAIN_FILES)],
                        work / "obj-fixed",
                        lambda s: ("gfortran", FFLAGS) if s.suffix == ".f" else
                        ("gcc", CFLAGS + inc + (["-DHAVE_CONFIG_H"] if s.name in R_MAIN_FILES else [])), args.jobs)
    fixed_defs = set().union(*(d for d, _ in fixed.values()))
    needed = set().union(*(u for _, u in fixed.values())) - fixed_defs

    edger_defs = {s for f, (d, _) in fixed.items() if f.name in EDGER_C for s in d}

    nmath_dir = rsrc / "src" / "nmath"
    nmath_pool = compile_all(sorted(nmath_dir.glob("*.c")), work / "obj-nmath",
                             lambda s: ("gcc", CFLAGS + inc + ["-DHAVE_CONFIG_H", "-I", str(nmath_dir)]),
                             args.jobs, strict=False)
    nmath_roots = {s for s in needed if any(s in d for d, _ in nmath_pool.values())} | set(NMATH_GLUE_ROOTS)
    nmath_files, nmath_unres = closure(nmath_roots, nmath_pool)

    moddir = work / "mod"
    moddir.mkdir()
    ffl = FFLAGS + ["-J", str(moddir)]
    for mod in ["la_constants.f90", "la_xisnan.F90"]:
        run(["gfortran", *ffl, "-c", str(lsrc / "SRC" / mod), "-o", str(work / (mod + ".o"))])
    lap_cands = [p for p in sorted((lsrc / "BLAS" / "SRC").iterdir()) if p.suffix in (".f", ".f90")] + \
                [p for p in sorted((lsrc / "SRC").iterdir())
                 if p.suffix in (".f", ".f90", ".F90") and re.match(r"(d|i|l|la_|xerbla)", p.name)] + \
                [lsrc / "INSTALL" / f for f in ["dlamch.f", "droundup_lwork.f"]]
    lap_pool = compile_all(lap_cands, work / "obj-lapack", lambda s: ("gfortran", ffl), args.jobs, strict=False)
    lap_roots = {s for s in needed | nmath_unres if any(s in d for d, _ in lap_pool.values())} | set(LAPACK_GLUE_ROOTS)
    lap_roots.discard("xerbla_")
    lap_files, lap_unres = closure(lap_roots, {k: v for k, v in lap_pool.items() if not k.name.startswith("xerbla")})
    # Fortran modules: a module of constants only (la_constants) defines no symbol, so add the
    # source of every module a closure file uses, until no new module appears
    mod_src = {"la_constants": lsrc / "SRC" / "la_constants.f90", "la_xisnan": lsrc / "SRC" / "la_xisnan.F90"}
    while True:
        used = {m.lower() for f in lap_files for m in re.findall(r"^\s*use\s+(\w+)", f.read_text(), re.M | re.I)}
        add = {mod_src[m] for m in used} - lap_files
        if not add:
            break
        lap_files |= add

    sysyms = system_symbols()
    leftover = (needed | nmath_unres | lap_unres) - fixed_defs - set().union(
        *(nmath_pool[f][0] for f in nmath_files), *(lap_pool[f][0] for f in lap_files))
    missing = sorted(s for s in leftover if s not in RSHIM_SYMBOLS and s not in sysyms)
    if missing:
        sys.exit(f"unresolved symbols (not in rshim or system libs): {missing}")
    # and the reverse: an edgeR update can leave an R excerpt or an rshim symbol unused (edgeR 5.0.0 dropped
    # R_qsort_I and R_alloc), so every one must still be needed by something else
    glue = set(re.findall(r"\w+", (PKG / "src" / "rprim.c").read_text()))
    for f, (defs, _) in fixed.items():
        if f.name in R_MAIN_FILES:
            users = set().union(*(u for g, (_, u) in fixed.items() if g != f),
                                *(nmath_pool[g][1] for g in nmath_files)) | glue | {"InitArithmetic"}  # rshim_init
            if not defs & users:
                sys.exit(f"R excerpt {f.name} is no longer used: remove it from R_MAIN_FILES")
    stale = sorted(RSHIM_SYMBOLS - leftover - glue)
    if stale:
        sys.exit(f"RSHIM_SYMBOLS no longer needed (remove them here and from src/rshim.c): {stale}")

    # ---- 2. output folders (only files this tool owns are replaced) ------------------
    manifest_path = PKG / "VENDORED.sha256"
    if manifest_path.exists():
        for line in manifest_path.read_text().splitlines():
            if line and not line.startswith("#") and line.split("\t")[1] != "block":
                p = PKG / line.split("\t")[0]
                if p.exists():
                    p.unlink()
    out_c, out_f = PKG / "src", PKG / "src" / "fortran"
    for d in (out_c, out_c / "nmath", out_f, out_f / "blas", out_f / "lapack", out_f / "linpack"):
        d.mkdir(exist_ok=True)
    rows = []          # path, kind, group, origin, upstream, upstream_sha256, body_sha256, copy_sha256
    written = {}

    def write(rel, text, kind, group, origin, upstream, up_sha, body):
        dst = PKG / rel
        key = rel.lower()
        if key in written:
            sys.exit(f"file name clash: {rel} and {written[key]}")
        if dst.exists() and Path(rel).name in OWN_C:
            sys.exit(f"refusing to overwrite libedger's own file {rel}")
        written[key] = rel
        dst.write_text(text) if isinstance(text, str) else dst.write_bytes(text)
        rows.append((rel, kind, group, origin, upstream, up_sha, body, sha256(dst)))

    # include rewrites for C sources: upstream header -> new header ('' = drop the line)
    def rewrite_includes(text, mapping):
        out = []
        for l in text.splitlines(keepends=True):
            m = re.match(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]', l)
            if m and m.group(2) in mapping:
                if mapping[m.group(2)]:
                    out.append(f'#include "{mapping[m.group(2)]}"\n')
                continue
            out.append(l)
        new = "".join(out)
        if re.search(r'^\s*#\s*include\s*<(R\.h|Rinternals\.h|Rmath\.h|Rconfig\.h|config\.h|R_ext/)', new, re.M):
            sys.exit("an upstream R include survived the rewrite")
        return new

    # edgeR C: files that define a Python entry point include edger.h, the rest helper.h
    for f in EDGER_C:
        src = (EDGER_SRC / f).read_text()
        defines_entry = any(re.search(rf"^\w[^;\n]*\b{n}\s*\(", src, re.M) for n in PY_ENTRY_POINTS)
        hdr = "edger.h" if defines_entry else "helper.h"
        new = rewrite_includes(src, {"edgeR.h": hdr, "R.h": hdr, "Rmath.h": ""})
        assert body_sha256(new) == body_sha256(src)
        write(f"src/{f}", new, "patched" if new != src else "copy", "pkg-c", "edgeR 5.0.0",
              f"edgeR/src/{f}", sha256(EDGER_SRC / f), body_sha256(src))
    src = (LIMMA_SRC / "weighted_lowess.c").read_text()
    new = rewrite_includes(src, {"R.h": "helper.h", "limma.h": ""})
    write("src/weighted_lowess.c", new, "patched", "pkg-c", "limma 4.0.0", "limma/src/weighted_lowess.c",
          sha256(LIMMA_SRC / "weighted_lowess.c"), body_sha256(src))
    for f in sorted(nmath_files):
        src = f.read_text()
        new = rewrite_includes(src, {"dpq.h": ""})
        write(f"src/nmath/{f.name}", new, "patched" if new != src else "copy", "r-core-c", "R 4.6.1 nmath",
              f"R-4.6.1/src/nmath/{f.name}", sha256(f), body_sha256(src))

    # R src/main excerpts
    for name, (upstream, specs) in R_MAIN_FILES.items():
        lines = (rsrc / upstream).read_text().splitlines(keepends=True)
        pieces = [cut(lines, a, b, k) for a, b, k in specs]
        body = "".join(f"/* ---- R-4.6.1/{upstream} lines {a + 1}-{b + 1} (verbatim) ---- */\n{''.join(lines[a:b + 1])}\n"
                       for a, b in pieces)
        ranges = ",".join(f"{a + 1}-{b + 1}" for a, b in pieces)
        write(f"src/{name}", R_EXCERPT_PROLOGUE + R_EXCERPT_EXTRA.get(name, "") + "\n" + body, "excerpt", "r-core-c",
              "R 4.6.1 src/main" if upstream.startswith("src/main/") else "R 4.6.1 appl",
              f"R-4.6.1/{upstream}:{ranges}", sha256(rsrc / upstream), "-")
    for name, parts in R_MAIN_INCLUDES.items():
        body, labels = "", []
        for upstream, specs in parts:
            lines = (rsrc / upstream).read_text().splitlines(keepends=True)
            pieces = [cut(lines, a, b, k) for a, b, k in specs]
            labels.append(f"R-4.6.1/{upstream}:" + ",".join(f"{a + 1}-{b + 1}" for a, b in pieces))
            body += "".join(f"/* ---- R-4.6.1/{upstream} lines {a + 1}-{b + 1} (verbatim) ---- */\n"
                            f"{''.join(lines[a:b + 1])}\n" for a, b in pieces)
        origin = "R 4.6.1 stats" if parts[0][0].startswith("src/library/stats/") else "R 4.6.1 src/main"
        write(f"src/{name}", body, "excerpt", "include-only", origin, ";".join(labels), "-", "-")

    # Fortran: edgeR, R appl, LAPACK closure (untouched)
    for f in EDGER_F:
        write(f"src/fortran/{f}", (EDGER_SRC / f).read_bytes(), "copy", "r-f", "edgeR 5.0.0", f"edgeR/src/{f}",
              sha256(EDGER_SRC / f), "-")
    for f in R_APPL_FILES:
        p = rsrc / "src" / "appl" / f
        write(f"src/fortran/linpack/{f}", p.read_bytes(), "copy", "r-f", "R 4.6.1 appl", f"R-4.6.1/src/appl/{f}", sha256(p), "-")
    for f in sorted(lap_files):
        grp = "lapack-f-noopt" if f.name in LAPACK_NOOPT else "lapack-f"
        sub = "blas" if f.relative_to(lsrc).parts[0] == "BLAS" else "lapack"   # BLAS/SRC vs SRC, INSTALL
        write(f"src/fortran/{sub}/{f.name}", f.read_bytes(), "copy", grp, "Netlib LAPACK 3.12.1",
              f"lapack-3.12.1/{f.relative_to(lsrc)}", sha256(f), "-")

    # ---- 3. headers ----------------------------------------------------------------
    headers = []

    # rapi.h: R's whole-file R_ext headers keep only the functions that a compiled source, a header written
    # here, or a macro of those headers names, as written or Rf_-remapped (error -> Rf_error)
    api_texts = [p.read_text() for p in sorted((PKG / "src").rglob("*.c")) + sorted((PKG / "src").glob("*.inc"))]
    api_texts += [(nmath_dir / f).read_text() for f in ["nmath.h", "dpq.h"]]
    api_texts += [(EDGER_SRC / "edgeR.h").read_text(), (LIMMA_SRC / "limma.h").read_text()]
    api_texts += [l for f in R_API_FILES for l in rinc(f) if re.match(r"\s*#\s*define\s", l)]
    api_words = set(re.findall(r"\w+", "".join(api_texts)))
    keep_api = api_words | {"Rf_" + w for w in api_words}
    api_block = lambda t: filter_decls(strip_r_includes(t), keep_api)

    # rapi.h
    h = Header("rapi.h")
    h.own("/* rapi.h -- the subset of R 4.6.1's C API that edger's C code uses.\n"
          " * Generated by tools/vendor_sources.py; every block below is verbatim R\n"
          " * text except the configure values. Layers: a core every file sees (the R\n"
          " * headers R's nmath includes); the rest of R.h and the Rinternals.h\n"
          " * declarations, hidden from nmath (EDGER_NMATH); and R-internal\n"
          " * definitions used by the R src/main excerpts (EDGER_R_INTERNALS). */\n"
          "#ifndef EDGER_RAPI_H\n#define EDGER_RAPI_H\n")
    h.own((TEMPLATES / "rapi_config.h.in").read_text())
    rh = rinc("R.h")
    h.block("R include/R.h", rh, *cut(rh, r"^#ifndef USING_R$", r"^#endif$", "until"))
    h.block("R include/R.h", rh, *cut(rh, r"^#ifndef __STDC_WANT_IEC_60559_FUNCS_EXT__$", r"^#endif$", "until"))
    h.own("#ifndef EDGER_NMATH")
    h.block("R include/R.h", rh, *cut(rh, r"^#if defined\(__cplusplus\) && !defined\(DO_NOT_USE_CXX_HEADERS\)$",
                                      None, "ifblock"))
    h.own("#endif /* !EDGER_NMATH */")
    # Rconfig.h is not copied: its values are configure results of the Linux R build; the ones edger's code uses
    # are in templates/rapi_config.h.in
    for f in R_API_CORE:
        L = rinc(f)
        h.block(f"R include/{f}", L, 0, len(L) - 1, api_block)
    h.own("#ifndef EDGER_NMATH")
    for f in R_API_REST:
        L = rinc(f)
        h.block(f"R include/{f}", L, 0, len(L) - 1, api_block)
    ri = rinc("Rinternals.h")
    for a, b, k in [(r"^#ifdef __cplusplus$", None, "ifblock"),
                    (r"^typedef int R_len_t;$", None, "line"), (r"^#define R_LEN_T_MAX INT_MAX$", None, "line"),
                    (r"^#if \( SIZEOF_SIZE_T > 4 \)$", None, "ifblock"), (r"^#ifdef LONG_VECTOR_SUPPORT$", None, "ifblock"),
                    (r"^#define LGLSXP\s", None, "line"), (r"^#define INTSXP\s", None, "line"),
                    (r"^#define REALSXP\s", None, "line"), (r"^typedef struct SEXPREC \*SEXP;$", None, "line"),
                    (r"^int  \(TYPEOF\)\(SEXP x\);$", None, "line"), (r"^int  \*\(INTEGER\)\(SEXP x\);$", None, "line"),
                    (r"^double \*\(REAL\)\(SEXP x\);$", None, "line"), (r"^LibExtern SEXP\s+R_DimSymbol;", None, "line"),
                    (r"^int Rf_asLogical\(SEXP x\);$", None, "line"), (r"^SEXP Rf_getAttrib\(SEXP, SEXP\);$", None, "line"),
                    (r"^SEXP Rf_install\(const char \*\);$", None, "line")]:
        h.block("R include/Rinternals.h", ri, *cut(ri, a, b, k))
    h.block("R include/Rinternals.h", ri, *cut(ri, r"^#ifndef R_NO_REMAP$", None, "line"))
    for a in [r"^#define asLogical\s+Rf_asLogical$", r"^#define getAttrib\s+Rf_getAttrib$",
              r"^#define install\s+Rf_install$"]:
        h.block("R include/Rinternals.h", ri, *cut(ri, a, None, "line"))
    h.own("#endif /* !R_NO_REMAP */")
    h.own("#endif /* !EDGER_NMATH */")
    h.own("#ifdef EDGER_R_INTERNALS")
    L = rinc("R_ext/Visibility.h")
    h.block("R include/R_ext/Visibility.h", L, 0, len(L) - 1, strip_r_includes)
    defn = (rsrc / "src/include/Defn.h").read_text().splitlines(keepends=True)
    h.block("R-4.6.1/src/include/Defn.h", defn, *cut(defn, r"^#ifndef NO_NLS$", None, "ifblock"))
    h.block("R-4.6.1/src/include/Defn.h", defn, *cut(defn, r"^#ifdef HAVE_LONG_DOUBLE$", None, "ifblock"))
    h.block("R-4.6.1/src/include/Defn.h", defn, *cut(defn, r"^void InitArithmetic\(void\);$", None, "line"))
    ar = (rsrc / "src/main/arithmetic.h").read_text().splitlines(keepends=True)
    h.block("R-4.6.1/src/main/arithmetic.h", ar, *cut(ar, r"^double R_pow\(double x, double y\);$", None, "line"))
    h.block("R-4.6.1/src/main/arithmetic.h", ar, *cut(ar, r"^static R_INLINE double R_POW\(double x, double y\)", None, "block"))
    h.own("#endif /* EDGER_R_INTERNALS */\n\n#endif /* EDGER_RAPI_H */")
    headers.append(h)

    # rmath.h: Rmath.h restricted to the nmath functions defined or called
    keep_math = {s[3:] if s.startswith("Rf_") else s for f in nmath_files for s in nmath_pool[f][0] | nmath_pool[f][1]}
    keep_math |= {s[3:] for s in needed if s.startswith("Rf_")} | {s[3:] for s in NMATH_GLUE_ROOTS}
    keep_math |= {"R_pow", "R_pow_di"}
    h = Header("rmath.h")
    h.own("/* rmath.h -- R 4.6.1 Rmath.h restricted to the nmath functions edger\n"
          " * defines or calls (prototypes and Rf_ renaming). Generated by\n"
          " * tools/vendor_sources.py from verbatim Rmath.h text. */\n"
          "#include \"rapi.h\"")
    rm = rinc("Rmath.h")
    h.block("R include/Rmath.h", rm, 0, len(rm) - 1, lambda t: filter_decls(strip_r_includes(t), keep_math))
    headers.append(h)

    # nmath.h: R's private nmath.h + dpq.h
    h = Header("nmath.h")
    h.own("/* nmath.h -- R 4.6.1 nmath's private headers nmath.h and dpq.h, for the\n"
          " * nmath .c files only. Generated by tools/vendor_sources.py; R's\n"
          " * #include lines of R headers are replaced by rapi.h (core layer) and\n"
          " * rmath.h. */")
    nm_h = (nmath_dir / "nmath.h").read_text().splitlines(keepends=True)
    h.block("R-4.6.1/src/nmath/nmath.h", nm_h, 0, len(nm_h) - 1,
            lambda t: strip_r_includes(t, {"config.h": '#  define EDGER_NMATH\n#  include "rapi.h"',
                                           "Rmath.h": '#include "rmath.h"'}))
    dpq = (nmath_dir / "dpq.h").read_text().splitlines(keepends=True)
    h.block("R-4.6.1/src/nmath/dpq.h", dpq, 0, len(dpq) - 1)
    headers.append(h)

    # linalg.h: BLAS, LAPACK, LINPACK prototypes the C code calls
    c_texts = [(EDGER_SRC / f).read_text() for f in EDGER_C] + [(PKG / "src" / f).read_text() for f in OWN_C]
    keep_la = {m for t in c_texts for m in re.findall(r"F77_(?:CALL|NAME|SUB)\s*\(\s*(\w+)\s*\)", t)}
    keep_la -= {"lowess", "spline"}           # edgeR's own Fortran, declared in helper.h
    keep_la |= {"R_pretty"}                   # appl/pretty.c, called by the GEPretty excerpt
    h = Header("linalg.h")
    h.own("/* linalg.h -- Fortran linear algebra called from edger's C code:\n"
          " * BLAS and LAPACK (Netlib 3.12.1) and R's LINPACK QR (src/appl).\n"
          " * Generated by tools/vendor_sources.py: R 4.6.1's BLAS.h, Lapack.h and\n"
          " * Applic.h restricted to the routines called. */\n"
          "#ifndef EDGER_LINALG_H\n#define EDGER_LINALG_H\n#include \"rapi.h\"")
    for f in ["R_ext/BLAS.h", "R_ext/Lapack.h", "R_ext/Applic.h"]:
        L = rinc(f)
        h.block(f"R include/{f}", L, 0, len(L) - 1, lambda t: filter_decls(strip_r_includes(t), keep_la))
    h.own("#endif /* EDGER_LINALG_H */")
    headers.append(h)

    # helper.h and edger.h: edgeR.h split, plus limma's lowess declarations
    eh = (EDGER_SRC / "edgeR.h").read_text().splitlines(keepends=True)
    entry_idx = [i for i, l in enumerate(eh) if any(re.match(rf"^\w[^;]*\b{n}\s*\(.*\);\s*$", l) for n in PY_ENTRY_POINTS)]
    if len(entry_idx) != len(PY_ENTRY_POINTS):
        sys.exit(f"expected {len(PY_ENTRY_POINTS)} entry prototypes in edgeR.h, found {len(entry_idx)}")
    last_endif = max(i for i, l in enumerate(eh) if l.startswith("#endif"))
    h = Header("helper.h")
    h.own("/* helper.h -- shared helpers of edger's kernels: edgeR's cmx struct,\n"
          " * workspaces and cross-file functions (edgeR.h without the entry points\n"
          " * that only Python calls, which are in edger.h), plus limma's\n"
          " * weighted-lowess declarations. Generated by tools/vendor_sources.py. */")
    ehmap = {"R.h": '#include "rapi.h"', "Rmath.h": '#include "rmath.h"', "R_ext/Applic.h": '#include "linalg.h"'}
    start = 0
    for i in entry_idx + [last_endif]:
        if i > start:
            h.block("edgeR src/edgeR.h", eh, start, i - 1, lambda t: strip_r_includes(t, ehmap))
        start = i + 1
    lh = (LIMMA_SRC / "limma.h").read_text().splitlines(keepends=True)
    s_end = find_line(lh, r"^\} lowessws;$")
    s_start = max(i for i in range(s_end) if lh[i].startswith("typedef struct {"))
    h.block("limma src/limma.h", lh, s_start, s_end)
    h.block("limma src/limma.h", lh, *cut(lh, r"^void lowess\(", None, "line"))
    h.block("edgeR src/edgeR.h", eh, last_endif, last_endif)
    headers.append(h)

    h = Header("edger.h")
    tpl = (TEMPLATES / "edger.h.in").read_text()
    pre, post = tpl.split("@EDGER_ENTRY_POINTS@\n")
    h.own(pre + "/* edgeR kernel entry points called only from Python */")
    for i in entry_idx:
        h.block("edgeR src/edgeR.h", eh, i, i)
    h.own(post)
    headers.append(h)

    for h in headers:
        write(f"src/{h.name}", h.text(), "generated", "header", "generated", "tools/vendor_sources.py", "-", "-")
        for label, rng, bsha in h.blocks:
            rows.append((f"src/{h.name}", "block", "-", label, rng, bsha, "-", "-"))

    # ---- 4. manifest ------------------------------------------------------------------
    hdr = ("# libedger vendored sources. kind: copy (byte-identical), patched (#include lines only;\n"
           "# body_sha256 = sha256 without #include lines, equal to upstream), excerpt (verbatim line\n"
           "# ranges), generated (header assembled from the 'block' rows below it).\n"
           "# path\tkind\tgroup\torigin\tupstream\tupstream_sha256\tbody_sha256\tcopy_sha256\n")
    manifest_path.write_text(hdr + "".join("\t".join(r) + "\n" for r in rows))
    kinds = {}
    for r in rows:
        kinds[r[1]] = kinds.get(r[1], 0) + 1
    print(f"wrote {len(written)} files: {kinds}")
    print(f"nmath {len(nmath_files)}, lapack {len(lap_files)}, rmath keep {len(keep_math)}, linalg keep {sorted(keep_la)}")


if __name__ == "__main__":
    main()
