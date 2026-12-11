# libedger: edger's computational C/Fortran as one static C library (libedger.a + libedger.h).
# The CMake build mirrors meson.build: the same compile groups, flags and merge step, so both give the
# same object code. Layout: include/ (the public libedger.h only), src/ (all C, private headers,
# src/nmath/, src/fortran/). Compile groups come from VENDORED.sha256. Flags reproduce the reference build
# (R 4.6.1, Debian 13): R CMD config CFLAGS/FFLAGS for edgeR, limma and R's own code, Debian lapack
# 3.12.1-6 FFLAGS (+ -frecursive, -O0 for dlamch.f and dlaruv.f) for BLAS/LAPACK.
cmake_minimum_required(VERSION 3.20)
project(libedger VERSION 0.1.0 LANGUAGES C Fortran)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
  message(FATAL_ERROR "libedger builds on Linux only")
endif()

# No build-type flags: every flag is set below (as meson's buildtype=plain).
set(CMAKE_BUILD_TYPE "" CACHE STRING "" FORCE)
include(CheckCCompilerFlag)
include(CheckFortranCompilerFlag)
include(CheckTypeSize)
include(GNUInstallDirs)

set(hardening -g -fstack-protector-strong -fstack-clash-protection -fcf-protection)
set(r_cflags -std=gnu23 -O2 -Wformat -Werror=format-security -Wdate-time -D_FORTIFY_SOURCE=2 ${hardening})
set(r_fflags -O2 ${hardening})
set(lapack_fflags -O2 -frecursive ${hardening})
set(lapack_noopt_fflags -O0 -frecursive ${hardening})

# Linux, gcc or clang. gcc (the reference) accepts every flag above, so there the flags are unchanged;
# clang gets the ones it supports (gnu2x before clang 18).
set(drop_c "")
foreach(a -std=gnu23 -fstack-clash-protection -fcf-protection)
  string(MAKE_C_IDENTIFIER "c${a}" var)
  check_c_compiler_flag(${a} ${var})
  if(NOT ${var})
    list(APPEND drop_c ${a})
  endif()
endforeach()
set(drop_f "")
foreach(a -fstack-clash-protection -fcf-protection)
  string(MAKE_C_IDENTIFIER "f${a}" var)
  check_fortran_compiler_flag(${a} ${var})
  if(NOT ${var})
    list(APPEND drop_f ${a})
  endif()
endforeach()
foreach(a IN LISTS drop_c)
  list(REMOVE_ITEM r_cflags ${a})
endforeach()
if("-std=gnu23" IN_LIST drop_c)
  list(PREPEND r_cflags -std=gnu2x)
endif()
foreach(a IN LISTS drop_f)
  list(REMOVE_ITEM r_fflags ${a})
  list(REMOVE_ITEM lapack_fflags ${a})
  list(REMOVE_ITEM lapack_noopt_fflags ${a})
endforeach()

# The platform part of R's configure results (see src/rapi.h): the size of long double.
check_type_size("long double" SIZEOF_LONG_DOUBLE LANGUAGE C)
list(APPEND r_cflags -DSIZEOF_LONG_DOUBLE=${SIZEOF_LONG_DOUBLE})

find_package(OpenMP REQUIRED COMPONENTS C)

# Files of each compile group, from VENDORED.sha256 (path, kind, group, ...)
file(STRINGS VENDORED.sha256 manifest)
foreach(line IN LISTS manifest)
  if(line MATCHES "^#")
    continue()
  endif()
  string(REPLACE "\t" ";" f "${line}")
  list(GET f 0 path)
  list(GET f 1 kind)
  list(GET f 2 group)
  if(NOT kind STREQUAL "block")
    string(REPLACE "-" "_" group "${group}")
    list(APPEND files_${group} ${path})
  endif()
endforeach()

# meson adds -D_FILE_OFFSET_BITS=64 and -fPIC to every compile; so does this build (-fPIC through
# POSITION_INDEPENDENT_CODE below), to get the same object code
set(common -D_FILE_OFFSET_BITS=64)
function(edger_group name)
  cmake_parse_arguments(G "" "" "SOURCES;OPTIONS" ${ARGN})
  add_library(${name} OBJECT ${G_SOURCES})
  set_target_properties(${name} PROPERTIES POSITION_INDEPENDENT_CODE ON
    Fortran_MODULE_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}/mod_${name})
  target_include_directories(${name} PRIVATE src)
  target_compile_options(${name} PRIVATE ${common} ${G_OPTIONS})
endfunction()

# R 4.6.1 nmath and src/main excerpts, compiled as inside libR
edger_group(r_core SOURCES ${files_r_core_c} OPTIONS ${r_cflags} -DHAVE_CONFIG_H)
# edgeR kernels and limma weighted lowess (package code: -DNDEBUG, OpenMP)
edger_group(kernels SOURCES ${files_pkg_c} OPTIONS ${r_cflags} -DNDEBUG)
target_link_libraries(kernels PRIVATE OpenMP::OpenMP_C)
# edgeR lowess/spline and R's LINPACK QR (R FFLAGS)
edger_group(r_fortran SOURCES ${files_r_f} OPTIONS ${r_fflags})
# Netlib BLAS/LAPACK 3.12.1 closure (Debian FFLAGS; dlamch.f and dlaruv.f at -O0)
edger_group(lapack SOURCES ${files_lapack_f} OPTIONS ${lapack_fflags})
edger_group(lapack_noopt SOURCES ${files_lapack_f_noopt} OPTIONS ${lapack_noopt_fflags})
# edger's R runtime shim
edger_group(rshim SOURCES src/rshim.c OPTIONS ${r_cflags})
# R primitives (edger's rcompat.c without Python; built with rcompat's flags)
edger_group(rprim SOURCES src/rprim.c OPTIONS ${r_cflags} -DNDEBUG)

# All groups in one relocatable object with only the libedger.h names global (src/libedger.sym), so the
# bundled R/BLAS/LAPACK names cannot clash with a caller's; then archived as libedger.a.
set(groups kernels r_core r_fortran lapack lapack_noopt rshim rprim)
set(objs "")
foreach(g IN LISTS groups)
  list(APPEND objs $<TARGET_OBJECTS:${g}>)
endforeach()
find_program(LD_PROGRAM ld REQUIRED)
set(sym ${CMAKE_CURRENT_SOURCE_DIR}/src/libedger.sym)
set(archive ${CMAKE_CURRENT_BINARY_DIR}/libedger.a)
add_custom_command(OUTPUT ${archive}
  COMMAND ${LD_PROGRAM} -r -o libedger.o ${objs}
  COMMAND ${CMAKE_OBJCOPY} --keep-global-symbols=${sym} libedger.o
  COMMAND ${CMAKE_COMMAND} -E rm -f ${archive}
  COMMAND ${CMAKE_AR} rcs ${archive} libedger.o
  DEPENDS ${groups} ${objs} ${sym}
  WORKING_DIRECTORY ${CMAKE_CURRENT_BINARY_DIR}
  COMMAND_EXPAND_LISTS
  VERBATIM)
add_custom_target(libedger_archive ALL DEPENDS ${archive})

# libedger as a target for the tests (and for projects that add_subdirectory() this folder)
add_library(edger STATIC IMPORTED GLOBAL)
set_target_properties(edger PROPERTIES IMPORTED_LOCATION ${archive})
target_include_directories(edger INTERFACE ${CMAKE_CURRENT_SOURCE_DIR}/include)
target_link_libraries(edger INTERFACE gfortran m OpenMP::OpenMP_C)
add_dependencies(edger libedger_archive)
add_library(libedger::edger ALIAS edger)

install(FILES ${archive} DESTINATION ${CMAKE_INSTALL_LIBDIR})
install(FILES include/libedger.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
# relocatable .pc: paths relative to the file itself, so cmake --install --prefix works
file(RELATIVE_PATH pc_to_prefix /p/${CMAKE_INSTALL_LIBDIR}/pkgconfig /p)
set(prefix "\${pcfiledir}/${pc_to_prefix}")
set(libdir "\${prefix}/${CMAKE_INSTALL_LIBDIR}")
set(includedir "\${prefix}/${CMAKE_INSTALL_INCLUDEDIR}")
set(version ${PROJECT_VERSION})
set(omp -fopenmp)
configure_file(libedger.pc.in libedger.pc @ONLY)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/libedger.pc DESTINATION ${CMAKE_INSTALL_LIBDIR}/pkgconfig)

include(CTest)
if(BUILD_TESTING)
  add_subdirectory(tests)
endif()
