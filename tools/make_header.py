"""Write include/libedger.h from tools/templates/libedger.h.in and the private headers in src/.

Every declaration is copied verbatim: the cmx typedef and some prototypes from src/helper.h,
the kernel entry points and the rshim block from src/edger.h, the body of src/rprim.h.

It also writes src/libedger.sym, the public function names (one per line), which the meson and CMake
builds keep global in libedger.a.

    python tools/make_header.py          write include/libedger.h and src/libedger.sym
    python tools/make_header.py --check  exit 1 if either is not up to date
    python tools/make_header.py --symbols print the public function names
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OUT = ROOT / "include" / "libedger.h"
SYM = SRC / "libedger.sym"

# kernels and helpers that edger's Python layer calls (py_exports.c), in edger.h order then helper.h order
EDGER_H_KERNELS = ["calc_cpm_log", "calc_cpm_raw", "average_log_cpm", "pred_fc_mat", "locfit_by_col_mat",
                   "update_prior", "compute_adjust_vec", "sample_weights_nb", "sample_weights_binom",
                   "bin_ql_fit_mat", "bin_ftest_mat", "glm_ftest_mat", "coxreid_disp_top_opt",
                   "fit_diff_splice_mat"]
HELPER_H_FUNCS = ["make_cmx", "compute_adj_profile_ll", "fit_glm_mat", "max_interpolant", "bin_fit_mat"]


def prototype(lines, name, src):
    hits = [ln for ln in lines if re.match(r"^[A-Za-z][\w \*]*?\b" + name + r"\s*\(.*\);\s*$", ln)]
    if len(hits) != 1:
        sys.exit(f"make_header: {name}: {len(hits)} prototypes in {src}")
    return hits[0]


def build():
    helper = (SRC / "helper.h").read_text().splitlines()
    edger = (SRC / "edger.h").read_text().splitlines()
    rprim = (SRC / "rprim.h").read_text().splitlines()

    # cmx: from 'typedef struct' to '} cmx;'
    end = helper.index("} cmx;")
    start = max(i for i in range(end) if helper[i] == "typedef struct")
    cmx = "\n".join(helper[start:end + 1])

    kernels = [prototype(edger, n, "edger.h") for n in EDGER_H_KERNELS]
    kernels += [prototype(helper, n, "helper.h") for n in HELPER_H_FUNCS]

    # rshim: from its comment block to the rshim_run prototype
    r0 = next(i for i, ln in enumerate(edger) if ln.startswith("/* ---- rshim"))
    r1 = next(i for i, ln in enumerate(edger) if ln.startswith("int rshim_run("))
    rshim = "\n".join(edger[r0:r1 + 1])

    # rprim.h: between its include guard and the final #endif
    g = rprim.index("#define EDGER_RPRIM_H")
    e = len(rprim) - 1 - rprim[::-1].index("#endif")
    body = "\n".join(rprim[g + 1:e]).strip("\n")

    tpl = (ROOT / "tools" / "templates" / "libedger.h.in").read_text()
    text = (tpl.replace("@CMX@", cmx).replace("@KERNELS@", "\n".join(kernels))
               .replace("@RSHIM@", rshim).replace("@RPRIM@", body))
    if "@" in re.sub(r"/\*.*?\*/", "", text, flags=re.S):
        sys.exit("make_header: unreplaced placeholder")
    return text


def symbols(text):
    """public function names: declarations that start a line outside comments and preprocessor lines"""
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return sorted(set(re.findall(r"^[A-Za-z][\w \*]*?\b(\w+)\s*\(", code, flags=re.M)) - {"typedef"})


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--symbols":
        print("\n".join(symbols(OUT.read_text())))
    elif arg == "--check":
        text = build()
        if OUT.read_text() != text or SYM.read_text() != "\n".join(symbols(text)) + "\n":
            sys.exit("include/libedger.h or src/libedger.sym is out of date: run python tools/make_header.py")
    else:
        text = build()
        OUT.write_text(text)
        SYM.write_text("\n".join(symbols(text)) + "\n")
