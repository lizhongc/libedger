/* test_values.c -- libedger against edger, bitwise.
 *
 * Every call of tools/make_reference.py is repeated here through libedger.h
 * only, and each result is compared bit for bit with edger's (ref_values.h).
 * Prints one line per check that differs and a summary; exit status 1 if any
 * check differs.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "libedger.h"
#include "ref_values.h"

#define N(a) (sizeof(a) / sizeof((a)[0]))

static int nfail = 0, ncheck = 0;

/* doubles of a reference array, in a fresh buffer the caller may modify */
static double *D(const uint64_t *bits, size_t n)
{
    double *d = malloc((n ? n : 1) * sizeof(double));
    memcpy(d, bits, n * sizeof(double));
    return d;
}

static double *Z(size_t n)
{
    return calloc(n ? n : 1, sizeof(double));
}

static void cmp_d(const char *what, const double *got, const uint64_t *ref, size_t n)
{
    size_t bad = 0, first = 0;
    for (size_t i = 0; i < n; i++)
    {
        uint64_t g;
        memcpy(&g, got + i, sizeof g);
        if (g != ref[i] && bad++ == 0)
        {
            first = i;
        }
    }
    ncheck++;
    if (bad)
    {
        double r;
        memcpy(&r, ref + first, sizeof r);
        printf("DIFF %-22s %zu of %zu values; first [%zu] got %.17g want %.17g (rel %.3g)\n", what, bad, n, first,
               got[first], r, fabs(got[first] - r) / fabs(r));
        nfail++;
    }
}

static void cmp_i(const char *what, const int *got, const int *ref, size_t n)
{
    ncheck++;
    for (size_t i = 0; i < n; i++)
    {
        if (got[i] != ref[i])
        {
            printf("DIFF %-22s [%zu] got %d want %d\n", what, i, got[i], ref[i]);
            nfail++;
            return;
        }
    }
}

static void check(const char *what, int ok)
{
    ncheck++;
    if (!ok)
    {
        printf("FAIL %s\n", what);
        nfail++;
    }
}

static double obj1(double t, void *data)
{
    (void)data;
    return (t - 0.3) * (t - 0.3) + 0.1 * t;
}

static double obj2(double t, void *data)
{
    (void)data;
    return t < 0.45 ? INFINITY : (t - 0.6) * (t - 0.6);
}

/* kernel calls through rshim_run */
typedef struct
{
    cmx y, l, p, o, d, w, g, lt;
    double *out, *coef, *mu, *dev, *s2, *dft, *lfc, *F, *P;
    int *iter, *failed, method, coefidx, upshot, nthr, which;
} kargs;

static void krun(void *v)
{
    kargs *a = v;
    switch (a->which)
    {
    case 0:
        calc_cpm_raw(&a->y, &a->l, a->out, a->nthr);
        break;
    case 1:
        calc_cpm_log(&a->y, &a->l, &a->p, a->out, a->nthr);
        break;
    case 2:
        fit_glm_mat(&a->y, &a->o, &a->d, &a->w, &a->g, 25, 1e-6, NULL, a->coef, a->mu, a->dev, a->iter, a->failed,
                    &a->method, a->nthr);
        break;
    case 3:
        glm_ftest_mat(&a->y, &a->o, &a->d, &a->w, &a->g, &a->coefidx, 1, a->dev, a->s2, a->dft, a->lfc, &a->lt,
                      a->upshot, a->F, a->P, a->nthr);
        break;
    }
}

static void run(kargs *a, int which, const char *what)
{
    rshim_status st;
    a->which = which;
    int failed = rshim_run(krun, a, &st);
    check(what, failed == 0);
    if (failed)
    {
        printf("     error: %s\n", st.error);
    }
}

int main(void)
{
    rshim_init();

    /* ---- elementwise ---- */
    {
        double *x = D(ew_x, EW_N), *y = Z(EW_N);
        struct { const char *name; void (*f)(const double *, ptrdiff_t, double *); const uint64_t *ref; } fs[] = {
            {"log", edger_log, ew_log}, {"log2", edger_log2, ew_log2}, {"log10", edger_log10, ew_log10},
            {"exp", edger_exp, ew_exp}, {"log1p", edger_log1p, ew_log1p}, {"sqrt", edger_sqrt, ew_sqrt},
            {"lgamma", edger_lgamma, ew_lgamma}, {"trigamma", edger_trigamma, ew_trigamma}};
        for (size_t i = 0; i < N(fs); i++)
        {
            fs[i].f(x, EW_N, y);
            cmp_d(fs[i].name, y, fs[i].ref, EW_N);
        }
        free(x);
        free(y);

        double *px = D(pow_x, POW_N), *pe = D(pow_e, POW_N), *pz = Z(POW_N);
        edger_pow(px, pe, POW_N, pz);
        cmp_d("pow", pz, pow_z, POW_N);
        free(px);
        free(pe);
        free(pz);

        double *q = D(f_q, F_N), *d1 = D(f_d1, F_N), *d2 = D(f_d2, F_N), *out = Z(F_N);
        const uint64_t *pf_ref[2][2] = {{pf_00, pf_01}, {pf_10, pf_11}};
        const uint64_t *qf_in[2][2] = {{qf_in_00, qf_in_01}, {qf_in_10, qf_in_11}};
        const uint64_t *qf_ref[2][2] = {{qf_00, qf_01}, {qf_10, qf_11}};
        for (int lo = 0; lo < 2; lo++)
        {
            for (int lg = 0; lg < 2; lg++)
            {
                edger_pf(q, d1, d2, F_N, lo, lg, out);
                cmp_d("pf", out, pf_ref[lo][lg], F_N);
                double *p = D(qf_in[lo][lg], F_N);
                edger_qf(p, d1, d2, F_N, lo, lg, out);
                cmp_d("qf", out, qf_ref[lo][lg], F_N);
                free(p);
            }
        }
        free(q);
        free(d1);
        free(d2);
        free(out);
    }

    /* ---- parse_dbl ---- */
    {
        double out[PARSE_N];
        for (int i = 0; i < PARSE_N; i++)
        {
            out[i] = edger_parse_dbl(parse_in[i], (ptrdiff_t)strlen(parse_in[i]));
        }
        cmp_d("parse_dbl", out, parse_out, PARSE_N);
    }

    /* ---- reductions ---- */
    {
        double *v = D(sum_v, SUM_N), *vn = D(sum_vn, SUM_N), *cs = Z(SUM_N);
        double s[4] = {edger_sum(v, SUM_N, 0), edger_sum(vn, SUM_N, 1), edger_sum(vn, SUM_N, 0), edger_mean(v, SUM_N)};
        cmp_d("sum/mean", s, sum_out, 4);
        edger_cumsum(v, SUM_N, cs);
        cmp_d("cumsum", cs, cumsum_out, SUM_N);
        free(v);
        free(vn);
        free(cs);

        double *m = D(cs_x, CS_N * CS_P), *mn = D(cs_xn, CS_N * CS_P), *ans = Z(CS_N);
        const uint64_t *ref[4] = {cs_op0, cs_op1, cs_op2, cs_op3};
        for (int op = 0; op < 4; op++)
        {
            check("colsums status", edger_colsums(m, CS_N, CS_P, op, 0, ans) == 0);
            cmp_d("colsums", ans, ref[op], op <= 1 ? CS_P : CS_N);
        }
        edger_colsums(mn, CS_N, CS_P, 2, 1, ans);
        cmp_d("rowSums na.rm", ans, cs_op2_narm, CS_N);
        edger_colsums(mn, CS_N, CS_P, 3, 1, ans);
        cmp_d("rowMeans na.rm", ans, cs_op3_narm, CS_N);
        check("colsums bad op", edger_colsums(m, CS_N, CS_P, 4, 0, ans) == EDGER_EARG);
        free(m);
        free(mn);
        free(ans);

        double *rx = D(rs_x, RS_N * RS_P), *ro = Z(RS_NG * RS_P);
        edger_rowsum(rx, RS_N, RS_P, rs_g, RS_NG, ro);
        cmp_d("rowsum", ro, rs_out, RS_NG * RS_P);
        free(rx);
        free(ro);
    }

    /* ---- optimize ---- */
    {
        int nw1 = -1, nw2 = -1;
        double o[2] = {edger_optimize(-2.0, 3.0, obj1, NULL, 1e-8, &nw1), edger_optimize(0.0, 1.0, obj2, NULL, 1e-10, &nw2)};
        cmp_d("optimize", o, opt_out, 2);
        check("optimize nwarn", nw1 == 0 && nw2 > 0);
    }

    /* ---- lowess ---- */
    {
        double *x = D(lo_x, LO_N), *y = D(lo_y, LO_N), *w = D(lo_w, LO_N), *ys = Z(LO_N), *rob = Z(LO_N);
        check("lowess status", edger_lowess(x, y, LO_N, 2.0 / 3, 3, 0.01 * (x[LO_N - 1] - x[0]), ys) == 0);
        cmp_d("lowess", ys, lo_out, LO_N);
        edger_weighted_lowess(x, y, w, LO_N, 0.3, 4, 0.0, ys, rob);
        cmp_d("weighted_lowess fit", ys, wlo_fit, LO_N);
        cmp_d("weighted_lowess rob", rob, wlo_rob, LO_N);
        free(x);
        free(y);
        free(w);
        free(ys);
        free(rob);
    }

    /* ---- QR ---- */
    {
        double *x = D(qr_x, QR_N * QR_P), *qraux = Z(QR_P), *y = D(qr_y, QR_N * 2), *out = Z(QR_N * 2);
        int rank = -1, piv[QR_P];
        check("qr status", edger_qr(x, QR_N, QR_P, 1e-7, &rank, qraux, piv) == 0);
        cmp_d("qr qr", x, qr_qr, QR_N * QR_P);
        cmp_d("qr qraux", qraux, qr_qraux, QR_P);
        cmp_i("qr pivot", piv, qr_pivot, QR_P);
        check("qr rank", rank == QR_RANK);
        edger_qr_qy(x, QR_N, rank, qraux, y, 2, 1, out);
        cmp_d("qr.qty", out, qr_qty, QR_N * 2);
        edger_qr_qy(x, QR_N, rank, qraux, y, 2, 0, out);
        cmp_d("qr.qy", out, qr_qy, QR_N * 2);
        cmp_d("qr restored", x, qr_qr, QR_N * QR_P);
        free(x);
        free(qraux);
        free(y);
        free(out);

        double *ru = D(bs_ru, 16), *rl = D(bs_rl, 16), *b = D(bs_b, 10), *z = Z(8);
        check("backsolve", edger_backsolve(ru, 4, b, 5, 2, 4, 1, 0, z) == 0);
        cmp_d("backsolve upper", z, bs_u, 8);
        edger_backsolve(ru, 4, b, 5, 2, 4, 1, 1, z);
        cmp_d("backsolve upper t", z, bs_ut, 8);
        edger_backsolve(rl, 4, b, 5, 2, 4, 0, 0, z);
        cmp_d("backsolve lower", z, bs_l, 8);
        edger_backsolve(ru, 4, b, 5, 2, 3, 1, 0, z);
        cmp_d("backsolve k=3", z, bs_u3, 6);
        ru[2 * 5] = 0.0;   /* r[3, 3] = 0 */
        check("backsolve singular", edger_backsolve(ru, 4, b, 5, 2, 4, 1, 0, z) == 3);
        free(ru);
        free(rl);
        free(b);
        free(z);

        double *a = D(mp_a, 15), *bm = D(mp_b, 12), *v = D(mp_v, 3), *r = D(mp_r, 3), *an = D(mp_an, 15), *o = Z(20);
        check("matprod", edger_matprod(a, 5, 3, bm, 3, 4, o) == 0);
        cmp_d("matprod gemm", o, mp_ab, 20);
        edger_matprod(a, 5, 3, v, 3, 1, o);
        cmp_d("matprod gemv", o, mp_av, 5);
        edger_matprod(r, 1, 3, bm, 3, 4, o);
        cmp_d("matprod gemv t", o, mp_rb, 4);
        edger_matprod(an, 5, 3, bm, 3, 4, o);
        cmp_d("matprod NaN", o, mp_anb, 20);
        check("matprod non-conformable", edger_matprod(a, 5, 3, bm, 4, 3, o) == EDGER_EARG);
        free(a);
        free(bm);
        free(v);
        free(r);
        free(an);
        free(o);

        struct { const char *name; const uint64_t *x, *qr, *coef, *resid, *eff, *qraux; const int *piv, *rp; int p; } ls[] = {
            {"cdqrls p=3", ls_x, ls3_qr, ls3_coefficients, ls3_residuals, ls3_effects, ls3_qraux, ls3_pivot, ls3_rankpiv, 3},
            {"cdqrls p=4", ls_x4, ls4_qr, ls4_coefficients, ls4_residuals, ls4_effects, ls4_qraux, ls4_pivot, ls4_rankpiv, 4}};
        for (size_t i = 0; i < N(ls); i++)
        {
            int p = ls[i].p, rank, pivoted, ip[4];
            double *qr = D(ls[i].x, LS_N * p), *y = D(ls_y, LS_N), *coef = Z(p), *res = Z(LS_N), *eff = Z(LS_N), *qa = Z(p);
            check(ls[i].name, edger_cdqrls(qr, LS_N, p, y, 1e-7, coef, res, eff, &rank, ip, qa, &pivoted) == 0);
            cmp_d(ls[i].name, qr, ls[i].qr, LS_N * p);
            cmp_d(ls[i].name, coef, ls[i].coef, p);
            cmp_d(ls[i].name, res, ls[i].resid, LS_N);
            cmp_d(ls[i].name, eff, ls[i].eff, LS_N);
            cmp_d(ls[i].name, qa, ls[i].qraux, p);
            cmp_i(ls[i].name, ip, ls[i].piv, p);
            int rp[2] = {rank, pivoted};
            cmp_i(ls[i].name, rp, ls[i].rp, 2);
            free(qr);
            free(y);
            free(coef);
            free(res);
            free(eff);
            free(qa);
        }
    }

    /* ---- eigen, psort, axis ---- */
    {
        double *x = D(eig_x, 25), *val = Z(5), *vec = Z(25);
        check("la_rs", edger_la_rs(x, 5, val, vec) == 0);
        cmp_d("la_rs values", val, eig_values, 5);
        cmp_d("la_rs vectors", vec, eig_vectors, 25);
        free(x);
        free(val);
        free(vec);

        double *ps = D(ps_x, 11);
        check("psort", edger_psort(ps, 11, 4) == 0);
        cmp_d("psort", ps, ps_out, 11);
        check("psort bad k", edger_psort(ps, 11, 12) == EDGER_EARG);
        free(ps);

        double *in = D(ax_in, 2 * AX_N);
        size_t off = 0;
        for (int i = 0; i < AX_N; i++)
        {
            double usr[2], axp[3], at[64];
            int m0 = edger_axis_ticks(in[2 * i], in[2 * i + 1], ax_style[i], usr, axp, at, 0);
            int m = edger_axis_ticks(in[2 * i], in[2 * i + 1], ax_style[i], usr, axp, at, 64);
            check("axis_ticks count", m == ax_len[i] && m0 == m);
            double got[5 + 64];
            memcpy(got, usr, sizeof usr);
            memcpy(got + 2, axp, sizeof axp);
            memcpy(got + 5, at, (size_t)m * sizeof(double));
            cmp_d("axis_ticks", got, ax_out + off, 5 + (size_t)m);
            off += 5 + (size_t)ax_len[i];
        }
        check("axis_ticks bad style", edger_axis_ticks(0, 1, 'x', NULL, NULL, NULL, 0) == EDGER_EARG);
        free(in);
    }

    /* ---- kernels ---- */
    {
        const int nt = K_NTAG, nl = K_NLIB;
        double *y = D(k_y, nt * nl), *lib = D(k_lib, nl), *disp = D(k_disp, nt), *design = D(k_design, nl * 2);
        double prior = 0.25, one = 1.0, *loglib = Z(nl), *out = Z(nt * nl);
        for (int j = 0; j < nl; j++)
        {
            loglib[j] = log(lib[j]);
        }
        kargs a = {0};
        a.y = make_cmx(y, NULL, nt, nl, 0, 0);
        a.l = make_cmx(lib, NULL, nt, nl, 2, 0);
        a.p = make_cmx(&prior, NULL, nt, nl, 3, 0);
        a.nthr = 1;

        memcpy(out, y, (size_t)nt * nl * sizeof(double));   /* as R: ans <- duplicate(y) */
        a.out = out;
        run(&a, 0, "calc_cpm_raw");
        cmp_d("calc_cpm_raw", out, k_cpm, (size_t)nt * nl);
        memcpy(out, y, (size_t)nt * nl * sizeof(double));
        run(&a, 1, "calc_cpm_log");
        cmp_d("calc_cpm_log", out, k_cpmlog, (size_t)nt * nl);

        a.o = make_cmx(loglib, NULL, nt, nl, 2, 0);
        a.d = make_cmx(disp, NULL, nt, nl, 1, 0);
        a.w = make_cmx(&one, NULL, nt, nl, 3, 0);
        a.g = make_cmx(design, NULL, nl, 2, 0, 0);
        a.coef = Z(nt * 2);
        a.mu = Z(nt * nl);
        a.dev = Z(nt);
        a.iter = calloc(nt, sizeof(int));
        a.failed = calloc(nt, sizeof(int));
        a.nthr = 2;
        run(&a, 2, "fit_glm_mat");
        cmp_d("fit_glm coef", a.coef, k_coef, (size_t)nt * 2);
        cmp_d("fit_glm mu", a.mu, k_mu, (size_t)nt * nl);
        cmp_d("fit_glm dev", a.dev, k_dev, nt);
        cmp_i("fit_glm iter", a.iter, k_iter, nt);
        cmp_i("fit_glm failed", a.failed, k_failed, nt);
        check("fit_glm method", a.method == K_METHOD);

        double *lfcm = D(k_logfc, nt), lfc;
        a.s2 = D(k_s2, nt);
        a.dft = D(k_dft, nt);
        a.lt = make_cmx(lfcm, NULL, nt, 1, 0, 0);
        a.lfc = &lfc;
        a.coefidx = 2;
        a.F = Z(nt);
        a.P = Z(nt);
        a.nthr = 1;
        lfc = 0.0;
        a.upshot = 0;
        run(&a, 3, "glm_ftest_mat");
        cmp_d("glm_ftest F", a.F, k_F_plain, nt);
        cmp_d("glm_ftest P", a.P, k_P_plain, nt);
        lfc = 0.3;
        a.upshot = 1;
        run(&a, 3, "glm_ftest_mat treat");
        cmp_d("glm_ftest treat F", a.F, k_F_treat, nt);
        cmp_d("glm_ftest treat P", a.P, k_P_treat, nt);
    }

    printf("%d checks, %d differ\n", ncheck, nfail);
    return nfail != 0;
}
