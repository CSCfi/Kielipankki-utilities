#! /usr/bin/env python3


"""
test_scripttestlib.py

Very basic pytest tests for scripttestlib.
"""


import argparse
import importlib.util
import itertools
import os.path
import re
import shutil
import signal
import stat
import subprocess
import sys
import time

from copy import deepcopy
from types import ModuleType
from typing import Any

import pytest
import yaml

from scripttestlib import (
    collect_testcases, collect_testcases_by_file, check_program_run,
    expand_testcases, dict_deep_update, make_param_id,
    make_parametrized_test_functions, set_scripttest_timeout)
from scripttestlib import _scripttestlib


# TODO: Test more scripttestlib features, also failing tests.
_testcase_files_content = [
    ('scripttest1',
     [
         {
             'name': 'Test: prog + args as a list',
             'input': {
                 'prog': 'echo',
                 'args': ['Test1', 'Test1'],
             },
             'output': {
                 'stdout': 'Test1 Test1\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: prog + args as a string',
             'input': {
                 'prog': 'echo',
                 'args': 'Test1',
             },
             'output': {
                 'stdout': 'Test1\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: cmdline',
             'input': {
                 'cmdline': 'echo Test1',
             },
             'output': {
                 'stdout': 'Test1\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: cat stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: cat file',
             'input': {
                 'cmdline': 'cat infile.txt',
                 'file:infile.txt': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: cat non-existent file',
             'input': {
                 'cmdline': 'cat infile.txt',
             },
             'output': {
                 'stdout': '',
                 'stderr': {
                     'test': '!=',
                     'value': '',
                 },
                 'returncode': {
                     'test': '!=',
                     'value': 0,
                 },
             },
         },
         {
             'name': 'Test: copy file',
             'input': {
                 'cmdline': 'cp infile.txt outfile.txt',
                 'file:infile.txt': 'test1\ntest2\n',
             },
             'output': {
                 'stdout': '',
                 'stderr': '',
                 'file:outfile.txt': 'test1\ntest2\n',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: environment variable',
             'input': {
                 'envvars': {
                     'foo': 'bar',
                 },
                 'cmdline': 'sh -c \'echo $foo\'',
             },
             'output': {
                 'stdout': 'bar\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: environment variable with non-self reference',
             'input': {
                 'envvars': {
                     'foo': 'bar',
                     'bar': 'foo${foo}foo$$ $foo'
                 },
                 'cmdline': 'echo $bar',
                 'shell': True,
             },
             'output': {
                 'stdout': 'foobarfoo$ bar\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             # NOTE: This does not really test that the values of PATH are HOME
             # are got from the original environment, only that they are
             # non-empty. Testing difference from the original values seems
             # currently impossible: if we had 'oldpath': '$PATH', it would
             # take the new value of PATH. This is also perhaps a bit fragile,
             # as it assumes that the original values of PATH and HOME are
             # non-empty.
             'name': 'Test: environment variable with self reference',
             'input': {
                 'envvars': {
                     'PATH': '.:$PATH',
                     'HOME': 'foo${HOME}foo',
                     # This assumes that __zz__qwerty__ is has no value in the
                     # original environment
                     '__zz__qwerty__': 'x${__zz__qwerty__}x',
                 },
                 'cmdline': ('test "$PATH" != ".:" -a "$HOME" != "foofoo"'
                             ' -a "$__zz__qwerty__" = "xx"'),
                 'shell': True,
             },
             'output': {
                 'stdout': '',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: test with expected dict with only "value"',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': {
                     'value': 'test1\ntest2\n',
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple expected tests (list(dict): test+value)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     # Also test simple equality with a plain scalar value
                     'test1\ntest2\n',
                     {
                         'test': '!=',
                         'value': 'foo',
                     },
                     {
                         'test': 'regex',
                         'value': 'test1',
                     },
                     {
                         'test': 'regex',
                         'value': 'test2',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple expected tests with names',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         'name': 'not foo',
                         'test': '!=',
                         'value': 'foo',
                     },
                     {
                         'name': 'regexp match 1',
                         'test': 'regex',
                         'value': 'test1',
                     },
                     {
                         'name': 'regexp match 2',
                         'test': 'regex',
                         'value': 'test2',
                     },
                 ],
             },
         },
         {
             'name': 'Test: multiple expected tests (list(dict): test:value)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         '!=': 'foo',
                     },
                     {
                         'regex': 'test1',
                     },
                     {
                         'regex': 'test2',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple expected tests (dict: test:value)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': {
                     '!=': 'foo',
                     'regex': 'test1',
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple expected tests (dict: test:[values])',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': {
                     '!=': 'foo',
                     'regex': [
                         'test1',
                         'test2',
                     ],
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: regex with flags',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': {
                     'not-regex': 'test1.test2',
                     'regex DOTALL': 'test1.test2',
                     'not-regex DOTALL': 'test1 . test2',
                     'regex DOTALL|VERBOSE': 'test1 . test2',
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: regex with flags (with re. prefix)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': {
                     'not-regex': 'test1.test2',
                     'regex re.DOTALL': 'test1.test2',
                     'not-regex re.DOTALL': 'test1 . test2',
                     'regex re.DOTALL|re.VERBOSE': 'test1 . test2',
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: regex with flags (dict with opts in test)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         'test': 'regex DOTALL',
                         'value': 'test1.test2',
                     },
                     {
                         'test': 'regex DOTALL|VERBOSE',
                         'value': 'test1 . test2',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: regex with flags (explicit "reflags")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         'test': 'regex',
                         'reflags': 'DOTALL',
                         'value': 'test1.test2',
                     },
                     {
                         'test': 'regex',
                         'reflags': 'DOTALL|VERBOSE',
                         'value': 'test1 . test2',
                     },
                     {
                         'test': 'regex',
                         'reflags': 'DOTALL | re.VERBOSE',
                         'value': 'test1 . test2',
                     },
                     {
                         'test': 'regex',
                         'reflags': ['DOTALL', 'VERBOSE'],
                         'value': 'test1 . test2',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: test <, >, <=, >=',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         'test': '>',
                         'value': 'a',
                     },
                     {
                         'test': '>=',
                         'value': 'a',
                     },
                     {
                         'test': '<',
                         'value': 'z',
                     },
                     {
                         'test': '<=',
                         'value': 'z',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: test in, not-in, contains, not-contains',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     # "in", "not-in" with list value
                     {
                         'name': '"in" with list value',
                         'test': 'in',
                         'value': [
                            'a',
                            'test1\ntest2\n',
                         ],
                     },
                     {
                         'name': '"not-in" with list value',
                         'test': 'not-in',
                         'value': [
                            'test0\ntest1\ntest2\n',
                            'b',
                         ],
                     },
                     # "in", "not-in" with string value
                     {
                         'name': '"in" with string value',
                         'test': 'in',
                         'value': 'test0\ntest1\ntest2\n',
                     },
                     {
                         'name': '"not-in" with string value',
                         'test': 'not-in',
                         'value': 'test0\ntest2\n',
                     },
                     # "in", "not-in" with test name as key, str value
                     {
                         'in': 'test0\ntest1\ntest2\n',
                         'not-in': 'test0\ntest2\n',
                     },
                     # "in", "not-in" with test name as key, list value
                     {
                         'in': [
                             [
                                 'a',
                                 'test1\ntest2\n',
                             ],
                             'test0\ntest1\ntest2\n',
                         ],
                     },
                     {
                         'not-in': [[
                            'test0\ntest1\ntest2\n',
                            'b',
                         ]],
                     },
                     # "contains", "not-contains"
                     {
                         'name': 'contains',
                         'test': 'contains',
                         'value': 'test',
                     },
                     {
                         'name': 'not-contains',
                         'test': 'not-contains',
                         'value': 'test3',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: test with alternative test names',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': [
                     {
                         'test': 'not-equal',
                         'value': '',
                     },
                     {
                         'test': 'greater',
                         'value': 'a',
                     },
                     {
                         'test': 'greater-equal',
                         'value': 'a',
                     },
                     {
                         'test': 'less',
                         'value': 'z',
                     },
                     {
                         'test': 'less-equal',
                         'value': 'z',
                     },
                     {
                         'test': 'matches',
                         'value': 'test1',
                     },
                     {
                         'test': 'not-matches',
                         'value': 'foo',
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: test "python"',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n',
             },
             'output': {
                 'stdout': [
                     {'python': 'return value == "test1\\ntest2\\n"'},
                     # Test availability of module re
                     {
                         'name': 'availability of module re',
                         'test': 'python',
                         'value': 'return re.search(r".*1", value) is not None',
                     },
                     {
                         'test': 'python',
                         'value': 'return "test3" not in value',
                     },
                     {
                         'name': 'multi-line Python function',
                         'test': 'python',
                         'value': 's = "test3"\nreturn s not in value',
                     },
                 ],
             },
         },
         {
             'name': 'Test: test "shell"',
             'input': {
                 'cmdline': 'cat in.txt | tee out.txt',
                 'shell': True,
                 'file:in.txt': 'test1\ntest2\n',
                 'envvars': {
                     'foo': 'bar',
                 },
             },
             'output': {
                 'stdout': [
                     {'shell': 'test "x" = "x"'},
                     {'shell': 'diff - in.txt'},
                     # Test that input and output files are accessible
                     {
                         'name': 'input and output files accessible',
                         'test': 'shell',
                         'value': 'diff in.txt out.txt',
                     },
                     # Test environment variables
                     {
                         'name': 'environment variables',
                         'test': 'shell',
                         'value': 'test "$foo" = "bar"',
                     },
                     # Test $(...)
                     {
                         'name': '$(...)',
                         'test': 'shell',
                         'value': 'test "$(wc -l < out.txt)" = 2',
                     },
                 ],
                 # Test that file content works
                 'file:out.txt': [
                     {
                         'name': 'file content',
                         'test': 'shell',
                         'value': 'diff - in.txt',
                     },
                 ],
             },
         },
         {
             'name': 'Test: expected value from file',
             'input': {
                 'cmdline': 'cat in.txt | tee out.txt',
                 'shell': True,
                 'file:in.txt': 'test1\ntest2\n',
             },
             'output': {
                 'stdout': [
                     {'value': {'file': 'in.txt'}},
                     {'value': {'file': 'out.txt'}},
                 ],
                 'file:out.txt': [
                     {'value': {'file': 'in.txt'}},
                     {'==': {'file': 'in.txt'}},
                     # Test transformation with value from file
                     {
                         'name': 'transformation with value from file',
                         'test': 'contains',
                         'value': {'file': 'in.txt'},
                         'transform-actual': {
                             'prepend': 'test0\n',
                         },
                     },
                     {
                         'test': 'in',
                         'value': {'file': 'in.txt'},
                         'transform-expected': {
                             'prepend': 'test0\n',
                         },
                     },
                     # Same with "transform" instead of
                     # "transform-expected"
                     {
                         'test': 'in',
                         'value': {'file': 'in.txt'},
                         'transform': {
                             'prepend': 'test0\n',
                         },
                     },
                 ],
             },
         },
         {
             'name': 'Test: expected value generated with Python code',
             'input': {
                 'cmdline': 'cat in.txt | tee out.txt',
                 'shell': True,
                 'file:in.txt': 'test1\ntest2\n',
             },
             'output': {
                 'stdout': [
                     {'value': {'python': 'return "test1\\ntest2\\n"'}},
                 ],
                 'file:out.txt': [
                     {'value': {'python': 'return "test1\\ntest2\\n"'}},
                     {'==': {'python': 'return "test1\\ntest2\\n"'}},
                     {'!=': {'python': 'return "test1\\n"'}},
                     {
                         'name': 'multi-line Python function',
                         'test': '!=',
                         'value': {'python': 's = "test1"\nreturn s'},
                     },
                     # Test transformation with value generated with Python
                     {
                         'name': 'transformation with value generated with Python',
                         'test': 'contains',
                         'value': {'python': 'return "test1\\ntest2\\n"'},
                         'transform-actual': {
                             'prepend': 'test0\n',
                         },
                     },
                     {
                         'test': 'in',
                         'value': {'python': 'return "test1\\ntest2\\n"'},
                         'transform-expected': {
                             'prepend': 'test0\n',
                         },
                     },
                 ],
             },
         },
         {
             'name': 'Test: expected value generated with shell command',
             'input': {
                 'cmdline': 'cat in.txt | tee out.txt',
                 'shell': True,
                 'file:in.txt': 'test1\ntest2\n',
                 'envvars': {
                     'foo': 'test1',
                 },
             },
             'output': {
                 'stdout': [
                     {'value': {'shell': 'echo test1; echo test2'}},
                 ],
                 'file:out.txt': [
                     {'value': {'shell': 'echo test1; echo test2'}},
                     {'==': {'shell': 'echo test1; echo test2'}},
                     {'!=': {'shell': 'echo test1'}},
                     # Environment variable access
                     {
                         'name': 'environment variable access',
                         'value': {'shell': 'echo "$foo"; echo test2'},
                     },
                     # Test transformation with value generated with shell
                     {
                         'name': 'transformation with value generated with shell',
                         'test': 'contains',
                         'value': {'shell': 'echo test1; echo test2'},
                         'transform-actual': {
                             'prepend': 'test0\n',
                         },
                     },
                     {
                         'test': 'in',
                         'value': {'shell': 'echo test1; echo test2'},
                         'transform-expected': {
                             'prepend': 'test0\n',
                         },
                     },
                 ],
             },
         },
         {
             'name': 'Test: input value generated with Python code',
             'input': {
                 'cmdline': 'cat in1.txt in2.txt',
                 'shell': True,
                 'file:in1.txt': {
                     'value': {'python': 'return "test1\\ntest2\\n"'},
                 },
                 # With transformation
                 'file:in2.txt': {
                     'value': {'python': 'return "test1\\ntest2\\n"'},
                     'transform': {
                         'replace': '/[0-9]/*/',
                     },
                 },
             },
             'output': {
                 'stdout': 'test1\ntest2\ntest*\ntest*\n',
             },
         },
         {
             'name': 'Test: input value generated with shell command',
             'input': {
                 'cmdline': 'cat in1.txt in2.txt',
                 'shell': True,
                 'file:in1.txt': {
                     'value': {'shell': 'echo test1; echo test2'},
                 },
                 # With transformation
                 'file:in2.txt': {
                     'value': {'shell': 'echo test1; echo test2'},
                     'transform': {
                         'replace': '/[0-9]/*/',
                     },
                 },
             },
             'output': {
                 'stdout': 'test1\ntest2\ntest*\ntest*\n',
             },
         },
         {
             'name': 'Test: pipe with shell = True',
             'input': {
                 'cmdline': 'printf "test\ntest\n" | wc -l',
                 'shell': True,
             },
             'output': {
                 'stdout': '2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: output redirection with shell = True',
             'input': {
                 'cmdline': 'printf "test\ntest\n" > test.out',
                 'shell': True,
             },
             'output': {
                 'file:test.out': 'test\ntest\n',
                 'stdout': '',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: (non-)existence of files',
             'input': {
                 'cmdline': 'printf "test\ntest\n" > test.out',
                 'shell': True,
             },
             'output': {
                 'stdout': '',
                 'stderr': '',
                 'returncode': 0,
                 'file:test.out': {
                     '!=': None,
                 },
                 'file:test2.out': None,
             },
         },
         # Test default values
         {
             'defaults': {
                 'input': {
                    'cmdline': 'cat',
                    'shell': True,
                 },
                 'output': {
                     'stderr': '',
                     'returncode': 0,
                 },
             },
         },
         {
             'name': 'Test: default values',
             'input': {
                 'stdin': 'test\n',
             },
             'output': {
                 'stdout': 'test\n',
             },
         },
         {
             'name': 'Test: default values, with local overrides',
             'input': {
                 'cmdline': 'cat > test.out; false',
                 'stdin': 'test\n',
             },
             'output': {
                 'file:test.out': 'test\n',
                 'returncode': 1,
             },
         },
         # Change default values
         {
             'defaults': {
                 'input': {
                    'cmdline': 'cat test.in > /dev/stderr',
                 },
                 'output': {
                     'stderr': {},
                 },
             },
         },
         {
             'name': 'Test: changed default values, with local overrides',
             'input': {
                 'file:test.in': 'test\n',
             },
             'output': {
                 'stderr': 'test\n',
             },
         },
         # Change default values for input only
         {
             'defaults': {
                 'input': {
                    'file:test.in': 'test2\n',
                 },
             },
         },
         {
             'name': 'Test: changed only input defaults',
             'output': {
                 'stderr': 'test2\n',
             },
         },
         # Change default values for output only
         {
             'defaults': {
                 'output': {
                    'stderr': 'test3\n',
                 },
             },
         },
         {
             'name': 'Test: changed only output defaults',
             'input': {
                 'file:test.in': 'test3\n',
             },
         },
         {
             'name': 'Test: override default with a dict value',
             'input': {
                 'file:test.in': 'test4\n',
             },
             'output': {
                 'stderr': 'test4\n',
             },
         },
         # Default value with a dict and local override
         {
             'defaults': {
                 'output': {
                    'stderr': {
                        'value': 'test5\n',
                    },
                 },
             },
         },
         {
             'name': 'Test: default output with a dict value',
             'input': {
                 'file:test.in': 'test5\n',
             },
         },
         {
             'defaults': {
                 'output': {
                    'stderr': {
                        'value': 'test6\n',
                    },
                 },
             },
         },
         {
             'name': 'Test: default output with a changed dict value',
             'input': {
                 'file:test.in': 'test6\n',
             },
         },
         {
             'name': 'Test: overriding default output with a dict value',
             'input': {
                 'file:test.in': 'test7\n',
             },
             'output': {
                 'stderr': {
                     'value': 'test7\n',
                 },
             },
         },
         {
             'name': 'Test: overriding default output with a scalar value',
             'input': {
                 'file:test.in': 'test8\n',
             },
             'output': {
                 'stderr': 'test8\n',
             },
         },
         # Clear default values
         {
             'defaults': {},
         },
         {
             'name': 'Test: try to use cleared default values',
             'status': 'xfail:Tries to use cleared default values',
             'input': {
                 'file:test.in': 'test\n',
             },
             'output': {
                 'stderr': 'test\n',
             },
         },
         # Input and output transformation options
         {
             'name': 'Test: transform-actual filter-out for stdout',
             'input': {
                 'cmdline': 'printf "foo\nbar\n"',
              },
             'output': {
                 'stdout': {
                     'value': 'f\nbar\n',
                     'transform-actual': {
                         'filter-out': 'o',
                     },
                 },
                 'stderr': '',
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: transform-actual filter-out for all output',
             'input': {
                 'cmdline': 'printf "foo\nbar\n" | tee /dev/stderr test.out',
                 'shell': True,
              },
             'output': {
                 'transform-actual': {
                     'filter-out': 'o',
                 },
                 'stdout': 'f\nbar\n',
                 'stderr': 'f\nbar\n',
                 'file:test.out': 'f\nbar\n',
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: transform-actual filter-out for named output file',
             'input': {
                 'cmdline': 'printf "foo\nbar\n" > test.out',
                 'shell': True,
              },
             'output': {
                 'stdout': '',
                 'stderr': '',
                 'file:test.out': {
                     'value': 'f\nbar\n',
                     'transform-actual': {
                         'filter-out': 'o',
                     },
                 },
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: transform-actual filter-out with a regexp',
             'input': {
                 'cmdline': 'printf "aabb\nccdd\neeff\n"',
                 'shell': True,
              },
             'output': {
                 'transform-actual': {
                     'filter-out': 'c.*\n',
                 },
                 'stdout': 'aabb\neeff\n',
                 'stderr': '',
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: multiple transform-actual filter-out transformations',
             'input': {
                 'cmdline': 'printf "foo\nbar\nbaz\n" | tee /dev/stderr test.out',
                 'shell': True,
              },
             'output': {
                 'transform-actual': {
                     'filter-out': 'o',
                 },
                 'stdout': {
                     'value': 'f\nar\naz\n',
                     'transform-actual': {
                         'filter-out': 'b',
                     },
                 },
                 'stderr': {
                     'value': 'f\nbr\nbz\n',
                     'transform-actual': {
                         'filter-out': 'a',
                     },
                 },
                 'file:test.out':  {
                     'value': 'f\nbar\nbaz\n',
                     'transform-actual': {
                         # "foo" is not found, as "o" is filtered out first
                         'filter-out': 'foo\n',
                     },
                 },
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: transform-actual filter-out with a list value',
             'input': {
                 'cmdline': 'printf "foo\nbar\nbaz\n"',
              },
             'output': {
                 'transform-actual': {
                     'filter-out': [
                         'o',
                         'b',
                     ],
                 },
                 'stdout': 'f\nar\naz\n',
                 'stderr': '',
                 'returncode': 0,
              },
         },
         {
             'name': 'Test: append and prepend to stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'bar\n',
                     'transform': {
                         'prepend': 'foo\n',
                         'append': 'baz\n',
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nbar\nbaz\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: append and prepend to input file',
             'input': {
                 'cmdline': 'cat file.in',
                 'file:file.in': {
                     'value': 'bar\n',
                     'transform': {
                         'prepend': 'foo\n',
                         'append': 'baz\n',
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nbar\nbaz\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: append and prepend to stdout',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n'
             },
             'output': {
                 'stdout': [
                     {
                         'value': 'bar\n',
                         'transform-expected': {
                             'prepend': 'foo\n',
                             'append': 'baz\n',
                         },
                     },
                     # The same with "transform" instead of
                     # "transform-expected"
                     {
                         'value': 'bar\n',
                         'transform': {
                             'prepend': 'foo\n',
                             'append': 'baz\n',
                         },
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: append and prepend to output file',
             'input': {
                 'cmdline': 'cat > file.out',
                 'shell': True,
                 'stdin': 'foo\nbar\nbaz\n'
             },
             'output': {
                 'file:file.out': {
                     'value': 'bar\n',
                     'transform-expected': {
                         'prepend': 'foo\n',
                         'append': 'baz\n',
                     },
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: completely replace output file content',
             'input': {
                 'cmdline': 'cat > file.out',
                 'shell': True,
                 'stdin': 'foo\nbar\nbaz\n'
             },
             'output': {
                 'file:file.out': {
                     'value': 'bar\n',
                     'transform-expected': {
                         'set-value': 'foo\nbar\nbaz\n',
                     },
                 },
             },
         },
         {
             'name': 'Test: completely replace output file content (implicit set-value)',
             'input': {
                 'cmdline': 'cat > file.out',
                 'shell': True,
                 'stdin': 'foo\nbar\nbaz\n'
             },
             'output': {
                 'file:file.out': {
                     'value': 'bar\n',
                     'transform-expected': 'foo\nbar\nbaz\n',
                 },
             },
         },
         {
             'name': 'Test: transform with implicit set-value in list',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': {
                     'value': '',
                     'transform-expected': [
                         'cat: foo: ',
                         {'append': 'No such file or directory\n'},
                     ],
                 },
                 'returncode': {
                     'value': 0,
                     'transform-expected': 1,
                 },
             },
         },
         {
             'name': 'Test: transform with implicit set-value None',
             'input': {
                 'cmdline': 'cat foo bar',
                 'file:foo': {
                     'value': 'foo\n',
                     'transform': [
                         None,
                     ],
                 },
                 'file:bar': {
                     'value': '',
                     'transform': 'bar\n',
                 },
             },
             'output': {
                 'stdout': {
                     'value': 'foo\n',
                     'transform-expected': 'bar\n',
                 },
                 'stderr': {
                     'value': '',
                     'transform-expected': [
                         'cat: foo: ',
                         {'append': 'No such file or directory\n'},
                     ],
                 },
                 'file:foo': {
                     'value': 'foo\n',
                     'transform-expected': [
                         None,
                     ],
                 },
                 'file:bar': {
                     'value': 'baz\n',
                     'transform-expected': 'bar\n',
                 },
                 'returncode': {
                     'value': 0,
                     'transform-expected': 1,
                 },
             },
         },
         {
             'name': 'Test: transform stdin with shell (+ append)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\n',
                     'transform': {
                         'shell': 'head -1 | tr -d "fb"',
                         'append': 'baz\n',
                     },
                 },
             },
             'output': {
                 'stdout': 'oo\nbaz\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform stdout with shell (+ append)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'oo\nbaz\n'
             },
             'output': {
                 'stdout': {
                     'value': 'foo\nbar\n',
                     'transform-expected': [
                         {'shell': 'head -1 | tr -d "fb"'},
                         {'append': 'baz\n'},
                     ],
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform actual stdout with shell command referring to input or output file',
             'input': {
                 'cmdline': 'cat in.txt | tee out.txt',
                 'shell': True,
                 'file:in.txt': '1\n2\n3\n',
             },
             'output': {
                 'stdout': [
                     '1\n2\n3\n',
                     {
                         'test': '==',
                         'value': '',
                         'transform-actual': {'shell': 'diff - in.txt'},
                     },
                     {
                         'test': '==',
                         'value': '',
                         'transform-actual': {'shell': 'diff - out.txt'},
                     },
                 ],
                 'file:out.txt': [
                     '1\n2\n3\n',
                     {
                         'test': '==',
                         'value': '',
                         'transform-actual': {'shell': 'diff - in.txt'},
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform actual stdout with shell command referring to environment',
             'input': {
                 'cmdline': 'echo "$foo"',
                 'shell': True,
                 'envvars': {
                     'foo': 'bar',
                 },
             },
             'output': {
                 'stdout': [
                     'bar\n',
                     {
                         'test': '==',
                         'value': 'barbar\n',
                         'transform-actual': {'shell': 'echo "$foo$foo"'},
                     },
                 ],
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform stdin with Python (+ append)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\n',
                     'transform': {
                         'python': ('return re.sub(r"\\n.*", "\\n", value,'
                                    ' flags=re.DOTALL)[1:]'),
                         'append': 'baz\n',
                     },
                 },
             },
             'output': {
                 'stdout': 'oo\nbaz\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform stdout with shell (+ append)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'oo\nbaz\n'
             },
             'output': {
                 'stdout': {
                     'value': 'foo\nbar\n',
                     'transform-expected': {
                         'python': (
                             'return re.sub(r"\\n.*", "\\n", value,'
                                            ' flags=re.DOTALL)[1:]\n'),
                         'append': 'baz\n',
                     },
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: transform cmdline',
             'input': {
                 'cmdline': {
                     'value': 'echo "foobar"',
                     'transform': {
                         'replace': '/foo/bar/',
                     },
                 },
             },
             'output': {
                 'stdout': 'barbar\n',
             },
         },
         {
             'name': 'Test: replace string in stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'str': 'b',
                             'with': 'x',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nxar\nxaz\n',
             },
         },
         {
             'name': 'Test: replace string in stdin, without "with"',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'str': 'b',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nar\naz\n',
             },
         },
         {
             'name': 'Test: replace string in stdin, with count',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'str': 'b',
                             'with': 'x',
                             'count': 1,
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nxar\nbaz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[ao]',
                             'with': 'V',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\nbVr\nbVz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, refer to groups',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '(.)([ao]+)',
                             'with': '\\2\\1',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'oof\nabr\nabz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, refer to named groups',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '(?P<c>.)(?P<v>[ao]+)',
                             'with': '\\g<v>\\g<c>',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'oof\nabr\nabz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, /.../.../',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': '/[ao]/V/',
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\nbVr\nbVz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, /.../.../, alt delim',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': '![ao]!V!',
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\nbVr\nbVz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, /.../.../, refer to groups',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': '/(?P<c>.)(?P<v>[ao]+)/\\g<v>\\g<c>/',
                     },
                 },
             },
             'output': {
                 'stdout': 'oof\nabr\nabz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, without "with"',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[ao]',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'f\nbr\nbz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, with "count"',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[ao]',
                             'with': 'V',
                             'count': 2,
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\nbar\nbaz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[ao]',
                             'with': 'V',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\nbVr\nbVz\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, with "reflags" (with "re.")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[or] . b',
                             'with': '-',
                             'reflags': 're.DOTALL|re.VERBOSE',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fo-a-az\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, with "reflags" (without "re.")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex': '[or] . b',
                             'with': '-',
                             'reflags': 'DOTALL|VERBOSE',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fo-a-az\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, flags appended to "regex" (with "re.")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex re.DOTALL|re.VERBOSE': '[or] . b',
                             'with': '-',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fo-a-az\n',
             },
         },
         {
             'name': 'Test: replace regex in stdin, flags appended to "regex" (without "re.")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': {
                             'regex DOTALL|VERBOSE': '[or] . b',
                             'with': '-',
                         },
                     },
                 },
             },
             'output': {
                 'stdout': 'fo-a-az\n',
             },
         },
         {
             'name': 'Test: list of replacements in stdin',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': {
                         'replace': [
                             {
                                 'regex': '[ao]',
                                 'with': 'V',
                             },
                             {
                                 'str': 'b',
                                 'with': 'x',
                             },
                             '/[xz]/a/',
                         ],
                     },
                 },
             },
             'output': {
                 'stdout': 'fVV\naVr\naVa\n',
             },
         },
         {
             'name': 'Test: transformations of None',
             'input': {
                 'cmdline': 'cat f1.txt f2.txt f3.txt f4.txt f5.txt f6.txt f7.txt',
                 'file:f1.txt': {
                     'value': None,
                     'transform': {
                         'prepend': 'foo\n'
                     },
                 },
                 'file:f2.txt': {
                     'value': None,
                     'transform': {
                         'append': 'foo\n'
                     },
                 },
                 'file:f3.txt': {
                     'value': None,
                     'transform': {
                         'filter-out': 'o'
                     },
                 },
                 'file:f4.txt': {
                     'value': None,
                     'transform': {
                         'replace': '/o/x/'
                     },
                 },
                 'file:f5.txt': {
                     'value': None,
                     'transform': {
                         'set-value': 'zz\n'
                     },
                 },
                 'file:f6.txt': {
                     'value': None,
                     'transform': {
                         'python': 'return "x\\n" if value is None else "y\\n"'
                     },
                 },
                 'file:f7.txt': {
                     'value': None,
                     'transform': {
                         'shell': 'tr "a" "b"'
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nfoo\nzz\nx\n',
                 'stderr': ('cat: f3.txt: No such file or directory\n'
                            'cat: f4.txt: No such file or directory\n'
                            'cat: f7.txt: No such file or directory\n'),
             },
         },
         {
             'name': 'Test: transformations of int: set-value',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': 'cat: foo: No such file or directory\n',
                 'returncode': {
                     'value': 0,
                     'transform-expected': [
                         {'set-value': 1},
                     ],
                 },
             },
         },
         {
             'name': 'Test: transformations of int: implicit set-value',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': 'cat: foo: No such file or directory\n',
                 'returncode': {
                     'value': 0,
                     'transform-expected': 1,
                 },
             },
         },
         {
             'name': 'Test: transformations of int: keep intact',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': 'cat: foo: No such file or directory\n',
                 'returncode': {
                     'value': 1,
                     'transform-expected': [
                         {'prepend': 2},
                         {'append': 3},
                         {'filter-out': '3'},
                         {'replace': '/3/4/'},
                         {'set-value': 'foo'},
                         {'set-value': None},
                         # Implicit set-value
                         'bar',
                         None,
                     ],
                 },
             },
         },
         {
             'name': 'Test: transformations of int: Python',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': 'cat: foo: No such file or directory\n',
                 'returncode': {
                     'value': 0,
                     'transform-expected': [
                         {'python': 'return value + 1'},
                     ],
                 },
             },
         },
         {
             'name': 'Test: transformations of int: shell',
             'input': {
                 'cmdline': 'cat foo',
             },
             'output': {
                 'stdout': '',
                 'stderr': 'cat: foo: No such file or directory\n',
                 'returncode': {
                     'value': 0,
                     'transform-expected': [
                         {'shell': 'tr 0 1'},
                     ],
                 },
             },
         },
         {
             'name': 'Test: transformation set-value str and None',
             'input': {
                 'cmdline': 'cat f1.txt f2.txt f3.txt f4.txt',
                 'file:f1.txt': {
                     'value': 'foo\n',
                     'transform': {
                         # Should not change
                         'set-value': 1,
                     },
                 },
                 'file:f2.txt': {
                     'value': 'bar\n',
                     'transform': {
                         # Should change
                         'set-value': None,
                     },
                 },
                 'file:f3.txt': {
                     'value': None,
                     'transform': {
                         # Should not change
                         'set-value': 1,
                     },
                 },
                 'file:f4.txt': {
                     'value': None,
                     'transform': {
                         # Should change
                         'set-value': 'baz\n',
                     },
                 },
             },
             'output': {
                 'stdout': 'foo\nbaz\n',
                 'stderr': ('cat: f2.txt: No such file or directory\n'
                            'cat: f3.txt: No such file or directory\n'),
                 'returncode': 1,
             },
         },
         {
             'name': 'Test: transformations of expected list (test "in")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\n',
             },
             'output': {
                 'stdout': [
                     {
                         'test': 'in',
                         'value': [
                             'foo\nbar\n',
                             'xxx\n',
                         ],
                     },
                 ],
             },
             'transform': [
                 {},
                 {
                     'input': {
                         'stdin': {
                             'prepend': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'prepend': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'append': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'append': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'filter-out': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'filter-out': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'replace': '/f/b/',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'replace': '/f/b/',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'set-value': 'zzz\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'set-value': 'zzz\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'python': 'return value[2:]',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'python': 'return value[2:]',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'shell': 'tr z x',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'shell': 'tr z x',
                         },
                     },
                 },
             ],
         },
         {
             # "not-in" is tested separately from "in", as
             # transformation "set-value" would not produce
             # correct-results for "not-in"
             'name': 'Test: transformations of expected list (test "not-in")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\n',
             },
             'output': {
                 'stdout': [
                     {
                         'test': 'not-in',
                         'value': [
                             'foo\nbar\nbaz\n',
                             'xxx\n',
                         ],
                     },
                 ],
             },
             'transform': [
                 {},
                 {
                     'input': {
                         'stdin': {
                             'prepend': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'prepend': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'append': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'append': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'filter-out': 'foo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'filter-out': 'foo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'replace': '/f/b/',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'replace': '/f/b/',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'python': 'return value[2:]',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'python': 'return value[2:]',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'shell': 'tr z x',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'shell': 'tr z x',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation sequences',
             'input': {
                 'cmdline': 'cat',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\n',
                     'transform': [
                         {'prepend': 'foo1\n'},
                         {'prepend': 'foo0\n'},
                         {'filter-out': 'o'},
                     ],
                 },
             },
             'output': {
                 'stdout': {
                     'value': 'foo\n',
                     'transform-expected': [
                         {'append': 'bar\n'},
                         {'append': 'baz\n'},
                         {'prepend': 'foo1\n'},
                         {'prepend': 'foo0\n'},
                         {'filter-out': 'o'},
                     ],
                 },
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: global, file-specific and test-specific transformations',
             'input': {
                 'cmdline': 'tee file.out',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\nzoo\n',
                 },
             },
             'output': {
                 'transform-expected': [
                     {'append': 'zoo\n'},
                 ],
                 'transform-actual': [
                     {'filter-out': 'b'},
                 ],
                 # Actual is now 'foo\nar\naz\nzoo\n'
                 'stdout': [
                     {
                         'regex DOTALL': 'foo\n.*',
                         # Does not match, as "zoo\n" is appended to the
                         # expected value
                         'not-regex': ['foo\n', 'zooz'],
                     },
                     {
                         'transform-expected': [
                             { 'filter-out': 'z' },
                         ],
                         'transform-actual': [
                             { 'append': 'goo\n' },
                         ],
                     },
                     # Actual is now 'foo\nar\naz\nzoo\ngoo\n'
                     {
                         # z's are filtered out from the expected value, so
                         # "zz" should match
                         'regex': ['zz', 'g'],
                     },
                     {
                         'transform-expected': [
                             { 'filter-out': 'b' },
                             { 'append': 'goo\n' },
                         ],
                         'transform-actual': [
                             # No-op for "bar\n" as "b" has been filtered out
                             { 'filter-out': ['bar\n', 'z'] },
                         ],
                         'value': 'foo\nbar\nbaz\n',
                     },
                 ],
                 'file:file.out': {
                     # Global transformations apply ("zoo\n" appended to
                     # expected values)
                     'regex': 'az\n',
                     # But transformations specific to stdout do not
                     'not-regex': ['az', 'zoo', 'goo'],
                 },
                 # Global transformations apply
                 'stderr': {
                     'value': '',
                     'transform-actual': [
                         { 'append': 'zoo\n' },
                     ],
                 },
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: global, file-specific and test-specific transformations, with transform instead of transform-expected',
             'input': {
                 'cmdline': 'tee file.out',
                 'stdin': {
                     'value': 'foo\nbar\nbaz\nzoo\n',
                 },
             },
             'output': {
                 'transform': [
                     {'append': 'zoo\n'},
                 ],
                 'transform-actual': [
                     {'filter-out': 'b'},
                 ],
                 # Actual is now 'foo\nar\naz\nzoo\n'
                 'stdout': [
                     {
                         'regex DOTALL': 'foo\n.*',
                         # Does not match, as "zoo\n" is appended to the
                         # expected value
                         'not-regex': ['foo\n', 'zooz'],
                     },
                     {
                         'transform': [
                             { 'filter-out': 'z' },
                         ],
                         'transform-actual': [
                             { 'append': 'goo\n' },
                         ],
                     },
                     # Actual is now 'foo\nar\naz\nzoo\ngoo\n'
                     {
                         # z's are filtered out from the expected value, so
                         # "zz" should match
                         'regex': ['zz', 'g'],
                     },
                     {
                         'transform': [
                             { 'filter-out': 'b' },
                             { 'append': 'goo\n' },
                         ],
                         'transform-actual': [
                             # No-op for "bar\n" as "b" has been filtered out
                             { 'filter-out': ['bar\n', 'z'] },
                         ],
                         'value': 'foo\nbar\nbaz\n',
                     },
                 ],
                 'file:file.out': {
                     # Global transformations apply ("zoo\n" appended to
                     # expected values)
                     'regex': 'az\n',
                     # But transformations specific to stdout do not
                     'not-regex': ['az', 'zoo', 'goo'],
                 },
                 # Global transformations apply
                 'stderr': {
                     'value': '',
                     'transform-actual': [
                         { 'append': 'zoo\n' },
                     ],
                 },
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: global transformation groups',
             'input': {
                 'cmdline': 'cat',
                 'shell': True,
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': {
                     'value': 'foo\nbar\nbaz\n',
                 },
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'append': 'zoo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': [
                             {'append': 'zoo\n'},
                             {'replace': '/o/a/'},
                         ],
                     },
                     'output-expected': {
                         'stdout': [
                             {'append': 'zoo\n'},
                             {'replace': '/o/a/'},
                         ],
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'append': 'xxx\n',
                         },
                     },
                     'output-actual': {
                         'stdout': {
                             'filter-out': 'xxx\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: global transformation groups, output instead of output-expected',
             'input': {
                 'cmdline': 'cat',
                 'shell': True,
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': {
                     'value': 'foo\nbar\nbaz\n',
                 },
             },
             'transform': [
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output': {
                         'stdout': {
                             'append': 'zoo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': [
                             {'append': 'zoo\n'},
                             {'replace': '/o/a/'},
                         ],
                     },
                     'output': {
                         'stdout': [
                             {'append': 'zoo\n'},
                             {'replace': '/o/a/'},
                         ],
                     },
                 },
             ],
         },
         {
             'name': 'Test: global transformation group, mixing files, file:F',
             'input': {
                 'cmdline': 'cat input.txt > output.txt',
                 'shell': True,
                 'file:input.txt': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'files': {
                     'output.txt': 'foo\nbar\nbaz\n',
                 },
             },
             'transform': [
                 {
                     'input': {
                         'files': {
                             'input.txt': {
                                 'append': 'zoo\n',
                             },
                         },
                     },
                     'output-expected': {
                         'file:output.txt': {
                             'append': 'zoo\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: global transformation group, transform cmdline',
             'input': {
                 'cmdline': 'cat input.txt',
                 'shell': True,
                 'file:input.txt': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': 'foo\nbar\nbaz\n',
                 'stderr': '',
                 'returncode': 0,
             },
             'transform': [
                 {
                     'input': {
                         'cmdline': {
                             'append': ' > output.txt'
                         },
                     },
                     'output-expected': {
                         'file:output.txt': {
                             'set-value': 'foo\nbar\nbaz\n',
                         },
                         'stdout': {
                             'set-value': '',
                         },
                     },
                 },
                 {
                     'input': {
                         'cmdline': {
                             'append': ' input2.txt'
                         },
                         'file:input2.txt': {
                             'set-value': 'zoo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'append': 'zoo\n',
                         },
                     },
                 },
                 {
                     'input': {
                         'cmdline': {
                             'append': ' input2.txt',
                         },
                     },
                     'output-expected': {
                         'stderr': {
                             'set-value': 'cat: input2.txt: No such file or directory\n',
                         },
                         'returncode': {
                             'set-value': 1,
                         }
                     },
                 },
                 # Implicit set-value
                 {
                     'input': {
                         'cmdline': 'cat input.txt input2.txt',
                     },
                     'output-expected': {
                         'stderr': 'cat: input2.txt: No such file or directory\n',
                         'returncode': 1,
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and global transformations',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 # Global transformations
                 'transform-expected': [
                     {'filter-out': 'z'},
                 ],
                 'transform-actual': [
                     {'filter-out': 'z'},
                 ],
                 'stdout': 'foo\nbar\nbaz\n',
                 # After transformation: 'foo\nbar\nba\n'
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             # Global transformations applied before this
                             'append': 'oo\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and global transformations (without "-expected")',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 # Global transformations
                 'transform': [
                     {'filter-out': 'z'},
                 ],
                 'transform-actual': [
                     {'filter-out': 'z'},
                 ],
                 'stdout': 'foo\nbar\nbaz\n',
                 # After transformation: 'foo\nbar\nba\n'
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output': {
                         'stdout': {
                             # Global transformations applied before this
                             'append': 'oo\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and file-specific transformations',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 # File-specific transformations
                 'stdout': {
                     # After transformation: 'foo\nbar\nba\n'
                     'value': 'foo\nbar\nbaz\n',
                     'transform-expected': [
                         {'filter-out': 'z'},
                     ],
                     'transform-actual': [
                         {'filter-out': 'z'},
                     ],
                 },
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             # File-specific transformations applied before this
                             'append': 'oo\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and file-specific transformations (without -expected)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 # File-specific transformations
                 'stdout': {
                     # After transformation: 'foo\nbar\nba\n'
                     'value': 'foo\nbar\nbaz\n',
                     'transform': [
                         {'filter-out': 'z'},
                     ],
                     'transform-actual': [
                         {'filter-out': 'z'},
                     ],
                 },
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'append': 'zoo\n',
                         },
                     },
                     'output': {
                         'stdout': {
                             # File-specific transformations applied before this
                             'append': 'oo\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and test-specific transformations',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': [
                     {'value': 'foo\nbar\nbaz\n'},
                     # Test-specific transformations
                     {
                         'transform-expected': [
                             {'filter-out': 'x'},
                         ],
                         'transform-actual': [
                             {'filter-out': 'z'},
                         ],
                     },
                     # After transformation: 'foo\nbar\nba\n'
                     {'value': 'foox\nbarx\nba\n'},
                 ],
             },
             'transform': [
                 {},  # No transformations
                 {
                     # These should work for the above value tests
                     # both before and after the test-specific
                     # transformations
                     'input': {
                         'stdin': {
                             'append': 'yyy\n',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'append': 'yyy\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and test-specific transformations (without -expected)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': [
                     {'value': 'foo\nbar\nbaz\n'},
                     # Test-specific transformations
                     {
                         'transform': [
                             {'filter-out': 'x'},
                         ],
                         'transform-actual': [
                             {'filter-out': 'z'},
                         ],
                     },
                     # After transformation: 'foo\nbar\nba\n'
                     {'value': 'foox\nbarx\nba\n'},
                 ],
             },
             'transform': [
                 {},  # No transformations
                 {
                     # These should work for the above value tests
                     # both before and after the test-specific
                     # transformations
                     'input': {
                         'stdin': {
                             'append': 'yyy\n',
                         },
                     },
                     'output': {
                         'stdout': {
                             'append': 'yyy\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation groups and dict with test names',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': {
                     '==': 'foo\nbar\nbaz\n',
                     '!=': 'goo',
                     'contains': [
                         'foo\n',
                         'baz\n',
                     ],
                     'regex': 'b..\n',
                 },
             },
             'transform': [
                 {},  # No transformations
                 {
                     'input': {
                         'stdin': {
                             'replace': '/\n/yyy\n/',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'replace': '/\n/yyy\n/',
                         },
                     },
                 },
                 {
                     'input': {
                         'stdin': {
                             'append': 'xxx\n',
                         },
                     },
                     'output-actual': {
                         'stdout': {
                             'filter-out': 'xxx\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: transformation group names',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'foo\nbar\nbaz\n',
             },
             'output': {
                 'stdout': 'foo\nbar\nbaz\n',
             },
             'transform': [
                 {},  # No transformations
                 {
                     'name': 'trans 1',
                     'input': {
                         'stdin': {
                             'replace': '/\n/yyy\n/',
                         },
                     },
                     'output-expected': {
                         'stdout': {
                             'replace': '/\n/yyy\n/',
                         },
                     },
                 },
                 {
                     'name': 'trans 2',
                     'input': {
                         'stdin': {
                             'append': 'xxx\n',
                         },
                     },
                     'output-actual': {
                         'stdout': {
                             'filter-out': 'xxx\n',
                         },
                     },
                 },
             ],
         },
         {
             'name': 'Test: "files" in input and output',
             'input': {
                 'cmdline': 'cat a.txt b.txt | tee out1.txt > out2.txt',
                 'shell': True,
                 'files': {
                     'a.txt': 'a\n',
                     'b.txt': {
                         'value': 'b\n',
                     },
                 },
                 'stdin': '',
             },
             'output': {
                 'files': {
                     'out1.txt': 'a\nb\n',
                     'out2.txt': {
                         'value': 'a\nb\n',
                     },
                 },
                 'stdout': '',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         # Multiple inputs with the same output
         {
             'name': 'Test: multiple inputs with same output',
             'input': [
                 {
                     'name': 'cat file',
                     'cmdline': 'cat infile.txt',
                     'file:infile.txt': 'test1\ntest2\n'
                 },
                 {
                     'name': 'cat redirect file',
                     'cmdline': 'cat < infile.txt',
                     'shell': True,
                     'file:infile.txt': 'test1\ntest2\n'
                 },
                 {
                     'name': 'cat stdin',
                     'cmdline': 'cat',
                     'stdin': 'test1\ntest2\n'
                 },
                 {
                     # Without 'name'
                     'prog': 'cat',
                     'stdin': 'test1\ntest2\n'
                 },
                 {
                     'name': 'printf',
                     'cmdline': 'printf "test1\\ntest2\\n"',
                     'shell': True,
                 },
             ],
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple cmdlines in input',
             'input': {
                 'cmdline': [
                     'cat infile.txt',
                     'cat < infile.txt',
                     'printf "test1\\ntest2\\n"',
                 ],
                 'shell': True,
                 'file:infile.txt': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple cmdlines and alternative input files',
             'input': {
                 'cmdline': [
                     'grep -h "test" infile1.txt infile2.txt',
                     'grep -hv "[abc]" infile1.txt infile2.txt',
                     'cat infile1.txt infile2.txt | grep "test"',
                 ],
                 'shell': True,
                 'file:infile1.txt': [
                     'aaaa\ntest1\n',
                     'bbbb\ntest1\n',
                     'cccc\ntest1\n',
                 ],
                 'file:infile2.txt': [
                     'aaaa\ntest2\n',
                     'bbbb\ntest2\n',
                     'cccc\ntest2\n',
                 ],
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple cmdlines and alt input files as "files"',
             'input': {
                 'cmdline': [
                     'grep -h "test" infile1.txt infile2.txt',
                     'grep -hv "[abc]" infile1.txt infile2.txt',
                 ],
                 'shell': True,
                 'files': [
                     {
                         'infile1.txt': 'aaaa\ntest1\n',
                         'infile2.txt': 'aaaa\ntest2\n',
                     },
                     {
                         'infile1.txt': '',
                         'infile2.txt': 'aaaa\ntest1\ntest2\n',
                     },
                 ],
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple cmdlines and envvars',
             'input': {
                 'cmdline': [
                     'echo "$FOO$SEP$BAR"',
                     'echo "$FOO-$BAR"',
                 ],
                 'shell': True,
                 'envvars': [
                     {
                         'FOO': 'x',
                         'SEP': '-',
                         'BAR': 'y',
                     },
                     {
                         'FOO0': 'x',
                         'FOO': '$FOO0',
                         'SEP': '-',
                         'BAR': 'y',
                     },
                 ],
             },
             'output': {
                 'stdout': 'x-y\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         {
             'name': 'Test: multiple named inputs with multiple alternatives',
             'input': [
                 {
                     'name': 'grep',
                     'cmdline': [
                         'grep -h "test" infile1.txt infile2.txt',
                         'grep -hv "[abc]" infile1.txt infile2.txt',
                     ],
                     'shell': True,
                     'file:infile1.txt': [
                         'aaaa\ntest1\n',
                         'bbbb\ntest1\n',
                     ],
                     'file:infile2.txt': [
                         'aaaa\ntest2\n',
                         'bbbb\ntest2\n',
                     ],
                 },
                 {
                     'name': 'cat',
                     'cmdline': [
                         'cat infile1.txt infile2.txt',
                         'cat infile3.txt',
                     ],
                     'file:infile1.txt': 'test1\n',
                     'file:infile2.txt': 'test2\n',
                     'file:infile3.txt': 'test1\ntest2\n',
                 },
                 {
                     'name': 'printf',
                     'cmdline': [
                         'printf "test1\\ntest2\\n"',
                         'printf "test1\ntest2\n"',
                     ],
                     'shell': True,
                 },
             ],
             'output': {
                 'stdout': 'test1\ntest2\n',
                 'stderr': '',
                 'returncode': 0,
             },
         },
         # Note that the tests do not really check whether the tests marked to
         # be skipped or xfailing really are skipped or xfail. How could that
         # be tested?
         {
             'name': 'Test: skipping test',
             'status': 'skip',
             'input': {
             },
             'output': {
                 'stdout': '',
             },
         },
         {
             'name': 'Test: skipping test with reason',
             'status': 'skip: Test skipping',
             'input': {
             },
             'output': {
                 'stdout': '',
             },
         },
         {
             'name': 'Test: conditionally skipping test (skip)',
             'status': 'skipif: sys.version_info > (2, 0)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': '',
             },
         },
         {
             'name': 'Test: conditionally skipping test (do not skip)',
             'status': 'skipif: sys.version_info > (4, 0)',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'test1\ntest2\n'
             },
             'output': {
                 'stdout': 'test1\ntest2\n',
             },
         },
         {
             'name': 'Test: xfailing test',
             'status': 'xfail',
             'input': {
                 'cmdline': 'echo test'
             },
             'output': {
                 'stdout': '',
             },
         },
         {
             'name': 'Test: xfailing test with reason',
             'status': 'xfail: Test xfailing',
             'input': {
                 'cmdline': 'echo test'
             },
             'output': {
                 'stdout': '',
             },
         },
         {
             'name': 'Test: both transform and transform-expected in value',
             'input': {
                 'cmdline': 'echo ab',
             },
             'output': {
                 'stdout': {
                     'value': 'a',
                     'transform': {'append': 'b'},
                     'transform-expected': {'append': '\n'},
                 },
             },
         },
         {
             'name': 'Test: both transform and transform-expected in output',
             'input': {
                 'cmdline': 'echo ab',
             },
             'output': {
                 'transform': {'append': 'b'},
                 'transform-expected': {'append': '\n'},
                 'stdout': 'a',
             },
         },
         {
             'name': ('Test: grouped output transforms with value-specific'
                      ' transform-expected'),
             'input': {
                 'cmdline': 'echo a',
             },
             'output': {
                 'stdout': {
                     'value': 'a',
                     'transform-expected': {'append': '\n'},
                 },
             },
             'transform': [
                 {
                     'output': {'stdout': {'append': 'X'}},
                     'output-actual': {'stdout': {'append': 'X'}},
                 },
             ],
         },
         {
             'name': 'Test: CR LF in stdin to stdout',
             'input': {
                 'cmdline': 'cat',
                 'stdin': 'a\r\nb\r\n',
             },
             'output': {
                 'stdout': 'a\r\nb\r\n',
             },
         },
         {
             'name': 'Test: CR LF in input file to stdout',
             'input': {
                 'cmdline': 'cat in.txt',
                 'file:in.txt': 'a\r\nb\r\nc\rd\n',
             },
             'output': {
                 'stdout': 'a\r\nb\r\nc\rd\n',
             },
         },
         {
             'name': 'Test: CR LF in output file',
             'input': {
                 'cmdline': ("printf 'a\\r\\nb\\r\\nc\\rd\\n' > out.txt;"
                             " cat out.txt"),
                 'shell': True,
             },
             'output': {
                 'file:out.txt': [
                     'a\r\nb\r\nc\rd\n',
                     {'!=': 'a\nb\nc\nd\n'},
                 ],
                 'stdout': {
                     'value': {'file': 'out.txt'},
                 },
             },
         },
     ]),
]

# Testcase contents in the format expected by check_program_run.
_testcases = expand_testcases(_testcase_files_content)


@pytest.fixture(autouse=True)
def restore_sys_path(monkeypatch: pytest.MonkeyPatch) -> None:
    """pytest fixture: restore `sys.path` after each test.

    Collecting test cases prepends the base directory (often a
    temporary directory in these tests) to `sys.path`.
    """
    monkeypatch.setattr(sys, 'path', sys.path[:])


@pytest.fixture
def testcase_files(tmpdir):
    """pytest fixture: testcase files from _testcase_files_content

    Returns a pair (testcases, testcase file name patterns).
    """
    testcases = []
    fname_patts = []
    for basename, content in _testcase_files_content:
        for ext, write_fn in (
            ('.py', lambda outf, content: (
                outf.write('testcases = ' + repr(content) + '\n'))),
            ('.yaml', lambda outf, content: yaml.dump(content, outf)),
            ):
            with open(os.path.join(tmpdir, basename + ext), 'w') as outf:
                write_fn(outf, content)
            testcases.append((basename + ext, content))
            # print(basename + ext, content)
            fname_patts.append('scripttest*' + ext)
    return (testcases, fname_patts)


def test_collect_testcases(testcase_files, tmpdir):
    """Test scripttestlib.collect_testcases."""

    def count_tests(testcase_conts):
        # FIXME: This does not yet count correctly. Maybe we should add tests
        # for this function?
        count = 0
        default_values = {}
        for tc in testcase_conts:
            # print(tc)
            if 'defaults' in tc:
                default_values = dict_deep_update(
                    default_values, deepcopy(tc['defaults']))
                # print('defaults ->', default_values)
            else:
                output = dict_deep_update(
                    deepcopy(default_values.get('output')),
                    tc.get('output', {}))
                # print('output', output)
                # print('count', count, '-> ', end='')
                for outputitem in output:
                    if (outputitem in ['stdout', 'stderr', 'returncode']
                            or outputitem.startswith('file:')):
                        tests = output[outputitem]
                        if not isinstance(tests, list):
                            tests = [tests]
                        for test in tests:
                            if (isinstance(test, dict)
                                    and 'value' not in test):
                                for val in test.values():
                                    if isinstance(val, list):
                                        count += len(val)
                                    elif val not in ['transform',
                                                     'transform-expected',
                                                     'transform-actual']:
                                        count += 1
                            else:
                                count += 1
                # print(count)
        return count

    def getitem(value):
        if isinstance(value, list) or isinstance(value, tuple):
            return value[0]
        else:
            return value

    fname_testcase_contents, testcase_filespecs = testcase_files
    testcases = collect_testcases(*testcase_filespecs, basedir=str(tmpdir))
    # print(testcases)
    # FIXME: Uncomment the following when count_tests works correctly.
    # assert len(testcases) == sum(
    #     count_tests(tc_conts) for _, tc_conts in fname_testcase_contents)
    testcase_num = 0
    for fname, testcase_contents in fname_testcase_contents:
        # print(fname, testcase_contents)
        default_values = {}
        for testcase_cont_num, testcase_cont in enumerate(testcase_contents):
            if 'defaults' in testcase_cont:
                assert all(key in ['input', 'output', 'status']
                           for key in testcase_cont['defaults'])
                # deepcopy is needed because otherwise default_values may
                # reference parts of testcase_cont['defaults'], and when
                # default_values changes, testcase_cont['defaults'] may also
                # change, which may result in incorrect results for the second
                # testcase file. An alternative would be to use deepcopy in the
                # testcase_files fixture to make a separate copy the whole
                # content for both files.
                default_values = dict_deep_update(
                    default_values, deepcopy(testcase_cont['defaults']))
                continue
            testcase = testcases[testcase_num]
            # Handle xfailing and skipping tests
            try:
                testcase = testcase.values
                assert (testcase_cont.get('status')
                        .startswith(('skip', 'skipif', 'xfail')))
            except AttributeError:
                pass
            assert len(testcase) == 4
            name, input_, inputitem, expected = (
                getitem(item) for item in testcase)
            # TODO: Test the values more thoroughly
            assert isinstance(name, str)
            assert isinstance(input_, dict)
            assert (inputitem in ['stdout', 'stderr', 'returncode']
                    or inputitem.startswith('file:'))
            assert isinstance(expected, dict)
            exp_val = expected.get('value')
            assert ((isinstance(exp_val, str) and inputitem != 'returncode')
                    or (isinstance(exp_val, int)
                        and inputitem == 'returncode')
                    or (isinstance(exp_val, list)
                        and expected['test'] in ['in', 'not-in'])
                    or (isinstance(exp_val, dict) and len(exp_val) == 1
                        and list(exp_val.keys())[0] in ['file', 'python',
                                                        'shell'])
                    or (exp_val is None and inputitem.startswith('file:')))
            testcase_num += 1


def test_dict_deep_update():
    """Test dict_deep_update."""

    def check(val1, val2, result):
        assert dict_deep_update(deepcopy(val1), val2) == result

    da1 = {'a': 1}
    db2 = {'b': 2}
    dbc3 = {'b': {'c': 3}}
    dbc4 = {'b': {'c': 4}}
    dbd5 = {'b': {'d': 5}}
    dbe = {'b': {}}
    check(None, None, None)
    check(None, {}, {})
    check({}, None, {})
    check(1, {}, {})
    check({}, da1, da1)
    check(da1, 1, 1)
    check(da1, db2, {'a': 1, 'b': 2})
    check(db2, dbc3, dbc3)
    check(dbc3, db2, db2)
    check(da1, dbc3, {'a': 1, 'b': {'c': 3}})
    check(dbc3, da1, {'a': 1, 'b': {'c': 3}})
    check(dbc3, dbc4, dbc4)
    check(dbc3, dbd5, {'b': {'c': 3, 'd': 5}})
    check(dbd5, dbe, dbe)


def test_empty_values(tmpdir):
    """Test with empty values for some required items."""
    with pytest.raises(ValueError) as e_info:
        check_program_run('Empty cmdline',
                          {'name': 'Empty cmdline',
                           'input': {'cmdline': ''}},
                          '', None,
                          tmpdir=str(tmpdir))
    with pytest.raises(ValueError) as e_info:
        check_program_run('Empty input info',
                          {'name': 'Empty input info',
                           'input': {}},
                          '', None,
                          tmpdir=str(tmpdir))
    with pytest.raises(ValueError) as e_info:
        check_program_run('Empty prog',
                          {'name': 'Empty prog',
                           'input': {'prog': ''}},
                          '', None,
                          tmpdir=str(tmpdir))
    with pytest.raises(ValueError) as e_info:
        check_program_run('Empty input args',
                          {'name': 'Empty input args',
                           'input': {'args': []}},
                          '', None,
                          tmpdir=str(tmpdir))


def test_unknown_keys(tmpdir):
    """Test with unknown keys in test cases."""
    # Unknown key at top level
    with pytest.raises(ValueError) as e_info:
        expand_testcases([('fname', [{'unknown': 'test'}])])
    # Unknown key in "input"
    with pytest.raises(ValueError) as e_info:
        expand_testcases([('fname', [{'input': {'cmdlinex': 'test'},
                                      'output': {'stdout': ''}}])])
    # Unknown key in "output"
    with pytest.raises(ValueError) as e_info:
        expand_testcases([('fname', [{'input': {'cmdline': 'test'},
                                      'output': {'transformx': 'test'}}])])
    # Unknown key in "transform"
    with pytest.raises(ValueError) as e_info:
        expand_testcases([('fname', [{'input': {'cmdline': 'test'},
                                      'output': {'stdout': ''},
                                      'transform': [{'outputx': 'test'}]}])])
    # Unknown key in "defaults"
    with pytest.raises(ValueError) as e_info:
        expand_testcases([('fname', [{'defaults': {'test': 'test'}}])])
    # "defs" should allow any keys
    expand_testcases([('fname', [{'defs': {'a': 'b', 'c': 'd'}}])])


def test_duplicate_filename(tmpdir):
    """Test with a file specified as both file:fname and files: {fname}."""
    with pytest.raises(ValueError) as e_info:
        check_program_run('Duplicate input file name',
                          {'name': 'Duplicate input file name',
                           'input': {
                               'cmdline': 'cat a',
                               'files': {'a': ''},
                               'file:a': '',
                           }},
                          '', None,
                          tmpdir=str(tmpdir))
        check_program_run('Duplicate output file name',
                          {'name': 'Duplicate output file name',
                           'input': {'cmdline': 'cat'},
                           'output': {
                               'files': {'a': ''},
                               'file:a': '',
                           }},
                          '', None,
                          tmpdir=str(tmpdir))


@pytest.mark.parametrize('name, input, outputitem, expected',
                         _testcases, ids=make_param_id)
def test_check_program_run(name, input, outputitem, expected, tmpdir):
    """Test scripttestlib.check_program_run with the testcases."""
    check_program_run(name, input, outputitem, expected, tmpdir=str(tmpdir))


def test_collect_testcases_by_file(testcase_files, tmpdir):
    """Test collect_testcases_by_file groups testcases by filename."""
    testcases, fname_patts = testcase_files
    testcases_by_file = collect_testcases_by_file(
        *fname_patts, basedir=str(tmpdir), granularity='value')
    # One dict entry per file, each containing the expanded testcases
    # of that file only (compare with collect_testcases instead of
    # expand_testcases of the content, as yaml.dump sorts dict keys)
    assert (sorted(testcases_by_file.keys())
            == sorted(fname for fname, _ in testcases))
    for fname in testcases_by_file:
        assert testcases_by_file[fname] == collect_testcases(
            fname, basedir=str(tmpdir), granularity='value')


def _write_testcase_yaml(
        fname: str,
        name: str,
        input_: dict[str, Any],
        output: dict[str, Any],
) -> None:
    """Write a YAML file with a single test case.

    Args:
        fname: Name of the file to write; its directory is created if
            needed
        name: Name of the test case
        input_: Input of the test case
        output: Expected output of the test case
    """
    os.makedirs(os.path.dirname(fname), exist_ok=True)
    with open(fname, 'w') as outf:
        yaml.dump([{'name': name, 'input': input_, 'output': output}], outf)


def _exec_module_file(fname: str) -> ModuleType:
    """Execute Python file `fname` as a module and return the module.

    The module is not added to `sys.modules`.
    """
    spec = importlib.util.spec_from_file_location(
        os.path.basename(fname)[:-3], fname)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_collect_testcases_defaults(tmpdir):
    """Test collect_testcases with default filespecs and basedir.

    The default basedir is the directory of the calling test_*.py
    module, and the default filespecs match scripttest_*.{py,yaml,yml}
    and scripttests/*.{py,yaml,yml}.
    """
    testdir = os.path.join(tmpdir, 'tests')
    for fname in ['scripttest_a.yaml', 'scripttests/b.yml', 'c.yaml',
                  'scripttestc.yaml']:
        _write_testcase_yaml(os.path.join(testdir, fname), fname,
                             {'cmdline': 'true'}, {'returncode': 0})
    with open(os.path.join(testdir, 'test_collect.py'), 'w') as outf:
        outf.write('from scripttestlib import collect_testcases\n'
                   'testcases = collect_testcases(granularity="programrun")\n')
    module = _exec_module_file(os.path.join(testdir, 'test_collect.py'))
    assert sorted(testcase[0] for testcase in module.testcases) == [
        'scripttest_a.yaml 1: scripttest_a.yaml',
        'scripttests/b.yml 1: scripttests/b.yml',
    ]


@pytest.mark.parametrize('modname, in_testdir', [
    ('test_x.py', True),
    ('x_test.py', True),
    # Not a test module: the closest test module is this one
    ('x.py', False),
])
def test_get_test_dir(tmpdir, modname, in_testdir):
    """Test that _get_test_dir recognizes test_*.py and *_test.py."""
    testdir = os.path.join(tmpdir, 'tests')
    os.makedirs(testdir)
    modfname = os.path.join(testdir, modname)
    with open(modfname, 'w') as outf:
        outf.write('from scripttestlib._scripttestlib import _get_test_dir\n'
                   'test_dir = _get_test_dir()\n')
    module = _exec_module_file(modfname)
    expected = (testdir if in_testdir
                else os.path.dirname(os.path.abspath(__file__)))
    assert module.test_dir == expected


def test_make_parametrized_test_functions_default_progpath(tmpdir):
    """Test that by default, the programs are searched in the parent
    directory of the test dir and then in the test dir, as with the
    default test_scripts.py, also if the path contains braces.
    """
    parentdir = os.path.join(tmpdir, 'coll{x}')
    testdir = os.path.join(parentdir, 'tests')
    os.makedirs(testdir)
    for dirname, progname, output in [
            (parentdir, 'prog-in-parent', 'prog-in-parent'),
            (testdir, 'prog-in-testdir', 'prog-in-testdir'),
            # The program in the parent directory is found first
            (parentdir, 'prog-in-both', 'prog-in-both: parent'),
            (testdir, 'prog-in-both', None),
    ]:
        progfname = os.path.join(dirname, progname)
        with open(progfname, 'w') as outf:
            outf.write(f'#! /bin/sh\necho {dirname}\n')
        os.chmod(progfname, os.stat(progfname).st_mode | stat.S_IXUSR)
        if output is not None:
            _write_testcase_yaml(
                os.path.join(testdir, f'scripttest_{progname}.yaml'), output,
                {'prog': progname}, {'stdout': f'{dirname}\n'})
    with open(os.path.join(testdir, 'test_progpath.py'), 'w') as outf:
        outf.write('from scripttestlib import (\n'
                   '    collect_testcases_by_file,'
                   ' make_parametrized_test_functions)\n'
                   'test_funcs = make_parametrized_test_functions(\n'
                   '    collect_testcases_by_file(granularity="programrun"))\n')
    module = _exec_module_file(os.path.join(testdir, 'test_progpath.py'))
    assert len(module.test_funcs) == 3
    workdir = os.path.join(tmpdir, 'work')
    os.makedirs(workdir)
    for func in module.test_funcs.values():
        # Call the generated test function with the parameters with
        # which it is parametrized
        for params in func.pytestmark[0].args[1]:
            func(*params, workdir)


def test_collect_testcases_same_module_name(tmpdir):
    """Test that same-named test case modules in different dirs differ."""
    testcases = {}
    for subdir in ['dir1', 'dir2']:
        dirname = os.path.join(tmpdir, subdir, 'scripttests')
        os.makedirs(dirname)
        content = [{
            'name': f'Test in {subdir}',
            'input': {'cmdline': f'echo {subdir}'},
            'output': {'stdout': f'{subdir}\n'},
        }]
        with open(os.path.join(dirname, 'scripttest_x.py'), 'w') as outf:
            outf.write('testcases = ' + repr(content) + '\n')
        testcases[subdir] = collect_testcases(
            'scripttests/*.py', basedir=os.path.join(tmpdir, subdir),
            granularity='programrun')
    for subdir in ['dir1', 'dir2']:
        assert len(testcases[subdir]) == 1
        assert testcases[subdir][0][0] == (
            f'scripttests/scripttest_x.py 1: Test in {subdir}')


def test_collect_testcases_dataclass(tmpdir):
    """Test a test case module with a dataclass with string annotations.

    The dataclass looks up its module in `sys.modules`, from which the
    module is removed after executing it.
    """
    dirname = os.path.join(tmpdir, 'scripttests')
    os.makedirs(dirname)
    with open(os.path.join(dirname, 'scripttest_dc.py'), 'w') as outf:
        outf.write('from __future__ import annotations\n'
                   'from dataclasses import dataclass\n'
                   '@dataclass\n'
                   'class Case:\n'
                   '    name: str\n'
                   'testcases = [{\n'
                   '    "name": Case("Dataclass").name,\n'
                   '    "input": {"cmdline": "true"},\n'
                   '    "output": {"returncode": 0},\n'
                   '}]\n')
    testcases = collect_testcases(
        'scripttests/*.py', basedir=str(tmpdir), granularity='programrun')
    assert [testcase[0] for testcase in testcases] == [
        'scripttests/scripttest_dc.py 1: Dataclass']
    assert 'scripttests.scripttest_dc' not in sys.modules


def test_make_parametrized_test_functions():
    """Test make_parametrized_test_functions generates valid test functions."""
    # Create minimal test data
    testcases_by_file = {
        'scripttest_example.yaml': [
            ('Test1', 'input1', 'outputitem1', 'expected1'),
            ('Test2', 'input2', 'outputitem2', 'expected2'),
        ],
        'tests/scripttest_foo.py': [
            ('Test3', 'input3', 'outputitem3', 'expected3'),
        ],
    }

    # Generate test functions
    test_funcs = make_parametrized_test_functions(testcases_by_file)

    # Should have one function per file
    assert len(test_funcs) == 2

    # Check function names are properly sanitized
    assert 'test_scripttest_example_yaml' in test_funcs
    assert 'test_tests_scripttest_foo_py' in test_funcs

    # Check function names and parametrize marks
    for fname, func in test_funcs.items():
        assert func.__name__ == fname
        # Should be parametrized with the test cases of the file
        assert func.pytestmark[0].args[1] == testcases_by_file[
            {'test_scripttest_example_yaml': 'scripttest_example.yaml',
             'test_tests_scripttest_foo_py': 'tests/scripttest_foo.py'}[
                 fname]]


@pytest.mark.parametrize('filename, expected_func_name', [
    ('simple.yaml', 'test_simple_yaml'),
    ('path/to/file.yaml', 'test_path_to_file_yaml'),
    ('script-test_name.yaml', 'test_script_test_name_yaml'),
    ('multiple.dots.in.name.yaml', 'test_multiple_dots_in_name_yaml'),
])
def test_make_parametrized_test_functions_filename_sanitization(
        filename, expected_func_name):
    """Test that filename sanitization works correctly."""
    testcases_by_file = {filename: [('T1', 'i1', 'o1', 'e1')]}
    test_funcs = make_parametrized_test_functions(testcases_by_file)
    assert list(test_funcs.keys()) == [expected_func_name]


def test_make_parametrized_test_functions_duplicate_names():
    """Test that file names sanitized to the same name get unique names."""
    testcases_by_file = {
        'a-b.yaml': [('T1', 'i1', 'o1', 'e1')],
        'a_b.yaml': [('T2', 'i2', 'o2', 'e2')],
        # Sanitized to the name that would be the first candidate for
        # making the name for a_b.yaml unique
        'a_b.yaml.2': [('T3', 'i3', 'o3', 'e3')],
        'a.b.yaml': [('T4', 'i4', 'o4', 'e4')],
    }
    test_funcs = make_parametrized_test_functions(testcases_by_file)
    # Files are processed in sorted order: a-b.yaml, a.b.yaml, a_b.yaml,
    # a_b.yaml.2
    assert {name: func.pytestmark[0].args[1][0][0]
            for name, func in test_funcs.items()} == {
                'test_a_b_yaml': 'T1',
                'test_a_b_yaml_3': 'T4',
                'test_a_b_yaml_4': 'T2',
                'test_a_b_yaml_2': 'T3',
            }


def _expand_value_testcases(
        testcases: list[dict[str, Any]],
        fname: str = 'fname',
) -> list[Any]:
    """Expand `testcases` of file `fname` at granularity ``value``.

    Args:
        testcases: Test case dicts
        fname: The name of the test case file

    Returns:
        A list of test case tuples (or `pytest.param` objects) as
        returned by `expand_testcases`.
    """
    return expand_testcases([(fname, testcases)], granularity='value')


def _check_testcases(testcases: list[Any], tmpdir: Any) -> None:
    """Run `check_program_run` for each of the expanded `testcases`.

    Args:
        testcases: Test case tuples as returned by `expand_testcases`
        tmpdir: The pytest `tmpdir` fixture value
    """
    for testcase in testcases:
        check_program_run(*testcase, tmpdir=str(tmpdir))


@pytest.mark.parametrize('expected', [
    {'value': 'a', 'transform-expected': {'append': '\n'}},
    'a\n',
])
def test_grouped_output_transform_not_dropped(expected, tmpdir):
    """Test that a grouped output transformation is always applied.

    The grouped transformation must be applied also when the expected
    value has a value-specific ``transform-expected``.
    """
    testcases = _expand_value_testcases([{
        'name': 'Grouped output transformation',
        'input': {'cmdline': 'echo a'},
        'output': {'stdout': expected},
        'transform': [{'output': {'stdout': {'append': 'X'}}}],
    }])
    assert len(testcases) == 1
    with pytest.raises(AssertionError):
        check_program_run(*testcases[0], tmpdir=str(tmpdir))


@pytest.mark.parametrize('test_name, exp_val', [
    ('not-contains', 'abc'),
    ('not_contains', 'abc'),
    ('not-regex DOTALL', 'a.c'),
    ('not-matches', 'a.c'),
    ('!=', 'abc\n'),
])
def test_grouped_transform_test_names(test_name, exp_val, tmpdir):
    """Test that tests in a dict are kept with grouped transformations.

    Test names with hyphens and options should be recognized, so that
    the tests are not dropped silently.
    """
    testcases = _expand_value_testcases([{
        'name': 'Grouped transformation, test name ' + test_name,
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': {test_name: exp_val, 'name': 'subtest'}},
        'transform': [{'output-actual': {'stdout': {'append': ''}}}],
    }])
    assert len(testcases) == 1
    assert testcases[0][0].endswith('(subtest): stdout')
    with pytest.raises(AssertionError):
        check_program_run(*testcases[0], tmpdir=str(tmpdir))


def test_unknown_test_name():
    """Test that an unknown test name raises ValueError."""
    # With a grouped transformation, at expansion
    with pytest.raises(ValueError, match='Unknown test "not-contain"'):
        _expand_value_testcases([{
            'input': {'cmdline': 'echo abc'},
            'output': {'stdout': {'not-contain': 'abc'}},
            'transform': [{'output-actual': {'stdout': {'append': ''}}}],
        }])


def test_dict_of_tests_with_name(tmpdir):
    """Test that "name" in a dict of tests is not treated as a test."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': {'contains': 'b', 'name': 'subtest'}},
    }])
    assert len(testcases) == 1
    assert testcases[0][3]['test'] == 'contains'
    check_program_run(*testcases[0], tmpdir=str(tmpdir))


def test_add_output_test(tmpdir, monkeypatch):
    """Test adding a custom output test with add_output_test."""
    # Restore the test registry afterwards
    monkeypatch.setattr(_scripttestlib, '_assert_funcs',
                        dict(_scripttestlib._assert_funcs))
    testcase = {
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': {'starts-with-test': 'ab'}},
    }
    with pytest.raises(ValueError, match='Unknown test'):
        _expand_value_testcases([testcase])
    _scripttestlib.add_output_test(
        'starts-with-test', lambda exp, val: val.startswith(exp))
    testcases = _expand_value_testcases([testcase])
    check_program_run(*testcases[0], tmpdir=str(tmpdir))
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': {'starts_with_test': 'b'}},
    }])
    with pytest.raises(AssertionError):
        check_program_run(*testcases[0], tmpdir=str(tmpdir))


def test_add_output_test_exported():
    """Test that add_output_test is exported from the package."""
    import scripttestlib
    assert scripttestlib.add_output_test is _scripttestlib.add_output_test


@pytest.mark.parametrize('name', [
    '==', 'equal', 'matches', 'not-matches', 'not-regex', 'contains',
    'shell', '', 'a b', None,
])
def test_add_output_test_invalid_name(name, monkeypatch):
    """Test that add_output_test rejects built-in and invalid names."""
    monkeypatch.setattr(_scripttestlib, '_assert_funcs',
                        dict(_scripttestlib._assert_funcs))
    with pytest.raises(ValueError, match='test name|built-in test'):
        _scripttestlib.add_output_test(name, lambda exp, val: True)


def test_add_output_test_replace(tmpdir, monkeypatch):
    """Test that a test added with add_output_test can be replaced."""
    monkeypatch.setattr(_scripttestlib, '_assert_funcs',
                        dict(_scripttestlib._assert_funcs))
    _scripttestlib.add_output_test('custom-test', lambda exp, val: False)
    _scripttestlib.add_output_test('custom_test', lambda exp, val: True)
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a'},
        'output': {'stdout': {'custom-test': 'a'}},
    }])
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('expected, error', [
    ({'value': 'b', 'tset': 'contains'}, 'Unrecognized key.*tset'),
    ({'value': 'b', 'test': 'contain'}, 'Unknown test "contain"'),
    ({'regex': 'x', 'transform-actual': {'append': 'x'}},
     'Expected value transformations .* mixed with other keys: regex'),
    ({'regx': 'x'}, 'Unknown test "regx"'),
    ({'regex': 'x', 'name': 'subtest', 'contain': 'x'},
     'Unknown test "contain"'),
])
def test_invalid_expected_value_dict(expected, error):
    """Test that invalid expected value dicts raise ValueError.

    The error message should contain the file name, the number and
    name of the test case.
    """
    with pytest.raises(ValueError,
                       match=r'^scripttest_x\.yaml: test case 2 \(Test\): '
                       + error):
        _expand_value_testcases(
            [
                {'defaults': {'output': {'returncode': 0}}},
                {
                    'name': 'Test',
                    'input': {'cmdline': 'echo abc'},
                    'output': {'stdout': ['abc\n', expected]},
                },
            ],
            fname='scripttest_x.yaml')


def test_transforms_dict_with_name(tmpdir):
    """Test that a file-specific transformation dict may have "name"."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a'},
        'output': {'stdout': [
            {'name': 'append b', 'transform-actual': {'append': 'b'}},
            'a\nb',
        ]},
    }])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


def test_expansion_error_context():
    """Test the context added to an error message from expansion."""
    with pytest.raises(ValueError,
                       match=r'^f\.yaml: test case 1: Unrecognized key'):
        _expand_value_testcases([{'inptu': {}}], fname='f.yaml')
    with pytest.raises(ValueError,
                       match=r'^f\.yaml: test case 2: .*not a dict'):
        _expand_value_testcases([{'defaults': {}}, 'x'], fname='f.yaml')


@pytest.mark.parametrize('testcase, error', [
    ({'input': 'echo', 'output': {'stdout': ''}},
     'Value of test case "input" .*is not a dict'),
    ({'input': [{'cmdline': 'echo'}, 'echo'], 'output': {'stdout': ''}},
     'Value of test case "input" .*is not a dict'),
    ({'input': {'cmdline': 'echo'}, 'output': 'x'},
     'Value of test case "output" is not a dict'),
    ({'input': {'cmdline': 'echo', 'files': ['a']}, 'output': {'stdout': ''}},
     'Value of "input" "files" is not a dict'),
    ({'input': {'cmdline': 'echo'}, 'output': {'stdout': ''},
      'transform': {'input': {}}},
     'Value of test case "transform" is not a list'),
    ({'input': {'cmdline': 'echo'}, 'output': {'stdout': ''},
      'transform': []},
     'Value of test case "transform" is an empty list'),
    ({'input': {'cmdline': 'echo'}, 'output': {'stdout': ''},
      'transform': [{'input': 'x'}]},
     'Value of test case "transform" "input" is not a dict'),
    ({'defaults': {'input': 'echo'}},
     'Value of "defaults" "input" is not a dict'),
    ({'defaults': 'x'},
     'Value of test case "defaults" is not a dict'),
])
def test_expansion_type_errors(testcase, error):
    """Test that values of wrong types raise ValueError with context."""
    with pytest.raises(ValueError, match=r'^f: test case 1: ' + error):
        _expand_value_testcases([testcase], fname='f')


@pytest.mark.parametrize('status, error', [
    ('xfial', 'Unknown test status "xfial"'),
    ('skipif', 'Missing condition'),
    ('skipif:  ', 'Missing condition'),
    ('fail: reason', 'Unknown test status "fail: reason"'),
])
def test_invalid_status(status, error):
    """Test that an invalid test status raises ValueError."""
    testcase = {
        'name': 'Test',
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': 'abc\n'},
    }
    with pytest.raises(ValueError,
                       match=r'^f: test case 1 \(Test\): ' + error):
        _expand_value_testcases([{**testcase, 'status': status}],
                                fname='f')
    # The mark of the preceding test case is not used
    with pytest.raises(ValueError,
                       match=r'^f: test case 2 \(Test\): ' + error):
        _expand_value_testcases([{**testcase, 'status': 'xfail'},
                                 {**testcase, 'status': status}],
                                fname='f')
    # Invalid default status
    with pytest.raises(ValueError, match=r'^f: test case 1: ' + error):
        _expand_value_testcases([{'defaults': {'status': status}}],
                                fname='f')


@pytest.mark.parametrize('status, markname, reason', [
    ('skip', 'skip', None),
    (' xfail : Reason ', 'xfail', 'Reason'),
    ('skipif: sys.version_info > (2, 0)', 'skipif', None),
])
def test_valid_status(status, markname, reason):
    """Test valid test status values."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo abc'},
        'output': {'stdout': 'abc\n'},
        'status': status,
    }])
    assert len(testcases) == 1
    mark = testcases[0].marks[0]
    assert mark.name == markname
    if reason:
        assert mark.kwargs['reason'] == reason


@pytest.mark.parametrize('input_', [
    {'cmdline': 'sleep 5'},
    # Without killing the process group, cat would keep stdout open
    {'cmdline': 'sleep 30 | cat', 'shell': True},
    # The shell exits but its background child keeps stdout open
    {'cmdline': 'sleep 30 &', 'shell': True},
])
def test_timeout(input_, tmpdir):
    """Test that a program run times out with input "timeout"."""
    testcases = _expand_value_testcases([{
        'name': 'Timeout',
        'input': {**input_, 'timeout': 0.2},
        'output': {'stdout': '', 'returncode': 0},
    }])
    assert len(testcases) == 2
    start = time.monotonic()
    with pytest.raises(pytest.fail.Exception,
                       match=(r'^fname 1: Timeout: .*'
                              r'timed out after 0.2 s: sleep')):
        check_program_run(*testcases[0], tmpdir=str(tmpdir))
    assert time.monotonic() - start < 4
    # The timed-out result is cached, so the second test of the same
    # program run fails immediately
    start = time.monotonic()
    with pytest.raises(pytest.fail.Exception, match='timed out'):
        check_program_run(*testcases[1], tmpdir=str(tmpdir))
    assert time.monotonic() - start < 0.5


def test_timeout_option(tmpdir, monkeypatch):
    """Test the default timeout and overriding it with timeout: 0."""
    monkeypatch.setattr(_scripttestlib, '_option_scripttest_timeout', 0)
    set_scripttest_timeout(0.2)
    testcases = _expand_value_testcases([
        {
            'name': 'Default timeout',
            'input': {'cmdline': 'sleep 2'},
            'output': {'returncode': 0},
        },
        {
            'name': 'No timeout',
            'input': {'cmdline': 'sleep 0.4', 'timeout': 0},
            'output': {'returncode': 0},
        },
        {
            'name': 'Shell test with default timeout',
            'input': {'cmdline': 'echo a'},
            'output': {'stdout': {'shell': 'sleep 2'}},
        },
    ])
    with pytest.raises(pytest.fail.Exception,
                       match=(r'^fname 1: Default timeout: .*'
                              r'timed out after 0.2 s')):
        check_program_run(*testcases[0], tmpdir=str(tmpdir))
    check_program_run(*testcases[1], tmpdir=str(tmpdir))
    with pytest.raises(pytest.fail.Exception,
                       match=(r'^fname 3: Shell test with default timeout:'
                              r' stdout 1: Shell command timed out after 0.2 s:'
                              r' sleep')):
        check_program_run(*testcases[2], tmpdir=str(tmpdir))


@pytest.mark.parametrize('timeout, error', [
    (0.2, (r'^fname 1: : stdout 1: Shell command timed out after 0.2 s:'
           r' sleep')),
    (0, None),
])
def test_timeout_input_shell(timeout, error, tmpdir, monkeypatch):
    """Test that input "timeout" applies to shell commands."""
    monkeypatch.setattr(_scripttestlib, '_option_scripttest_timeout', 0)
    set_scripttest_timeout(0.1)
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a', 'timeout': timeout},
        'output': {'stdout': {'shell': 'sleep 0.4'}},
    }])
    if error:
        with pytest.raises(pytest.fail.Exception, match=error):
            check_program_run(*testcases[0], tmpdir=str(tmpdir))
    else:
        check_program_run(*testcases[0], tmpdir=str(tmpdir))


@pytest.mark.parametrize('timeout', [-1, 'x', True, float('inf'),
                                     float('nan')])
def test_invalid_timeout(timeout):
    """Test that an invalid timeout raises ValueError."""
    with pytest.raises(ValueError, match='Invalid timeout'):
        _expand_value_testcases([{
            'input': {'cmdline': 'echo', 'timeout': timeout},
            'output': {'returncode': 0},
        }])
    with pytest.raises(ValueError, match='Invalid timeout'):
        set_scripttest_timeout(timeout)


def test_parse_timeout_option():
    """Test converting and checking the value of --scripttest-timeout."""
    assert _scripttestlib._parse_timeout_option('0.5') == 0.5
    assert _scripttestlib._parse_timeout_option('0') == 0
    for value in ('-1', 'inf', 'nan', 'x'):
        with pytest.raises(argparse.ArgumentTypeError):
            _scripttestlib._parse_timeout_option(value)


def test_program_run_cache_progpath(tmpdir):
    """Test that the program run cache takes into account progpath.

    The same input with a different progpath may run a different
    program, so the cached output must not be used.
    """
    for dirname in ('one', 'two'):
        os.makedirs(os.path.join(tmpdir, dirname))
        progname = os.path.join(tmpdir, dirname, 'scripttest-prog')
        with open(progname, 'w') as outf:
            outf.write(f'#! /bin/sh\necho {dirname}\n')
        os.chmod(progname, 0o755)
    input_ = {'cmdline': 'scripttest-prog'}
    for dirname in ('one', 'two'):
        check_program_run(
            'Cache', input_, 'stdout',
            {'value': dirname + '\n', 'test': '=='},
            tmpdir=str(tmpdir),
            progpath=os.path.join(tmpdir, dirname) + ':{PATH}')


def test_envvars(tmpdir, monkeypatch):
    """Test environment variable values in envvars.

    Backslashes in values should not be interpreted, the input should
    not be modified and non-string values should be converted to
    strings.
    """
    monkeypatch.setenv('SCRIPTTEST_X', r'a\1b')
    monkeypatch.setenv('SCRIPTTEST_Y', r'y\g<0>')
    input_ = {
        'cmdline': ('printenv SCRIPTTEST_X SCRIPTTEST_Y SCRIPTTEST_N'
                    ' SCRIPTTEST_D'),
        'envvars': {
            'SCRIPTTEST_X': '$SCRIPTTEST_X:c',
            'SCRIPTTEST_Y': 'z${SCRIPTTEST_Y}',
            'SCRIPTTEST_N': 5,
            'SCRIPTTEST_D': '$$SCRIPTTEST_X:$SCRIPTTEST_X',
        },
    }
    input_orig = deepcopy(input_)
    check_program_run(
        'envvars', input_, 'stdout',
        {'value': 'a\\1b:c\nzy\\g<0>\n5\n$SCRIPTTEST_X:a\\1b:c\n',
         'test': '=='},
        tmpdir=str(tmpdir))
    assert input_ == input_orig


@pytest.mark.parametrize('flags, expected', [
    ('', 0),
    (None, 0),
    ('DOTALL', re.DOTALL),
    ('re.DOTALL', re.DOTALL),
    ('DOTALL|VERBOSE', re.DOTALL | re.VERBOSE),
    (' re.DOTALL | I ', re.DOTALL | re.IGNORECASE),
    (['DOTALL', 're.VERBOSE|M'], re.DOTALL | re.VERBOSE | re.MULTILINE),
])
def test_make_re_flags(flags, expected):
    """Test converting regular expression flags."""
    assert _scripttestlib._make_re_flags(flags) == expected


@pytest.mark.parametrize('flags', [
    'DOTAL',
    'DOTALL|',
    'compile',
    '__import__("os")',
    ['DOTALL', 'X Y'],
])
def test_make_re_flags_invalid(flags):
    """Test that invalid regular expression flags raise ValueError."""
    with pytest.raises(ValueError, match='Unknown regular expression flag'):
        _scripttestlib._make_re_flags(flags)


def test_python_namespace(tmpdir):
    """Test that Python code does not modify the module namespace."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo abc'},
        'output': {
            'stdout': [
                {'python': 'return re.match("ab", value)'},
                {'python': 'global _assert_funcs\n_assert_funcs = None\n'
                           'return True'},
                {'value': 'abc', 'transform-actual': {'python':
                                                      'return value[:3]'}},
            ],
        },
    }])
    assert len(testcases) == 3
    _check_testcases(testcases, tmpdir)
    assert 'func' not in vars(_scripttestlib)
    assert isinstance(_scripttestlib._assert_funcs, dict)


def test_shell_transform_tmpdir_env(tmpdir):
    """Test that shell transformations get the tmpdir and envvars.

    Shell transformations of inputs (both input-specific and global
    ones) and of list values should run in the temporary directory and
    with the environment variables in "envvars".
    """
    testcases = _expand_value_testcases([{
        'input': {
            'cmdline': 'cat - in.txt',
            'envvars': {'SCRIPTTEST_V': 'v'},
            'stdin': {
                'value': '',
                'transform': {'shell': 'echo "$SCRIPTTEST_V"; pwd'},
            },
            'file:in.txt': 'w\n',
            # Applied before the input-specific transformation
            'transform': {'shell': 'cat; echo "$SCRIPTTEST_V"; pwd'},
        },
        'output': {
            'stdout': [
                {'value': {'shell': 'echo v; pwd; echo w; echo v; pwd'}},
                {'value': ['x', 'y'], 'test': 'in',
                 'transform-expected': {'shell': 'cat > /dev/null; pwd'},
                 'transform-actual': {'shell': 'tail -1'}},
            ],
        },
    }])
    assert len(testcases) == 2
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('input_, output', [
    # latin-1 maps bytes one to one to characters
    ({'cmdline': 'cat', 'stdin': '\xe4\xff'},
     {'stdout': '\xe4\xff'}),
    ({'cmdline': 'od -An -tx1', 'stdin': '\xff'},
     {'stdout': {'regex': r'^ *ff\n$'}}),
    ({'cmdline': 'od -An -tx1 in.txt', 'file:in.txt': '\xe4'},
     {'stdout': {'regex': r'^ *e4\n$'}}),
    ({'cmdline': "printf '\\344\\377' > out.txt", 'shell': True},
     {'file:out.txt': '\xe4\xff'}),
    ({'cmdline': "printf '\\344'", 'shell': True},
     {'stdout': [
         {'value': {'shell': "printf '\\377'"},
          'transform-expected': {'shell': "tr '\\377' '\\344'"}},
         {'shell': "test \"$(od -An -tx1)\" = ' e4'"},
     ]}),
])
def test_encoding_latin1(input_, output, tmpdir):
    """Test input and output in latin-1 (binary data)."""
    testcases = _expand_value_testcases([{
        'input': {**input_, 'encoding': 'latin-1'},
        'output': output,
    }])
    _check_testcases(testcases, tmpdir)


def test_encoding_utf8_invalid(tmpdir):
    """Test that invalid UTF-8 is represented as backslash escapes."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': "printf '\\377'; printf 'a\\377' > out.txt",
                  'shell': True},
        'output': {'stdout': '\\xff', 'file:out.txt': 'a\\xff'},
    }])
    assert len(testcases) == 2
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('encoding, error', [
    ('utf-9', 'Unknown encoding'),
    (1, 'Unknown encoding'),
    (None, 'Unknown encoding'),
    ('rot13', 'Not a text encoding'),
    ('base64', 'Not a text encoding'),
])
def test_encoding_unknown(encoding, error):
    """Test that an unknown or non-text encoding raises ValueError."""
    with pytest.raises(ValueError, match=error):
        _expand_value_testcases([{
            'input': {'cmdline': 'echo', 'encoding': encoding},
            'output': {'returncode': 0},
        }])


def test_collect_testcases_sorted(tmpdir):
    """Test that test case files are collected in sorted order."""
    names = ['scripttest_' + c for c in 'fedcba']
    for name in names:
        _write_testcase_yaml(
            os.path.join(tmpdir, name + '.yaml'), name,
            {'cmdline': 'echo'}, {'returncode': 0})
    testcases = collect_testcases('scripttest_*.yaml', basedir=str(tmpdir),
                                  granularity='value')
    assert ([testcase[0].split(':')[0] for testcase in testcases]
            == [name + '.yaml 1' for name in sorted(names)])


@pytest.mark.parametrize('input_, expected_count', [
    # No input
    (None, 1),
    ({}, 1),
    # A null item in a list of inputs uses the default input as is
    ([None, {'stdin': 'b\n'}], 2),
])
def test_default_input_only(input_, expected_count, tmpdir):
    """Test that a test case without input uses the default input.

    Such test cases previously generated no tests at all.
    """
    testcase = {
        'name': 'Default input',
        'output': {'stdout': {'regex': '^[ab]\n$'}},
    }
    if input_ is not None:
        testcase['input'] = input_
    testcases = _expand_value_testcases([
        {'defaults': {'input': {'cmdline': 'cat', 'stdin': 'a\n'},
                      'output': {'returncode': 0}}},
        # Items with only reusable definitions (or nothing) are not
        # test cases
        {'defs': [{'a': 'b'}]},
        {},
        testcase,
    ])
    assert len(testcases) == expected_count * 2
    assert testcases[0][1] == {'cmdline': 'cat', 'stdin': 'a\n'}
    _check_testcases(testcases, tmpdir)


def test_default_input_not_shared():
    """Test that test cases do not share the default input dict."""
    testcases = _expand_value_testcases([
        {'defaults': {'input': {'cmdline': 'cat', 'envvars': {'A': 'a'}}}},
        {'output': {'stdout': ''}},
        {'input': {}, 'output': {'stdout': ''}},
        {'input': {'stdin': ''}, 'output': {'stdout': ''}},
    ])
    assert len(testcases) == 3
    inputs = [testcase[1] for testcase in testcases]
    for input1, input2 in itertools.combinations(inputs, 2):
        assert input1 is not input2
        assert input1['envvars'] is not input2['envvars']


def test_cmdline_shell_tmpdir_env(tmpdir):
    """Test that shell transformations of cmdline get tmpdir and envvars.

    The shell transformations and shell values of cmdline should run in
    the temporary directory and with the environment variables in
    "envvars".
    """
    testcases = _expand_value_testcases([{
        'input': [
            {
                'cmdline': {
                    'value': 'echo',
                    'transform': {'shell': 'cat; echo " $SCRIPTTEST_V"; pwd'},
                },
                'envvars': {'SCRIPTTEST_V': 'v'},
            },
            {
                'cmdline': {
                    'value': {'shell': 'echo "echo $SCRIPTTEST_V"; pwd'},
                },
                'envvars': {'SCRIPTTEST_V': 'v'},
            },
        ],
        'output': {
            'stdout': {'value': {'shell': 'echo "v $(pwd)"'}},
        },
    }])
    assert len(testcases) == 2
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('output', [
    {'stdout': 'a\n', 'transform-actual': None},
    {'stdout': {'value': 'a\n', 'transform-actual': None}},
    {'stdout': [{'transform-actual': None}, 'a\n']},
])
def test_null_transform_actual(output, tmpdir):
    """Test that a null transform-actual is ignored."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a'},
        'output': output,
    }])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


def test_empty_transform_expected(tmpdir):
    """Test that an empty transform-expected is not taken as a test."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a'},
        'output': {'stdout': [{'transform-expected': {}}, 'a\n']},
    }])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


def test_failed_run_not_cached(tmpdir):
    """Test that a program run raising an exception is not cached."""
    run = _scripttestlib.ProgramRunner.run
    assert run('t', {'cmdline': 'echo a'}, str(tmpdir))['stdout'] == 'a\n'
    for _ in range(2):
        with pytest.raises(ValueError, match='Empty cmdline'):
            run('t', {'cmdline': ''}, str(tmpdir))


def test_file_transforms_not_applied_to_preceding(tmpdir):
    """Test that file-specific transformations apply only to later tests."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a'},
        'output': {'stdout': [
            {'not-contains': 'X'},
            'a\n',
            {'transform-actual': {'append': 'X'}},
            {'contains': 'X'},
            'a\nX',
        ]},
    }])
    assert len(testcases) == 4
    _check_testcases(testcases, tmpdir)


def test_grouped_transforms_input_list_names():
    """Test test names with a list of inputs and grouped transformations."""
    testcases = _expand_value_testcases([{
        'name': 'T',
        'input': [{'cmdline': 'echo a'}, {'cmdline': 'echo b'}],
        'output': {'returncode': 0},
        'transform': [{}, {'input': {'cmdline': {'append': ' c'}}}],
    }])
    assert [testcase[0] for testcase in testcases] == [
        f'fname 1.{inputnum}:{transnum}: T (transform {transnum}):'
        ' returncode'
        for inputnum in (1, 2) for transnum in (1, 2)]


def test_defs_ignored(tmpdir):
    """Test that "defs" in input, output and transform is ignored."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo a', 'defs': [{'x': 1}, {'y': 2}]},
        'output': {'stdout': 'a\n', 'defs': {'x': 1}},
        'transform': [{'defs': [{'x': 1}]}],
    }])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('default_input, input_, expected', [
    ({'files': {'in.txt': 'a\n'}}, {}, 'a\n'),
    ({'file:in.txt': 'a\n'}, {'files': {'in.txt': 'b\n'}}, 'b\n'),
    ({'files': {'in.txt': 'a\n'}}, {'file:in.txt': 'b\n'}, 'b\n'),
])
def test_default_input_files(default_input, input_, expected, tmpdir):
    """Test input files in default input, overridden in a test case."""
    testcases = _expand_value_testcases([
        {'defaults': {'input': {'cmdline': 'cat in.txt', **default_input}}},
        {'input': input_, 'output': {'stdout': expected}},
    ])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


def test_default_output_files(tmpdir):
    """Test output files in default output, overridden in a test case."""
    testcases = _expand_value_testcases([
        {'defaults': {'output': {'files': {'out.txt': 'a\n'}}}},
        {'input': {'cmdline': 'sh -c "echo b > out.txt"'},
         'output': {'file:out.txt': 'b\n'}},
    ])
    assert len(testcases) == 1
    _check_testcases(testcases, tmpdir)


@pytest.mark.parametrize('testcase, error', [
    ({'name': 'T', 'output': {'stdout': ''}}, 'No "input"'),
    ({'input': None, 'output': {'stdout': ''}}, 'No "input"'),
    ({'input': {'cmdline': 'echo'}}, 'No "output"'),
])
def test_missing_input_output(testcase, error):
    """Test that a test case without input or output raises ValueError."""
    with pytest.raises(ValueError, match=error):
        _expand_value_testcases([testcase])


def test_input_shell_timeout_cached(tmpdir):
    """Test that a timeout of an input shell command is cached."""
    testcases = _expand_value_testcases([{
        'name': 'T',
        'input': {
            'cmdline': 'cat',
            'stdin': {'value': {'shell': 'echo x >> count; sleep 5'}},
            'timeout': 0.2,
        },
        'output': {'stdout': '', 'stderr': '', 'returncode': 0},
    }])
    assert len(testcases) == 3
    start = time.monotonic()
    for testcase in testcases:
        with pytest.raises(pytest.fail.Exception,
                           match=(r'^fname 1: T: [a-z]+: Shell command timed'
                                  r' out after 0.2 s: echo x')):
            check_program_run(*testcase, tmpdir=str(tmpdir))
    assert time.monotonic() - start < 3
    with open(os.path.join(tmpdir, 'count')) as f:
        assert f.read() == 'x\n'


@pytest.mark.parametrize('testcase', [
    {'input': {'cmdline': 'echo', 'file:/tmp/x': ''},
     'output': {'stdout': '\n'}},
    {'input': {'cmdline': 'echo', 'files': {'a/../../x': ''}},
     'output': {'stdout': '\n'}},
    {'input': {'cmdline': 'echo'}, 'output': {'file:../x': None}},
    {'input': {'cmdline': 'echo'}, 'output': {'stdout': '\n'},
     'transform': [{'input': {'file:../x': {'append': 'x'}}}]},
])
def test_invalid_file_name(testcase):
    """Test that file names outside the temporary directory are rejected."""
    with pytest.raises(ValueError, match='Invalid file name'):
        _expand_value_testcases([testcase])


def test_invalid_file_name_value(tmpdir):
    """Test that a file value outside the temporary directory is rejected."""
    testcases = _expand_value_testcases([{
        'input': {'cmdline': 'echo'},
        'output': {'stdout': {'value': {'file': '../x'}}},
    }])
    with pytest.raises(ValueError, match='Invalid file name'):
        _check_testcases(testcases, tmpdir)


def _process_exists(pid: int) -> bool:
    """Return `True` if process `pid` exists and is not a zombie."""
    try:
        with open(f'/proc/{pid}/stat') as f:
            # The state follows the command name in parentheses
            return f.read().rpartition(')')[2].split()[0] != 'Z'
    except FileNotFoundError:
        return False


def _wait_for(cond, timeout: float = 5) -> bool:
    """Wait at most `timeout` seconds for ``cond()`` to be true."""
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def _make_ctx(tmpdir: Any, timeout: float = 0) -> Any:
    """Return a `_RunContext` for `tmpdir` with `timeout`."""
    return _scripttestlib._RunContext(
        tmpdir=str(tmpdir), env=None, encoding='utf-8', timeout=timeout)


@pytest.mark.skipif(not os.path.isdir('/proc'), reason='requires /proc')
@pytest.mark.parametrize('signum', [signal.SIGTERM, signal.SIGHUP])
def test_run_process_terminated(signum, tmpdir):
    """Test that the process group is killed when Python is terminated."""
    libdir = os.path.dirname(os.path.dirname(_scripttestlib.__file__))
    pidfile = os.path.join(tmpdir, 'pid')
    script = (
        f'import sys; sys.path.insert(0, {libdir!r})\n'
        'from scripttestlib import _scripttestlib as s\n'
        f's._run_process("echo $$ > pid; exec sleep 30", "",'
        f' s._RunContext({str(tmpdir)!r}, None, "utf-8", 0), shell=True)\n')
    proc = subprocess.Popen([sys.executable, '-c', script],
                            stderr=subprocess.DEVNULL)
    pid = None
    try:
        assert _wait_for(lambda: os.path.getsize(pidfile) > 0
                         if os.path.exists(pidfile) else False)
        with open(pidfile) as f:
            pid = int(f.read())
        proc.send_signal(signum)
        proc.wait(timeout=10)
        assert _wait_for(lambda: not _process_exists(pid))
    finally:
        proc.kill()
        if pid and _process_exists(pid):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.skipif(not shutil.which('setsid'), reason='requires setsid')
def test_timeout_escaped_descendant(tmpdir, monkeypatch):
    """Test a timeout with a descendant outside the process group.

    The descendant keeps the output pipes open, but the timeout should
    still take effect.
    """
    monkeypatch.setattr(_scripttestlib, '_pipe_close_timeout', 0.2)
    start = time.monotonic()
    try:
        with pytest.raises(_scripttestlib._ProcessTimeout):
            _scripttestlib._run_process(
                'setsid sh -c "echo \\$\\$ > pid; exec sleep 30" & sleep 30',
                '', _make_ctx(tmpdir, 0.2), shell=True)
        assert time.monotonic() - start < 5
    finally:
        pidfile = os.path.join(tmpdir, 'pid')
        if _wait_for(lambda: os.path.exists(pidfile), 2):
            with open(pidfile) as f:
                pid = f.read().strip()
            if pid:
                os.kill(int(pid), signal.SIGKILL)


@pytest.mark.skipif(not os.path.isdir('/proc'), reason='requires /proc')
def test_background_process_killed(tmpdir):
    """Test that a background process is killed after a normal exit."""
    stdout, _, _ = _scripttestlib._run_process(
        'sleep 30 > /dev/null 2>&1 & echo $!', '', _make_ctx(tmpdir),
        shell=True)
    pid = int(stdout)
    try:
        assert _wait_for(lambda: not _process_exists(pid))
    finally:
        if _process_exists(pid):
            os.kill(pid, signal.SIGKILL)
