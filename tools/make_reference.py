"""Write tests/ref_values.h: inputs and edger's results for tests/test_values.c.

The results come from edger's own Python module _C (Pyedge edger/, edgeR 5.0.0), built with
gcc (the reference build), so the C tests check libedger bitwise against edger.
Use an edger older than 0.1.1: from 0.1.1 edger's _C is built from libedger's own code, and the
check would be circular. Doubles are stored as their 64-bit patterns, so NA, NaN payloads and -0
survive exactly.

    python tools/make_reference.py EDGER_BUILD_DIR    (the directory holding _C.*.so)

Needs numpy. Run once; the header is committed.
"""
import sys
import warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, sys.argv[1])
import _C  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "tests" / "ref_values.h"
NA = np.array([0x7FF00000000007A2], dtype=np.uint64).view(np.float64)[0]   # R's NA_real_
rng = np.random.default_rng(20261210)
lines = []


def dbl(name, a):
    a = np.asarray(a, dtype=np.float64)
    bits = a.reshape(-1, order="F").view(np.uint64)
    body = ", ".join(f"0x{b:016x}u" for b in bits) if bits.size else "0"
    lines.append(f"static const uint64_t {name}[] = {{{body}}};  /* {bits.size} */")


def ints(name, a):
    a = np.asarray(a, dtype=np.int64).reshape(-1, order="F")
    body = ", ".join(str(int(v)) for v in a) if a.size else "0"
    lines.append(f"static const int {name}[] = {{{body}}};  /* {a.size} */")


def scalar(name, v):
    lines.append(f"#define {name} {v}")


# ---- elementwise ----
x = np.array([NA, np.nan, np.inf, -np.inf, 0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 1e-300, 1e300, 3.7, -2.5,
              1e-10, 10.0, 100.0, 1e5, -3.0, 0.25])
x = np.concatenate([x, rng.normal(0, 3, 20), rng.uniform(0, 50, 20)])
scalar("EW_N", x.size)
dbl("ew_x", x)
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    for f in ["log", "log2", "log10", "exp", "log1p", "sqrt", "lgamma", "trigamma"]:
        dbl("ew_" + f, getattr(_C, "r_" + f)(x))

    # ---- pow, pf, qf ----
    px = np.concatenate([x, x])
    pe = np.concatenate([np.full(x.size, 2.0), np.resize([0.5, -1.0, 3.0, np.nan, np.inf, -np.inf, 0.0, 1.5, NA, -0.5], x.size)])
    scalar("POW_N", px.size)
    dbl("pow_x", px)
    dbl("pow_e", pe)
    dbl("pow_z", _C.r_pow(px, pe))

    q = np.concatenate([[NA, np.nan, 0.0, np.inf, -1.0], rng.uniform(0, 6, 25)])
    d1 = np.concatenate([[1.0, 2.0, NA, 3.0, 4.0], rng.uniform(0.5, 10, 25)])
    d2 = np.concatenate([[10.0, np.nan, 5.0, np.inf, 20.0], rng.uniform(1, 60, 25)])
    p = np.concatenate([[NA, np.nan, 0.0, 1.0, 0.5], rng.uniform(0, 1, 25)])
    scalar("F_N", q.size)
    dbl("f_q", q)
    dbl("f_p", p)
    dbl("f_d1", d1)
    dbl("f_d2", d2)
    for lower in (0, 1):
        for logp in (0, 1):
            dbl(f"pf_{lower}{logp}", _C.r_pf(q, d1, d2, bool(lower), bool(logp)))
            pp = np.log(p) if logp else p
            dbl(f"qf_in_{lower}{logp}", pp)
            dbl(f"qf_{lower}{logp}", _C.r_qf(pp, d1, d2, bool(lower), bool(logp)))

# ---- parse_dbl ----
fields = ["1.5", " 2.25e3 ", "NA", "", "inf", "-INF", "nan", "abc", "1e400", "-0", "0.1",
          "123456789012345678901234", "1.", ".5", "1e", "+3", "4.9e-324", "\t7\r", "1e-400", "0.30000000000000004",
          "  ", "1,5", "-.25E+2", "99999999999999999999e-20"]
scalar("PARSE_N", len(fields))
lines.append("static const char *parse_in[] = {" + ", ".join('"' + s.replace("\t", "\\t").replace("\r", "\\r") + '"'
                                                    for s in fields) + "};")
dbl("parse_out", _C.r_parse_dbl(fields))

# ---- reductions ----
v = np.concatenate([rng.normal(1e3, 1e3, 40), [1e16, -1e16, 3.0]])
vn = v.copy()
vn[[3, 10]] = np.nan
scalar("SUM_N", v.size)
dbl("sum_v", v)
dbl("sum_vn", vn)
dbl("sum_out", [_C.r_sum(v, False), _C.r_sum(vn, True), _C.r_sum(vn, False), _C.r_mean(v)])
dbl("cumsum_out", _C.r_cumsum(v))

m = rng.normal(0, 1e4, (7, 4))
mn = m.copy()
mn[1, 2] = np.nan
mn[5, 0] = np.nan
scalar("CS_N", 7)
scalar("CS_P", 4)
dbl("cs_x", m)
dbl("cs_xn", mn)
for op in range(4):
    dbl(f"cs_op{op}", _C.r_colsum(m, op))
for op in (2, 3):
    dbl(f"cs_op{op}_narm", _C.r_colsum(mn, op, True))

rx = rng.normal(0, 1, (9, 3))
g = np.array([0, 1, 0, 2, 1, 1, 0, 2, 2], dtype=np.int32)
scalar("RS_N", 9)
scalar("RS_P", 3)
scalar("RS_NG", 3)
dbl("rs_x", rx)
ints("rs_g", g)
dbl("rs_out", _C.r_rowsum(rx, g, 3))

# ---- optimize (the same objectives are in test_values.c) ----
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    o1 = _C.r_brent_fmin(-2.0, 3.0, lambda t: (t - 0.3) * (t - 0.3) + 0.1 * t, 1e-8)
    o2 = _C.r_brent_fmin(0.0, 1.0, lambda t: np.inf if t < 0.45 else (t - 0.6) * (t - 0.6), 1e-10)
dbl("opt_out", [o1, o2])

# ---- lowess ----
lx = np.sort(rng.uniform(0, 10, 25))
ly = np.sin(lx) + rng.normal(0, 0.3, 25)
lw = rng.uniform(0.2, 2, 25)
scalar("LO_N", 25)
dbl("lo_x", lx)
dbl("lo_y", ly)
dbl("lo_w", lw)
dbl("lo_out", _C.r_lowess(lx, ly, 2 / 3, 3, 0.01 * (lx[-1] - lx[0])))
fit, rob = _C.r_weighted_lowess(lx, ly, lw, 0.3, 4, 0.0)
dbl("wlo_fit", fit)
dbl("wlo_rob", rob)

# ---- QR ----
qx = rng.normal(0, 1, (8, 4))
qx[:, 2] = qx[:, 0] + qx[:, 1]          # rank deficient: pivoting
qy = rng.normal(0, 1, (8, 2))
scalar("QR_N", 8)
scalar("QR_P", 4)
dbl("qr_x", qx)
dbl("qr_y", qy)
r = _C.r_qr(qx, 1e-7)
dbl("qr_qr", r["qr"])
dbl("qr_qraux", r["qraux"])
ints("qr_pivot", r["pivot"])
scalar("QR_RANK", r["rank"])
dbl("qr_qty", _C.r_qr_qy(r["qr"], r["qraux"], r["rank"], qy, True))
dbl("qr_qy", _C.r_qr_qy(r["qr"], r["qraux"], r["rank"], qy, False))

br = np.triu(rng.normal(0, 1, (4, 4))) + 3 * np.eye(4)
bl = br.T.copy()
bb = rng.normal(0, 1, (5, 2))
dbl("bs_ru", br)
dbl("bs_rl", bl)
dbl("bs_b", bb)
dbl("bs_u", _C.r_backsolve(br, bb, 4, True, False))
dbl("bs_ut", _C.r_backsolve(br, bb, 4, True, True))
dbl("bs_l", _C.r_backsolve(bl, bb, 4, False, False))
dbl("bs_u3", _C.r_backsolve(br, bb, 3, True, False))

ma = rng.normal(0, 1, (5, 3))
mb = rng.normal(0, 1, (3, 4))
mv = rng.normal(0, 1, (3, 1))
mr = rng.normal(0, 1, (1, 3))
man = ma.copy()
man[2, 1] = np.nan
dbl("mp_a", ma)
dbl("mp_b", mb)
dbl("mp_v", mv)
dbl("mp_r", mr)
dbl("mp_an", man)
dbl("mp_ab", _C.r_matprod(ma, mb))
dbl("mp_av", _C.r_matprod(ma, mv))
dbl("mp_rb", _C.r_matprod(mr, mb))
dbl("mp_anb", _C.r_matprod(man, mb))

lx_ = rng.normal(0, 1, (10, 3))
ly_ = rng.normal(0, 1, 10)
lx4 = np.column_stack([lx_, lx_[:, 0] - lx_[:, 2]])
scalar("LS_N", 10)
dbl("ls_x", lx_)
dbl("ls_x4", lx4)
dbl("ls_y", ly_)
for nm_, xx in (("ls3", lx_), ("ls4", lx4)):
    z = _C.r_cdqrls(xx, ly_, 1e-7)
    for key in ("qr", "coefficients", "residuals", "effects", "qraux"):
        dbl(f"{nm_}_{key.split('.')[0]}", z[key])
    ints(f"{nm_}_pivot", z["pivot"])
    ints(f"{nm_}_rankpiv", [z["rank"], int(z["pivoted"])])

# ---- eigen, psort, axis ----
s = rng.normal(0, 1, (5, 5))
s = s + s.T
dbl("eig_x", s)
e = _C.r_la_rs(s)
dbl("eig_values", e["values"])
dbl("eig_vectors", e["vectors"])

ps = rng.normal(0, 1, 11)
dbl("ps_x", ps)
dbl("ps_out", _C.r_psort(ps, 4))

axes = [(0.0, 1.0, "r"), (-3.2, 17.9, "i"), (5.0, 5.0, "r"), (1e-3, 2e-3, "r"), (0.0, 0.0, "i"),
        (100.0, -3.0, "r"), (-1e300, 1e300, "r"), (np.inf, 2.0, "i"), (0.123, 0.1230000001, "r")]
scalar("AX_N", len(axes))
dbl("ax_in", [v for a, b, _ in axes for v in (a, b)])
lines.append("static const char ax_style[] = {" + ", ".join(f"'{c}'" for *_, c in axes) + "};")
ax_out, ax_len = [], []
for a, b, c in axes:
    t = _C.r_axis_ticks(a, b, c)
    ax_out += list(t["usr"]) + list(t["axp"]) + list(t["at"])
    ax_len.append(len(t["at"]))
dbl("ax_out", ax_out)
ints("ax_len", ax_len)

# ---- kernels ----
ntag, nlib = 30, 6
lib_true = rng.uniform(5e5, 2e6, nlib)
mu0 = rng.gamma(2.0, 50.0, ntag)
y = rng.poisson(np.outer(mu0, lib_true / 1e6)).astype(np.float64)
y[3, :] = 0                                     # an all-zero gene
lib = y.sum(axis=0)
disp = rng.uniform(0.02, 0.3, ntag)
design = np.column_stack([np.ones(nlib), np.repeat([0.0, 1.0], nlib // 2)])
scalar("K_NTAG", ntag)
scalar("K_NLIB", nlib)
dbl("k_y", y)
dbl("k_lib", lib)
dbl("k_disp", disp)
dbl("k_design", design)

dbl("k_cpm", _C.calculate_cpm_raw(y, (lib, ntag, nlib, True, False), 1))
dbl("k_cpmlog", _C.calculate_cpm_log(y, (lib, ntag, nlib, True, False), (np.array([0.25]), ntag, nlib, True, True), 1))

offs = (np.log(lib), ntag, nlib, True, False)
dsp = (disp, ntag, nlib, False, True)
wts = (np.array([1.0]), ntag, nlib, True, True)
fg = _C.fit_glm(y, offs, dsp, wts, design, 25, 1e-6, None, 2)
dbl("k_coef", fg["coefficients"])
dbl("k_mu", fg["fitted.values"])
dbl("k_dev", fg["deviance"])
ints("k_iter", fg["iter"])
ints("k_failed", fg["failed"])
scalar("K_METHOD", 0 if fg["method"] == "oneway" else 1)

s2 = fg["deviance"] / 4 + rng.uniform(0.1, 1.0, ntag)
dft = rng.uniform(8, 20, ntag)
lfcmat = fg["coefficients"][:, [1]] / np.log(2)
dbl("k_s2", s2)
dbl("k_dft", dft)
dbl("k_logfc", lfcmat)
for tag, lfc, ups in (("plain", 0.0, False), ("treat", 0.3, True)):
    ft = _C.glm_ftest(y, offs, dsp, wts, design, np.array([2], dtype=np.int32), fg["deviance"], s2, dft,
                      np.array([lfc]), lfcmat, ups, 1)
    dbl(f"k_F_{tag}", ft["F"])
    dbl(f"k_P_{tag}", ft["PValue"])

OUT.write_text("/* ref_values.h -- inputs and edger's results for test_values.c.\n"
               " * Generated by tools/make_reference.py from edger's _C (gcc build); do not edit. */\n"
               "#include <stdint.h>\n\n" + "\n".join(lines) + "\n")
print(f"wrote {OUT} ({len(lines)} entries)")
