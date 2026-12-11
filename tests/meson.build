# libedger tests: header, symbols, link isolation, results bitwise against edger
pub_inc = include_directories('../include')
mh = files('../tools/make_header.py')

test('header up to date', py, args : [mh, '--check'])
test('vendored files unchanged', py, args : [files('check_manifest.py')])

header_only = executable('header_only', 'header_only.c',
  include_directories : pub_inc,
  c_args : ['-std=c99', '-Wall', '-Wextra', '-pedantic', '-Werror'],
  link_with : libedger_link, link_args : libedger_args, dependencies : openmp)
test('header alone', header_only)

test('symbols', py, args : [files('check_symbols.py'), find_program('nm').full_path(), libedger, files('../include/libedger.h')])

link_isolation = executable('link_isolation', 'link_isolation.c',
  include_directories : pub_inc,
  link_with : libedger_link, link_args : libedger_args + ['-lblas'], dependencies : openmp)
test('link isolation', link_isolation)

test_values = executable('test_values', 'test_values.c',
  include_directories : pub_inc,
  link_with : libedger_link, link_args : libedger_args, dependencies : openmp)
test('values vs edger', test_values)
