#! /usr/bin/env python3
# -*- mode: Python; -*-

"""Distribute uncommitted changes into fixup commits for a branch.

Usage (run at the top level of the repository, with nothing staged):

    fixup_hunks.py plan <base> <plan.json> [<new file>...]
        Split the uncommitted changes of tracked files into hunks, find
        with `git blame` the commit in <base>..HEAD that last touched the
        lines each hunk changes (or, for a pure addition, the lines next
        to it), and write the plan to <plan.json>. Prints a table of the
        hunks. Untracked files are included only when listed as
        <new file> arguments (paths relative to the top level), because
        the working tree may hold many unrelated untracked files; a
        listed file may be ignored by .gitignore (such as a test input
        *.vrt).

    fixup_hunks.py commit <plan.json>
        Create one commit "fixup! <sha>" for each target commit, in branch
        order, from the hunks assigned to it, and then one ordinary commit
        for each entry of the plan's optional "new_commits" list, in list
        order. Each hunk's "target" must be the full SHA of a branch
        commit, the "id" of a "new_commits" entry, or "new" to leave the
        hunk uncommitted. A "new_commits" entry is
        {"id": "N1", "message_file": "<path>"}; the file holds the
        complete commit message. Fails if HEAD or the uncommitted changes
        differ from when the plan was made.

The commits are built in the index from HEAD's file contents, so the
working tree is never modified. Fold the fixups afterwards with
`git rebase --autosquash <base>`; the new commits stay on top, in order.
"""

import hashlib
import json
import os
import re
import subprocess
import sys

HUNK_RE = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
ENC = 'utf-8'
ERRS = 'surrogateescape'


def git(*args: str, input_bytes: bytes | None = None) -> bytes:
    """Run git and return its stdout; exit with git's message on failure."""
    proc = subprocess.run(
        ['git', *args], check=False, input=input_bytes, capture_output=True
    )
    if proc.returncode != 0:
        sys.exit(
            f'git {" ".join(args)} failed:\n{proc.stderr.decode(ENC, ERRS)}'
        )
    return proc.stdout


def text(b: bytes) -> str:
    return b.decode(ENC, ERRS)


def head_lines(path: str, rev: str = 'HEAD') -> list[str]:
    """Return the lines (with line ends) of path in rev."""
    return text(git('show', f'{rev}:{path}')).splitlines(keepends=True)


def tracked_diff() -> str:
    return text(
        git(
            '-c',
            'core.quotePath=false',
            'diff',
            '-U0',
            '--no-color',
            '--no-ext-diff',
            '--no-renames',
            '--src-prefix=a/',
            '--dst-prefix=b/',
            'HEAD',
            '--',
        )
    )


def check_toplevel() -> None:
    """Exit unless the current directory is the top level of the working
    tree (diff paths are relative to it)."""
    if text(git('rev-parse', '--show-prefix')).strip():
        sys.exit('Run this script at the top level of the working tree.')


def check_new_files(paths: list[str]) -> None:
    """Exit unless every path is an existing regular file not tracked by
    git."""
    for path in paths:
        if not os.path.isfile(path) or os.path.islink(path):
            sys.exit(f'Not a regular file: {path}')
        if git('ls-files', '-z', '--', path).strip():
            sys.exit(f'Already tracked, not a new file: {path}')


def changes_fingerprint(diff: str, untracked: list[str]) -> str:
    """Hash the uncommitted changes, so that the command commit can check
    that they have not changed since the plan."""
    h = hashlib.sha256(diff.encode(ENC, ERRS))
    for path in untracked:
        h.update(path.encode(ENC, ERRS))
        with open(path, 'rb') as f:
            h.update(f.read())
    return h.hexdigest()


def parse_diff(diff: str) -> list[dict]:
    """Parse a `git diff -U0` into hunks with their old and new lines
    (line ends kept)."""
    hunks: list[dict] = []
    path = None
    kind = 'modify'
    cur = None
    last_side = ''
    for line in diff.splitlines(keepends=True):
        if cur is not None and line[:1] in '+-':
            cur['new' if line[0] == '+' else 'old'].append(
                line[1:] if line.endswith('\n') else line[1:] + '\n'
            )
            last_side = line[0]
        elif cur is not None and line.startswith('\\'):
            # "\ No newline at end of file" applies to the previous line
            side = 'new' if last_side == '+' else 'old'
            cur[side][-1] = cur[side][-1].rstrip('\n')
        elif line.startswith('diff --git '):
            path, kind, cur = None, 'modify', None
        elif line.startswith('new file mode'):
            kind = 'add'
        elif line.startswith('deleted file mode'):
            kind = 'delete'
        elif line.startswith(('Binary files ', 'GIT binary patch')):
            hunks.append(
                {
                    'path': path or line.strip(),
                    'kind': 'binary',
                    'old': [],
                    'new': [],
                }
            )
        elif line.startswith('--- '):
            if line.rstrip('\n') != '--- /dev/null':
                path = line[6:].rstrip('\n')
        elif line.startswith('+++ '):
            if line.rstrip('\n') != '+++ /dev/null':
                path = line[6:].rstrip('\n')
            if path and path.startswith('"'):
                sys.exit(f'Quoted path not supported: {path}')
        elif m := HUNK_RE.match(line):
            os_, oc, ns, nc = m.groups()
            cur = {
                'path': path,
                'kind': kind,
                'header': line.rstrip('\n'),
                'old_start': int(os_),
                'old_count': 1 if oc is None else int(oc),
                'new_start': int(ns),
                'new_count': 1 if nc is None else int(nc),
                'old': [],
                'new': [],
            }
            hunks.append(cur)
    return hunks


def blame(path: str, start: int, end: int) -> list[str]:
    """Return the commit SHA of each line start..end of path in HEAD."""
    out = text(
        git('blame', '--porcelain', '-L', f'{start},{end}', 'HEAD', '--', path)
    )
    return [
        ln.split()[0]
        for ln in out.splitlines()
        if re.match(r'^[0-9a-f]{40} \d+ \d+', ln)
    ]


def classify(hunk: dict, branch: dict[str, None]) -> None:
    """Set the hunk's candidate commits, status and default target."""
    if hunk['kind'] in ('binary', 'untracked', 'add'):
        hunk.update(candidates=[], status=hunk['kind'], target=None)
        return
    n = len(head_lines(hunk['path']))
    if hunk['old_count'] > 0:
        shas = blame(
            hunk['path'],
            hunk['old_start'],
            hunk['old_start'] + hunk['old_count'] - 1,
        )
        how = 'lines'
    else:
        # Pure addition after line old_start: use the lines before and
        # after it.
        lines = [
            x for x in (hunk['old_start'], hunk['old_start'] + 1) if 1 <= x <= n
        ]
        shas = [s for x in lines for s in blame(hunk['path'], x, x)]
        how = 'neighbours'
    cands = sorted({s for s in shas if s in branch}, key=list(branch).index)
    has_base = any(s not in branch for s in shas)
    if len(cands) == 1 and not has_base:
        status, target = f'auto ({how})', cands[0]
    elif len(cands) == 1 and how == 'neighbours':
        status, target = 'auto (one neighbour from base)', cands[0]
    elif not cands:
        status, target = f'base ({how} predate the branch)', None
    elif has_base:
        status, target = f'mixed ({how}: branch and base)', None
    else:
        status, target = f'ambiguous ({how})', None
    hunk.update(candidates=cands, status=status, target=target)


def cmd_plan(base: str, out_path: str, untracked: list[str]) -> None:
    check_toplevel()
    check_new_files(untracked)
    if git('diff', '--cached', '--name-only').strip():
        sys.exit(
            'The index has staged changes; unstage them first'
            ' (git restore --staged .).'
        )
    commits = text(
        git('rev-list', '--reverse', '--no-merges', f'{base}..HEAD')
    ).split()
    if not commits:
        sys.exit(f'No commits in {base}..HEAD.')
    merges = text(git('rev-list', '--merges', f'{base}..HEAD')).split()
    subjects = {
        c: text(git('log', '-1', '--format=%s', c)).strip() for c in commits
    }
    branch: dict[str, None] = dict.fromkeys(commits)  # ordered set
    diff = tracked_diff()
    hunks = parse_diff(diff)
    for path in untracked:
        with open(path, 'rb') as f:
            content = text(f.read())
        hunks.append(
            {
                'path': path,
                'kind': 'untracked',
                'old': [],
                'new': content.splitlines(keepends=True),
            }
        )
    for i, h in enumerate(hunks, 1):
        h['id'] = f'H{i}'
        classify(h, branch)
    plan = {
        'base': base,
        'head': text(git('rev-parse', 'HEAD')).strip(),
        'fingerprint': changes_fingerprint(diff, untracked),
        'new_files': untracked,
        'commits': [{'sha': c, 'subject': subjects[c]} for c in commits],
        'merges': merges,
        'hunks': hunks,
    }
    with open(out_path, 'w', encoding=ENC, errors=ERRS) as f:
        json.dump(plan, f, indent=1, ensure_ascii=False)
    short = {c: f'{c[:9]} {subjects[c][:50]}' for c in commits}
    print(
        f'Branch commits (oldest first): {len(commits)};'
        f' merge commits: {len(merges)}'
    )
    for c in commits:
        print(f'  {short[c]}')
    print()
    for h in hunks:
        where = h.get('header', h['kind'])
        tgt = short.get(h['target'], '?') if h['target'] else '? (assign)'
        print(
            f'{h["id"]:>4}  {h["path"]}  {where}\n      {h["status"]} -> {tgt}'
        )
        if not h['target'] and h['candidates']:
            print(
                '      candidates: '
                + '; '.join(short[c] for c in h['candidates'])
            )
    print(f'\nPlan written to {out_path}')


def apply_hunks(lines: list[str], hunks: list[dict], path: str) -> list[str]:
    """Apply -U0 hunks (positions relative to `lines`) to a copy of `lines`."""
    result = list(lines)
    for h in sorted(hunks, key=lambda h: h['old_start'], reverse=True):
        start = h['old_start'] - 1 if h['old_count'] > 0 else h['old_start']
        if result[start : start + h['old_count']] != h['old']:
            sys.exit(
                f'{h["id"]}: old lines do not match the planned HEAD version'
                f' of {path}'
            )
        result[start : start + h['old_count']] = h['new']
    return result


def head_mode(path: str, rev: str) -> str:
    return text(git('ls-tree', rev, '--', path)).split()[0]


def stage(path: str, content: list[str], mode: str) -> None:
    blob = text(
        git(
            'hash-object',
            '-w',
            '--stdin',
            input_bytes=''.join(content).encode(ENC, ERRS),
        )
    ).strip()
    git('update-index', '--add', '--cacheinfo', f'{mode},{blob},{path}')


def cmd_commit(plan_path: str) -> None:
    with open(plan_path, encoding=ENC, errors=ERRS) as f:
        plan = json.load(f)
    check_toplevel()
    if text(git('rev-parse', 'HEAD')).strip() != plan['head']:
        sys.exit('HEAD has moved since the plan was made; make a new plan.')
    check_new_files(plan['new_files'])
    if (
        changes_fingerprint(tracked_diff(), plan['new_files'])
        != plan['fingerprint']
    ):
        sys.exit(
            'The uncommitted changes differ from the plan; make a new plan.'
        )
    if git('diff', '--cached', '--name-only').strip():
        sys.exit('The index has staged changes; unstage them first.')
    order = [c['sha'] for c in plan['commits']]
    new_commits = plan.get('new_commits', [])
    messages = {}
    for nc in new_commits:
        if nc['id'] in order or nc['id'] == 'new' or nc['id'] in messages:
            sys.exit(f'Invalid or duplicate new commit id: {nc["id"]!r}')
        with open(nc['message_file'], encoding=ENC, errors=ERRS) as f:
            messages[nc['id']] = f.read()
        if not messages[nc['id']].strip():
            sys.exit(
                f'Empty commit message for {nc["id"]}: {nc["message_file"]}'
            )
    # HEAD moves with each commit made here; hunk positions refer to this
    # commit
    orig = plan['head']
    hunks = plan['hunks']
    for h in hunks:
        t = h.get('target')
        if t != 'new' and t not in order and t not in messages:
            sys.exit(
                f'{h["id"]} ({h["path"]}): target must be a branch commit SHA,'
                f" a new commit id or 'new', not {t!r}."
            )
        if h['kind'] == 'binary' and t != 'new':
            sys.exit(f"{h['id']}: binary changes can only have target 'new'.")
    unused = [
        nid for nid in messages if not any(h['target'] == nid for h in hunks)
    ]
    if unused:
        sys.exit(f'New commits without hunks: {", ".join(unused)}')
    by_file: dict[str, list[dict]] = {}
    for h in hunks:
        by_file.setdefault(h['path'], []).append(h)
    for path, hs in by_file.items():
        if (
            any(h['kind'] in ('add', 'delete') for h in hs)
            and len({h['target'] for h in hs}) > 1
        ):
            sys.exit(
                f'{path}: all hunks of an added or deleted file must have'
                ' the same target.'
            )
    done: set[str] = set()  # ids of hunks already committed
    made = []
    for sha in order + list(messages):
        group = [h for h in hunks if h['target'] == sha]
        if not group:
            continue
        for path in dict.fromkeys(h['path'] for h in group):
            first = by_file[path][0]
            if first['kind'] == 'untracked':
                mode = '100755' if os.access(path, os.X_OK) else '100644'
                stage(path, first['new'], mode)
            elif first['kind'] == 'delete':
                git('update-index', '--force-remove', '--', path)
            else:
                applied = [
                    h
                    for h in by_file[path]
                    if h['id'] in done or h['target'] == sha
                ]
                base_lines = (
                    [] if first['kind'] == 'add' else head_lines(path, orig)
                )
                mode = (
                    '100644'
                    if first['kind'] == 'add'
                    else head_mode(path, orig)
                )
                stage(path, apply_hunks(base_lines, applied, path), mode)
        if sha in messages:
            git(
                'commit',
                '--quiet',
                '--cleanup=whitespace',
                '-F',
                '-',
                input_bytes=messages[sha].encode(ENC, ERRS),
            )
            label = f'{sha}: {messages[sha].splitlines()[0]}'
        else:
            git('commit', '--quiet', '-m', f'fixup! {sha}')
            label = f'fixup! {sha[:9]}'
        done.update(h['id'] for h in group)
        made.append((label, len(group)))
    for label, n in made:
        print(f'{label}  ({n} hunk{"s" if n > 1 else ""})')
    left = [h['id'] for h in hunks if h['target'] == 'new']
    print(f"Left uncommitted (target 'new'): {', '.join(left) or 'none'}")


def main() -> None:
    if len(sys.argv) >= 4 and sys.argv[1] == 'plan':
        cmd_plan(sys.argv[2], sys.argv[3], sys.argv[4:])
    elif len(sys.argv) == 3 and sys.argv[1] == 'commit':
        cmd_commit(sys.argv[2])
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
