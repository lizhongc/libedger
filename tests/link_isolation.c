/* link_isolation.c -- libedger's bundled R/BLAS/LAPACK names stay internal.
 *
 * This program defines its own Rf_error and links the system BLAS (-lblas).
 * If libedger.a exported either name, the link would fail (duplicate Rf_error)
 * or bind silently to libedger's copy (dgemm_). Checks: the program's dgemm_
 * comes from the system libblas, and libedger still uses its own (a
 * correct edger_matprod while this program's names are in scope).
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include "libedger.h"

void dgemm_(const char *, const char *, const int *, const int *, const int *, const double *, const double *,
            const int *, const double *, const int *, const double *, double *, const int *, size_t, size_t);

int rf_error_calls = 0;
void Rf_error(const char *fmt, ...)
{
    (void)fmt;
    rf_error_calls++;
}

int main(void)
{
    double a[4] = {1, 2, 3, 4}, b[4] = {5, 6, 7, 8}, c[4] = {0}, z[4];
    double one = 1.0, zero = 0.0;
    int n = 2, fail = 0;
    rshim_init();

    Dl_info info;
    if (!dladdr((void *)dgemm_, &info) || info.dli_fname == NULL || strstr(info.dli_fname, "libblas") == NULL)
    {
        printf("FAIL dgemm_ does not come from the system libblas (%s)\n", info.dli_fname ? info.dli_fname : "?");
        fail = 1;
    }
    dgemm_("N", "N", &n, &n, &n, &one, a, &n, b, &n, &zero, c, &n, 1, 1);
    edger_matprod(a, 2, 2, b, 2, 2, z);
    /* [1 3; 2 4] %*% [5 7; 6 8] = [23 31; 34 46] */
    double want[4] = {23, 34, 31, 46};
    if (memcmp(c, want, sizeof want) || memcmp(z, want, sizeof want))
    {
        printf("FAIL products differ\n");
        fail = 1;
    }
    if (rf_error_calls)
    {
        printf("FAIL libedger called the program's Rf_error\n");
        fail = 1;
    }
    if (!fail)
    {
        printf("dgemm_ from %s; libedger's own copies used\n", info.dli_fname);
    }
    return fail;
}
