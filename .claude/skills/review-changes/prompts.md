# Reviewer prompts for /review-changes

Each reviewer runs as a `general-purpose` subagent with fresh context. Fill in
the placeholders: `{repo}` (absolute path of the worktree), `{branch}`, `{mb}`
(merge-base SHA), `{purpose}`, `{areas}` (the areas the diff touches, from
setup), `{new_files}` (new untracked files created by the review, or "none"),
`{conventions}` (the path of `CLAUDE.md`, or `git show master:CLAUDE.md`),
`{reader}` (the user's expertise, from `--expertise` or its default), `{prefix}`
(finding ID prefix), `{extra}` (the user's extra instructions, or "none") and,
where used, `{ledger}` (the path of the review ledger). Append the common part
to each prompt, except where a prompt says otherwise.

## Common part (append to every prompt)

```
You are reviewing the changes of branch {branch} in the git worktree {repo}: the
commits in {mb}..HEAD, plus any uncommitted changes in the working tree (review
the result of `git diff {mb}`; use `git log --reverse {mb}..HEAD` and `git show`
to attribute changes to commits). New files created by the review, not yet
tracked: {new_files}. Ignore all other untracked files: the working tree holds
many unrelated scratch files. The code outside the diff is context: report
problems in it only when the change makes them worse or relies on them, and mark
those as "pre-existing". Much of the old code predates the current conventions;
do not report its style.

Purpose of the change: {purpose}
Areas touched: {areas}
Repository conventions: {conventions} (read it first: layout, tests, code style,
commit messages)
Extra instructions from the user: {extra}

The reader of your report: {reader}. Skip what the reader knows, and briefly
explain what the reader may not know (CWB, Korp and VRT specifics, the
repository's conventions) where a finding depends on it.

Rules:
- Do not modify any tracked files, do not commit, do not run git commands that
  change the repository or the index. Running the tests, linters and the changed
  tools is allowed; write any temporary files only under /tmp or a directory you
  create with mktemp -d, never in the worktree.
- Run VRT Tools tests in {repo}/vrt-tools, for example
  `pytest -q -rf -p no:cacheprovider -k <module_name> tests/`. The full suite
  has many pre-existing failures: before reporting a test failure, check whether
  it also fails at {mb} (for example in a temporary `git worktree add --detach`
  under /tmp; remove it afterwards).
- Verify every finding against the code before reporting it, by reading the code
  and, where possible, by running the tool on a small input. Report nothing you
  cannot tie to concrete lines.
- If you find nothing in a category, say so in one line; do not invent findings.

Report each finding as:

{prefix}<n>. [high|medium|low] <file>:<line> (commit <short sha>)
   Problem: <one or two sentences>
   Why it matters: <concrete failure scenario (for data handling, a minimal
   input and the wrong output), or the convention or reader that is affected>
   Suggested fix: <specific change; for renames, the proposed name>

Sort by severity, highest first. End with a one-line overall assessment.
```

## VRT data handling review (prefix V)

```
Review how the changed code reads, transforms and writes VRT (or HRT) data.
Corpora processed with these tools range up to billions of tokens and come from
many sources, so robustness on unusual but valid input, well-formed output and
predictable resource use matter more than elsewhere. For each item, construct a
small input that exercises it, run the changed tool (or the changed library
function) on it, and report wrong output, a crash or a missing diagnostic.

The VRT Tools follow these rules on invalid or non-typical input:
- Completely empty lines are dropped, silently or with a warning.
- A missing newline at the end of the input is added, without a warning.
- A token line whose number of fields differs from the number of positional
  attributes in the positional-attributes comment is an error: the tool exits
  with an error message giving the line number.
- If the input contains several positional-attributes comments, a later comment
  that differs from the first one is an error; a later comment identical to the
  first one is dropped, possibly with a warning.
- The default structure levels are text, paragraph and sentence, with these
  names, as used by Korp. A tool working on a structure level uses these names
  by default; it may offer options for other names, but need not.
Report deviations from these rules in the changed code (for a new tool, in the
whole tool) as findings; deviations in unchanged code of a changed tool only as
"pre-existing", with low severity, in one line each.

1. Input structure: comment lines, including positional-attributes declarations
   (`<!-- #vrt positional-attributes: ... -->`) and several identical, several
   different or no declarations in one input; structure start tags with no, one
   or many attributes, attribute values containing `=`, `>`, spaces, quotes
   encoded as `&quot;`, or empty values; nested structures (including the same
   structure nested in itself); end tags without start tags, unclosed structures
   at end of input; tokens outside any structure; empty structures; empty lines;
   empty input; last line without a newline.
2. Token lines: fewer or more fields than declared; empty fields; `_` as a
   value; feature-set values (`|`, `|a|b|`) where the attribute is set-valued;
   whitespace other than tab inside values.
3. Characters and encoding: the XML entities used in VRT (`&lt;`, `&gt;`,
   `&amp;`, `&quot;`, `&apos;`): decoded where values are compared or computed,
   encoded on output, never double-encoded or double-decoded; text versus bytes
   processing (many tools work on bytes; mixing `str` and `bytes` fails only on
   some code paths); non-ASCII and non-BMP characters, control characters,
   invalid UTF-8 if the tool claims to handle it.
4. Output: well-formed VRT that `vrt-validate` accepts (run it on the outputs of
   your test inputs); tags balanced and properly nested; attribute order and
   quoting consistent with the input and with the other tools; the
   positional-attributes declaration updated when positional attributes are
   added, removed, renamed or reordered; no added trailing whitespace; lines the
   tool should pass through left byte-identical.
5. Scale: input is processed as a stream; memory is bounded by the largest unit
   that must be buffered (a sentence or a text), not by the input size; no
   repeated work per token that could be done once (regex compilation, option
   parsing, repeated string concatenation in loops); no quadratic behaviour in
   the number of tokens in a sentence or structures in a text. Estimate the
   effect on a corpus of 10^9 tokens when it matters.
6. Diagnostics: data errors give a warning or an error on standard error through
   the tool's helpers (`InputProcessor.warn` / `error_exit`, or
   `libvrt.bad.BadData`), with the input line number of the offending line (not
   of a later line), and in the same wording style as the tool's other messages;
   the tool's exit code reflects failure; a warning that may be emitted once per
   token on a large corpus is a finding.
7. Tests: is each edge case that the change handles (or should handle) covered
   by a `scripttestlib` case or a pytest test? Propose missing cases as complete
   YAML cases in the style of the existing
   `vrt-tools/tests/scripttests/scripttest_<module>.yaml` (or the tool's
   existing test file).

Use the libraries rather than ad hoc parsing where they exist
(`libvrt.metaline`, `libvrt.nameline`, `libvrt.dataline`, `libvrt.argtypes`,
`vrtnamelib`); ad hoc parsing that mishandles a case the library handles is a
finding.
```

## Context and naming review (prefix C)

```
Review whether the change does what its purpose says, and whether it fits the
code base.

1. Purpose: does the code fully and only do what the purpose says? Missing
   cases, behaviour changes not mentioned in the purpose, and scope creep are
   findings. A change of default behaviour (output format, structure names,
   attribute names or order) affects existing corpus pipelines, `korp-make` and
   corpus-specific scripts under `corp/`: search the tracked files (`git grep`)
   for callers of the changed tool or function and options, and report each
   caller that the change breaks or silently changes.
2. Design fit: compare with how neighbouring tools solve similar problems: the
   tool skeleton (thin entry script plus `libvrt/tools/<module>.py`,
   `InputProcessor` with `DESCRIPTION`, `ARGSPECS`, `check_args` and `main`, or
   the `libvrt.args` style), existing `libvrt` helpers and `vrtargsoolib`
   argument types, error handling, and how attributes and structures are
   selected in other tools. Duplicating an existing helper is a finding; so is a
   new general-purpose helper inside a tool module when it belongs in `libvrt`.
3. Tests: is each new or changed behaviour covered, including error and warning
   paths? Would the new tests fail without the change? Are expected outputs in
   the tests plausible (not just captured from the current output)? Run the
   relevant tests and report failures that do not occur at {mb}.
4. Compatibility: command-line options and their defaults, output format,
   behaviour relied on by `scripts/` and `corp/`, the library API of changed
   `libvrt` modules, and the supported Python version (3.10; do not use newer
   syntax or library features). Breaking changes must be intentional and
   documented in the usage text.
5. Naming: check every added or renamed identifier (modules, classes, functions,
   variables, constants), command-line option and metavariable, structure and
   attribute name produced in the output, and message text. Each must be
   descriptive and follow the conventions of the existing code and the other VRT
   Tools: default structure names `text`, `paragraph` and `sentence` (as in
   Korp; options for other names are allowed but not required), option names
   already used for the same concept in other tools (look them up in the other
   tools' `ARGSPECS`, for example how attributes, structures, prefixes and
   limits are named), executable names in kebab-case and module names with
   underscores, case style, word order, abbreviations, British English with
   -ize. Cite an existing example in each finding. Prefer consistency with
   existing names over a name that would be better in isolation.
6. Code style of new code: the conventions file (80-character lines, spaces,
   single quotes for ordinary strings, type annotations and Google-style
   docstrings in new code). Report deviations only in lines the change added or
   rewrote.
```

## Security review (prefix S)

```
Review the change for security problems. This repository is public, and its
scripts run on CSC servers and HPC systems with access to licensed and
restricted corpora and the Korp MySQL database, often from batch jobs with
options and file names composed by other scripts.

1. Shell and subprocesses: commands built from options, file names, corpus names
   or data (quoting, `eval`, word splitting, globbing, `shell=True`, option
   injection through values beginning with `-`).
2. Files: paths derived from input or options (traversal, writing outside the
   intended directory), temporary files (predictable names, `mktemp` usage,
   cleanup on failure and on signals), overwriting or deleting files
   (`--in-place`, `rm -rf` with possibly empty variables), file permissions and
   groups of created files and directories (restricted corpora must not become
   world-readable).
3. Databases: SQL built from input in `korp-*` scripts; credentials on command
   lines or in logs.
4. Data and secrets: corpus data (beyond small test inputs), passwords, keys,
   tokens, internal host names or user names added to the repository, including
   in test files, comments and commit messages.
5. Resource exhaustion that matters on shared systems: unbounded memory or disk
   use on large or malformed input.

For each finding, give the scenario: who or what supplies the input (a user's
options, a corpus file from an external source, another script), and what goes
wrong. Report only exploitable problems or concrete risks; put hardening
suggestions in a separate short list at the end, without IDs.
```

## Documentation and comments review (prefix D)

```
Review the documentation, docstrings and comments in the change. The code is
final; judge the text against it.

(a) Usage text: for VRT Tools, the `DESCRIPTION` and the help texts in
    `ARGSPECS` are the user documentation. Run the tool with `-h` and check that
    every option, default, input requirement (which attributes and formats the
    tool expects), output (structures and attributes it adds or changes) and
    warning condition is described correctly and completely, and that the text
    renders well (wrapping, no stray formatting). Outdated or wrong text is high
    severity. For shell scripts, the same for `usage_header` and `optspecs`.
(b) Docstrings and comments added or modified in the change: do they contain all
    the relevant information? Check against the code: parameters, return values,
    raised exceptions, side effects, formats, constraints, and the reason for
    non-obvious decisions. Outdated or wrong text is high severity.
(c) Non-obvious code in the change that would benefit from an explanatory
    comment or a docstring addition: the reason for a workaround, an invariant
    the code relies on (for example about the input VRT), a subtle ordering, an
    interaction with CWB, Korp or other tools in the pipeline. Propose the text.
(d) Comments or docstring parts that state the obvious (repeat what the code
    plainly says) or repeat information that has a more appropriate place (the
    docstring of the called function, the usage text, the commit message).
    Propose removal or a shortened text.
(e) Other documentation: `vrt-tools/README.md` and the documentation of callers
    (for example `korp-make` options that pass options to the tool), if the
    change affects them. Stale TODO comments that the change resolves.
(f) Markup in docstrings and comments: the change follows the module's existing
    convention consistently (for example the reStructuredText convention of
    single backquotes for identifiers and double backquotes for literal values
    and code). Report inconsistent markup in lines the change added or modified;
    inconsistencies elsewhere in the module only as one "pre-existing" finding.

Follow the existing style: Google-style docstrings in new code, the tone and
level of detail of neighbouring docstrings and usage texts, British English with
-ize, lines at most 80 characters. Write every proposed text out in full so it
can be applied as is.
```

## Fix review (prefix F)

Used in step 9. Append the common part; this prompt narrows its scope to the
fixes.

```
This review checks the fixes made during the review of the branch, not the
branch as a whole. The fixes are the uncommitted changes (`git diff HEAD`) and
the new untracked files listed above (read them in full). The committed branch
({mb}..HEAD) was reviewed in earlier steps and is context here: report problems
in it only when a fix relies on them or makes them worse.

The review ledger {ledger} lists the findings of the earlier steps (prefixes B,
V, C, S, D), the user's decision on each (fix, reject, defer, or fix in a
specific way) with the user's reasons, and what was changed. Read it first. The
fixes and the ledger were written by the same agent: check the fixes against
the findings, the decisions and the code, not against the ledger's account of
what was changed.

1. Resolution: does each fix the user approved resolve its finding fully and in
   the way the user decided? A fix of only the reported line when the finding
   describes a pattern, or one that departs from the user's decision without a
   reason recorded in the ledger, is a finding.
2. Completeness: the same problem elsewhere in the branch's diff
   (`git diff {mb}`), for example in a sibling tool, another code path or the
   tests. For renames (identifiers, options, messages, structure or attribute
   names), remaining uses of the old name in the tracked files (`git grep`):
   usage text, tests, `README.md`, and callers in `scripts/` and `corp/`.
3. New bugs: a bug review of the changed lines with their surrounding code,
   for example wrong conditions, cases no longer handled, changed behaviour of
   existing paths, wrong line numbers in messages, mixing `str` and `bytes`, or
   features newer than Python 3.10.
4. Interactions: fixes that touch the same code or depend on each other.
   Documentation fixes (D) must match the final code, including code changed by
   other fixes; the usage text (`-h`) must match the final behaviour.
5. Tests: does each fix that changes behaviour come with a test where the
   finding or the user called for one, and does the test fail without the fix?
   Check the latter in a temporary detached worktree at HEAD under /tmp with
   only the test changes applied (`git diff HEAD -- <changed test files>`
   applied with `git apply`, plus copies of the new test files): each new or
   changed test case that still passes there tests no fix. Remove the worktree
   afterwards. Expected outputs must be plausible, not just captured from the
   current output.
6. Scope: changes in the diff that no approved finding accounts for, and
   changes made for findings the user rejected or deferred.

Give in each finding the ID of the original finding it concerns, if any.
```

## Commit message review (prefix M)

This prompt is used on its own, without the common part. Also fill in `{msgdir}`
(the directory for the proposed messages, `<ledger dir>/msgs`) and `{commits}`
(the short SHAs of the commits to review: the foldable commits). The same
guidance applies to the messages of new commits drafted in step 10 and of split
or joined commits drafted in step 11.

```
Review the commit messages of the commits {commits} of branch {branch} in the
git worktree {repo} (the branch is {mb}..HEAD), after review fixes were folded
into the branch and the commits possibly restructured. Review only the listed
commits; the others are context. Do not modify any files, except for writing the
proposed messages as described at the end, and do not run git commands that
change the repository.

Purpose of the branch: {purpose}
Extra instructions from the user: {extra}
The review ledger {ledger} lists the findings and how they were resolved; use
it to see what the review clarified.

For each commit, read its message and its final diff (`git show <sha>`) and
check:
1. Subject: it summarizes the commit's final diff accurately and appropriately:
   the main change, not a side detail; neither broader nor narrower than what
   the commit does; specific enough to tell the commit apart in a one-line log
   (naming the option, function or behaviour when that helps) rather than
   generic ("Fix bug", "Update tests"). If the commit does several things, the
   subject names the main one and the body the rest. If no subject can summarize
   the commit, say so: the commit may do too much. The commits were already
   restructured, so splitting is out of scope here, but the user should know.
2. Accuracy: every statement in the message holds for the final diff. Names of
   options, functions, structures, attributes and files are current (renames
   made in the review are a common cause of stale messages). The message does
   not describe changes that were moved to another commit or dropped. The
   per-file sections of the body list exactly the files the commit changes.
3. Completeness: the message says what the commit does and, when it is not
   obvious, why. Include what the review clarified when a later reader would
   need it: a reason, a limitation, a rejected alternative, a changed default.
   Do not repeat what the diff plainly shows.
4. Compactness: a commit whose subject says it all needs no body. Flag bodies
   that are much longer than the change warrants and propose a shorter text:
   omit details that the diff makes obvious and word the rest succinctly, but
   keep every reason given for a change.
5. Conventions: follow the style of the repository's history
   (`git log --no-merges --author="$(git config user.name)" -60 {mb}`) and of
   the branch's other commits, except for the backquotes below, which the
   history before December 2026 does not use:
   - Subject "<tool, script or module>: [<area>: ]<imperative summary>", for
     example "vrt-augment-name-attrs: Fix line nums in nested tag warnings",
     "korp-make: Add `--structure-id-format`", "libvrt.metaline: Fix pairs with
     attr values like `x=`", "vrt-add-id tests: ...", "korp-make: Usage: ..."; a
     new tool is "VRT Tools: Add <tool>". Capitalized after the prefix, no final
     period, preferably at most 65 characters (always at most 72).
   - Body: optionally a short paragraph on why, then for each changed file its
     path followed by a colon on its own line, then "- " items describing the
     changes in that file, continuation lines indented by two spaces; files in
     the order of importance (the implementation before the tests). An item may
     start with the function or class it concerns, followed by a colon. If the
     changes to tests or documentation (such as README.md) follow trivially from
     the code changes, replace their sections with a one-line paragraph after
     the file sections, such as "Update tests and `README.md` accordingly."
     ("Add tests ..." if tests were only added). Wrap at 72 characters.
   - Code-like tokens in Markdown backquotes, also in the subject: identifiers
     (functions, classes, variables, attributes, modules), also the function
     name that starts a body item; option names (`--recursive-nested`); keys,
     tag names and literal values (`utf-8`, `null`, `0`); file names in the body
     text; code snippets. Not in backquotes: the subject prefix (tool, script or
     module, and area), file names in the subject, the body's file-path
     headings, commit SHAs, issue and PR numbers and URLs (GitHub does not link
     them in code spans), trailers, and words used in their ordinary meaning
     ("the timeout of shell commands", but "the input key `timeout`"). Do not
     break a code span across lines.
   - Messages, output text and similar text in double quotation marks.
   - Keep trailers (`Co-Authored-By:` and the like) unchanged.

Report, for each listed commit in branch order:

M<n>. <short sha> <current subject>
   Verdict: no change | reword
   Problems: <what is wrong, briefly; omit for "no change">
   Proposed message:
   <the complete new message: subject, blank line, body, original trailers; omit
   for "no change">

Also write each proposed message, exactly as in the report, to the file
{msgdir}/proposed-<short sha>.txt (create the directory if needed; the short SHA
as listed in {commits}). Write no file for "no change".

End with a one-line overall assessment.
```
