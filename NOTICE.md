# Notices

libedger is distributed under the GNU General Public License, version 2 or (at your option) any later version, the licence of edgeR and limma.
The text is in `LICENSE`.

libedger contains code from the projects below.
Their code is copied verbatim: whole files (in C files only `#include` lines are rewritten), excerpts of line ranges, and headers assembled from verbatim blocks.
`VENDORED.sha256` lists every vendored file with its origin and checksums.
The components below remain the property of their copyright holders and are included under their licences.

| Component | Where in libedger | Licence | Copyright holders |
|---|---|---|---|
| edgeR 5.0.0 (Bioconductor 3.24): C kernels, `lowess.f`, `spline.f`, `locfit_lite.c` | `src/`, `src/fortran/` | GPL (>= 2) | the edgeR authors: Yunshun Chen, Lizhong Chen, Aaron TL Lun, Davis J McCarthy, Pedro Baldoni, Matthew E Ritchie, Belinda Phipson, Yifang Hu, Xiaobei Zhou, Mark D Robinson, Gordon K Smyth |
| limma 4.0.0 (Bioconductor 3.24): `weighted_lowess.c` | `src/` | GPL (>= 2) | the limma authors (Gordon K Smyth et al.) |
| R 4.6.1: nmath (math library), excerpts of `src/main` (arithmetic, sorting, `pretty`), stats `lowess`, LINPACK QR routines, and header blocks | `src/`, `src/nmath/`, `src/fortran/linpack/` | GPL (>= 2) | The R Core Team; The R Foundation; Ross Ihaka; Robert Gentleman; Morten Welinder |
| Netlib BLAS and LAPACK 3.12.1 (the routines used) | `src/fortran/blas/`, `src/fortran/lapack/` | modified BSD (`LICENSE-LAPACK`) | The University of Tennessee and The University of Tennessee Research Foundation; The University of California Berkeley; The University of Colorado Denver |

libedger's own C files are `src/rshim.c` (from edger), `src/rprim.c` and `src/rprim.h`.
`src/rprim.c` holds loops transcribed from the R 4.6.1 sources named in its comments.
They are distributed under GPL (>= 2).
