---
name: review-changes
description: Review a Kielipankki-utilities branch (tuned for VRT Tools; also usable for scripts/) in steps (simplify, bugs, VRT data handling, context and naming, security, documentation), with user checkpoints after each step, then commit the approved fixes, folded into the branch's Claude-co-authored commits they directly relate to or as new commits, optionally restructure those commits (split, join, reorder), and review the commit messages. Use only when the user types /review-changes.
argument-hint: [<worktree path>] [--base <ref>] [--steps simplify,bugs,vrt,context,security,docs] [--level low|medium|high|xhigh] [--fold auto|all|none] [--purpose "<text>"] [--expertise "<text>"] [extra instructions]
disable-model-invocation: true
---

Review a branch step by step and commit the approved fixes. Arguments:
$ARGUMENTS

Arguments:
- The worktree path: the git worktree whose current branch is reviewed. Default:
  the top level of the current repository.
- `--base`: the branch the work is based on. Default: `master`.
- `--steps`: comma-separated subset of
  `simplify,bugs,vrt,context,security,docs`, in that order. Default: all, except
  that `vrt` is proposed only if the diff touches code that reads or writes VRT
  (or HRT) data, and `security` only if the diff touches a risky area (see setup
  item 6).
- `--level`: effort level for `/code-review`. Default: `high`. Never `max`
  unless the user asks for it.
- `--fold`: which existing commits the fixes may be folded into (see "Folding"
  below). `auto` (default): only the commits co-authored by Claude; `all`: every
  commit of the branch; `none`: none, all fixes go into new commits on top.
- `--purpose`: what the change should do and why.
- `--expertise`: the user's expertise, which sets the level of explanation, for
  example "maintainer, expert on CWB, Korp and VRT" or "knows Python and pytest,
  new to VRT". Default: what the user's instructions (`CLAUDE.md`,
  `CLAUDE.local.md`, memory) say about it; without that, "a developer who knows
  Python and Git, but not necessarily CWB, Korp or VRT".
- Anything else is extra instructions from the user; they take precedence over
  this skill and go to every reviewer.

Files used by this skill (in this skill's directory): `prompts.md` (reviewer
prompts) and `fixup_hunks.py` (maps fixes to commits). The repository's
conventions are in `CLAUDE.md` at the top level of `master` (it may be missing
from an older branch: then read it with `git show master:CLAUDE.md` and give its
path to the reviewers as that command).

## Ground rules

- **Folding.** The user's own commits (made without Claude's assistance) stay as
  the user wrote them: their contents and messages are not changed. A commit
  counts as co-authored by Claude if it has a `Co-Authored-By:` trailer whose
  value contains `Claude`
  (`git log --format='%h %(trailers:key=Co-Authored-By,valueonly,separator=%x2C) %s' <MB>..HEAD`).
  With `--fold auto`, fixes to co-authored commits are folded into them, and
  fixes related to the user's own commits go into new commits on top; so a
  branch of only co-authored commits is folded entirely, and a branch of only
  the user's commits gets only new commits and is not rewritten. `--fold all`
  also folds into the user's commits; `--fold none` folds into nothing. The
  commits in which fixes may be folded are called *foldable* below.
- **Related changes only.** Even into a foldable commit, a review change is
  folded only if it is directly related to that commit: it corrects or completes
  the commit's own change (a bug in the code the commit added, a missing test or
  documentation of it, a name it introduced). Other changes go into new commits:
  fixes to code the branch did not change, a refactoring or new helper that
  fixes in several commits rely on (such as a new parameter object passed
  through several functions), and features or improvements beyond what the
  commit set out to do. A change folded in only because `git blame` points at
  the commit makes the commit harder to understand and to revert.
- **Authorization to commit and rewrite.** By approving the setup checkpoint,
  the user authorizes for this branch only: a temporary local commit of review
  changes and, if there are foldable commits, fixup and reword (`amend!`)
  commits and rewriting the branch with `git rebase --autosquash` onto its
  merge-base. The new commits on top are created only after the user has
  approved them (step 10), and the commits are restructured only as approved in
  step 11. Never rebase onto a newer base, never touch other branches, and
  **never push**; if a rewritten branch has been pushed (to `origin` or
  `mirror`), say that a `--force-with-lease` push will be needed and leave it to
  the user.
- **Untracked files.** The working tree holds many untracked scratch files
  (data, backups, session transcripts), and `.gitignore` ignores patterns such
  as `*.vrt`, `*.txt`, `*.out` and `tmp` that legitimate test inputs may match.
  Never use `git add -A`, `git add .` or `git commit -a` with untracked files in
  mind; stage with `git add -u` (tracked files) plus `git add -f -- <path>` for
  each new file the review created. Keep the list of those new files in the
  ledger; it is passed to `fixup_hunks.py` and used for the expected tree.
  "Clean" below means `git status --porcelain --untracked-files=no` is empty.
- **Public repository.** Never add corpus data (beyond small test inputs),
  passwords, keys or internal host details to a fix or a test.
- **Checkpoints.** After each step, stop and wait for the user's decisions.
  Present findings numbered by step (`B1`, `V1`, `C1`, `S1`, `D1`, `F1`, ...)
  and let the user answer in free text, for example "fix B1, B3; reject B2:
  intended, because ...; defer C4; discuss S1". Do not use question dialogs for
  findings. Ask about any finding the answer leaves undecided.
- **Ledger.** Keep `<scratchpad>/review-<branch with / replaced by ->/ledger.md`
  up to date: setup facts, the new files created by the review, every finding
  with its decision and the user's reason, and what was changed. After each step
  that changes files, also save `git diff <MB>` there as `step-<n>.patch` (plus
  copies of the new files), so that work can be recovered.
- **Old code.** Much of the code base predates the current conventions (tabs, no
  type annotations, other docstring styles, `vrtargslib` instead of
  `vrtargsoolib`). Do not restyle code outside the change, and do not report its
  style as a finding unless the change makes it worse.
- **Explanations.** Match the explanations at the checkpoints to the user's
  expertise (`--expertise`): skip what the user knows, and briefly explain the
  domain specifics (CWB, Korp, VRT, the repository's conventions) that the user
  may not know. Give the reviewers the same description as `{reader}`.

## 1. Setup

In the worktree:
1. Require a clean working tree and index (tracked files only, see above);
   otherwise stop and ask.
2. Determine the branch, base, `MB=$(git merge-base <base> HEAD)` and the
   commits `git log --reverse --oneline <MB>..HEAD`. Use `MB` (not the base
   branch) everywhere below. If `MB` equals `HEAD` (the branch is already merged
   into the base), ask which commits to review (`--base <ref>`).
3. Check for merge commits (`git rev-list --merges <MB>..HEAD`) and whether the
   branch exists on a remote (`git branch -r --contains <first commit>`).
   Determine which commits are co-authored by Claude and, from `--fold`, which
   are foldable. If the foldable commits are followed by commits of the user,
   folding rewrites those too: their contents and messages stay the same, but
   their SHAs change.
4. Record the original head:
   `git update-ref refs/review-backup/<branch>/<yyyymmdd-hhmm> HEAD`.
5. Purpose: if `--purpose` was not given, draft one from the commit messages (in
   this repository, commit bodies usually list the changes per file) and the
   tool's usage text, and ask the user to confirm or correct it. Say that a
   purpose derived from the code itself is a weak basis for review.
6. Areas: from `git diff --stat <MB>`, list the areas the diff touches: VRT
   Tools (`vrt-tools/`: tools, `libvrt`, older `vrt*lib.py` modules, tests),
   `scripts/` (Bash and Python), `corp/` (corpus-specific; reviewed with the
   generic parts only), others. Propose `vrt` if the diff touches code that
   reads or writes VRT or HRT data. Propose `security` if the diff runs
   subprocesses or shell commands built from input or options, handles file
   paths or temporary files, deletes or overwrites files, accesses databases
   (MySQL in `korp-*` scripts), or adds data files.
7. Test baseline: start the full checks of the touched areas (section "Checks")
   in the background on the original head, and save the list of failing tests as
   `<ledger dir>/baseline-failures.txt`. The `vrt-tools` suite takes 2 to 3
   minutes and has many pre-existing failures; later runs are compared with this
   baseline.

**Checkpoint:** show the repo, branch, base and `MB`, the commits (marking the
co-authored and the foldable ones), the fold mode and what it means for this
branch (folding, new commits on top, or both; whether the branch will be
rewritten), merges (if any and the branch will be rewritten, propose
`--rebase-merges` for step 10 or no folding), the remote status, the purpose,
the expertise, the areas, steps and level, and the backup ref. Wait for "go".

## 2. Simplify (`simplify`)

Run `/simplify` through the Skill tool, with the shell's working directory in
the worktree; mention the base `MB` in its arguments, and that code outside the
branch's diff must not be restyled. Then show `git diff` (its edits). If it
changed code outside the branch's diff, point that out.

**Checkpoint:** the user keeps, reverts or partly reverts the edits. Apply that,
run the checks (section "Checks") on the changed files, then commit what is kept
(staged as in "Untracked files") as a temporary local commit
`WIP: review changes (temporary)`, so that the reviewers in later steps see it
as committed code. If nothing is kept, make no commit.

## 3. Bugs (`bugs`)

Run `/code-review <level> <branch>` through the Skill tool, in the worktree.
Afterwards, check which base it compared against; drop findings outside
`git diff <MB>` or list them separately as pre-existing. Renumber its findings
`B1...` and add the commit each one belongs to.

**Checkpoint:** decisions on the `B` findings. Do not fix anything yet.

## 4. VRT data handling (`vrt`)

Launch a `general-purpose` subagent with the "VRT data handling review" prompt
and the common part from `prompts.md`. It complements step 3 with VRT-specific
edge cases and scale. Run it in the background, together with steps 5 and 6,
while you wait for the user's step 3 decisions; present each step's findings
only after the previous step's decisions. Tell the user that findings may
overlap with step 3, and mark overlaps.

**Checkpoint:** decisions on the `V` findings.

## 5. Context and naming (`context`)

Launch a `general-purpose` subagent with the "Context and naming review" prompt
and the common part from `prompts.md`.

**Checkpoint:** decisions on the `C` findings.

## 6. Security (`security`)

Launch a `general-purpose` subagent with the "Security review" prompt and the
common part from `prompts.md`. This step uses a subagent instead of
`/security-review` because the subagent gets the explicit base and the
repository's risk profile.

**Checkpoint:** decisions on the `S` findings.

## 7. Apply the approved fixes

Apply the fixes the user approved in steps 3 to 6 as uncommitted changes,
grouped by finding. For renames (including option names), update every use,
including tests, usage text and other scripts that call the tool (`grep -r` over
the tracked files, for example `git grep`). For new tests, prefer
`scripttestlib` YAML cases next to the existing ones for the tool; record new
files in the ledger. Run the checks. Show `git diff` grouped by finding ID.

**Checkpoint:** the user approves or adjusts the fixes.

## 8. Documentation and comments (`docs`)

Launch a `general-purpose` subagent with the "Documentation and comments review"
prompt and the common part from `prompts.md`. It reviews `git diff <MB>`, which
now includes the uncommitted fixes; give it the list of new files, as they are
untracked.

**Checkpoint:** decisions on the `D` findings. Apply the approved ones and show
the diff.

## 9. Final check of the fixes

1. Bring the ledger up to date, then launch a `general-purpose` subagent with
   the "Fix review" prompt and the common part from `prompts.md`. It checks the
   fixes of steps 7 and 8 (the uncommitted diff and the new files) against the
   findings and the user's decisions in the ledger: whether each fix resolves
   its finding as decided, misses other occurrences, breaks something, or goes
   beyond the approved findings. A generic code review of the uncommitted diff
   lacks that context and has found little here. Present the `F` findings; fix
   the approved ones and record them in the ledger. If those fixes are more than
   small corrections, ask whether to run the fix review again.
2. Run the full checks (section "Checks") and compare with the baseline. Report
   new failures verbatim, and also baseline failures that now pass.

**Checkpoint:** the user confirms that the fixes are complete.

## 10. Commit the fixes

1. If there is a temporary commit from step 2, undo it while keeping its
   changes:
   `git reset --soft HEAD~1 && git restore --staged .` (check first that `HEAD`
   is that commit). All review changes are now uncommitted on top of the
   original branch head; files that the temporary commit added are untracked
   again and must be in the ledger's list of new files.
2. Record the expected final tree without touching the real index:
   `cp "$(git rev-parse --git-path index)" <ledger dir>/expected.index`, then
   `GIT_INDEX_FILE=<ledger dir>/expected.index git add -u`,
   `GIT_INDEX_FILE=<ledger dir>/expected.index git add -f -- <new files>` (if
   any) and `GIT_INDEX_FILE=<ledger dir>/expected.index git write-tree`. Note
   the tree SHA in the ledger, and save `git diff <MB>` as `final.patch` for
   reference.
3. Plan, at the top level of the worktree:
   `python3 -I <skill dir>/fixup_hunks.py plan <MB> <ledger dir>/fixup-plan.json <new files>`.
   It prints each hunk with the commit that last touched its lines (or, for a
   pure addition, the lines next to it). Untracked files not listed are ignored.
   The automatic target is only the related commit; whether the hunk is folded
   into it depends on the fold mode.
4. Propose the commits:
   - **Related commit.** For each hunk, determine the commit it relates to: the
     automatic target, checked for sense (a fix belongs to the commit that
     introduced the problem; see the ledger's findings), or, for hunks without
     one (`base`, `mixed`, `ambiguous`, `untracked`, `binary`), the commit whose
     change caused the finding or, for a new test file, the commit that added or
     changed the tested behaviour.
   - **Fixups.** A hunk whose related commit is foldable gets that commit as its
     target, if the hunk is directly related to it (ground rule "Related changes
     only"); otherwise it goes into a new commit, even when `git blame` points
     at a foldable commit.
   - **New commits.** All other hunks go into new commits on top, with targets
     `N1`, `N2`, ... Split the changes logically into commits that are
     preferably atomic: each makes one coherent change (a fix with its test and
     its usage-text update, a rename with all its uses, one documentation
     improvement) and leaves the tests passing. Related changes from different
     review steps go into the same commit; unrelated ones do not, even when they
     touch the same lines' neighbourhood. Order the commits so that none depends
     on a later one, and so that each is described naturally relative to the
     branch's commits (mention the related commit in the body only when it helps
     a later reader). A new commit that would belong earlier in the branch (for
     example a refactoring that earlier commits could build on) stays on top
     here; step 11 can move it. A hunk of `-U0` granularity that mixes changes
     belonging to different commits cannot be split by the script: assign it to
     the commit of its main part and say so, or, if the user wants it split,
     leave it as `new` and commit its parts by hand afterwards
     (`git apply --cached` of partial patches, staging explicitly).
   - **Messages.** Draft each new commit's message following the message
     guidance in the "Commit message review" prompt of `prompts.md`, ending with
     the attribution line from the system reminder.

   **Checkpoint:** show the fixups (hunk, target commit, reason) and, for each
   proposed new commit in order, its message, the hunks with their finding IDs,
   and the diff of its contents. Wait for approval; this approval is the request
   to create the commits and, if there are fixups, to rewrite the branch.
5. Write each new commit's approved message to `<ledger dir>/new-N<k>.txt`, add
   to the plan a `"new_commits"` list
   (`[{"id": "N1", "message_file": "<ledger dir>/new-N1.txt"}, ...]`, in commit
   order), write the targets (full SHAs, `N<k>`, or `new` for hunks to commit by
   hand) into the plan's `"target"` fields, and run
   `python3 -I <skill dir>/fixup_hunks.py commit <ledger dir>/fixup-plan.json`.
   It refuses if anything changed since the plan. It creates the fixup commits
   first and the new commits after them; commit hand-split hunks now.
6. If there are fixup commits, rewrite:
   `GIT_EDITOR=true git rebase --autosquash <MB>` (with `--rebase-merges` only
   if the user agreed to it). The new commits stay on top, in order. **Conflicts
   are expected** when a fix is next to a change made by a later commit; Git
   treats touching changes as conflicting. For each conflict, the correct
   content of a file in the commit being replayed is: that commit's original
   version of the file, plus the review fixes assigned to that commit or earlier
   ones, and nothing from later commits. Show the user each conflict and the
   proposed resolution, resolve after approval, `git add` the resolved file, and
   `GIT_EDITOR=true git rebase --continue`. A conflict often cascades into the
   next commit or two; resolve those the same way. If the user prefers,
   `git rebase --abort` restores the state with the fixup commits unsquashed.
   Without fixup commits, nothing is rewritten.
7. Verify: `git rev-parse 'HEAD^{tree}'` must equal the expected tree SHA, and
   the working tree must be clean. If not, stop and report the difference
   (`git diff <expected tree> HEAD`).

## 11. Restructure the commits

The commits now have their final contents, so their structure can be judged;
doing it before the message review means that the messages of split, joined and
moved commits are reviewed with the others. Only foldable commits and the new
commits of step 10 are split or joined; the user's other commits keep their
contents and messages, and are moved only if the user agrees. If there is
nothing worth proposing, say so in one line and go on to step 12. If the branch
has merge commits, propose no restructuring across them.

1. Read the commits (`git log --reverse --stat <MB>..HEAD`, `git show <sha>`)
   and propose changes that make them more logical, self-contained or atomic:
   - **Split** a commit that makes several unrelated changes (signs: no subject
     can name the whole change; body items with nothing in common; tests of
     unrelated behaviours), or that mixes a preparatory change with the change
     that uses it: the preparatory change (a refactoring, a new helper, a test
     helper) becomes a commit of its own before it. Test or documentation
     changes go with the code change they belong to, not into a commit of their
     own, unless they stand on their own (a new shared test helper, a
     documentation correction of older text).
   - **Join** commits that make one change in parts, or a later commit that only
     fixes or completes an earlier foldable commit of the branch.
   - **Move** a commit where it belongs: a preparatory commit before the commits
     that build on it (for example a new commit of step 10 that earlier commits
     could have used), related commits next to each other. No commit may depend
     on a later one.

   Do not propose changes whose gain is small: a commit that does two closely
   related things is fine. Each resulting commit must leave the tests passing;
   say which proposals make that hard (for example a split whose first part
   needs a temporary variant of code that the second part replaces).

   **Checkpoint:** numbered proposals `R1`, `R2`, ..., each with the commits
   involved, the resulting commits in order with a draft subject, what each
   contains (files, functions, tests), the expected conflicts and why the change
   helps. Offer `<ledger dir>/patches-with-messages.txt`, every commit's message
   and patch in branch order (`git log --reverse --stat -p <MB>..HEAD`), for
   reading the commits as a whole. The user approves, adjusts or rejects each
   proposal; this approval is the request to rewrite the branch.
2. Rebuild the branch in a temporary detached worktree, so that the review
   worktree is not touched:
   `git worktree add --detach <ledger dir>/rebuild <MB>`. Then, in branch order:
   - an unchanged commit: `git cherry-pick <sha>` (keeps its author, author date
     and message);
   - a moved commit: the same, at its new place;
   - a split: for each part, apply that part of the commit's patch and commit it
     with the original author and date:
     `git diff <sha>^ <sha> -- <paths> | git apply --index` for whole files, a
     partial patch (selected hunks of `git diff -U0`, applied with
     `git apply --index --unidiff-zero`) or an edit of the file to the part's
     content within a file; then `git commit -C <sha>` and
     `git commit --amend -F <message file>` (amending keeps the author and the
     author date);
   - a join: `git cherry-pick --no-commit` each commit, then
     `git commit -C <first sha>` and amend the message.
   Resolve conflicts as in step 10 item 6: the content of a file in a rebuilt
   commit is the content its changes give at that point, and nothing from later
   commits. Show each nontrivial resolution to the user. Draft the messages of
   the split and joined commits following the message guidance in `prompts.md`;
   they are reviewed in step 12.
3. Verify the rebuilt branch:
   - `git rev-parse '<new head>^{tree}'` equals the expected tree of step 10
     (restructuring changes no final content);
   - `git range-diff <MB> <old head> <new head>` shows only the intended
     changes;
   - the targeted checks (section "Checks") pass at every rebuilt commit
     (compare failures with those at `MB`), run in the rebuild worktree;
   - for a fix split into a commit of its own, its new tests fail without the
     fix (check out the implementation files of the parent commit and run the
     new tests), where that is practical.
   Report anything else as a problem before going on.
4. Move the branch: in the review worktree, check that it is clean, record the
   old and new head in the ledger, and run `git reset --keep <new head>`. Remove
   the temporary worktree (`git worktree remove <ledger dir>/rebuild`). The
   backup ref of setup item 4 still points at the original head.

## 12. Commit messages

1. Launch a `general-purpose` subagent with the "Commit message review" prompt
   of `prompts.md`, listing as the commits to review the foldable commits,
   including those created or changed in step 11. Do this even if no fixes were
   folded into them, as the review may have clarified what a commit does or why.
   The user's own commits that are not foldable are not reworded; the new
   commits' messages were approved in step 10 item 4, but those of split and
   joined commits are drafts and are reviewed here. The subagent writes each
   proposed message to `<ledger dir>/msgs/proposed-<short sha>.txt`; take the
   proposals from those files, not by parsing its report, and check that each
   file's commit is the one the report gives the proposal for.

   **Checkpoint:** for each reviewed commit, show its message at the current
   head and the proposed one (or "no change", with the reason) one after the
   other. The user approves or edits them; this approval is the request to
   reword the commits.
2. Reword, without an interactive rebase: for each commit to reword, write its
   complete new message (subject, blank line, body, and the original trailers
   such as `Co-Authored-By:`) to `<ledger dir>/msg-<short sha>.txt`. Then write
   `<ledger dir>/amend-<short sha>.txt`: the line
   `amend! <the commit's current subject>`, a blank line and the new message,
   and run
   `GIT_EDITOR="cp <ledger dir>/amend-<short sha>.txt" git commit --fixup=reword:<sha>`.
   This creates an empty `amend!` commit carrying the new message. The editor
   replaces the whole prepared message, so the `amend!` line must be in the
   file; without it, the commit is an ordinary empty commit that autosquash
   ignores. Then run `GIT_EDITOR=true git rebase --autosquash <MB>` (with
   `--rebase-merges` if used above). It cannot conflict, as no contents change.
   Verify again that `HEAD^{tree}` equals the expected tree, and show
   `git log --format='%h %s' <MB>..HEAD` and the new messages.

## 13. Report

1. Optionally (ask): if the commits were not checked one by one in step 11, run
   the targeted checks of the changed tools at each rewritten or new commit, to
   keep the branch bisectable, in a temporary detached worktree under the
   scratchpad (`git worktree add --detach <path> <sha>`); compare the failures
   with those of the same tests at `MB`. Remove the temporary worktree
   afterwards (`git worktree remove <path>`).
2. Show the summary from the ledger: the new commit list
   (`git log --oneline <MB>..HEAD`), which commits received fixups, which
   commits were added on top, how the commits were restructured, which messages
   were reworded, per step what was fixed, rejected (with reasons) and deferred,
   check results and anything skipped, and the backup ref with how to restore it
   (`git reset --hard <backup ref>`) and delete it
   (`git update-ref -d <backup ref>`). Deferred findings and rejected findings
   with reasons are useful for the PR description or the merge commit message
   (items 3 and 4).
3. Pull request (optional, offer): if the branch has an open pull request
   (`gh pr list --head <branch> --state open`), offer to draft an updated
   description and a comment noting the update. In the drafts:
   - check the existing description's statements against the code: they may
     predate the review or be wrong;
   - write commit SHAs as plain text, not in backquotes: GitHub links them only
     outside code spans;
   - link file names to the files at the branch head commit
     (`https://github.com/<owner>/<repo>/blob/<full sha>/<path>`, which stays
     valid after the branch is deleted, as the merge keeps the commit), and old
     locations of moved files at the merge-base; reference-style links keep the
     text readable;
   - quote only numbers that a run in this review gave (for example failure
     counts);
   - follow the user's typography conventions for natural-language texts, if any
     (for example typographic quotation marks and en dashes outside code), and
     the existing style of the description.
   Check the rendering and the links with
   `gh api markdown -f mode=gfm -f context=<owner>/<repo> -F text=@<file>`. Save
   the drafts in the ledger directory. Push the branch, update the pull request
   and post the comment only when the user asks, after approving the texts; the
   links to the head commit work only after the push.
4. Merge commit message (optional, offer): for a user who merges the branch
   directly rather than on GitHub, draft a merge commit message modelled after
   the user's earlier merges
   (`git log --merges --first-parent --author="$(git config user.name)" -15 <base>`).
   They vary, but typically have:
   - the subject "Merge <summary of the branch>", with " (#<n>)" if there is a
     pull request;
   - the line "Merge pull request #<n> from <owner>/<branch>" or "Merge branch
     '<branch>'";
   - a short paragraph on what the branch does and why;
   - sections per file or directory with "- " items for the main changes (not
     one item per commit);
   - optionally a closing paragraph on compatibility or other notes for users;
   - for a branch without a pull request, the list of commit subjects that
     `git merge --log` appends; merges of pull requests omit it.
   Follow the commit message conventions of the "Commit message review" prompt
   (ASCII, backquotes, lines at most 72 characters). Save it as
   `<ledger dir>/merge-msg.txt`, and give the command for merging with it
   (`git merge --no-ff -F <file> <branch>`, on the base branch). Pushing a merge
   that contains the pull request's head commit to the base branch marks the
   pull request as merged on GitHub.

## Checks

There is no CI and no lint configuration; use the tools on `PATH` (`pytest`,
`ruff`, `pyright`, `shellcheck`). Old code produces many lint diagnostics, so
lint only the changed files and report only diagnostics on lines the change
added or modified (compare with `git diff -U0 <MB> -- <file>`).

- VRT Tools (run in `vrt-tools/`):
  - Targeted: `pytest -q -rf -p no:cacheprovider -k <module_name> tests/` (for
    example `-k vrt_augment_name_attrs` matches the tool's `scripttestlib` cases
    and any `tests/tools/test_<module_name>.py`), plus the tests of any changed
    `libvrt` module (`tests/libvrt/test_<module>.py`) and of the tools that use
    it (`git grep -l`).
  - Full: `pytest -q -rf -p no:cacheprovider tests/` (2 to 3 minutes). Save the
    `FAILED` lines, sorted, and compare with the baseline (`comm`).
  - Usage text: run each changed tool with `-h` (argparse fails only then on
    help strings with a bare `%`, and `DESCRIPTION` formatting problems show
    only there), and on a small sample input if the tests do not cover the
    change.
  - Lint:
    `ruff check --select E,W,F --line-length 80 <changed .py files and entry scripts>`
    and `pyright <changed .py files>`, filtered to changed lines as above.
- `scripts/` and other shell code: `bash -n <file>` and `shellcheck <file>`
  (filtered to changed lines); for Python scripts, the lint commands above. Most
  scripts need the CSC or Korp server environment (CWB, MySQL); if a script
  cannot be run here, say so and do not fake a run.
- Flaky tests: rerun once each test whose result differs from the baseline (new
  failures, and baseline failures that now pass). Report a test whose result
  changes between runs as flaky, not as a regression or a fix, and record it in
  the ledger, so that later comparisons and texts (such as failure counts in a
  pull request description) take it into account.
- Report every failure with its output. If a check was skipped, say so.
