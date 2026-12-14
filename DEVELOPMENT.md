# libedger development

## Origin

libedger is where edger's computational code lives and changes (edgeR 5.0.0, limma 4.0.0, R 4.6.1, Netlib LAPACK 3.12.1).
edger (Pyedge project, `edger/`) copies libedger's `src/`, `include/`, `VENDORED.sha256` and `tools/meson_sources.py` into its `csrc/libedger/` with its `tools/sync_libedger.py`, and compiles them with its own `meson.build`.
libedger started on 2026-12-10 as a copy of that code from edger; on 2026-12-11 the direction was reversed and the vendoring tool moved here.
Written for libedger: `src/rprim.c`, `src/rprim.h`, `include/libedger.h`, `tests/`, and `tools/make_header.py`, `merge_archive.py` and `make_reference.py`.

## Changing the code

1. Vendored files: `python3 tools/vendor_sources.py --workdir <scratch>`.
   It reads the upstream R, LAPACK, edgeR and limma sources from the Pyedge project and needs R 4.6.1's headers in `/usr/share/R/include`.
2. R primitives: edit `src/rprim.c` and `src/rprim.h`, then run `python3 tools/make_header.py`.
3. Run the tests of both builds.
4. Copy the change to edger: in the Pyedge project, run `python edger/tools/sync_libedger.py`, then edger's tests.

Flags and compile groups are in three files: `meson.build`, `CMakeLists.txt` and edger's `meson.build`.
Change all three together.

## Layout

```
include/      libedger.h, the public header (generated); the only installed header
src/          edgeR/limma C, R excerpts (*.c, *.inc), rshim.c (R's error/warning runtime), rprim.c
              private headers: rapi.h rmath.h nmath.h linalg.h helper.h edger.h rprim.h
              libedger.sym: the public names (generated with libedger.h)
  nmath/      R's math library
  fortran/    lowess.f, spline.f, linpack/, blas/, lapack/
tools/        vendor_sources.py  writes the vendored files of src/ and VENDORED.sha256 from upstream
              meson_sources.py   files of one compile group (from VENDORED.sha256; meson only)
              make_header.py     writes include/libedger.h and src/libedger.sym; --check; --symbols
              merge_archive.py   builds libedger.a with only the public names global (meson only)
              make_reference.py  writes tests/ref_values.h from edger's _C
              templates/         libedger.h.in; rapi_config.h.in and edger.h.in (for vendor_sources.py)
tests/        the tests (below), for both builds
meson.build, tests/meson.build           the meson build
CMakeLists.txt, tests/CMakeLists.txt     the CMake build
VENDORED.sha256                          every vendored file with its origin and checksums
README.md, NOTICE.md, CITATION.cff, LICENSE, LICENSE-LAPACK, libedger.pc.in
```

## Two builds

`meson.build` and `CMakeLists.txt` do the same things, group for group: the same compile groups from `VENDORED.sha256` (CMake parses the manifest itself), the same flags and compiler checks, the same merge step, the same install files and tests.
CMake adds `-D_FILE_OFFSET_BITS=64` and `-fPIC` explicitly, because meson adds them to every compile by itself.
A change to flags, groups or tests must be made in both files (flags and groups also in edger's `meson.build`, see Changing the code).
To check that they still agree, compare `compile_commands.json` of the two builds (`-DCMAKE_EXPORT_COMPILE_COMMANDS=ON` for CMake) and the disassembly of their objects.

## Compile groups and flags

The flags reproduce the reference build (R 4.6.1 on Debian 13) and must stay as they are:

| Group | Files | Flags |
|---|---|---|
| r_core | R nmath and src/main excerpts | R CFLAGS + `-DHAVE_CONFIG_H` |
| kernels | edgeR and limma C | R CFLAGS + `-DNDEBUG` + OpenMP |
| r_fortran | lowess.f, spline.f, LINPACK | R FFLAGS |
| lapack | BLAS/LAPACK | Debian LAPACK FFLAGS + `-frecursive` |
| lapack_noopt | dlamch.f, dlaruv.f | as lapack, at `-O0` |
| rshim | rshim.c | R CFLAGS |
| rprim | rprim.c | R CFLAGS + `-DNDEBUG` (as edger's rcompat.c) |

R CFLAGS and R FFLAGS are `R CMD config CFLAGS` and `FFLAGS` of the reference R; the exact lists are at the top of `meson.build` and `CMakeLists.txt`.

With clang, both builds drop any flag the compiler lacks, and fall back from `-std=gnu23` to `-std=gnu2x`.
clang 19 accepts all of them, so none is dropped.

## libedger.a

All group objects are linked into one relocatable object (`ld -r`).
Only the names in `src/libedger.sym` stay global (`objcopy --keep-global-symbols`), and that object is archived as `libedger.a`.
meson combines the groups into `libedger_all.a` first and runs `tools/merge_archive.py`; CMake runs `ld`, `objcopy` and `ar` directly.
binutils does this for both gcc and clang objects.

## libedger.h

Run `python3 tools/make_header.py` after changing `src/rprim.h`, `tools/templates/libedger.h.in` or the lists of kernels in `make_header.py`.
Every declaration is copied verbatim from the internal headers.
The script also writes `src/libedger.sym`.
The `header up to date` test fails if either file is stale.

## rprim.c

`src/rprim.c` implements the R primitives (`edger_*`) with pointers, sizes and caller-provided buffers.
Its loops are those of edger's former `rcompat.c`, unchanged (statement order, `LDOUBLE` accumulators); `npy_intp` became `ptrdiff_t` (the same type).
Since edger 0.1.1, edger's `rcompat.c` only converts Python objects and calls these functions.
Added in libedger: allocation checks, the argument checks that rcompat made in Python (`op`, `k`, style, conformability), and zeroing of output buffers that rcompat allocated zeroed.
As in edger, these functions do not run inside `rshim_run` (decision of 2026-12-10); their preconditions are in `rprim.h`.

## Tests (`meson test -C build` or `ctest --test-dir build`)

| Test | Checks |
|---|---|
| header up to date | `include/libedger.h` matches `make_header.py` |
| vendored files unchanged | every file in `VENDORED.sha256` is byte-identical to its entry |
| header alone | `libedger.h` compiles alone with `-std=c99 -Wall -Wextra -pedantic -Werror` and links |
| symbols | the global symbols of `libedger.a` are exactly the 49 public names; no Python symbols |
| link isolation | a program with its own `Rf_error` and the system `libblas` links; its `dgemm_` comes from libblas, libedger uses its own |
| values vs edger | 116 checks of every R primitive and 4 kernels (cpm, log-cpm, fit_glm, glm_ftest plain and TREAT/UPSHOT), bitwise against edger |

The reference values in `tests/ref_values.h` were made on 2026-12-10 from edger's `_C` built with gcc, while edger still had its own copy of the code, so they are an independent check.
Since 0.1.1, edger's `_C` is built from libedger's code, so regenerating from it would test libedger against itself.
Regenerate only from an edger build older than 0.1.1 (for example the 0.1.0 release):

```sh
meson setup ~/.cache/libedger/edger-ref <edger 0.1.0 source> && ninja -C ~/.cache/libedger/edger-ref
python tools/make_reference.py ~/.cache/libedger/edger-ref      # needs numpy
```

## Verification (Debian 13, gcc 14.2.0, clang 19.1.7, gfortran 14.2.0, binutils 2.44, meson 1.12.1, CMake 3.31.6)

Last run 2026-12-11, after the move to `src/` and the addition of the CMake build:

| Build | Warnings | Tests | Value checks bitwise equal to edger | Objects identical to edger's gcc build |
|---|---|---|---|---|
| meson, gcc | 0 | 6 of 6 | 116 of 116 | 162 of 162 |
| meson, clang | 0 (no flag dropped) | 6 of 6 | 116 of 116 | not compared (other compiler) |
| CMake, gcc | 0 | 6 of 6 | 116 of 116 | 162 of 162 |
| CMake, clang | 0 (no flag dropped) | 6 of 6 | 116 of 116 | not compared (other compiler) |

The clang builds use libomp as the OpenMP runtime.
An installed libedger (meson and CMake) builds a program through `pkg-config libedger`.
