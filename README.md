# libedger

libedger is a static C library that holds the numerical code of edgeR's differential analysis pipelines.
It contains the C kernels of edgeR 5.0.0 and limma 4.0.0, and the parts of R 4.6.1 and Netlib BLAS/LAPACK 3.12.1 that those kernels and edgeR's R code rely on.
A program calls it through one header, `libedger.h`.
Its results are bitwise those of edgeR.

## Used by edger

[edger](https://pypi.org/project/edger-official/) is the official Python port of edgeR (installed as `edger-official`, imported as `edger`).
Since version 0.1.1, edger compiles libedger's code into its extension module.
edger's own C code only converts Python objects to C buffers and back.
It calls the edgeR kernels through `rshim_run` and R's arithmetic through the `edger_*` functions.
So every number that edger computes comes from libedger.
Another language with a C interface (C++, Rust, Julia, ...) can use libedger in the same way.

libedger's own builds run on Linux.
edger compiles the same code on Linux and macOS.

## What is in the library

libedger has three layers.

| Layer | What it does | Public names |
|---|---|---|
| edgeR/limma kernels | The C code that edgeR's R functions call: counts per million, negative binomial and binomial GLM fits, quasi-likelihood F-tests, quasi-dispersion priors, sample weights, Cox-Reid common dispersion, locfit trends, diffSplice fits | 19, such as `fit_glm_mat`, `glm_ftest_mat`, `calc_cpm_raw` |
| R primitives | R's own arithmetic, used by edgeR's R code between the kernel calls: sums and means in long double, R's wrappers of `log`, `exp`, `sqrt`, `^`, `pf`/`qf`, `%*%`, `qr`, `backsolve`, symmetric `eigen`, `lowess`, `optimize`, axis ticks, and readr's number parser | 28, all named `edger_*` |
| Runtime | R's math library (nmath), excerpts of R's `src/main`, LINPACK QR, the BLAS/LAPACK routines that are used, and rshim, which replaces R's error and warning handling | `rshim_init`, `rshim_run` (the rest is hidden) |

The R primitives are there because matching R bit for bit needs R's arithmetic, not the host language's.
For example, R's `sum()` adds in long double, so its result can differ in the last bits from a plain double sum such as NumPy's.
A port that reproduces edgeR's R code calls `edger_sum` wherever R calls `sum()`.

## How the results stay R's

- **Verbatim code.** The kernels, R code and BLAS/LAPACK routines are upstream files, copied unchanged.
  In C files only `#include` lines are rewritten.
  `VENDORED.sha256` records each file's origin and checksums, and a test checks every file against it.
  `tools/vendor_sources.py` writes these files from the upstream sources.
- **Reference flags.** The code is compiled with the flags of the reference build: R 4.6.1's flags (on Debian 13) for edgeR, limma and R's code, and Debian's LAPACK flags for BLAS/LAPACK.
  With gcc, the object code is identical to edger's.
- **Checked values.** A test compares 116 results (every R primitive and four kernels) bit for bit with edger.
- **Hidden internals.** Only the names in `libedger.h` are global in `libedger.a` (see Linking).

## Build and install

With CMake (>= 3.20):

```sh
cmake -S . -B build                   # CC=clang cmake -S . -B build for clang
cmake --build build -j
ctest --test-dir build
cmake --install build                 # libedger.a, libedger.h, pkgconfig/libedger.pc
```

or with meson (>= 1.4) and ninja:

```sh
meson setup build                     # CC=clang meson setup build for clang
ninja -C build
meson test -C build
meson install -C build
```

Both builds use the same flags and give the same object code.
Either needs a C compiler, gfortran, OpenMP and binutils (`ld`, `objcopy`, `ar`).
The CMake build does not need Python; the meson build runs two small Python scripts in `tools/`.
Programs that link libedger need neither.
The tests also need the system BLAS (`libblas`); with CMake, three of the six tests run only if Python 3 is found.

The flags are fixed by the build (they reproduce edgeR's reference build): CMake ignores `CMAKE_BUILD_TYPE`, and meson uses `buildtype=plain`.

A CMake project can also build libedger as part of itself: `add_subdirectory(libedger)` and link the target `libedger::edger`.

## Linking

```sh
cc prog.c $(pkg-config --cflags --libs libedger)
# or: cc prog.c -I<prefix>/include -L<libdir> -ledger -lgfortran -lm -fopenmp
```

Build the program with the same compiler family as libedger: gcc uses the OpenMP runtime libgomp, clang uses libomp.

Only the names in `libedger.h` are global in `libedger.a`.
The bundled R, BLAS and LAPACK symbols (`dgemm_`, `Rf_error`, ...) are local, so a program can link its own BLAS or LAPACK next to libedger.

## API (`libedger.h`)

- `rshim_init()`: call once before anything else (sets R's NA, NaN and Inf).
- edgeR kernels (19 functions, prototypes as in edgeR's `src/edgeR.h`): they take edgeR's `cmx` matrix views over caller-owned buffers, built with `make_cmx`.
  Run each one through `rshim_run(fn, arg, &status)`: if the kernel calls R's `error()`, it returns 1 with the message in `status.error`; warnings are collected in `status.warn`.
- R primitives (`edger_*`, 28 functions): plain calls with pointers and sizes, results in caller-provided buffers.
  Each declaration states its rules and preconditions.
  As in edger they do not run inside `rshim_run`: inputs that make LAPACK or BLAS report an argument error (for example `edger_la_rs` with `n = 0`, or `edger_backsolve` with `k` larger than the matrix) abort the process.

Matrices are column-major throughout.

An R primitive is a plain call:

```c
#include <stdio.h>
#include "libedger.h"

int main(void)
{
    double x[4] = {1, 2, 3, 4}, s;
    rshim_init();
    s = edger_sum(x, 4, 0);            /* R sum(x), long-double accumulation */
    printf("%g\n", s);
    return 0;
}
```

A kernel runs through `rshim_run`.
This computes edgeR's `cpm(counts, lib.size)` for 2 genes and 2 samples:

```c
#include <stdio.h>
#include <string.h>
#include "libedger.h"

typedef struct { cmx counts, lib; double *cpm; } cpm_args;

static void cpm_call(void *v)
{
    cpm_args *a = v;
    calc_cpm_raw(&a->counts, &a->lib, a->cpm, 1);       /* 1 OpenMP thread */
}

int main(void)
{
    double counts[4] = {10, 30, 20, 60};                /* genes x samples, column-major */
    double lib[2] = {1e5, 2e5}, cpm[4];
    rshim_status st;
    cpm_args a;
    rshim_init();
    a.counts = make_cmx(counts, NULL, 2, 2, 0, 0);      /* type 0: the full matrix */
    a.lib = make_cmx(lib, NULL, 2, 2, 2, 0);            /* type 2: one row, the same for every gene */
    a.cpm = cpm;
    memcpy(cpm, counts, sizeof counts);                 /* the kernel scales cpm in place */
    if (rshim_run(cpm_call, &a, &st))
    {
        fprintf(stderr, "edgeR error: %s\n", st.error);
        return 1;
    }
    printf("%g %g %g %g\n", cpm[0], cpm[1], cpm[2], cpm[3]);   /* 100 300 100 300 */
    return 0;
}
```

## Citation

If you use libedger, please cite the edgeR v4 paper:

Chen Y, Chen L, Lun ATL, Baldoni PL, Smyth GK (2025). edgeR v4: powerful differential analysis of sequencing data with expanded functionality and improved support for small counts and larger datasets. *Nucleic Acids Research* 53(2), gkaf018. https://doi.org/10.1093/nar/gkaf018

## Licence

GPL (>= 2), the licence of edgeR and limma (`LICENSE`).
BLAS and LAPACK are under the modified BSD licence (`LICENSE-LAPACK`).
`NOTICE.md` lists every component and its copyright holders.
