
# `scripttestlib`: testing scripts with pytest


_(**Please note** that `scripttestlib` is not related to the
[scripttest library](https://github.com/pypa/scripttest), even though
they both help in testing command-line scripts.)_


## Introduction

`scripttestlib` is a Python module that allows writing tests for a
script (shell command) and running them with
[pytest](https://docs.pytest.org). Tests are written by specifying the
input and expected output of a shell command in one of two formats:

1. a Python data structure (a list of dictionaries) named `testcases`
   in a Python module, or
2. a YAML file with the same structure (a sequence of mappings),
   converted to the Python data structure.

You can also generate a YAML file with the
[`make-scripttest`](make-scripttest) script (see
[below](#generating-a-test-case-with-make-scripttest) for some more
information).

Known issues and planned improvements are listed in
[`ROADMAP.md`](ROADMAP.md).

### Setting up tests

The tests for a collection of scripts should be placed in a
subdirectory `tests` of the collection. The actual scripttest tests
should be in the subdirectory `tests/scripttests` (preferred) or named
with prefix `scripttest_` in `tests` (secondary). Files with the
extension `.py`, `.yaml` or `.yml` are considered in these locations.

The directory `tests` should contain the file `conftest.py` for
configuring pytest for `scripttestlib` and a
[pytest](https://docs.pytest.org) test module for running
`scripttestlib` tests, for example `test_scripts.py`. If a collection
is at the top level of this repository and if it only uses
`scripttestlib` tests and basic pytest tests that do not require any
special configuration, you can use the
[`conftest.py`](tests/conftest.py) and
[`test_scripts.py`](tests/test_scripts.py) here in
[`scripttestlib/tests`](tests) by creating symbolic links to them. If
additional configuration is needed, you can use these files as the
basis for custom files.

If you write a custom `conftest.py`, call
`scripttestlib.add_pytest_options(parser)` and
`scripttestlib.pytest_grouped_output.pytest_addoption(parser)` in its
`pytest_addoption` hook and
`scripttestlib.set_options_from_pytest_config(config)` and
`scripttestlib.pytest_grouped_output.pytest_configure(config)` in its
`pytest_configure` hook, as in [`conftest.py`](tests/conftest.py).
In a custom test module, `collect_testcases_by_file` and
`collect_testcases` by default look for the test case files in the
directory of the calling test module, and
`make_parametrized_test_functions` by default adds the parent
directory of the test module and the test module directory to
`$PATH`. The calling test module is recognized by its file name
matching `test_*.py` or `*_test.py`, the default test module patterns
of pytest; a custom pytest ini option `python_files` is ignored.
Please see the docstrings of the functions for more information.

### Running tests

`scripttestlib` tests are run with pytest:

1.  Run all `scripttestlib` tests for a collection of scripts
    (assuming that the default name of `test_scripts.py` is used for
    the test module running the tests):

    ```
    pytest -k test_scripts
    ```

2.  Run the tests only for a script `script-x`:

    ```
    pytest -k script-x
    ```

    This requires that the names of the `scripttestlib` tests for
    `script-x` contain `script-x` (see [below](#test-cases)).
    Alternatively, select the tests by the name of the test case file
    with hyphens and dots replaced with underscores: for example,
    `pytest -k scripttest_script_x` selects the tests in
    `scripttests/scripttest_script_x.yaml`.

Run the tests of each collection separately, in the directory of the
collection or by giving its `tests` directory as an argument to
pytest, for example `pytest vrt-tools/tests`. The `tests` directories
of the collections are Python packages with the same name `tests`, so
with pytest's default import mode, the test modules and `conftest.py`
files of different collections clash if they are run in a single
pytest session. Running several collections in one session may work
with `pytest --import-mode=importlib`, provided that the tests of the
collections do not rely on importing modules from the package `tests`
or on being run in the directory of the collection (for example, by
running programs as `./prog`).

A test fails if running the program to be tested takes more than 60
seconds, after which the program and its child processes are killed.
The same limit applies to each shell command in transformations,
values and tests. The timeout can be changed with the pytest option
`--scripttest-timeout=`*SECONDS* (`0` for no timeout) and for an
individual test with the input key `timeout` (see
[below](#test-cases)).

The output of the program is read until its standard output and
standard error are closed, so a child process left running in the
background that keeps them open makes the program run last until the
child exits or the timeout is reached. Other child processes left
running in the background are killed when the program exits.

### Grouped test output

By default, `scripttestlib` tests are organized by their source files
(YAML or Python files), and the pytest output displays tests grouped by
file. This provides better organization when there are many test files,
making it easier to see which test group is running.

**Example output (default short format):**

```
tests/test_scripts.py::hrt_encode_tags ...................... [ 12%]
.................................................................
tests/test_scripts.py::vrt_drop_attrs ....................... [ 45%]
.................................................................
```

#### Output format options

The appearance of grouped test headers can be controlled with the
`--scripttest-grouped-output` option, which takes one of the following
values:

- `short` (default): Simplified test names with common prefixes and
  suffixes removed (e.g., `vrt_drop_attrs` instead of
  `test_scripttest_vrt_drop_attrs_yaml`). Test case files whose names
  differ only in the extension, such as `scripttest_x.py` and
  `scripttest_x.yaml`, get the same short name; use `full` to tell
  them apart.
- `full`: Complete function names without any simplification.
- `none`: Disable grouping and use standard pytest output.

Grouping is active only at the default verbosity and with `-q`: with
`-v`, pytest shows each test on a line of its own.

#### Configurable module patterns

By default, grouping is applied only to `test_scripts*` modules. You can
customize this with the `--scripttest-grouped-modules` option, whose
value is a comma-separated list of glob patterns matched against the
file names of test modules without the directory (so a pattern for
`test_scripts.py` must also match the `.py` extension):

```
# Apply grouping to multiple module patterns
pytest --scripttest-grouped-modules=test_scripts*,test_custom*

# Apply grouping to all test_* modules
pytest --scripttest-grouped-modules=test_*
```

#### Configuration via pytest.ini

These options can be set in `pytest.ini` to apply by default:

```ini
[pytest]
addopts = --scripttest-grouped-output=full --scripttest-grouped-modules=test_scripts*,test_custom*
```


## The structure of a `scripttestlib` test

### Test cases

A `scripttestlib` test contains the following information for a single
test case:

-   `name`: A name or description of the test (`str`). This should
    contain the name of the script to make it easy to run tests for
    only a certain script.

-   `input`: A dict or a list of dicts containing input information
    for the test. If the value is a list of dicts, a separate test is
    generated for each item with the same output information.

    The input dict may contain the following keys:

    -   `name`: a name or description of the (sub-)test, mainly useful
        if `input` is a list of dicts, generating multiple tests
        (`str`)
    -   `prog`: program (script) name (`str`). The program is searched
        in `$PATH` as usual, but the test functions generated by
        `make_parametrized_test_functions` (as in the default
        [`test_scripts.py`](tests/test_scripts.py)) by default prepend
        to `$PATH` the parent directory of the test module (typically
        the directory of the script collection) and the directory of
        the test module itself, in this order, so typically the bare
        name of the script can be used.
    -   `args`: a list of command-line arguments, either a single
        string with arguments quoted as in shell, or as a list of
        unquoted strings (`str`)
    -   `cmdline`: complete command line (`str` or `dict`; see below),
        with arguments quoted as in shell (an alternative to `prog`
        and `args`)
	-   `shell`: if `True`, pass `cmdline` to shell, allowing the use
        of pipes, redirection and other features. Note that this works
        only with `cmdline`, not with `prog` and `args`.
    -   `envvars`: a dict of environment variable values, added to or
        replacing values in the original environment. A value may
        reference other environment variables with `$VAR` or `${VAR}`,
        which is replaced by the value of `VAR`. A self-reference
        considers only the value in the original environment, whereas
        other references also consider the added or replaced values. A
        literal `$` is encoded as `$$`. *Note* that the test functions
        generated by `make_parametrized_test_functions` (as in the
        default [`test_scripts.py`](tests/test_scripts.py)) prepend
        directories to `PATH` also if it is set here (see `prog`
        above).
    -   `stdin`: the content of standard input (`str` or `dict`; see below)
    -   `file:FNAME`: the content of input file FNAME (`str` or
        `dict`; see below). FNAME is relative to the temporary
        directory in which the test is run; it may contain directories
        but no `..` components.
    -   `files`: a dict of input files with file names as keys and
        values as for `file:FNAME`. Both `files` and `file:FNAME` can
        be used, but each file must be specified only once.
    -   `encoding`: the encoding of standard input, standard output,
        standard error, input and output files and the input and
        output of shell commands in values, transformations and tests
        (`str`: the name of a text encoding supported by Python;
        default: `utf-8`); see [below](#encoding-and-line-breaks)
    -   `timeout`: the maximum running time of the program and of
        each shell command in values, transformations and tests in
        seconds, after which the test fails (a finite non-negative
        `int` or `float`; `0` for no timeout); overrides the value of
        the pytest option `--scripttest-timeout` (default: 60)
    -   `transform`: transform the base content of standard input and
        all input files according to the specified options
        (`list(dict)`, `dict`, `str` or `int`). Currently the
        following options are supported:
		-   `prepend`: content to prepend to `value` (`str`); `None`
            is treated as an empty string, `int` returned intact
		-   `append`: content to append to `value` (`str`); `None`
            is treated as an empty string, `int` returned intact
		-   `filter-out`: remove the substrings matching the regular
			expression that is the value of the option. The value of
			the option may also be a list of regular expressions, in
			which case their matches are removed in order. `int` and
			`None` are returned intact.
        -   `replace`: replace a substring or regular expression match
            with a replacement. `int` and `None` are returned intact.
            The value can be a `dict`, `str` or
            `list` of `dict` or `str`. A `dict` value may contain the
            following keys (`str` and `regex` are mutually exclusive):
            -   `str`: fixed string to be replaced
            -   `regex`: regular expression whose matches are to be
                replaced
            -   `with`: replacement string (empty string if omitted);
                with regular expressions, may also refer to parts
                matching parenthesized groups as `\N` or `\g<N>` where
                _N_ is the number of the group in the regular
                expression, or to named groups (`(?P<name>regex)`) as
                `\g<name>`
            -   `count`: the number of replacements (optional;
                default: all)
            -   `reflags`: regular expression flags for `regex`: names
                of the flag constants of the Python module `re`,
                optionally prefixed by `re.`, separated by `|` or given
                as a list; e.g., `DOTALL|VERBOSE` is the same as
                `re.DOTALL|re.VERBOSE`. Alternatively, the flags can be
                suffixed to the *key* `regex` following a space, in
                which case they must not contain spaces.

            A `str` value is of the form `/`_regex_`/`_with_`/`
            replacing matches of regular expression _regex_ with
            _with_. Instead of the slash, another punctuation
            character may be used. If the value is a `list`, its each
            item is processed in order as above.
        -   `set-value`: the value to replace `value` with completely.
            An `int` can only be replaced with an `int`, whereas
            `None` can replace `str` and vice versa; other type
            combinations return the original value intact.
		-   `python`: Python 3 code to transform `value`: the body of
            a function of one argument named `value` containing the
            base value and returning the transformed value. The Python
            regular expression module `re` is available for the code.
		-   `shell`: shell command line reading `value` from standard
            input and writing the transformed value to standard
            output. The shell used is the default shell. The command
            line is executed in the temporary directory containing the
            input and output files and with the environment variables
            specified in `envvars` of `input`. *Note* that the command
            should *not* change the input and output files, as their
            values may be cached for tests with the same input. An
            `int` `value` is converted to a string for processing and
            the returned value back to `int`; a `None` is returned
            intact.

		If the value is a plain dictionary, the order of the
        transformations is not defined, so they should be independent
        of each other. If the value is a list of single-item
        dictionaries, the transformations are applied in the list
        order, each transformation to the output of the preceding one.
        If the value is a plain `str` or `int`, or a list contains a
        plain `str` or `int` (or `None`), it is treated as replacing
        the value completely (implicit `set-value`). A `null` value
        (`None`), an empty list and an empty dict mean no
        transformations; this applies also to `transform`,
        `transform-expected` and `transform-actual` in `output` and in
        expected values below, but not to grouped transformations (see
        below).

	`cmdline`, `stdin`, `file:FNAME` and the values under `files` may
    be either plain strings containing the content, or dicts of one or
    two items:

	-   `value`: the base value (obligatory), subject to
        transformations specified in `transform` (`str` or a
        single-item `dict`; see below)
	-   `transform`: options for transforming the base value to the
        actual content. The options are those listed above for all
        inputs. If transformations are defined for both specific
        inputs and for all inputs, the input-specific transformations
        are applied after the general ones. (Transformations for all
        inputs do not apply to `cmdline`.)

	The dict variant of the input could be used in conjunction with
    [defining common values that can be reused in multiple
    places](#reusable-definitions), for example.

    If the value of `value` is a single-item `dict`, it must have one
    of the following keys and value *val*, based on which the real
    input value (`str`) is generated as follows:

    -   `python`: the value returned by the Python 3 function whose
        body is *val*; the argument `value` of the function is `None`.
        The Python regular expression module `re` is available for the
        code; other modules need to be imported in the code.
    -   `shell`: the standard output produced by the shell command
        line *val*. The shell used is the default shell. The command
        line is executed in the temporary directory to which input and
        output files are generated (although they do not exist at this
        stage) and with the environment variables specified in
        `envvars`.

    For all keys except `name`, `args`, `shell`, `encoding`,
    `timeout`, `transform` and `defs`, the value for the key may be a
    list of values of the indicated type, in which case separate tests
    are generated for each combination of list items. For example,
    `{cmdline: [c1, c2], stdin: [s1, s2]}` corresponds to inputs
    `[{cmdline: c1, stdin: s1}, {cmdline: c1, stdin: s2}, {cmdline:
    c2, stdin: s1}, {cmdline: c2, stdin: s2}]`

-   `output`: Expected output for the test and options transforming
    the output:
    -   `returncode`: program return code (`int`)
    -   `stdout`: the content of standard output (`str`, `dict` or
        `list`; see below)
    -   `stderr`: the content of standard error (`str`, `dict` or
        `list`; see below)
    -   `file:FNAME`: the content of file FNAME (`str`, `dict` or
        `list`; see below); FNAME as for input files
    -   `files`: a dict of output files with file names as keys and
        values as for `file:FNAME`. Both `files` and `file:FNAME` can
        be used, but each file must be specified only once.
    -   `transform` (or `transform-expected`): transformations to be
        applied to all
        expected output values (except `returncode`) before testing;
        the same options are supported as for `input: transform`. If
        both `transform` and `transform-expected` are specified, both
        are applied, those of `transform` first.
    -   `transform-actual`: transformations to be applied to all
        actual output values (except `returncode`) before testing;
        the same options are supported as for `input: transform`

    The expected values may have several different forms:

    1. a simple scalar value, in which case the actual value is
       compared for equality with it;
    2. a dict with `value` and possibly other optional items:
	   -   `value`: the expected value (obligatory): `str`, `int`,
           `None` or a `dict` of one item (see below)
	   -   `test`: the test name: one of the values shown below; if
		   omitted, defaults to `==`, that is, equality)
       -   `name`: a name for the subtest (useful when multiple
           different test conditions are used)
       -   `reflags`: regular expression flags for regular expression
           match tests
       -   `transform` (or `transform-expected`): transformations of
           the expected value
           (same options as for input transformations above); if
           both are specified, both are applied, those of `transform`
           first
       -   `transform-actual`: transformations of the actual value
           (same options as for input transformations above)
    3. a dict with test names (see below) as keys and expected values
       as values (the value may also be a list, in which case each
       item in the list is treated as a separate value to be tested),
       and optionally `name` for a name for the subtest;
    4. a list whose items may be any of the other: all tests must
       pass; or
	5. a dict with `transform` (`transform-expected`) or
       `transform-actual` or both (but with no `value` and no other
       keys except `name`) for specifying file-specific
       transformations to be applied to all subsequent tests for the
       file after global but before value-specific transformations;
       this makes sense only when the expected value is a list with
       tests specified after the transformation item.

    Supported test names are the following, some with aliases
    (*actual* is the actual value, *expected* the expected value
    specified as the value, either directly or as the value of
    `value`):

    -   `==`, `equal`: *actual* equals *expected*
    -   `!=`, `not-equal`: *actual* is not equal to *expected*
    -   `<`, `less`: *actual* is less than *expected*
    -   `<=`, `less-equal`: *actual* is less than or equal to
        *expected*
    -   `>`, `greater`: *actual* is greater than *expected*
    -   `>=`, `greater-equal`: *actual* is greater than or equal to
        *expected*
    -   `in`: *actual* is contained in *expected*
    -   `not-in`: *actual* is not contained in *expected*
    -   `contains`: *actual* contains *expected*
    -   `not-contains`: *actual* does not contain *expected*
    -   `regex`, `matches`: *actual* matches the Python regular
        expression *expected* (using `re.search`)
    -   `not-regex`, `not-matches`: *actual* does not match the Python
        regular expression *expected* (using `re.search`)
    -   `python`: Python 3 code to test *actual*: the body of a
        function of one argument named `value` containing the actual
        value and returning `True` (when cast to `bool`) if the test
        passes. The Python regular expression module `re` is available
        for the code.
    -   `shell`: shell command line reading *actual* from standard
        input and returning true (0) if the test passes. The shell
        used is the default shell. The command line is executed in the
        temporary directory containing the input and output files and
        with the environment variables specified in `envvars` of
        `input`. The command should *not* change the input and output
        files.

    Custom tests can be added with
    `scripttestlib.add_output_test(`*name*`, `*test\_fn*`)`, where
    *test\_fn* is a function taking the expected and the actual value
    as arguments and returning a true value if the test passes.
    Hyphens and underscores in *name* are equivalent, and the names
    and aliases of the built-in tests cannot be used. Options
    following the name of a custom test in a test case (separated by
    whitespace) are ignored. As test names are checked when the test
    cases are collected, the function must be called before that: in
    `conftest.py` or in the test module before calling
    `collect_testcases_by_file` or `collect_testcases`.

    For the tests `regex` (`matches`) and `not-regex` (`not-matches`),
    a value for the `flags` parameter to the `re.search` function can
    be passed either via the value of `reflags` or appended to the
    test name, separated by whitespace. The value consists of the
    names of the flag constants of the Python module `re`, optionally
    prefixed by `re.`, separated by `|` (without spaces when appended
    to the test name); the value of `reflags` may also be a list of
    names. For example, the test name may be `regex DOTALL|VERBOSE`,
    corresponding to `re.search(`*expected*`, `*actual*`,
    re.DOTALL|re.VERBOSE)`.

    For the tests `in` and `not-in`, the expected value may be either
    `str` or `list`: if `str`, the actual value should be contained in
    the expected one, and if `list`, the actual value should be one of
    the values in the list. Note that when using a `dict` with test
    names as keys, a `list` value should be enclosed in another
    `list`, so that it is not interpreted as multiple individual `str`
    values. A `list` value is transformed by transforming each item
    separately.

    A value may also be specified as a single-item `dict` with one of
    the following keys and value *val*, based on which the expected
    value (`str`) is generated as follows:

    -   `file`: the content of the file *val* in the temporary
        directory containing the input and output files (`None` if the
        file *val* does not exist); *val* as FNAME for input files.
    -   `python`: the value returned by the Python 3 function whose
        body is *val*; the argument `value` of the function is `None`.
        The Python regular expression module `re` is available for the
        code; other modules need to be imported in the code.
    -   `shell`: the standard output produced by the shell command
        line *val*. The shell used is the default shell. The command
        line is executed in the temporary directory containing the
        input and output files and with the environment variables
        specified in `envvars` of `input`. The command should *not*
        change the input and output files.

    The value for a non-existent file is `None` in Python, and `null`,
    `~` or an empty value in YAML, so you can test that file
    `outfile.txt` does not exist as `file:outfile.txt: null` (YAML).

	Transforming actual values is useful in particular for removing
    such parts of the output that change on each run, such as
    timestamps.

	If both a value-specific `transform` (`transform-expected`) or
    `transform-actual`
    and ones affecting all values are specified, the value-specific
    ones are applied after those affecting all values. File-specific
    transformations are applied after those affecting all files but
    before value-specific transformations. If file-specific
    transformations are specified in multiple batches for a file, the
    transformations of a batch are appended to the existing list of
    transformations, and all those transformations are applied to the
    tests after the batch.

-   `transform`: Grouped transformations: a list of `dict`s of
    transformations to be applied at the same time. These are used to
    generate multiple separate tests from the same base data with
    certain transformations. Each item in the list is used to generate
    a new test (or a set of tests) with the specified transformations
    applied. For example, adding a command line argument could be
    accompanied with a change to the output.

    The `dict`s in the list can contain the following keys:

    -   `name`: descriptive name for the transformation group
        (`str`)
    -   `input`: transformations to be added to input files and
        command line (`transform`)
    -   `output` (or `output-expected`): transformations to be added
        to output (`transform-expected`)
    -   `output-actual`: transformations to be added to output
        (`transform-actual`)

    The values of `input`, `output` (`output-expected`) and `output-actual` are
    `dict`s with keys corresponding to (transformable) items in the
    `input` and `output` `dict`s of a test (files, `cmdline`, `stdin`,
    `stdout`, `stderr`, `returncode`) and values corresponding to
    transformation `dict`s or lists of them, as for `transform` of
    `input` items and `transform` (`transform-expected`) and
    `transform-actual` of `output` items.

    Grouped transformations are applied to values after global,
    file-specific and test-specific ones.

    If untransformed tests should also be generated, the list must
    also include an empty `dict` `{}`. An empty list and a `null`
    value are errors. In the `dict`s of the list, a `null`
    transformation value is an implicit `set-value` to `null`.

-   `status`: The status of the test (optional). Tests should pass by
    default, but `status` can mark otherwise. Allowed values are:

	- `skip`: the test is skipped unconditionally;
	- `skipif:`*condition*: the test is skipped if *condition*
      evaluates to `True` (see [pytest
      documentation](https://docs.pytest.org/en/latest/historical-notes.html#string-conditions)
      for more information); or
    - `xfail`: the test is expected to fail.

	The values `skip` and `xfail` may optionally be followed by a
    colon and a reason (text) for the expected failure. Other values
    are errors.

### Encoding and line breaks

Standard input, standard output, standard error and input and output
files are encoded in UTF-8, unless another encoding is specified with
the input key `encoding`. The encoding does not affect the command
line or environment variables. In the output, bytes that are invalid
in the encoding are represented as backslash escapes, such as `\xff`,
so that they make a test fail instead of causing an error. A character
in the input that cannot be encoded in the encoding causes an error.
Test case files in YAML are read in UTF-8.

The encoding `latin-1` (ISO-8859-1) maps each byte to the Unicode
character with the same code, so it can be used to test binary data or
data in an encoding other than UTF-8 byte by byte. In YAML, a byte can
then be written as the escape `\x`*NN* in a double-quoted string, for
example `"\xe4\xff"` for the bytes 0xE4 and 0xFF. The encoding can also
be specified for several test cases in [default
values](#default-values).

Line breaks are not translated, so CR LF line breaks are kept as they
are.

YAML normalizes line breaks in block scalars (`|` and `>`) and in
multi-line flow scalars to LF, so a CR has to be written as the escape
`\r` in a double-quoted string or added with a transformation, for
example:

```yaml
- name: 'CR LF'
  input:
    cmdline: cat in.txt
    file:in.txt: "a\r\nb\r\n"
  output:
    stdout:
      value: |
        a
        b
      transform:
        replace:
          str: "\n"
          with: "\r\n"
```

### Default values

The sequence of test cases may also contain items specifying default
values for the tests that follow. Default value items contain the
single key `defaults`, whose value is a mapping, which may contain
keys `input`, `output` and `status`, with values as described above.
These values become default values for the test cases that follow; the
test cases can override the values individually. For example, the YAML
specification

    - defaults:
        input:
          cmdline: echo 'test\n'
          stdin: 'test\n'
        output:
          stdout: 'test\n'
    - name: Test
      input:
        cmdline: cat

is equivalent to

    - name: Test
      input:
        cmdline: cat
        stdin: 'test\n'
      output:
        stdout: 'test\n'

A test case may also omit `input` or `output` (or have a `null` value
or an empty dict `{}` for it), in which case the default value is
used as such. If there is no default value either, a missing or
`null` value is an error, whereas `input: {}` fails only when the
test is run and `output: {}` generates no tests. A `null` item in a
list of inputs likewise stands for the default input. An item
containing only `defs` is not a test case, even if default values
exist.

Similarly, a default values item overrides the values in a possible
previous default values. To clear the default values completely, use

    - defaults: {}

### Reusable definitions

In a test specified in YAML, the sequence of test cases may contain
items defining reusable values with YAML anchors (`&`*anchor*) that
can be referenced to elsewhere via alias nodes (`*`*anchor*). These
items consist of a mapping with a single key `defs`,
whose value is sequence of items with YAML anchors. Alternatively, a
test case itself, its `input` and `output` and the items of grouped
transformations may contain `defs` with similar content; `defs` is
otherwise ignored.

For example:

    - defs:
      - &empty_output
          stdout: ''
          stderr: ''
          returncode: 0

This can be referenced in a test as follows:

    - name: Test
      input:
        cmdline: cat /dev/null
      output:
        *empty_output

This is equivalent to:

    - name: Test
      input:
        cmdline: cat /dev/null
      output:
        stdout: ''
        stderr: ''
        returncode: 0

**Note** that anchor names must be unique within a YAML file: even
though the YAML specification allows non-unique anchor names (an alias
node would refer to the nearest preceding anchor of the name), the
Python `yaml` module used in `scripttestlib` does not.

In Python code, reusable definitions need to be defined in a separate
variable (or separate variables) that can be referenced in multiple
places in the actual test cases. For example:

    _defs = {
        'empty_output': {
            'stdout': '',
            'stderr': '',
            'returncode': 0,
        },
    }
    testcases = [
        {
            'name': 'Test',
            'input': {
                'cmdline': 'cat /dev/null',
            },
            'output': _defs['empty_output'],
        },
    ]


## Test granularity

By default, each single output value generates a pytest test of its
own, with a single value assertion. Alternatively, you can group in
the same test all the value tests for an output item (such as
`stdout`) of a program run or all the tests for all output items of a
program run (test item). The granularity is specified with the custom
pytest command-line option `--scripttest-granularity`, whose value can
be `value` (default), `outputitem` or `programrun`.


## Generating a test case with `make-scripttest`

You can use the script `make-scripttest` in this directory to generate
a YAML representation of a test case based on a program run. The
output produced by the program run is considered as the expected
output.

The usage of `make-scripttest` is as follows:

`make-scripttest` `--name` *name* [ *options* ] *command* [ *args* ]
`>` *output.yaml*

The arguments are:

-   *name*: The name or description of the test.
-   *command*: The command (script or other program) to run
-   *args*: Arguments to *command*
-   *options*: One or more of the following options:
    -   `--input-files` *file* [ *file* ]: *command* uses the files
        *file* as input files; their content is recorded before the
        program run.
    -   `--output-files` *file* [ *file* ]: *command* outputs the
        files *file*: after the program run, their content is recorded
        as the expected output, in addition to standard output and
        standard error.
    -   `--environment-variables` *var* [ *var* ]: *command* uses the
        environment variables *var*: their content is recorded before
        the program run.
	-   `--use-cmdline`: output the full command as a single value
        (`cmdline`) instead of separate program (`prog`) and argument
        list (`args`)

`make-scripttest` writes to standard output a YAML description of the
program run. It can redirected to a file and used as a `scripttestlib`
test.
