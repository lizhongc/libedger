# libedger tests (as tests/meson.build): header, symbols, link isolation, results bitwise against edger.
# The three Python checks run only if Python 3 is found.
add_executable(header_only header_only.c)
target_compile_options(header_only PRIVATE ${common} -std=c99 -Wall -Wextra -pedantic -Werror)
target_link_libraries(header_only PRIVATE edger)
# -I, not -isystem, so that warnings in libedger.h are reported
set_target_properties(header_only PROPERTIES NO_SYSTEM_FROM_IMPORTED ON)
add_test(NAME "header alone" COMMAND header_only)

add_executable(link_isolation link_isolation.c)
target_compile_options(link_isolation PRIVATE ${common})
target_link_libraries(link_isolation PRIVATE edger blas)
add_test(NAME "link isolation" COMMAND link_isolation)

add_executable(test_values test_values.c)
target_compile_options(test_values PRIVATE ${common})
target_link_libraries(test_values PRIVATE edger)
add_test(NAME "values vs edger" COMMAND test_values)

find_package(Python3 COMPONENTS Interpreter)
if(Python3_FOUND)
  add_test(NAME "header up to date"
    COMMAND Python3::Interpreter ${PROJECT_SOURCE_DIR}/tools/make_header.py --check)
  add_test(NAME "vendored files unchanged"
    COMMAND Python3::Interpreter ${CMAKE_CURRENT_SOURCE_DIR}/check_manifest.py)
  find_program(NM_PROGRAM nm REQUIRED)
  add_test(NAME symbols
    COMMAND Python3::Interpreter ${CMAKE_CURRENT_SOURCE_DIR}/check_symbols.py ${NM_PROGRAM}
            ${PROJECT_BINARY_DIR}/libedger.a ${PROJECT_SOURCE_DIR}/include/libedger.h)
endif()
