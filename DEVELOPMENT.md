# libedger development

## Origin

libedger started as a copy of the computational code of edger (Pyedge project, `edger/`, edgeR 5.0.0, limma 4.0.0, R 4.6.1, Netlib LAPACK 3.12.1), taken on 2026-12-10.
Since 2026-12-11 the direction is the reverse: libedger is where that code lives and changes, and edger copies libedger's `src/`, `include/`, `VENDORED.sha256` and `tools/meson_sources.py` into its `csrc/libedger/` (edger's `tools/sync_libedger.py`) and compiles them with its own meson.build.
The vendoring tool moved here from edger on the same day.

Copied unchanged: edger's `c/` (without `py_exports.c` and `rcompat.c`), `fortran/`, `include/` (the six internal headers), `VENDORED.sha256`, `LICENSE`, `LICENSE-LAPACK`, `tools/meson_sources.py`, and the flag logic of `meson.build`.
New: `src/rprim.c`, `src/rprim.h`, `include/libedger.h`, the tools below and `tests/`.
On 2026-12-11 the files moved to the usual C library layout: edger's `c/`, `fortran/` and internal headers are all under `src/`; `include/` holds only the public header.
The bytes are unchanged; `VENDORED.sha256` lists the new paths.

## Layout

```
include/      libedger.h, the public header (generated); the only installed header
src/          edgeR/limma C, R excerpts (*.c, *.inc), rshim.c (R's error/warning runtime), rprim.c (new)
              private headers: rapi.h rmath.h nmath.h linalg.h helper.h edger.h rprim.h
  nmath/      R's math library
  fortran/    lowess.f, spline.f, linpack/, blas/, lapack/
  libedger.sym  the public names (generated with libedger.h)
tools/        vendor_sources.py  writes the vendored files of src/ and VENDORED.sha256 from upstream
              meson_sources.py   files of one compile group (from VENDORED.sha256; meson only)
              make_header.py     writes include/libedger.h and src/libedger.sym; --check; --symbols
              merge_archive.py   builds libedger.a with only the public names global (meson only)
              make_reference.py  writes tests/ref_values.h from edger's _C
              templates/         libedger.h.in; rapi_config.h.in and edger.h.in (for vendor_sources.py)
tests/        the tests (below), for both builds
meson.build, tests/meson.build           the meson build
CMakeLists.txt, tests/CMakeLists.txt     the CMake build
```

## Two builds

`meson.build` and `CMakeLists.txt` do the same things, group for group: the same compile groups from `VENDORED.sha256` (CMake parses the manifest itself), the same flags and compiler checks, the same merge step, the same install files and tests.
CMake adds `-D_FILE_OFFSET_BITS=64` and `-fPIC` explicitly, because meson adds them to every compile by itself.
A change to flags, groups or tests must be made in both files.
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

With clang, `meson.build` drops any flag the compiler lacks and falls back from `-std=gnu23` to `gnu2x`.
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

The functions of edger's `rcompat.c` with the Python I/O replaced by pointers, sizes and caller-provided buffers.
The loops are unchanged (statement order, `LDOUBLE` accumulators), and `npy_intp` became `ptrdiff_t` (the same type).
Added only: allocation checks, argument checks that rcompat made through Python (`op`, `k`, style, conformability), and zeroing of output buffers that rcompat allocated zeroed.
Errors are not run through `rshim_run`, as in edger (decision of 2026-12-10); the preconditions are in `rprim.h`.

## Tests (`meson test -C build` or `ctest --test-dir build`)

| Test | Checks |
|---|---|
| header up to date | `include/libedger.h` matches `make_header.py` |
| vendored files unchanged | every file in `VENDORED.sha256` is byte-identical to its entry |
| header alone | `libedger.h` compiles alone with `-std=c99 -Wall -Wextra -pedantic -Werror` and links |
| symbols | the global symbols of `libedger.a` are exactly the 49 public names; no Python symbols |
| link isolation | a program with its own `Rf_error` and the system `libblas` links; its `dgemm_` comes from libblas, libedger uses its own |
| values vs edger | 116 checks of every R primitive and 4 kernels (cpm, log-cpm, fit_glm, glm_ftest plain and TREAT/UPSHOT), bitwise against edger |

The reference values in `tests/ref_values.h` come from edger's `_C` built with gcc.
To regenerate them, build edger out of tree and run:

```sh
meson setup ~/.cache/libedger/edger-ref <Pyedge>/edger && ninja -C ~/.cache/libedger/edger-ref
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
