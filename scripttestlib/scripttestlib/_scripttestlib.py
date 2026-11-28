#! /usr/bin/env python3


"""
Module scripttestlib._scripttestlib

The actual implementation of the scripttestlib library, a module
(Python package) for processing tests of complete scripts, for running
with pytest.

Please see ../../README.md and the docstrings of functions for more
information.
"""


# TODO:
# - Support overriding "status" (xfail, skip, skipif) in a grouped
#   transformation and in an individual test specified as a dict.


from __future__ import annotations

import argparse
import codecs
import glob
import importlib
import importlib.util
import inspect
import math
import os
import os.path
import re
import shlex
import signal
import sys
import threading
import weakref

from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
from subprocess import Popen, PIPE, TimeoutExpired
from types import ModuleType
from typing import Any

import pytest
import yaml


# A test case: a tuple (name, input, outputitem, expected), as taken
# as arguments by check_program_run; in the lists returned by
# expand_testcases, a test case with "status" is instead a pytest.param
# wrapping the tuple with a mark
_TestcaseTuple = tuple[Any, Any, Any, Any]

# Scripttest granularity: one of "value", "outputitem" or "programrun"; see the
# help text in add_pytest_option_scripttest_granularity for more information.
_option_scripttest_granularity = 'value'

# Default encoding of program input and output and files
_default_encoding = 'utf-8'

# Default timeout in seconds for program runs and shell commands; 0 for
# no timeout. See the help text in add_pytest_option_scripttest_timeout.
_default_scripttest_timeout: float = 60
_option_scripttest_timeout = _default_scripttest_timeout

# Default patterns for test case file names: scripttest{_,s/}*.{py,yaml,yml}
_testcase_filespecs_default = [
    f'scripttest{suff}*.{ext}' for suff in ('_', 's/')
    for ext in ('py', 'yaml', 'yml')]

# pytest option parsers to which the scripttestlib options have been
# added by add_pytest_options
_option_parsers = weakref.WeakSet()


def add_pytest_options(parser: pytest.Parser) -> None:
    """Add scripttestlib custom options.

    The options are --scripttest-granularity and --scripttest-timeout.

    Do nothing if the options have already been added to `parser`, so
    that the function can be called from the ``conftest.py`` files of
    several test collections run in the same pytest session.
    """
    if parser in _option_parsers:
        return
    _option_parsers.add(parser)
    # If more custom options are added for scripttestlib, handle them
    # here
    add_pytest_option_scripttest_granularity(parser)
    add_pytest_option_scripttest_timeout(parser)


def set_options_from_pytest_config(config: pytest.Config) -> None:
    """Configure scripttestlib based on custom command-line option(s)."""
    set_scripttest_granularity(config.option.scripttest_granularity)
    set_scripttest_timeout(config.option.scripttest_timeout)


def add_pytest_option_scripttest_granularity(parser):
    """Add custom option --scripttest-granularity to pytest option parser."""
    parser.getgroup('scripttestlib').addoption(
        '--scripttest-granularity',
        choices=['value', 'outputitem', 'programrun'], default='value',
        help=('Parametrize scripttestlib tests at the given granularity,'
              ' indicating what is made a pytest test of its own (from'
              ' finest to coarsest): "value" (each value to be tested'
              ' is made its own test), "outputitem" (each output item'
              ' of a program run) or "programrun" (each program run)'
              ' (default: "%(default)s").')
        )


def set_scripttest_granularity(granularity):
    """Set scripttest granularity to one of {value, outputitem, programrun}."""
    global _option_scripttest_granularity
    _option_scripttest_granularity = granularity


def _get_granularity():
    """Return the value of the custom --scripttest-granularity option"""
    return _option_scripttest_granularity


def add_pytest_option_scripttest_timeout(parser: pytest.Parser) -> None:
    """Add custom option --scripttest-timeout to pytest option parser."""
    parser.getgroup('scripttestlib').addoption(
        '--scripttest-timeout',
        type=_parse_timeout_option, default=_default_scripttest_timeout,
        metavar='SECONDS',
        help=('Fail a scripttestlib test if running the program to be'
              ' tested or a shell command in transformations, values'
              ' or tests takes more than SECONDS seconds, unless'
              ' overridden with "timeout" in the test input; 0 for no'
              ' timeout (default: %(default)s).')
        )


def _parse_timeout_option(value: str) -> float:
    """Convert and check the value of the option --scripttest-timeout.

    Args:
        value: The option value

    Returns:
        `value` as a `float`.

    Raises:
        argparse.ArgumentTypeError: If `value` is not a valid timeout
            (see `_check_timeout`).
    """
    try:
        return _check_timeout(float(value))
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def set_scripttest_timeout(timeout: float) -> None:
    """Set the default timeout of program runs and shell commands.

    The timeout is set to `timeout` seconds.

    Args:
        timeout: Timeout in seconds; 0 for no timeout

    Raises:
        ValueError: If `timeout` is not a valid timeout (see
            `_check_timeout`).
    """
    global _option_scripttest_timeout
    _option_scripttest_timeout = _check_timeout(timeout)


def _get_timeout() -> float:
    """Return the value of the custom --scripttest-timeout option."""
    return _option_scripttest_timeout


def _check_encoding(encoding: Any) -> str:
    """Return `encoding` if it is a valid text encoding name.

    Args:
        encoding: The encoding name to check

    Returns:
        `encoding`, if it is the name of a text encoding known to
        Python.

    Raises:
        ValueError: If `encoding` is not a known encoding name or if it
            is not a text encoding (such as ``rot13`` or ``base64``).
    """
    try:
        if not isinstance(encoding, str):
            raise LookupError
        codecs.lookup(encoding)
    except LookupError:
        raise ValueError(f'Unknown encoding: {encoding!r}') from None
    try:
        # Non-text codecs cannot be used with str.encode and
        # bytes.decode
        ''.encode(encoding)
        b''.decode(encoding)
    except LookupError:
        raise ValueError(f'Not a text encoding: {encoding!r}') from None
    return encoding


def _check_timeout(timeout: Any) -> float:
    """Return `timeout` if it is a valid timeout value.

    Args:
        timeout: The timeout value to check

    Returns:
        `timeout`, if it is a finite non-negative number (seconds).

    Raises:
        ValueError: If `timeout` is not a finite non-negative number.
    """
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or timeout < 0):
        raise ValueError(
            f'Invalid timeout: {timeout!r}: expected a finite non-negative'
            ' number of seconds')
    return timeout


def _get_test_dir() -> str:
    """Return the directory of the calling pytest test module.

    The test module is the closest caller in the call stack whose
    module file name (`__file__`) begins with ``test_`` or ends with
    ``_test.py``, typically ``test_scripts.py`` executing at import
    time. These are the default test module patterns of pytest; a
    custom pytest ini option ``python_files`` is ignored, as the
    pytest configuration is not available here. The path is not
    resolved, so for a test module symlinked to another directory, the
    directory of the symbolic link is returned.

    The result is not cached, as several test modules in different
    directories may call this in the same pytest session.

    Returns:
        Absolute path to the directory of the test module; if no such
        caller is found, the absolute path of the current directory.
    """
    frame = inspect.currentframe()
    while frame:
        frame_file = frame.f_globals.get('__file__', '.')
        basename = os.path.basename(frame_file)
        if basename.startswith('test_') or basename.endswith('_test.py'):
            # abspath, not realpath: test_scripts.py is typically a
            # symbolic link, and the directory of the link (the tests
            # directory of the collection) is wanted
            return os.path.dirname(os.path.abspath(frame_file))
        frame = frame.f_back
    return os.path.abspath('.')


def make_param_id(val):
    """Return a parameter id string for value `val`

    To be used as the value of the `ids` argument of
    `pytest.mark.parametrize` for generating more readable parameter
    values in test ids.
    """
    # If all values of a list or tuple are the same, use only one of them
    if (isinstance(val, (list, tuple))
            and all(item == val[0] for item in val[1:])):
        val = val[0]
    if isinstance(val, dict) and 'value' in val and 'test' in val:
        # Generate a more readable representation for the expected value
        value = val['value']
        if isinstance(value, (int, bool)) or value is None:
            value = str(value)
        if not isinstance(value, str):
            value = repr(value)
        # Abridge long values
        if len(value) > 80:
            value = value[:60] + '[...]' + value[-20:]
        return val['test'] + ':' + value
    return val if isinstance(val, str) else None


def _load_testcases_from_files(
        filespecs: Sequence[str],
        basedir: str | None,
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Load the test cases in the files matching `filespecs` in `basedir`.

    Load the test cases from the variable `testcases` of Python
    modules (with `_import_module_from_file`) and from YAML files. As
    a side effect, prepend `basedir` to `sys.path`.

    Args:
        filespecs: Glob patterns of test case files, relative to
            `basedir`; if empty, use `_testcase_filespecs_default`
        basedir: Directory in which to search for test case files; if
            `None`, use the directory of the calling pytest test module
            as detected by `_get_test_dir`

    Returns:
        A list of (filename, test case dicts) tuples, with filename
        relative to `basedir`, in the order of `filespecs` and within
        each in sorted order (so that the order does not depend on the
        file system).
    """
    if not filespecs:
        filespecs = _testcase_filespecs_default
    if basedir is None:
        basedir = _get_test_dir()

    testcases_list = []
    # Prepend basedir to sys.path (on every call), so that test case
    # modules can import helper modules from basedir; the test case
    # modules themselves are loaded with _import_module_from_file,
    # which does not need it
    sys.path[0:0] = [basedir]
    # Invalidate import caches just in case, as the Python modules might have
    # been constructed on-the-fly
    importlib.invalidate_caches()
    for filespec in filespecs:
        filespec = os.path.join(basedir, filespec)
        for fname in sorted(glob.iglob(filespec)):
            fname_rel = os.path.relpath(fname, basedir)
            # print(basedir, filespec, fname, fname_rel)
            if fname.endswith('.py'):
                # The module name (with a package prefix for a file in
                # a subdirectory) is the __name__ of the module; the
                # module is in sys.modules only while being executed
                modulename = os.path.basename(fname)[:-3]
                pkgname = os.path.dirname(fname_rel).replace('/', '.')
                if pkgname:
                    modulename = pkgname + '.' + modulename
                testcases_list.append(
                    (fname_rel,
                     _import_module_from_file(modulename, fname).testcases))
            elif fname.endswith(('.yaml', '.yml')):
                with open(fname, 'r', encoding='utf-8') as yf:
                    testcases_list.append(
                        (fname_rel, [item for items in yaml.safe_load_all(yf)
                                     for item in items]))
    return testcases_list


def _import_module_from_file(modulename: str, fname: str) -> ModuleType:
    """Import and return module `modulename` from file `fname`.

    The module is loaded from `fname` each time and it is kept in
    `sys.modules` only while executing it, so that test case modules
    with the same name in different directories (for example, in
    different test collections run in the same pytest session) do not
    get mixed up. Executing the module may need it in `sys.modules`:
    for example, a dataclass with annotations as strings looks up its
    module there.
    """
    spec = importlib.util.spec_from_file_location(modulename, fname)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    prev_module = sys.modules.get(modulename)
    sys.modules[modulename] = module
    try:
        spec.loader.exec_module(module)
    finally:
        if prev_module is None:
            del sys.modules[modulename]
        else:
            sys.modules[modulename] = prev_module
    return module


def collect_testcases(*filespecs, basedir=None, granularity=None):
    """Return a list of tuples for the test cases in `filespecs`

    Collect the test cases found in the files matching one of
    `filespecs` in the directory `basedir`. The test cases are either
    in Python modules in a variable named `testcases` or in YAML
    files. If no `filespecs` are specified, use those listed in
    `_testcase_filespecs_default`. If `basedir` is `None` (the
    default), use the directory of the pytest test module running the
    scripttestlib tests as detected by `_get_test_dir`, typically
    `test_scripts.py`.

    The output tuples have the items (name, input, outputitem,
    expected), and they can be used as parameters to
    `check_program_run`.

    In general, each item in the output tuples is a list or tuple,
    containing the values to be tested in a single pytest test,
    determined by `granularity`: ``value`` (each value to be tested is
    made its own test), ``outputitem`` (each output item of a program
    run) or ``programrun`` (each program run). If `granularity` is
    `None`, the value of the custom --scripttest-granularity
    command-line option is used. If all the
    values for name or input are the same in a tuple, the single value
    is used instead of the tuple.

    Raises:
        ValueError: As `expand_testcases`.
    """
    return expand_testcases(_load_testcases_from_files(filespecs, basedir),
                            granularity=granularity)


def collect_testcases_by_file(
        *filespecs: str,
        basedir: str | None = None,
        granularity: str | None = None,
) -> dict[str, list[_TestcaseTuple]]:
    """Return test cases grouped by file.

    Like `collect_testcases`, but returns a dict mapping filename to
    a list of test case tuples, keeping tests organized by their
    source file. This is useful for creating separate pytest test
    functions per file.

    Args:
        Same as collect_testcases()

    Returns:
        Dict mapping filename to list of (name, input, outputitem,
            expected) tuples or `pytest.param` objects wrapping them

    Raises:
        ValueError: As `expand_testcases`.
    """
    # Expand testcases per file instead of all at once
    return {
        fname: expand_testcases([(fname, testcases_dictlist)],
                                granularity=granularity)
        for fname, testcases_dictlist in _load_testcases_from_files(
            filespecs, basedir)
    }


def make_parametrized_test_functions(
        testcases_by_file: dict[str, list[_TestcaseTuple]],
        progpath: str | None = None,
) -> dict[str, Callable[..., None]]:
    """Generate pytest test functions organized by file.

    Creates a dictionary of test functions, one per file, ready to be
    registered in a test module's globals(). This enables pytest to
    display test results grouped by their source file.

    Args:
        testcases_by_file: Dict mapping filename to list of test case
            tuples or `pytest.param` objects wrapping them, as returned
            by collect_testcases_by_file()
        progpath: The program path (`$PATH`) for running the programs
            to be tested, as for `check_program_run`, with `{PATH}`
            replaced with the current value of `$PATH`. If `None`
            (default), use the parent directory of the calling pytest
            test module (as detected by `_get_test_dir`), followed by
            the directory of the module itself and the current `$PATH`
            (``'{test_dir}/..:{test_dir}:{PATH}'``), so that the
            scripts of a collection are found, before other programs
            with the same name, when the test module is in the `tests`
            subdirectory of the collection.

    Returns:
        Dict mapping function name to test function, to be added to
        the globals of the test module. The function name is
        ``test_`` followed by the file name in which each sequence of
        path separators, dots and hyphens is replaced with an
        underscore, for example ``test_scripttests_scripttest_x_yaml``
        for ``scripttests/scripttest_x.yaml``. If several file names
        result in the same function name, `_<n>` is appended to all
        but the first one (in sorted order), with the smallest integer
        `<n>` >= 2 making the name different from all other function
        names.

    Example:
        ```python
        from scripttestlib import (
            collect_testcases_by_file, make_parametrized_test_functions)

        testcases_by_file = collect_testcases_by_file()
        test_funcs = make_parametrized_test_functions(testcases_by_file)
        globals().update(test_funcs)
        ```
    """
    if progpath is None:
        # Escape braces, as progpath is used as a format string
        test_dir = _get_test_dir().replace('{', '{{').replace('}', '}}')
        progpath = f'{test_dir}/..:{test_dir}:{{PATH}}'
    base_names = {fname: 'test_' + re.sub(r'[/\\.-]+', '_', fname)
                  for fname in testcases_by_file}
    all_base_names = set(base_names.values())
    test_functions = {}
    for fname, testcases in sorted(testcases_by_file.items()):
        test_func_name = base_names[fname]
        if test_func_name in test_functions:
            # Make the name unique, also with respect to the names of
            # files not yet processed
            num = 2
            while (f'{base_names[fname]}_{num}' in test_functions
                   or f'{base_names[fname]}_{num}' in all_base_names):
                num += 1
            test_func_name = f'{base_names[fname]}_{num}'
        test_functions[test_func_name] = _make_parametrized_test_function(
            testcases, test_func_name, progpath)
    return test_functions


def _make_parametrized_test_function(
        testcases: list[_TestcaseTuple],
        func_name: str,
        progpath: str,
) -> Callable[..., None]:
    """Return a parametrized test function for a single test case file.

    Args:
        testcases: List of (name, input, outputitem, expected) tuples
            or `pytest.param` objects wrapping them, with which to
            parametrize the test function
        func_name: Name of the test function
        progpath: Program path passed to `check_program_run`
    """

    @pytest.mark.parametrize('name, input, outputitem, expected',
                             testcases, ids=make_param_id)
    def test_file(name, input, outputitem, expected, tmpdir):
        check_program_run(name, input, outputitem, expected, str(tmpdir),
                          progpath=progpath)

    test_file.__name__ = func_name
    test_file.__qualname__ = func_name
    return test_file


# Keys allowed in test cases: top level as a dict with second-level
# values as sets of strings (regular expressions)
_allowed_keys = {
    'defaults': {
        'input',
        'output',
        'status',
    },
    # Reusable definitions may contain any keys
    'defs': {
        '.*',
    },
    # name and status are not dicts
    'name': set(),
    'status': set(),
    'input': {
        'name',
        'prog',
        'args',
        'cmdline',
        'shell',
        'envvars',
        'stdin',
        'files',
        'file:.+',
        'transform',
        'timeout',
        'encoding',
        'defs',
    },
    'output': {
        'returncode',
        'stdout',
        'stderr',
        'files',
        'file:.+',
        'transform',
        'transform-expected',
        'transform-actual',
        'defs',
    },
    'transform': {
        'name',
        'input',
        'output',
        'output-expected',
        'output-actual',
        'defs',
    },
}

# Keys allowed in top level
_allowed_keys_top = set(_allowed_keys.keys())

# Input keys whose list values are not expanded to separate inputs
# (see expand_testcases)
_input_unexpanded_keys = frozenset({
    'name',
    'args',
    'shell',
    'transform',
    'timeout',
    'encoding',
    'defs',
})

# Functions for checking the values of input keys
_input_value_checks: dict[str, Callable[[Any], Any]] = {
    'timeout': _check_timeout,
    'encoding': _check_encoding,
}

# Keys allowed on the second level: regular expressions based on
# _allowed_keys
_allowed_keys_re = dict((key, re.compile('|'.join(vals)))
                        for key, vals in _allowed_keys.items())


def _check_testcase_keys(obj, branch=None):
    """Check that `obj` in `branch` of a testcase is a dict with allowed keys.

    Raise `ValueError` if `obj` is not a dict or if a non-allowed key
    or an invalid file name in a key ``file:FNAME`` is found. The
    allowed keys for each "branch" are listed in the `_allowed_keys`
    global variable above. If `branch` is `None`, treat `obj` as a
    complete testcase and check the top-level keys.
    """
    where = 'test case ' + ('top level' if branch is None else f'"{branch}"')
    _check_is_dict(obj, where)
    obj_keys = obj.keys()
    if branch is None:
        unknown = set(obj_keys) - _allowed_keys_top
    else:
        unknown = set(key for key in obj_keys
                      if not _allowed_keys_re[branch].fullmatch(key))
    _check_unknown_keys(unknown, where)
    for key in obj_keys:
        if key.startswith('file:') and branch in ('input', 'output'):
            _check_file_name(key[len('file:'):])


def _check_is_dict(obj: Any, where: str) -> None:
    """Raise `ValueError` if `obj` is not a dict.

    Args:
        obj: The object to check
        where: A description of `obj` for the error message

    Raises:
        ValueError: If `obj` is not a dict.
    """
    if not isinstance(obj, dict):
        raise ValueError(f'Value of {where} is not a dict: {obj!r}')


def _check_file_name(fname: str) -> None:
    """Raise `ValueError` if `fname` is not a valid test file name.

    Input and output files must be within the temporary directory of
    the test, so `fname` must be a relative path without ``..``
    components.

    Args:
        fname: The file name to check

    Raises:
        ValueError: If `fname` is absolute or contains ``..``.
    """
    if (not isinstance(fname, str) or os.path.isabs(fname)
            or '..' in fname.split('/')):
        raise ValueError(
            f'Invalid file name {fname!r}: expected a relative path'
            ' without ".."')


def _check_unknown_keys(unknown: set[str], where: str) -> None:
    """Raise `ValueError` if `unknown` is not empty.

    Args:
        unknown: The unknown keys found
        where: Where the keys were found, for the error message

    Raises:
        ValueError: If `unknown` is not empty.
    """
    if unknown:
        pl = 's' if len(unknown) > 1 else ''
        raise ValueError(f'Unrecognized key{pl} in {where}: '
                         + ', '.join(sorted(unknown)))


def expand_testcases(fname_testcases_dictlist, granularity=None):
    """Convert a list of (filename, test case dicts) to a list of tuples.

    The returned tuples have the items (name, input, outputitem,
    expected), and they can be used as parameters to
    `check_program_run`; the tuples of a test case with ``status`` are
    wrapped in `pytest.param` with the corresponding mark.
    `granularity` is the granularity of the generated pytest tests, as
    explained in `collect_testcases`.

    Raises:
        ValueError: If a test case is invalid: for example, it has an
            unknown key, test name or status, an invalid file name,
            timeout or encoding, or a value of a wrong type. The
            message begins with the file name and the number (and
            name) of the test case.
    """

    if granularity is None:
        granularity = _get_granularity()
    testcases = []
    default_values = {}
    item_descr_format = {
        'value': '{name}: {key}{num}',
        'outputitem': '{name}: {key}',
        'programrun': '{name}',
        }[granularity]

    def get_output_value(d):
        return d.get('output', d.get('expected'))

    def get_value(default_val, base_val):
        if default_val:
            # Make a deep copy of the default value so that overriding
            # defaults or modifying the result does not update the
            # defaults themselves (shared by test cases).
            if base_val:
                return dict_deep_update(deepcopy(default_val), base_val)
            else:
                return deepcopy(default_val)
        else:
            return base_val

    def make_subcase_tuple(subcases):
        """Convert a list of tuples to a tuple of lists (tuples)

        If all the values of the first or second item of the tuple are
        the same, make it a single value.
        """
        result = list(zip(*subcases))
        for i in range(2):
            if all(val == result[i][0] for val in result[i][1:]):
                result[i] = result[i][0]
        return result

    def make_subcases(fname, tc, tcnum, default_input, default_output):
        """Generate sub-testcases, expanding inputs and output.

        Generate sub-testcases for testcase `tc` (number `tcnum`) in
        file `fname`, with defaults `default_input` and
        `default_output`. If the input specification is a list, each
        item in it generates a separate test for each test case in the
        output. The return value is a list of tuples to be used as
        parameters to `check_program_run`.
        """
        inputs = tc.get('input')
        if not isinstance(inputs, list):
            inputs = [inputs]
        inputs = expand_inputs(inputs)
        # Name format depends on whether the input is a list or not
        name_format = ('{fname} {num:d}: {name}' if len(inputs) == 1
                       else '{fname} {num:d}.{inputnum:d}: {name}')
        if 'transform' in tc:
            name_format = name_format.replace('}:', '}:{transnum:d}:')
        # print('name_format', name_format)
        # Convert files: {FILE: ...} to file:FILE before merging with
        # the default output (converted in the same way), so that a
        # value for a file in the test case overrides the default
        # specified in the other way
        tc_output = get_output_value(tc)
        if tc_output is not None:
            _check_is_dict(tc_output, 'test case "output"')
            _convert_files_dict(tc_output, 'output')
        # print(tcnum, inputs)
        subcases = []
        tcname = tc.get('name') or ''
        for inputnum, input_ in enumerate(inputs):
            # print(tcname, inputnum, input_, file=sys.stderr)
            _convert_files_dict(input_, 'input')
            inputname = input_.get('name') or ''
            input_ = get_value(default_input, input_)
            _check_testcase_keys(input_, 'input')
            for key, check_func in _input_value_checks.items():
                if key in input_:
                    check_func(input_[key])
            output = get_value(default_output, tc_output)
            _check_testcase_keys(output, 'output')
            input_output = [(input_, output)]
            if 'transform' in tc:
                # Expand grouped transformations
                input_output = expand_grouped_transforms(
                    input_output, tc['transform'])
            for trnum, input_output_item in enumerate(input_output):
                real_input, real_output = input_output_item[0:2]
                transname = (
                    ': ' + input_output_item[2] if len(input_output_item) > 2
                    else '')
                subcase_name = (
                    tcname
                    + (f' ({inputname})' if inputname else '')
                    + (f' (transform {trnum + 1}{transname})'
                       if 'transform' in tc else ''))
                full_name = name_format.format(
                    fname=fname, num=tcnum + 1, inputnum=inputnum + 1,
                    transnum=trnum + 1, name=subcase_name)
                subcases.extend(make_output_subcases(
                    full_name, real_input, real_output))
        return subcases

    def expand_inputs(inputs):
        """Expand `inputs`: all item combinations of list-valued values.

        Return a list of input dicts generated from each item of
        `inputs` so that the result contains each combination (element
        of cross-product) of items of list-valued values.

        For example, `{cmdline: [c1, c2], stdin: [s1, s2]}` becomes
        `[{cmdline: c1, stdin: s1}, {cmdline: c1, stdin: s2},
        {cmdline: c2, stdin: s1}, {cmdline: c2, stdin: s2}]`.
        """
        expanded = []
        for input_ in inputs:
            # input_ may be None (no input or a null item in a list of
            # inputs) or empty, in which case the default input is used
            if not input_:
                expanded.append({})
                continue
            _check_is_dict(input_, 'test case "input" (or its item)')
            # Keys whose values should be expanded
            expand_keys = [
                key for key, val in input_.items()
                if key not in _input_unexpanded_keys
                and isinstance(val, list)]
            if expand_keys:
                expanded.extend(expand_input(input_, expand_keys))
            else:
                expanded.append(input_)
        return expanded

    def expand_input(input_, expand_keys):
        """Expand `input_`: return all item combinations of `expand_keys`.

        Return a list of copies of `input_` dict with one copy for
        each combination of items in the value lists of keys
        `expand_keys`.
        """
        expanded = []
        # Cross product containing tuples for all combinations of
        # indices for the values of keys in expand_keys in input_
        value_indices_iter = product(*(range(len(input_[key]))
                                       for key in expand_keys))
        for value_indices in value_indices_iter:
            # Tuple containing the actual values corresponding to
            # indices in value_indices
            values = tuple(input_[expand_keys[keynum]][index]
                           for keynum, index in enumerate(value_indices))
            expanded.append(make_input_item(input_, expand_keys,
                                            values, value_indices))
        return expanded

    def make_input_item(input_, expand_keys, values, value_indices):
        """Make and return a single input item from the arguments.

        Return a deep copy of `input_` dict with the values of keys
        listed in `expand_keys` replaced with values in tuple `values`
        (whose values are in the same order as key names in
        `expand_keys`. `value_indices` is a list of indices indicating
        the index of each value in `values` in the original list value
        in the input; it is used to add or append to the `name` of the
        input.
        """
        result = deepcopy(input_)
        # print('make_input_item', input_, values, expand_keys)
        for i, value in enumerate(values):
            # CHECK: Should we make a deep copy of value, too?
            result[expand_keys[i]] = value
            # print(i, value, expand_keys[i], result)
        # Generate a list "key1 i1, key2 i2, ..." for the expanded
        # keys and value indices, to be added as (or appended to) name
        name = ', '.join(expand_keys[keynum] + ' ' + str(index + 1)
                         for keynum, index in enumerate(value_indices))
        # If the input already has a name, append to it after a colon
        if 'name' in input_:
            name = result['name'] + ': ' + name
        result['name'] = name
        return result

    def make_output_subcases(name, input_, output):
        """Generate sub-testcases, expanding `output`

        Each test case in `output` becomes its own item, with the same
        base in `name` and the same `input_`. The return value is a
        list of tuples to be used as parameters to
        `check_program_run`.
        """
        # print('make_subcases', name, input_, output)
        result = []
        subcases = []
        for key, expected_vals in sorted(output.items()):
            # Transformations are handled below; reusable definitions
            # are not output items
            if key.startswith('transform') or key == 'defs':
                continue
            if expected_vals is None and not key.startswith('file:'):
                expected_vals = ['']
            elif not isinstance(expected_vals, list):
                expected_vals = [expected_vals]
            # Reset the values for each file if file-specific transformations
            # had been appended
            expected_trans = _get_expected_transforms(output)
            actual_trans = _add_transforms(
                [], output.get('transform-actual'))
            # print('trans', expected_trans, actual_trans)
            expected_val_count = len(expected_vals)
            for expected_val_num, expected_val in enumerate(expected_vals):
                subname = name
                if isinstance(expected_val, dict) and 'name' in expected_val:
                    subname += f' ({expected_val["name"]})'
                item_descr = item_descr_format.format(
                    name=subname, key=key,
                    num=(' ' + str(expected_val_num + 1)
                         if expected_val_count > 1 else ''))
                if isinstance(expected_val, dict):
                    kind = _get_expected_value_kind(expected_val)
                    exp_trans = _get_expected_transforms(expected_val)
                    act_trans = expected_val.get('transform-actual')
                    if kind == 'value':
                        test = expected_val.get('test', '==')
                        test, test_opts = _get_key_opts(test, expected_val)
                        exp_trans1 = expected_trans.copy()
                        act_trans1 = actual_trans.copy()
                        # print(exp_trans1, exp_trans, act_trans1, act_trans)
                        _add_transforms(exp_trans1, exp_trans)
                        _add_transforms(act_trans1, act_trans)
                        # print(exp_trans1, act_trans1)
                        # exp_trans1 = expected_trans.copy()
                        # exp_trans1.extend(exp_trans)
                        # act_trans1 = actual_trans.copy()
                        # act_trans1.extend(act_trans)
                        exp_output = {
                            'value': expected_val['value'],
                            'test': test,
                            'test-opts': test_opts,
                            'transform-expected': exp_trans1,
                            'transform-actual': act_trans1,
                        }
                        subcases.append((item_descr, input_, key, exp_output))
                    elif kind == 'transforms':
                        # File-specific transformations are appended to the
                        # global ones for all subsequent tests for this
                        # file; new lists, as the previous ones may be
                        # referred to by the preceding tests
                        expected_trans = _add_transforms(
                            expected_trans.copy(), exp_trans)
                        actual_trans = _add_transforms(
                            actual_trans.copy(), act_trans)
                    else:
                        for test_num, (test, exp_vals) in enumerate(
                                _get_expected_value_tests(expected_val),
                                start=1):
                            # print('test', test, exp_vals)
                            test, *test_opts = test.split()
                            for exp_val_num, exp_val in enumerate(exp_vals):
                                exp_output = {
                                    'value': exp_val,
                                    'test': test,
                                    'test-opts': test_opts,
                                    'transform-expected': expected_trans,
                                    'transform-actual': actual_trans,
                                }
                                # print(exp_val_num, exp_val, exp_output)
                                subitem_descr = item_descr
                                if granularity == 'value':
                                    subitem_descr += ' ' + str(test_num)
                                subcases.append(
                                    (subitem_descr, input_, key, exp_output))
                else:
                    exp_output = {
                        'value': expected_val,
                        'test': '==',
                        'transform-expected': expected_trans,
                        'transform-actual': actual_trans,
                    }
                    subcases.append((item_descr, input_, key, exp_output))
            if subcases and granularity != 'programrun':
                if granularity == 'value':
                    result.extend(subcases)
                elif granularity == 'outputitem':
                    result.append(make_subcase_tuple(subcases))
                subcases = []
        if subcases and granularity == 'programrun':
            result.append(make_subcase_tuple(subcases))
        # print('return subcases:', len(result), result)
        # for i in range(len(result)):
        #     print(len(result[i]), result[i])
        # print(len(result))
        return result

    def expand_grouped_transforms(input_outputs, transform_groups):
        """Expand grouped transformations `transform_groups` in `input_outputs`.

        Return `input_outputs` with a separate test generated for each
        input and output pair and transform group in
        `transform_groups`.

        `input_outputs` is a list of pairs (input, output): the input
        and its expected output.
        `transform_groups` is a list of dicts, each dict containing
        transformations to be applied to each (input, output) pair as
        a group. Such a dict may contain keys ``input``,
        ``output-expected`` and ``output-actual`` for adding
        transformations to input, expected output and actual output
        items.
        """
        if not isinstance(transform_groups, list):
            raise ValueError(
                'Value of test case "transform" is not a list:'
                f' {transform_groups!r}')
        if not transform_groups:
            # An empty list would silently generate no tests
            raise ValueError('Value of test case "transform" is an empty list')
        result = []
        for input_, output in input_outputs:
            for transform_group in transform_groups:
                if transform_group:
                    result.append(
                        add_transform_group(input_, output, transform_group))
                else:
                    # If the transformation is empty, return input_
                    # and output as is
                    result.append((input_, output))
        return result

    def add_transform_group(input_, output, transform_group):
        """Return copy of [`input_`, `output`] with `transform_group` added.

        Add to a deep copy of `input_` and `output` the applicable
        transformations in `transform_group` and return them as list
        of pairs or triples (lists). (The optional third item is the
        value of the ``name`` of the transformation group.)`input_`
        and `output` correspond to the dicts ``input`` and ``output``
        in a scripttestlib test.
        """
        result = [deepcopy(input_), deepcopy(output)]
        # Input and output top targets
        target_tops = {'input': result[0], 'output': result[1]}
        # print('add_transform_group', result, transform_group)
        # transform_group is a dict that may contain keys "input",
        # "output-expected" (alias "output"), "output-actual", "name"
        # and "defs" (ignored)
        _check_testcase_keys(transform_group, 'transform')
        for transform_top_name, transform_top in transform_group.items():
            if transform_top_name == 'name':
                result.append(transform_top)
                continue
            if transform_top_name == 'defs':
                continue
            _check_is_dict(transform_top,
                           f'test case "transform" "{transform_top_name}"')
            # target_top is "input" or "output"
            target_top, _, kind = transform_top_name.partition('-')
            # "output" == "output-expected"
            if target_top == 'output' and kind == '':
                kind = 'expected'
            # The key for these transformations in input_ or output:
            # "transform", "transform-expected" or "transform-actual"
            transform_key = 'transform' + (f'-{kind}' if kind else '')
            # Convert files: {FILE: ...} to file:FILE
            _convert_files_dict(transform_top,
                                'transform:' + transform_top_name)
            # print(transform_top_name, target_top, transform_key,
            #       transform_top)
            # target is test target (stdin, stdout, file, returncode),
            # transform_item the transform to be applied to it
            for target, transform_item in transform_top.items():
                # print(transform_key, target, transform_group,
                #       transform_item, result)
                if target.startswith('file:'):
                    _check_file_name(target[len('file:'):])
                # Add the transformation; if the target item does not
                # exist, default to None (non-existing)
                target_tops[target_top][target] = add_new_transform(
                    target_tops[target_top].get(target, {'value': None}),
                    transform_key, transform_item)
        # print('add_transform_group ->', result)
        return result

    def add_new_transform(target, transform_key, transform_items):
        """Append `transform_items` to `transform_key` of `target`.

        Append transformations in `transform_items` to the
        transformation type `transform_key` of `target` whose value is
        to be tested. `transformation_items` can be a dict or a list
        of dicts. Return `target` with the transformation appended.
        """
        # print("add_new_transform", transform_key, target, transform_items)
        if isinstance(target, list):
            return [add_new_transform(subtarget, transform_key, transform_items)
                    for subtarget in target]
        elif isinstance(target, dict):
            kind = _get_expected_value_kind(target)
            if kind == 'value':
                # Make the existing transformations (if any) a list,
                # to which to append
                target[transform_key] = _add_transforms(
                    [], target.get(transform_key))
            elif kind == 'transforms':
                # Return test-specific transformations (a
                # transformation dict within a list) intact
                return target
            else:
                # Dict with test names (possibly followed by options)
                # as keys, and possibly "name" for the name of the
                # subtest
                result = []
                for test_name, test_vals in _get_expected_value_tests(target):
                    for test_val in test_vals:
                        new_target = {
                            'test': test_name,
                            'value': test_val,
                        }
                        if 'name' in target:
                            new_target['name'] = target['name']
                        result.append(add_new_transform(
                            new_target, transform_key, transform_items))
                return result
        elif isinstance(target, (str, int)):
            # If target is not a dict, convert it to one, with the
            # original value as the value of key 'value'
            target = {
                'value': target,
                transform_key: [],
            }
        else:
            # print(target, transform_key, transform_items)
            raise ValueError(
                'Grouped transformations currently work only with string'
                ' values and dicts with key "value": ' + repr(target))
        if not isinstance(transform_items, list):
            transform_items = [transform_items]
        for transform_item in transform_items:
            target[transform_key].append(transform_item)
        # print("added", target)
        return target

    # print(fname_testcases_dictlist)
    for fname, testcases_dictlist in fname_testcases_dictlist:
        default_input = {}
        default_output = {}
        default_status = None
        for tcnum, tc in enumerate(testcases_dictlist):
            try:
                if not isinstance(tc, dict):
                    raise ValueError('Test case is not a dict')
                _check_testcase_keys(tc)
                if 'defaults' in tc:
                    # New defaults override (are merged to) possibly existing
                    # defaults
                    # print('Defaults:', tc['defaults'])
                    defaults = tc['defaults']
                    _check_testcase_keys(defaults, 'defaults')
                    # If defaults is empty, clear both input and output; without
                    # this, get for them would return None, so dict_deep_update
                    # would not update the values.
                    if defaults == {}:
                        defaults = {'input': {}, 'output': {}}
                        # print('Clear defaults')
                    # Convert files: {FILE: ...} to file:FILE, as in
                    # test cases
                    for key, value in (('input', defaults.get('input')),
                                       ('output', get_output_value(defaults))):
                        if value is not None:
                            _check_is_dict(value, f'"defaults" "{key}"')
                            _convert_files_dict(value, key)
                    # print(default_input, end=' -> ')
                    default_input = dict_deep_update(
                        default_input, defaults.get('input'))
                    # print(default_input)
                    # print(default_output, end=' -> ')
                    default_output = dict_deep_update(
                        deepcopy(default_output), get_output_value(defaults))
                    # print(default_output)
                    default_status = defaults.get('status')
                    # Check the status here, so that an invalid status
                    # is reported for the defaults item, also if no test
                    # case follows
                    if default_status:
                        _make_status_mark(default_status)
                    continue
                # Skip items containing only reusable definitions (or
                # nothing)
                if set(tc.keys()) <= {'defs'}:
                    continue
                for key, default in (('input', default_input),
                                     ('output', default_output)):
                    if tc.get(key) is None and not default:
                        raise ValueError(
                            f'No "{key}" in the test case and no default'
                            f' {key}')
                subcases = make_subcases(fname, tc, tcnum,
                                         default_input, default_output)
                status_value = tc.get('status') or default_status
                if status_value:
                    mark = _make_status_mark(status_value)
                    for subcase in subcases:
                        testcases.append(pytest.param(*subcase, marks=mark))
                else:
                    for subcase in subcases:
                        testcases.append(subcase)
            except ValueError as e:
                tcname = tc.get('name') if isinstance(tc, dict) else None
                raise ValueError(
                    f'{fname}: test case {tcnum + 1}'
                    + (f' ({tcname})' if tcname else '') + f': {e}'
                ) from e
    # print(len(testcases))
    return testcases


def _make_status_mark(status_value: str) -> pytest.MarkDecorator:
    """Return a pytest mark for test case status `status_value`.

    Args:
        status_value: The value of ``status`` in a test case: ``skip``
            or ``xfail``, optionally followed by a colon and a reason,
            or ``skipif`` followed by a colon and a condition

    Returns:
        The pytest mark (``skip``, ``xfail`` or ``skipif``) corresponding to
        `status_value`.

    Raises:
        ValueError: If the status is not one of the above or if
            ``skipif`` has no condition.
    """
    status, _, reason = str(status_value).partition(':')
    status = status.strip()
    reason = reason.strip() or None
    if status == 'skipif':
        if not reason:
            raise ValueError('Missing condition for test status "skipif"')
        return pytest.mark.skipif(reason)
    elif status in ('skip', 'xfail'):
        return getattr(pytest.mark, status)(reason=reason)
    raise ValueError(
        f'Unknown test status "{status_value}": expected "skip", "xfail"'
        ' or "skipif", optionally followed by a colon and a reason (for'
        ' "skipif", a condition)')


def _convert_files_dict(d, type_):
    """Convert files: {fname: ...} to file:fname: ... in dict d of type_

    type_ is "input" or "output", used only in the error message"""
    if 'files' in d:
        _check_is_dict(d['files'], f'"{type_}" "files"')
        for fname, value in d['files'].items():
            if ('file:' + fname) in d:
                raise ValueError(
                    ('Value for {type} file {fname} specified both as'
                     ' file:{fname} and as files: {{{fname}}}').format(
                         fname=fname, type=type_))
            d['file:' + fname] = value
        del d['files']


# The keys for transformations in output and expected values
_transform_keys = ('transform', 'transform-expected', 'transform-actual')
_transform_keys_set = frozenset(_transform_keys)


# The keys allowed in an expected value dict with key "value"
_expected_value_keys = {
    'value',
    'test',
    'name',
    'reflags',
    *_transform_keys,
}


def _get_expected_value_kind(value: dict[str, Any]) -> str:
    """Check the expected value dict `value` and return its kind.

    `value` is of one of the following kinds:

    1. ``value``: a dict with the key ``value``, which may also have
       the keys in `_expected_value_keys`, in which the value of
       ``test`` must be a known test name;
    2. ``transforms``: a dict without ``value`` with transformations:
       only the keys in `_transform_keys` and ``name`` are allowed; or
    3. ``tests``: a dict of tests: each key except ``name`` must be a
       known test name (possibly followed by options).

    Args:
        value: The expected value dict to check

    Returns:
        The kind of `value`: ``'value'``, ``'transforms'`` or
        ``'tests'``.

    Raises:
        ValueError: If `value` contains a key that is not allowed or an
            unknown test name.
    """
    keys = set(value.keys())
    if 'value' in value:
        _check_unknown_keys(keys - _expected_value_keys,
                            'an expected value with "value"')
        if 'test' in value:
            _canonical_test_name(value['test'])
        return 'value'
    elif keys & _transform_keys_set:
        unknown = keys - _transform_keys_set - {'name'}
        if unknown:
            raise ValueError(
                'Expected value transformations without "value" mixed with'
                ' other keys: ' + ', '.join(sorted(unknown)))
        return 'transforms'
    else:
        for key in keys - {'name'}:
            _canonical_test_name(key)
        return 'tests'


def _get_expected_value_tests(
        value: dict[str, Any]) -> list[tuple[str, list[Any]]]:
    """Return the tests in the expected value dict of tests `value`.

    Args:
        value: An expected value dict of kind ``tests`` (see
            `_get_expected_value_kind`)

    Returns:
        A list of pairs (test, values), in which test is the test
        name, possibly followed by options, and values is the list of
        the expected values for the test; the key ``name`` (the name
        of the subtest) is skipped.
    """
    return [(test, vals if isinstance(vals, list) else [vals])
            for test, vals in value.items() if test != 'name']


def _add_transforms(base: list[Any], add: Any) -> list[Any]:
    """Append the transformations `add` to the list `base`.

    Args:
        base: The list of transformations to append to (modified in
            place)
        add: The transformations to append: a dict is appended as
            single-item dicts, a list item by item and any other value
            except `None` as a single item; `None` is skipped

    Returns:
        `base` with `add` appended.
    """
    if isinstance(add, dict):
        base.extend({key: val} for key, val in add.items())
    elif isinstance(add, list):
        base.extend(add)
    elif add is not None:
        base.append(add)
    return base


def _get_expected_transforms(d: dict[str, Any]) -> list[Any]:
    """Return the transformations of expected values in `d` as a list.

    Concatenate the transformations in the values of the keys
    ``transform`` and ``transform-expected`` (in this order) of `d`,
    each normalized as by `_add_transforms`, so that both keys may be
    specified.

    Args:
        d: An output dict or an expected value dict

    Returns:
        A list of transformations.
    """
    result: list[Any] = []
    for key in ('transform', 'transform-expected'):
        _add_transforms(result, d.get(key))
    return result


def _get_key_opts(key, value_dict):
    """Return `key` and its possible space-separated options.

    Also append `value_dict['reflags']` if it exists.

    This function is used to process regular expression flags that may
    be specified either after the key ``regex`` (separated by a space)
    or as ``reflags`` in a `dict`.
    """
    key, *key_opts = key.split()
    reflags = value_dict.get('reflags', '')
    if isinstance(reflags, list):
        key_opts.extend(reflags)
    elif reflags:
        # Not split at whitespace, so that "DOTALL | VERBOSE" works
        key_opts.append(reflags)
    return key, key_opts


def dict_deep_update(a, b):
    """Recursively update dict `a` from dict `b`.

    In cases of conflict, values in `b` override those in `a`, also if
    the value in `b` is `None`; values that are dicts in both are
    updated recursively. Returns updated `a`.
    If `b` is `None`, returns `a` intact. If `a` is not a dict or `b`
    is not a non-empty dict, returns `b`: in particular, an empty dict
    `b` replaces `a`.
    Note that contents are not copied deeply, so the result typically
    contains references to parts of `b`. This needs to be kept in mind
    if modifying the result.
    Simplified from https://stackoverflow.com/a/7205107
    """
    # print('dict_deep_update', a, b)
    if b and isinstance(b, dict) and isinstance(a, dict):
        for key in b:
            if (key in a and isinstance(a[key], dict)
                    and isinstance(b[key], dict)):
                a[key] = dict_deep_update(a[key], b[key])
            else:
                a[key] = b[key]
        return a
    return b if b is not None else a


def add_output_test(name: str, test_fn: Callable[[Any, Any], Any]) -> None:
    """Add output test `name` with the binary boolean function `test_fn`.

    The test passes if ``test_fn(expected, actual)`` returns a true
    value. The test must be added before collecting the test cases
    using it, as test names are checked when the test cases are
    expanded. Adding a test with the name of a test added earlier
    replaces it. Options following the test name in a test case
    (separated by whitespace) are ignored.

    Args:
        name: The name of the test, as used in test cases; hyphens and
            underscores are equivalent
        test_fn: The test function, taking as arguments the expected
            and the actual value

    Raises:
        ValueError: If `name` is empty, contains whitespace or is the
            name or alias of a built-in test.
    """
    if not isinstance(name, str) or not name or len(name.split()) != 1:
        raise ValueError(f'Invalid test name: {name!r}')
    canonical_name = name.replace('-', '_')
    if canonical_name in _builtin_test_names:
        raise ValueError(
            f'Test name "{name}" is the name or alias of a built-in test')

    def assert_func(exp: Any, val: Any, item_descr: str, **kwargs) -> None:
        assert test_fn(exp, val)

    _assert_funcs[canonical_name] = assert_func


@dataclass(frozen=True)
class _RunContext:
    """The context of a program run for files and shell commands.

    Shell commands in values, transformations and tests are run in the
    same context as the program to be tested.

    Attributes:
        tmpdir: The working directory, containing the input and output
            files
        env: The environment variables; `None` for those of the
            current process
        encoding: The encoding of standard input and output, files and
            the input and output of shell commands
        timeout: The timeout in seconds for the program run and for
            each shell command; 0 for no timeout
    """
    tmpdir: str
    env: dict[str, str] | None
    encoding: str
    timeout: float


class ProgramRunner:

    """
    Class for running an external program and caching the results
    """

    _input = None
    _output = None

    class _Output(dict):

        """
        Class wrapping the output of a program run
        """

        def __init__(self, val, ctx: _RunContext) -> None:
            """Initialize with the dict `val` and run context `ctx`.

            Output files are read from ``ctx.tmpdir`` in
            ``ctx.encoding``; `ctx` is also used for shell commands in
            tests.
            """
            super().__init__()
            if isinstance(val, dict):
                self.update(val)
            # print('_Output', val, ctx)
            self.ctx = ctx

        def get(self, key, default=None):
            """Like dict.get, but with special treatment of keys "file:FNAME"

            If `key` is of the form "file:FNAME", return the content
            of the file ``FNAME`` in ``self.ctx.tmpdir``, or `None` if
            ``FNAME`` does not exist.
            """
            if key in self:
                return self[key]
            elif key.startswith('file:'):
                return _get_file_content(key.split(':', maxsplit=1)[1],
                                         self.ctx.tmpdir, self.ctx.encoding)
            return default

    @classmethod
    def run(cls, name, input_, tmpdir, progpath=None):
        """Run the program specified in `input_`

        The specification of `input_` is as for the scripttests in
        general: command line, environment variables, stdin and possible
        input file contents. The input and output files are located in
        `tmpdir`, and `progpath` is used as the program path. `name` is
        used only in error messages.

        Cache the output to cls._output. If the method is called with
        the same `input_` and `progpath` several times in a row, the
        cached value is returned instead of running the program again.

        If the program, or a shell command in the values or
        transformations of the input, does not finish within the
        timeout (``timeout`` in `input_` or the value of
        --scripttest-timeout), kill it and its child processes and fail
        the test (the timeout is cached as well, so that the other
        tests of the same program run fail immediately).
        """

        def get_prog_args(input_, ctx):
            shell = input_.get('shell', False)
            if 'cmdline' in input_:
                # Complete command line; shell transformations and
                # values are run in tmpdir with env
                cmdline = _make_value(input_['cmdline'], 'transform', ctx)
                if not cmdline:
                    raise ValueError('Empty cmdline in test "' + name + '"')
                if shell:
                    args = cmdline
                    prog = None
                else:
                    args = shlex.split(cmdline)
                    prog = args[0]
            else:
                # prog and/or args
                shell = False
                args = input_.get('args', [])
                # If args is a list, make a copy of it, so that _input
                # remains intact even if prog is modified below
                args = (shlex.split(args) if isinstance(args, str)
                        else args.copy())
                prog = input_.get('prog')
                if prog:
                    args[0:0] = [prog]
                elif args:
                    # If args only, prog is args[0]
                    prog = args[0]
                else:
                    raise ValueError(
                        'Missing or empty prog and args in test "' + name + '"')
            return prog, args, shell

        def make_env(input_):
            # Update environment variables
            if 'envvars' in input_ or progpath is not None:
                env = dict(os.environ)
                if 'envvars' in input_:
                    update_env(env, input_['envvars'])
                if progpath is not None:
                    env['PATH'] = progpath.format(PATH=env.get('PATH'))
            else:
                env = None
            # print(env)
            return env

        def update_env(env, new_vars):
            # Work on a copy of new_vars, so that the test input is not
            # modified; convert the values to strings (for example,
            # integers in YAML), None to an empty string
            new_vars = {var: '' if value is None else str(value)
                        for var, value in new_vars.items()}
            # Replace self-references with values from the original
            # environment; the replacement is a function, so that
            # backslashes in the value are not interpreted
            for var, value in new_vars.items():
                orig_value = env.get(var, '')
                var_re = re.escape(var)
                new_vars[var] = re.sub(
                    r'(?<!\$)\$(?:' + var_re + r'\b|\{' + var_re + r'\})',
                    lambda _mo: orig_value,
                    value)
            env.update(new_vars)
            # Replace other references with values taking into account the new
            # values
            for var in new_vars:
                env[var] = re.sub(
                    r'(?<!\$)\$(?:\w+|\{\w+\})',
                    lambda mo: env.get(mo.group(0).strip('${}'), ''),
                    env[var])
                # Replace double dollars with a single dollar
                env[var] = env[var].replace('$$', '$')
            return env

        def create_files(input_, ctx):
            input_trans = input_.get('transform', [])
            stdin = _make_value(input_.get('stdin', ''), 'transform', ctx,
                                input_trans)
            # Create input files
            for key, value in input_.items():
                if key.startswith('file:'):
                    fname = key.split(':', maxsplit=1)[1]
                    dirname = os.path.dirname(fname)
                    if dirname:
                        os.makedirs(os.path.join(ctx.tmpdir, dirname),
                                    exist_ok=True)
                    # print('create_files 0', key, value)
                    value = _make_value(value, 'transform', ctx,
                                        input_trans)
                    # print('create_files 1', key, value)
                    if value is not None:
                        # No newline translation, so that CRLF is kept
                        with open(os.path.join(ctx.tmpdir, fname), 'w',
                                  encoding=ctx.encoding, newline='') as f:
                            f.write(value)
            return stdin

        # Cache key: a copy of input_, so that changes to input_ do
        # not affect it, and progpath, which affects the program run.
        # tmpdir is not part of the key, as it differs for each pytest
        # test: the cached output keeps the context (ctx) of the
        # actual run, so output files are read and shell commands in
        # tests are run in the tmpdir of that run, which pytest keeps.
        # The key is updated only after the run, so that a run that
        # raised an exception is not cached.
        if cls._input != (input_, progpath):
            # print(input_, expected)
            timeout = input_.get('timeout')
            ctx = _RunContext(
                tmpdir=tmpdir, env=make_env(input_),
                encoding=input_.get('encoding', _default_encoding),
                timeout=_get_timeout() if timeout is None else timeout)
            try:
                prog, args, shell = get_prog_args(input_, ctx)
                stdin = create_files(input_, ctx)
                # Run the command
                # print('running', args)
                stdout, stderr, returncode = _run_process(
                    args, stdin, ctx, shell=shell)
                cls._output = cls._Output({
                    'stdout': stdout,
                    'stderr': stderr,
                    'returncode': returncode,
                }, ctx)
            except _ProcessTimeout as e:
                cls._output = e
            cls._input = (deepcopy(input_), progpath)
        if isinstance(cls._output, _ProcessTimeout):
            pytest.fail(f'{name}: {cls._output}', pytrace=False)
        return cls._output


def check_program_run(name, input_, outputitem, expected, tmpdir,
                      progpath=None):
    """Check a program run: execute a single test case.

    Arguments:
      `name`: A name or description of the test (str)
      `input_`: A dict containing input information for the test
      `outputitem`: The output item to be tested (str)
      `expected`: The expected output for the test and associated
          information (dict):
         ``value``: the actual expected value (str or int, or list for
             tests ``in`` and ``not-in``)
         ``test``: the test condition (str)
         ``test-opts``: test condition options (list): currently
             only regular expression flags
         ``transform-expected``: transformations to be applied to the
             expected value (list(dict))
         ``transform-actual` : transformations to be applied to the
             actual output value (list(dict))
      `tmpdir`: The temporary directory in which to run the tests (the
          working directory for the commands and the base directory for
          input and output files; not used if the output of the same
          program run is cached by `ProgramRunner`)
      `progpath`: The directory or directories from which to search
          for the programs (scripts) to be run. Multiple directories are
          separated with colons and `{PATH}` is replaced with the current
          value of `$PATH`. If None, use the current `$PATH`.

    Alternatively, the values of `name`, `input_`, `outputitem` and
    `expected` may be lists or tuples containing information for tests
    grouped together. For `name` and `input`, all the values of a list
    or tuple are expected to be the same and only the first value is
    used.

    Please see README.md for more details on the values of `input_` and
    `expected` (output).

    Input and output are encoded in the encoding specified with the
    key ``encoding`` in `input_` (default: UTF-8).

    If the program, or a shell command in the input, the expected
    values, the transformations or the tests, does not finish within
    the timeout, fail the test with `pytest.fail` (see
    `ProgramRunner.run`).
    """

    def getfirst(value):
        return value[0] if isinstance(value, (list, tuple)) else value

    # print("run", input_, outputitem, expected)
    output = ProgramRunner.run(
        getfirst(name), getfirst(input_), tmpdir, progpath)
    if not isinstance(outputitem, (list, tuple)):
        outputitem = [outputitem]
        expected = [expected]
    for itemnum, outputitem_item in enumerate(outputitem):
        try:
            _check_output(name, output, outputitem_item, expected[itemnum])
        except _ProcessTimeout as e:
            item_name = (name[itemnum] if isinstance(name, (list, tuple))
                         else name)
            pytest.fail(f'{item_name}: {e}', pytrace=False)


def _get_file_content(fname, dir_, encoding):
    """Return the content of file `fname` in directory `dir_`.

    The file is read in `encoding` without newline translation, so
    that CR LF line breaks are kept. Bytes invalid in `encoding` are
    represented as backslash escapes. Return `None` if the file does
    not exist.
    """
    fname = os.path.join(dir_, fname)
    if not os.path.isfile(fname):
        return None
    with open(fname, 'r', encoding=encoding, errors='backslashreplace',
              newline='') as f:
        value = f.read()
    return value


def _make_value(value, trans_key, ctx, global_trans=None,
                actual_value=None):
    """Apply possible transformations to value.

    value is the literal value or a dict containing key "value" and
    possible transformations. trans_key is the key in value dict whose
    transformations should be retrieved. ctx is the run context
    (_RunContext), used when the value of "value" is a dict with key
    "shell" and in shell transformations. global_trans is a dictionary
    of global transformations (affecting all inputs or outputs) to be
    applied before the local ones. actual_value overrides value: it is
    used when processing actual values, whose transformations are
    defined in the expected value (as actual values cannot be present in
    the test case).
    """
    # print('_make_value', repr(value), trans_key, global_trans,
    #       repr(actual_value))
    trans_value = None
    trans = None
    if isinstance(value, dict):
        trans = value.get(trans_key)
        if actual_value is not None:
            trans_value = actual_value
        elif 'value' not in value:
            raise ValueError('Missing key "value"')
        else:
            trans_value = value.get('value')
        trans_value = _handle_special_value(
            trans_value, 'input', ctx, ['python', 'shell'])
    elif actual_value is not None:
        trans_value = actual_value
    else:
        trans_value = value
    # print('_make_value before transform', repr(trans_value))
    trans_value = _transform_value(trans_value, global_trans, ctx)
    trans_value = _transform_value(trans_value, trans, ctx)
    # print('_make_value after transform', repr(trans_value))
    return trans_value


def _transform_value(value, trans, ctx):
    """Return `value` transformed according to `trans`.

    `trans` is a transformation or a list of them, in any form
    accepted by `_add_transforms`; an empty value means no
    transformations. Each transformation is a `dict` whose keys
    ``KEY`` should correspond to functions `_transform_value_KEY`
    (hyphens in ``KEY`` converted to underscores), or another value,
    treated as the value of ``set-value``. If `value` is a list, each
    item is transformed separately. `ctx` is the run context
    (`_RunContext`), used in shell transformations.

    Functions `_transform_value_KEY` should return the value intact if
    the transformation is not applicable to the type of the value.

    Raises:
        ValueError: If a transformation is unknown.
    """
    # print('_transform_value', repr(value), repr(trans))
    if not trans:
        return value
    trans = _add_transforms([], trans)
    # If value is a list, transform each item separately
    if isinstance(value, list):
        return [_transform_value(item, trans, ctx) for item in value]
    for transitem in trans:
        # If the transformation item is not a dict, treat the value as
        # the complete new value
        if not isinstance(transitem, dict):
            transitem = {'set-value': transitem}
        for transname, transval in transitem.items():
            # print(transname, transval)
            try:
                transfunc = globals()['_transform_value_'
                                      + transname.replace('-', '_')]
            except KeyError as e:
                raise ValueError('Unknown transformation "' + transname + '"')
            value = transfunc(value, transval, ctx=ctx)
    # print('->', repr(value))
    return value


def _check_output(name, output, outputitem, expected):
    """Check using an assertion if the actual values match expected.

    Arguments:
      `name`: Test name
      `output`: Actual values (ProgramRunner._Output)
      `outputitem`: The output item to be tested (str)
      `expected`: Expected value, test condition and possible options,
          and possible transformations (dict)
    """
    actual = output.get(outputitem)
    # print('_check_output', name, output, outputitem, expected, actual)
    ctx = output.ctx
    exp_val = _transform_value(
        _get_expected_value(expected, ctx),
        _get_expected_transforms(expected), ctx)
    act_val = _transform_value(
        actual, expected.get('transform-actual'), ctx)
    # print('_check_output', repr(expected), repr(actual),
    #       repr(exp_val), repr(act_val))
    _assert(expected.get('test'), exp_val, act_val, name,
            opts=expected.get('test-opts'), ctx=ctx)


def _get_expected_value(expected, ctx):
    """Return the expected value ``expected['value']``.

    A special value (a dict with the key ``file``, ``python`` or
    ``shell``) is handled with `_handle_special_value` in the run
    context `ctx` (`_RunContext`); other values are returned as is.
    """
    return _handle_special_value(expected.get('value'), 'expected', ctx)


def _handle_special_value(value, value_type, ctx, supported_keys=None):
    """Handle possible `dict` in `value`.

    If `value` is not a `dict`, return it as is.
    If `value` is a `dict`, it should have exactly one key, one of
    'file', 'python' and 'shell':
    - 'file': Return the content of the file named in the value in
      ``ctx.tmpdir``, decoded in ``ctx.encoding``, or `None` if the
      file does not exist; raise `ValueError` if the file name is
      absolute or contains ``..``.
    - 'python': Return the value generated by Python code: the return
      value of the function whose body is the value.
    - 'shell': Return the content written to stdout by the shell
      command line in the value.

    `value_type` is used in error messages (e.g. "expected"). `ctx`
    is the run context (`_RunContext`), whose `tmpdir` contains the
    file and in which the shell command is run. `supported_keys` is a
    list of supported keys; default: ``['file', 'python', 'shell']``.
    """
    if isinstance(value, dict):
        if len(value) != 1:
            raise ValueError(
                f'a dict as an {value_type} value must have exactly one key')
        if not supported_keys:
            supported_keys = ['file', 'python', 'shell']
        key = list(value.keys())[0]
        if key not in supported_keys:
            raise ValueError(
                f'a dict as an {value_type} value with key not in'
                f' {supported_keys}: {key}')
        if 'python' in value:
            return _exec_python_func(value['python'], None)
        elif 'shell' in value:
            return _exec_shell(value['shell'], '', ctx)[0]
        elif 'file' in value:
            _check_file_name(value['file'])
            return _get_file_content(value['file'], ctx.tmpdir, ctx.encoding)
    return value


def _re_search(patt, val, flags=''):
    """Wrap re.search: flags as a string (re. prefixes can be omitted)."""
    # print(patt, val, flags)
    return re.search(patt, val, flags=_make_re_flags(flags))


def _make_re_flags(flags: str | list[str] | None = '') -> int:
    """Convert regular expression `flags` to an int value.

    Args:
        flags: Names of `re` flag constants, such as ``DOTALL`` or
            ``re.DOTALL`` (the prefix ``re.`` can be omitted),
            separated by ``|``, or a list of such strings

    Returns:
        The flags combined, 0 if `flags` is empty.

    Raises:
        ValueError: If a flag name is not the name of a `re` flag.
    """
    if not flags:
        return 0
    if isinstance(flags, list):
        flags = '|'.join(flags)
    result = 0
    for name in str(flags).split('|'):
        name = name.strip()
        if name.startswith('re.'):
            name = name[3:]
        try:
            result |= re.RegexFlag[name]
        except KeyError:
            raise ValueError(
                f'Unknown regular expression flag "{name}" in "{flags}"'
            ) from None
    return result


def _re_sub(patt, repl, val, count=0, flags=''):
    """Wrap re.sub: flags as a string (re. prefixes can be omitted)."""
    return re.sub(patt, repl, val, count, flags=_make_re_flags(flags))


# Map test names to assertion function names (following _assert_)
_assert_name_map = {
    '==': 'equal',
    '!=': 'not_equal',
    '<': 'less',
    '<=': 'less_equal',
    '>': 'greater',
    '>=': 'greater_equal',
    'matches': 'regex',
    'not_matches': 'not_regex',
}


def _canonical_test_name(name: str) -> str:
    """Return the canonical name of test `name`.

    Options following the test name, separated by whitespace, are
    dropped, hyphens are replaced with underscores and aliases are
    mapped to the canonical names via `_assert_name_map`.

    Args:
        name: The test name as specified in a test case

    Returns:
        The canonical test name, a key in `_assert_funcs`.

    Raises:
        ValueError: If `name` is not the name of a known test.
    """
    parts = name.split() if isinstance(name, str) else []
    test_name = parts[0].replace('-', '_') if parts else ''
    test_name = _assert_name_map.get(test_name, test_name)
    if test_name not in _assert_funcs:
        raise ValueError(f'Unknown test "{name}"')
    return test_name


def _assert(test_name, expected, actual, item_descr, **kwargs):
    """Call the assertion function corresponding to test_name with the args."""
    # print('_assert', repr((test_name, expected, actual, item_descr, kwargs)))
    _assert_funcs[_canonical_test_name(test_name)](
        expected, actual, item_descr, **kwargs)


# Assertion functions: the first argument is the expected and the second the
# actual value. item_descr describes the test item; it is not used in the
# functions but it shows up in pytest traceback providing more information on
# the exact test within a single test case. **kwargs is used to pass
# information to functions that is not needed by all: 'opts' may be used to
# pass options to the function, such as regular expression flags, and 'ctx'
# the run context (_RunContext) for shell commands.

def _assert_equal(exp, val, item_descr, **kwargs):
    # This order or values makes the pytest value diff more natural
    assert exp == val

def _assert_not_equal(exp, val, item_descr, **kwargs):
    # This order or values makes the pytest value diff more natural
    assert exp != val

def _assert_less(exp, val, item_descr, **kwargs):
    assert val < exp

def _assert_less_equal(exp, val, item_descr, **kwargs):
    assert val <= exp

def _assert_greater(exp, val, item_descr, **kwargs):
    assert val > exp

def _assert_greater_equal(exp, val, item_descr, **kwargs):
    assert val >= exp

def _assert_in(exp, val, item_descr, **kwargs):
    assert val in exp

def _assert_not_in(exp, val, item_descr, **kwargs):
    assert val not in exp

def _assert_contains(exp, val, item_descr, **kwargs):
    assert exp in val

def _assert_not_contains(exp, val, item_descr, **kwargs):
    assert exp not in val

def _assert_regex(exp, val, item_descr, **kwargs):
    assert _re_search(exp, val, kwargs.get('opts')) is not None

def _assert_not_regex(exp, val, item_descr, **kwargs):
    assert _re_search(exp, val, kwargs.get('opts')) is None

def _assert_python(exp, val, item_descr, **kwargs):
    assert bool(_exec_python_func(exp, val)) == True

def _assert_shell(exp, val, item_descr, **kwargs):
    assert _exec_shell(exp, val, kwargs['ctx'])[2] == 0


# Assertion functions by canonical test name (as returned by
# _canonical_test_name); add_output_test adds to this
_assert_funcs: dict[str, Callable[..., None]] = {
    'equal': _assert_equal,
    'not_equal': _assert_not_equal,
    'less': _assert_less,
    'less_equal': _assert_less_equal,
    'greater': _assert_greater,
    'greater_equal': _assert_greater_equal,
    'in': _assert_in,
    'not_in': _assert_not_in,
    'contains': _assert_contains,
    'not_contains': _assert_not_contains,
    'regex': _assert_regex,
    'not_regex': _assert_not_regex,
    'python': _assert_python,
    'shell': _assert_shell,
}

# The canonical names and aliases of the built-in tests, which cannot
# be used for tests added with add_output_test
_builtin_test_names = frozenset(_assert_funcs) | frozenset(_assert_name_map)


# Value transformation functions

def _transform_value_prepend(value, prepend_value, **kwargs):
    """Return value with prepend_value prepended."""
    if value is None:
        value = ''
    elif not isinstance(value, str):
        return value
    return prepend_value + value


def _transform_value_append(value, append_value, **kwargs):
    """Return value with append_value appended."""
    if value is None:
        value = ''
    elif not isinstance(value, str):
        return value
    return value + append_value


def _transform_value_set_value(value, new_value, **kwargs):
    """Return `new_value`, discarding `value` if they have the same type."""
    return (new_value if isinstance(value, int) == isinstance(new_value, int)
            else value)


def _transform_value_filter_out(value, regexps, **kwargs):
    """Replace regexp `regexp` matches with "" `in `value`."""
    if not isinstance(value, str):
        return value
    if not isinstance(regexps, list):
        regexps = [regexps]
    for regexp in regexps:
        try:
            value = re.sub(regexp, '', value)
        except TypeError:
            pass
    return value


def _transform_value_replace(value, args, **kwargs):
    """Replace strings or regular expression matches in `value`.

    `args` can be a `dict`, `str` or `list` of `dict` or `str`. A
    `dict` value may contain the following keys: either `"str"` for
    the string to be replaced or `"regex"` for a regular expression,
    `"with"` for the replacement string (empty string if omitted), and
    optionally `"count"` for the number of replacements (default:
    all). A `str` value is of the form `/regex/with/` replacing
    matches of regular expression `regex` with `with`. Instead of the
    slash, another punctuation character may be used. If `args` is a
    `list`, each item in the list is processed in order as above.
    """
    if not isinstance(value, str):
        return value
    if isinstance(args, list):
        for item in args:
            value = _transform_value_replace(value, item)
    elif isinstance(args, str):
        if args:
            parts = args[1:].split(args[0])
            if len(parts) == 1:
                parts.append('')
            value = re.sub(parts[0], parts[1], value)
    elif isinstance(args, dict):
        repl = args.get('with', '')
        count = int(args.get('count', 0))
        if 'str' in args:
            # For str.replace, -1 replaces all
            if count == 0:
                count = -1
            value = value.replace(args['str'], repl, count)
        else:
            # Also handle cases with keys like "regex FLAGS"
            for key in args:
                if key.startswith('regex'):
                    _, opts = _get_key_opts(key, args)
                    value = _re_sub(args[key], repl, value, count, opts)
                    break
    return value


def _transform_value_python(value, code, **kwargs):
    """Return value transformed with Python code (function body)."""
    return _exec_python_func(code, value)


def _transform_value_shell(value, code, **kwargs):
    """Return value transformed with shell commands code."""
    if value is None:
        return value
    valuetype = type(value)
    value = _exec_shell(code, str(value), kwargs['ctx'])[0]
    return valuetype(value)


def _exec_python_func(code, value):
    """Execute Python code `code` (function body) with arg `value`.

    The code is executed in a namespace of its own, in which only the
    module `re` is available, so that it cannot modify (or depend on)
    the globals of this module.
    """
    funcdef = ('def func(value):\n'
               + re.sub(r'^', '    ', code, flags=re.MULTILINE))
    # print(funcdef)
    namespace = {'re': re}
    exec(funcdef, namespace)
    return namespace['func'](value)


def _exec_shell(code, stdin, ctx):
    """Execute shell `code` with `stdin` input in run context `ctx`.

    Run `code` in ``ctx.tmpdir`` with environment ``ctx.env``, and
    encode `stdin` and decode the output in ``ctx.encoding``, with
    invalid bytes in the output represented as backslash escapes.
    Return (stdout, stderr, returncode), as `_run_process`. Raise
    `_ProcessTimeout` if `code` does not finish within
    ``ctx.timeout``.
    """
    # print('_exec_shell', code, stdin, ctx)
    try:
        result = _run_process(code, stdin, ctx, shell=True)
    except _ProcessTimeout:
        raise _ProcessTimeout(ctx.timeout, code, 'Shell command') from None
    # print('->', result)
    return result


class _ProcessTimeout(Exception):
    """Exception raised when a process times out.

    `_run_process` raises it for any process, `_exec_shell` for a shell
    command in a value, transformation or test.
    """

    def __init__(self, timeout: float, cmd: str, what: str = '') -> None:
        """Initialize with `timeout`, command `cmd` and description `what`.

        The message is "[`what` ]timed out after `timeout` s: `cmd`".
        """
        super().__init__((what + ' ' if what else '')
                         + f'timed out after {timeout:g} s: {cmd}')


# Seconds to wait for the output pipes to be closed after killing a
# timed-out process group
_pipe_close_timeout: float = 5


def _exit_on_signal(signum: int, frame: Any) -> None:
    """Signal handler: exit pytest because of signal `signum`.

    `pytest.exit` raises an exception, so `_run_process` can kill the
    process group of the running process before pytest exits.
    """
    pytest.exit(f'Terminated by signal {signal.Signals(signum).name}',
                returncode=128 + signum)


@contextmanager
def _exit_on_termination_signals() -> Iterator[None]:
    """Context manager: make SIGTERM and SIGHUP exit pytest via an exception.

    By default, these signals terminate the Python process without
    running exception handlers. Processes run in a session of their
    own by `_run_process` would not receive the signal and would be
    left running. The handlers are installed only in the main thread
    (as required by `signal.signal`) and not for a signal ignored at
    the time (for example, SIGHUP with ``nohup``); the previous
    handlers are restored afterwards.
    """
    prev_handlers = {}
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGTERM, signal.SIGHUP):
            handler = signal.getsignal(sig)
            # SIG_IGN: the signal is ignored (for example, with
            # nohup); None: the handler was not installed from Python,
            # so it could not be restored
            if handler not in (signal.SIG_IGN, None):
                prev_handlers[sig] = signal.signal(sig, _exit_on_signal)
    try:
        yield
    finally:
        for sig, handler in prev_handlers.items():
            signal.signal(sig, handler)


def _run_process(
        args: str | Sequence[str],
        stdin: str,
        ctx: _RunContext,
        *,
        shell: bool = False,
) -> tuple[str, str, int]:
    """Run a process with input `stdin`, return its output and return code.

    The process is run in a session (and process group) of its own,
    so that on a timeout (or an exception, such as
    `KeyboardInterrupt`), it can be killed together with its child
    processes, such as those started by a shell or a shell script.
    Otherwise, a child process could keep the output pipes open and
    reading the output would hang. SIGTERM and SIGHUP are converted to
    an exception while the process runs, so that the process group is
    killed also then. After a normal exit, the process group is killed
    as well, so that background processes started by the process do
    not remain running. Note that the output is read until the pipes
    are closed, so a background process that keeps standard output or
    standard error open delays the return until it exits or the
    timeout is reached.

    Args:
        args: The program and its arguments (a list), or a command
            line for the shell (a string) if `shell` is `True`
        stdin: Standard input for the process
        ctx: The run context: the working directory, the environment
            variables, the encoding of `stdin` and the output (invalid
            bytes in the output are represented as backslash escapes,
            so that they make a test fail instead of raising
            `UnicodeDecodeError`) and the timeout (0 for no timeout)
        shell: Whether to run `args` with the shell

    Returns:
        A tuple (stdout, stderr, returncode).

    Raises:
        _ProcessTimeout: If the process does not finish within
            ``ctx.timeout`` seconds.
    """
    with _exit_on_termination_signals():
        proc = Popen(args, stdin=PIPE, stdout=PIPE, stderr=PIPE,
                     shell=shell, cwd=ctx.tmpdir, env=ctx.env,
                     start_new_session=True)
        try:
            stdout, stderr = proc.communicate(stdin.encode(ctx.encoding),
                                              timeout=ctx.timeout or None)
        except TimeoutExpired:
            _kill_process_group(proc)
            _close_pipes(proc)
            cmd = args if isinstance(args, str) else shlex.join(args)
            raise _ProcessTimeout(ctx.timeout, cmd) from None
        except BaseException:
            _kill_process_group(proc)
            proc.wait()
            raise
        # Kill possible background processes left running
        _kill_process_group(proc)
    return (stdout.decode(ctx.encoding, errors='backslashreplace'),
            stderr.decode(ctx.encoding, errors='backslashreplace'),
            proc.returncode)


def _close_pipes(proc: Popen) -> None:
    """Wait for the killed process `proc` and close its pipes.

    Wait at most `_pipe_close_timeout` seconds for the output pipes to
    be closed: a descendant process that has left the process group
    of `proc` (for example, with ``setsid``) may keep them open.
    """
    try:
        proc.communicate(timeout=_pipe_close_timeout)
    except TimeoutExpired:
        for pipe in (proc.stdout, proc.stderr):
            if pipe:
                pipe.close()
        proc.wait()


def _kill_process_group(proc: Popen) -> None:
    """Kill the process group of `proc` (with the id of the process)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        # The process group no longer exists
        pass
