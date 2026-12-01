
# `scripttestlib` roadmap

*This roadmap was generated with Claude Code by Claude Opus 5.5 (an AI
model by Anthropic) from an assessment of the library, with input from
the maintainer, on 2026-12-01. Its statements about the code were
checked against the code at the time.*

This document lists known issues and planned or possible improvements
to `scripttestlib`, roughly in order of priority. The items are not
commitments: they describe a possible direction and the reasoning
behind it, to help contributors and to avoid rediscovering the same
issues. For the current functionality, see [`README.md`](README.md).

In short, the preferred direction is to keep `scripttestlib` but to
restructure it: it could become a pytest [collector
plugin][pytest-nonpython] ([`pytest_collect_file`][pytest-collect-file])
with one pytest item per program run and a validated, versioned YAML
format. That would remove the generated test functions, the
grouped-output plugin, the shared [`test_scripts.py`][test-scripts] and
the symbolic links between test collections.

[pytest-nonpython]: https://docs.pytest.org/en/stable/example/nonpython.html
[pytest-collect-file]: https://docs.pytest.org/en/stable/reference/reference.html#pytest.hookspec.pytest_collect_file
[test-scripts]: tests/test_scripts.py


## Why not switch to an existing tool?

Several public tools test command-line programs from data files. The
most relevant ones (versions and activity as of November 2026):

| Tool | Status | Format / runner | Main gaps compared with `scripttestlib` |
|---|---|---|---|
| [scrut][] (Meta) | v0.5.1, very active | Rust binary; Markdown or cram `.t` transcripts | Input files via heredocs; no transformations or variants, no Python predicates; another binary to install on CSC servers |
| [testscript][] CLI ([go-internal][]) | v1.15.0, active | Go binary; txtar script with embedded files | Needs Go; sequential only; no reuse at the data level |
| [bats-core][] | v1.14.0 (July 2026), active | Bash `@test` functions | Tests are code, not data; no pytest integration |
| [pytest-workflow][] | v2.1.0, quiet since 2024 | YAML pytest plugin | No stdin, environment, transformations, update mode or timeout |
| [prysk][] + [pytest-prysk][] | 0.20.0 / 0.4.0, no core release since 2024 | `.t` transcripts, pytest plugin | Small user base |

Others ([cram][], [ShellSpec][], [commander][], [Venom][],
[trycmd][], snapshot plugins such as [syrupy][]) are unmaintained,
aimed at other kinds of testing, or require writing tests as code.

Switching would mean flattening about 15,000 lines of YAML test cases
(in [`vrt-tools/tests/scripttests`][vrt-scripttests]). Defaults,
anchors, cartesian expansion of list-valued inputs and grouped
transformations (variants) have no equivalent in these tools, so each
variant would become a test case of its own. The test files would grow
several times over and lose the “same data, one change” structure that
the VRT Tools tests rely on (`transform:` appears on about 260 lines).

What the alternatives have and `scripttestlib` lacks is mainly an
update (“bless”) mode, line-level glob or regex matching (scrut),
error positions as file and line, and maintenance by someone else.
Only scrut is a real contender, and only for new, simple test suites;
running two systems side by side would cost more than adding the
missing features here.

[scrut]: https://github.com/facebookincubator/scrut
[testscript]: https://pkg.go.dev/github.com/rogpeppe/go-internal/cmd/testscript
[go-internal]: https://github.com/rogpeppe/go-internal
[bats-core]: https://github.com/bats-core/bats-core
[pytest-workflow]: https://github.com/LUMC/pytest-workflow
[prysk]: https://github.com/prysk/prysk
[pytest-prysk]: https://github.com/prysk/pytest-prysk
[cram]: https://bitheap.org/cram/
[ShellSpec]: https://github.com/shellspec/shellspec
[commander]: https://github.com/commander-cli/commander
[Venom]: https://github.com/ovh/venom
[trycmd]: https://github.com/assert-rs/trycmd
[syrupy]: https://github.com/syrupy-project/syrupy
[vrt-scripttests]: ../vrt-tools/tests/scripttests/


## Known issues

- **Test granularity:** By default, each tested output value is a
  pytest test of its own (`--scripttest-granularity=value`), so the
  VRT Tools tests have about three pytest tests per program run, and
  pass and fail counts are inflated accordingly.
- **Run cache:** `ProgramRunner` caches only the most recent program
  run, so it helps only when the tests of a run are consecutive. With
  [`pytest-xdist`][xdist] or a random test order, programs are run
  again (the results remain correct).
- **Failure reports:** A failing check shows an assertion inside the
  library, the node ID is a long string built from parameter values
  (such as `...-input1-stdout-==:abc\n`), and the report shows
  neither the command line, the standard error, nor the location in
  the YAML file. Errors in test cases name the file and the number and
  name of the test case, but not the line.
- **Several collections in one pytest session:** The `tests`
  directories of the collections are packages with the same name, so
  they clash with pytest’s default [import mode][import-modes].
  `--import-mode=importlib` could work, but it also requires that the
  tests do not import from the `tests` package and do not depend on
  being run in the directory of the collection.
- **Fragile pytest internals:**
  [`pytest_grouped_output.py`][grouped-output] uses private attributes
  of pytest’s `TerminalReporter`, and the calling test module is found
  by inspecting the call stack (ignoring a custom `python_files`
  option).
- **No output size limit:** The output of a program is read into
  memory as a whole, so a program producing output without end can
  exhaust memory before the timeout is reached.
- **Remaining validation gaps:** Unknown transformation names are
  detected only when the test is run. A test case with `output: {}`
  and no default output generates no tests; this is documented in
  [`README.md`](README.md), but it may still be unexpected.

[xdist]: https://pytest-xdist.readthedocs.io/en/stable/distribution.html
[import-modes]: https://docs.pytest.org/en/stable/explanation/pythonpath.html#import-modes
[grouped-output]: scripttestlib/pytest_grouped_output.py


## Improvements, in order of priority

1. **Move to a collector plugin** (see
   [below](#restructuring-collection-and-processing)). This removes the
   grouped-output plugin and the call-stack inspection in
   `_get_test_dir`.
2. **One pytest item per program run, reporting all failed checks
   together.** The report should show the YAML file and line, the
   command line, the working directory, the return code, the standard
   error and a unified diff per output item. This would replace the
   granularity option and the run cache.
3. **Execution details:** use [`tmp_path`][tmp-path] instead of the
   legacy `tmpdir`; add an option to keep the temporary directories of
   failed tests; consider an optional limit for the size of the output.
   (Timeouts and the input key `encoding` already exist.)
4. **Update mode** (`--scripttest-update`): rewrite expected values
   that are literals or external golden files, and refuse to rewrite
   values built with transformations or anchors. This needs YAML
   round-tripping (for example, with [`ruamel.yaml`][ruamel]), or the
   mode can be limited to external files. This is the most valuable
   feature that the alternatives have.
5. **`requires: [cwb-encode, ...]`**, checked with `shutil.which`, to
   skip tests whose external programs are not available outside the CSC
   environment, replacing string conditions in `status: skipif`.
6. **`--scripttest-dump`**: print the expanded test cases, for
   debugging defaults, variants and expansion.
7. **`status` in grouped transformations and in individual expected
   values**, so that a single variant or check can be marked
   [`xfail` or skipped][skipping].

[tmp-path]: https://docs.pytest.org/en/stable/how-to/tmp_path.html
[ruamel]: https://pypi.org/project/ruamel.yaml/
[skipping]: https://docs.pytest.org/en/stable/how-to/skipping.html


## YAML format: evolve it, don’t replace it

YAML suits multi-line TSV data in block scalars, and anchors are
useful. The problems are semantic rather than syntactic:

- **Overloading:** `transform` means three different things depending
  on where it appears: transformations of all inputs, of a single
  value, and variants at the top level. A list means cartesian
  expansion under `input` but “all these checks” under `output`.
  `{file: x}` as a value refers to a file in the temporary directory,
  not to a file next to the YAML file.
- **Aliases:** `transform` = `transform-expected`, `output` =
  `output-expected`.
- **Keys with embedded data** (`file:FNAME`) prevent validation with a
  schema.
- **Ordered, stateful `defaults` items**, and `defs` items that exist
  only to hold anchors.
- **YAML 1.1 implicit typing:** `args: [--x, no]` yields `False`.

A possible version 2 of the format, with a top-level mapping and a
mechanical converter from version 1 (every version 1 construct maps to
a version 2 construct), using
[`scripttest_vrt_drop_attrs.yaml`][drop-attrs] as an example:

```yaml
scripttest: 2
defaults:
  expect: {returncode: 0, stderr: ''}
anchors:                          # replaces the defs items
  - &in1 !file data/input-1.vrt   # !file: relative to this YAML file
tests:
  - name: 'vrt-drop-attrs: Global --drop, multiple attrs'
    cmd: vrt-drop-attrs --drop="a,b,c"  # str: shlex.split; list: argv
    stdin: *in1
    files: {meta.tsv: '...'}            # the only form; no file:NAME keys
    expect:
      stdout: !file data/output-1yz.vrt
      files: {out.tsv: {regex: '^x\t'}} # {op: value}; scalar: equality
    normalize: [{replace: '/\d{4}-\d\d-\d\d/DATE/'}]
    matrix: {cmd: [...]}                # explicit cartesian expansion
    variants:                           # replaces top-level transform
      - {}
      - name: attrlist with spaces
        cmd: {replace: '/,/ /'}
    status: {xfail: reason}
    requires: [vrt-drop-attrs]
    timeout: 30
```

- **Validate against a [JSON Schema][json-schema] at load time.** The
  same schema would give completion and checking in editors via a
  `# yaml-language-server: $schema=...` comment (see
  [yaml-language-server][]). (Test cases are already checked when they
  are expanded, but without a schema.)
- **Report errors with YAML line numbers** from the node marks of the
  YAML loader.
- **Externalize large inputs and outputs** with `!file` (the largest
  test case files are over 80 KB); external golden files would also
  make an update mode simple.

A complete redesign, such as moving to shell transcripts, would suit
simple filters but would lose multi-file inputs and variants, so it is
not worth the migration.

[drop-attrs]: ../vrt-tools/tests/scripttests/scripttest_vrt_drop_attrs.yaml
[json-schema]: https://json-schema.org/
[yaml-language-server]: https://github.com/redhat-developer/yaml-language-server


## Restructuring collection and processing

The single module [`_scripttestlib.py`][scripttestlib-module] would
become four stages:

1. **Collector:** [`pytest_collect_file`][pytest-collect-file] matches
   `scripttest_*.{yaml,yml,py}` and returns a `ScripttestFile`
   (`pytest.File`) yielding one `ScripttestItem` (`pytest.Item`) per
   program run (see [Working with non-python tests][pytest-nonpython]).
   - Node IDs are built from test names, such as
     `scripttests/scripttest_vrt_drop_attrs.yaml::Global --drop[variant 2]`,
     and deduplicated. Unlike IDs based on indices, they keep
     [`--lf`][pytest-cache] stable when tests are added.
   - pytest’s normal output then groups tests by file, so
     [`pytest_grouped_output.py`][grouped-output] can be removed.
   - `pytest path/to/x.yaml` works directly, and
     [`pytest-xdist --dist loadfile`][xdist] gives parallelism by file.
2. **Load and normalize:** a pure function from YAML (or a Python
   `testcases` list) to typed dataclasses (such as `RunSpec`, `Check`
   and `Transform`). All expansion of defaults, matrices and variants
   happens here and can be unit-tested without pytest.
3. **Execute:** `runtest()` runs the program once (in a run context,
   as `_RunContext` now) and evaluates all checks, collecting the
   failures.
4. **Report:** `repr_failure()` and `reportinfo()` (with the YAML
   line).

Other changes:

- A registry for transformations, as already exists for tests
  (`_assert_funcs`, extended with `add_output_test`), instead of
  looking up `_transform_value_*` functions in `globals()`; this would
  also allow checking transformation names at expansion.
- Compile Python snippets once (they already run in a namespace of
  their own).
- Remove module-level state: the granularity and timeout globals, the
  class-level run cache and the modification of `sys.path`.

**Tradeoffs:** Custom items do not get fixtures, so the temporary
directory has to come from `config._tmp_path_factory` (private but
long stable) or from own `tempfile` handling. For multiple failures per
program run, an aggregated report is simpler and independent of the
pytest version; pytest’s [subtests][pytest-subtests] (built in since
pytest 9.0) are the alternative if separate pass and fail counts are
wanted.

Python `testcases` modules keep working: the collector loads them as
now, and they go through the same normalizer.

[scripttestlib-module]: scripttestlib/_scripttestlib.py
[pytest-cache]: https://docs.pytest.org/en/stable/how-to/cache.html
[pytest-subtests]: https://docs.pytest.org/en/stable/how-to/subtests.html


## Replacing the symbolic links

Test collections now use `scripttestlib` by symbolic links to
[`tests/conftest.py`](tests/conftest.py) and
[`tests/test_scripts.py`](tests/test_scripts.py), as in
[`vrt-tools/tests`](../vrt-tools/tests/). Once `scripttestlib` is a
plugin, the options are as follows (none requires packaging):

| Option | How | Pros | Cons |
|---|---|---|---|
| **A. `pytest.ini` and `conftest.py` at the repository root** (preferred) | `pytest.ini`: [`pythonpath`][ini-pythonpath] `= scripttestlib`, `testpaths = ...`; `conftest.py`: [`pytest_plugins`][pytest-plugins-var] `= ['scripttestlib.plugin']` | Nothing needed per collection; works from any subdirectory; no installation | The repository root becomes the [rootdir][]: node IDs get a prefix such as `vrt-tools/tests/`, and there is one `.pytest_cache`; the ini file is shared by all collections |
| B. A real `conftest.py` in each collection | Insert to `sys.path` and `from scripttestlib.plugin import *` | Explicit opt-in per collection | Boilerplate and path arithmetic in each collection; hooks must be idempotent (as now) |
| C. Packaging | `pyproject.toml` with a [`pytest11` entry point][pytest11]; `pip install -e scripttestlib` | The standard approach; loaded automatically | An installation step in every virtual environment on every server; loaded in unrelated projects too |

With pytest 7.4, option A works. Putting `-p scripttestlib.plugin` in
[`addopts`][ini-addopts] does *not* work, because plugins given with
`-p` are imported before the ini option `pythonpath` takes effect.

The `pytest.ini` at the root is needed also because of the conftest
cutoff: since pytest 7.4.0, if there is no ini file,
[`--confcutdir`][confcutdir] defaults to the rootdir, which would then
be the collection directory, so the `conftest.py` at the repository
root would not be loaded (see the [pytest 7.4.0
changelog][pytest-7-4-0]; not yet tested here).

Option A does not by itself allow running several collections in one
pytest session (see [Known issues](#known-issues)): that still needs
`--import-mode=importlib` and test collections that do not import from
their `tests` package or depend on the current directory.

[ini-pythonpath]: https://docs.pytest.org/en/stable/reference/reference.html#confval-pythonpath
[ini-addopts]: https://docs.pytest.org/en/stable/reference/reference.html#confval-addopts
[pytest-plugins-var]: https://docs.pytest.org/en/stable/how-to/writing_plugins.html#requiring-loading-plugins-in-a-test-module-or-conftest-file
[rootdir]: https://docs.pytest.org/en/stable/reference/customize.html#finding-the-rootdir
[pytest11]: https://docs.pytest.org/en/stable/how-to/writing_plugins.html#making-your-plugin-installable-by-others
[confcutdir]: https://docs.pytest.org/en/stable/reference/reference.html#cmdoption-confcutdir
[pytest-7-4-0]: https://docs.pytest.org/en/stable/changelog.html#pytest-7-4-0-2023-06-23


## Suggested order

1. Build the collector plugin with one item per program run, using
   the current (version 1) format, together with the root `pytest.ini`
   and `conftest.py`.
2. Add the version 2 format with a schema and a converter.
3. Add the update mode.

The smaller items (`requires`, `--scripttest-dump`, the transformation
registry, `status` in grouped transformations) are independent and can
be done at any point.
