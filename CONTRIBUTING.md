<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Contributing

## Developer Certificate of Origin

Every commit must carry a `Signed-off-by: Name <email>` line (DCO 1.1, <https://developercertificate.org/>).
Use `git commit -s`, or `git rebase --signoff <base>` before pushing. CI rejects commits without it.

## Commit messages

One line, Conventional Commits, no body:
`<type>(<scope>): <summary>` with type one of build, chore, ci, docs, feat, fix, perf, refactor, test.
`make commits` checks this locally.

## Review rule

Every change is reviewed by a person other than its author before it reaches the shared repository.
Decisions that change the architecture are written up as design notes in `docs/` and reviewed with the
change.

## Running the checks

```sh
make sync      # locked environment
make check     # ruff, REUSE, mypy, licence check, commit check, tests
make test      # tests only
```

## Data

Only synthetic or public documents enter the repository. Never commit a real citizen document, a crop
or text of one, or any personal value. Tests that need private documents read `AI4E_PRIVATE_SET` and
skip without it.

## Licences

New code is EUPL-1.2; data, templates and documentation CC-BY-4.0. Add an SPDX header to every new file.
Dependencies must not be AGPL, non-commercial or of unknown licence (`make licences`).
