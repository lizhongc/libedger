project('libedger', 'c', 'fortran',
  version : '0.1.0',
  license : 'GPL-2.0-or-later',
  meson_version : '>= 1.4.0',
  default_options : ['buildtype=plain', 'warning_level=0', 'b_ndebug=false'])

# libedger: edger's computational C/Fortran as one static C library (libedger.a + libedger.h).
# Layout: include/ (the public libedger.h only), src/ (all C, private headers, src/nmath/, src/fortran/).
# Vendored files and their compile groups are listed in VENDORED.sha256 (written by tools/vendor_sources.py).
# Compile flags reproduce the reference build (R 4.6.1, Debian 13):
#   R CMD config CFLAGS/FFLAGS for edgeR, limma and R's own nmath/appl/main code,
#   Debian lapack 3.12.1-6 FFLAGS (+ -frecursive, -O0 for dlamch.f and dlaruv.f) for BLAS/LAPACK.
# buildtype=plain keeps meson from adding its own -O/-g flags.
hardening = ['-g', '-fstack-protector-strong', '-fstack-clash-protection', '-fcf-protection']
r_cflags = ['-std=gnu23', '-O2', '-Wformat', '-Werror=format-security', '-Wdate-time', '-D_FORTIFY_SOURCE=2'] + hardening
r_fflags = ['-O2'] + hardening
lapack_fflags = ['-O2', '-frecursive'] + hardening
lapack_noopt_fflags = ['-O0', '-frecursive'] + hardening

# Linux, gcc or clang. gcc (the reference) accepts every flag above, so there the flags are unchanged;
# clang gets the ones it supports (gnu2x before clang 18).
cc = meson.get_compiler('c')
fc = meson.get_compiler('fortran')
# Only these flags vary between compilers; the others are kept as they are.
drop_c = []
foreach a : ['-std=gnu23', '-fstack-clash-protection', '-fcf-protection']
  if not cc.has_argument(a)
    drop_c += a
  endif
endforeach
drop_f = []
foreach a : ['-fstack-clash-protection', '-fcf-protection']
  if not fc.has_argument(a)
    drop_f += a
  endif
endforeach
flags = {'r_c' : r_cflags, 'r_f' : r_fflags, 'lapack_f' : lapack_fflags, 'lapack_noopt_f' : lapack_noopt_fflags}
kept = {}
foreach name, list : flags
  drop = name == 'r_c' ? drop_c : drop_f
  k = []
  foreach a : list
    if a not in drop
      k += a
    endif
  endforeach
  kept += {name : k}
endforeach
r_cflags = kept['r_c']
if '-std=gnu23' in drop_c
  r_cflags = ['-std=gnu2x'] + r_cflags
endif
r_fflags = kept['r_f']
lapack_fflags = kept['lapack_f']
lapack_noopt_fflags = kept['lapack_noopt_f']

# The platform part of R's configure results (see src/rapi.h): the size of long double.
# sinpi, cospi and tanpi always come from R's own src/nmath/cospi.c, never from the C library (glibc has
# them only from 2.41, macOS as __sinpi), so every platform runs the same code.
r_cflags += ['-DSIZEOF_LONG_DOUBLE=' + cc.sizeof('long double').to_string()]

openmp = dependency('openmp')
py = find_program('python3')
inc = include_directories('src')

group_files = {}
foreach g : ['r-core-c', 'pkg-c', 'r-f', 'lapack-f', 'lapack-f-noopt']
  group_files += {g : run_command(py, 'tools/meson_sources.py', g, check : true).stdout().strip().split('\n')}
endforeach

# R 4.6.1 nmath and src/main excerpts, compiled as inside libR
r_core = static_library('r_core', group_files['r-core-c'],
  include_directories : inc, c_args : r_cflags + ['-DHAVE_CONFIG_H'], pic : true)
# edgeR kernels and limma weighted lowess (package code: -DNDEBUG, OpenMP)
kernels = static_library('kernels', group_files['pkg-c'],
  include_directories : inc, c_args : r_cflags + ['-DNDEBUG'], dependencies : openmp, pic : true)
# edgeR lowess/spline and R's LINPACK QR (R FFLAGS)
r_fortran = static_library('r_fortran', group_files['r-f'], fortran_args : r_fflags, pic : true)
# Netlib BLAS/LAPACK 3.12.1 closure (Debian FFLAGS; dlamch.f and dlaruv.f at -O0)
lapack = static_library('lapack', group_files['lapack-f'], fortran_args : lapack_fflags, pic : true)
lapack_noopt = static_library('lapack_noopt', group_files['lapack-f-noopt'], fortran_args : lapack_noopt_fflags, pic : true)
# edger's R runtime shim
rshim = static_library('rshim', 'src/rshim.c', include_directories : inc, c_args : r_cflags, pic : true)
# R primitives (edger's rcompat.c without Python; built with rcompat's flags)
rprim = static_library('rprim', 'src/rprim.c', include_directories : inc, c_args : r_cflags + ['-DNDEBUG'], pic : true)

# All groups in one archive, then one relocatable object with only the libedger.h names global
# (tools/merge_archive.py), so the bundled R/BLAS/LAPACK names cannot clash with a caller's.
combined = static_library('edger_all', link_whole : [kernels, r_core, r_fortran, lapack, lapack_noopt, rshim, rprim])
libedger = custom_target('libedger',
  input : [combined, 'src/libedger.sym'],
  output : 'libedger.a',
  command : [py, files('tools/merge_archive.py'), find_program('ld'), find_program('objcopy'), find_program('ar'),
             '@INPUT0@', '@INPUT1@', '@OUTPUT@'],
  install : true,
  install_dir : get_option('libdir'))
install_headers('include/libedger.h')

omp_flag = '-fopenmp'
pc = configuration_data()
pc.set('prefix', get_option('prefix'))
pc.set('libdir', get_option('prefix') / get_option('libdir'))
pc.set('includedir', get_option('prefix') / get_option('includedir'))
pc.set('version', meson.project_version())
pc.set('omp', omp_flag)
configure_file(input : 'libedger.pc.in', output : 'libedger.pc', configuration : pc,
  install : true, install_dir : get_option('libdir') / 'pkgconfig')

libedger_link = [libedger]
libedger_args = ['-lgfortran', '-lm']
subdir('tests')
