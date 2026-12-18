<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# AI4Evidence

AI4Evidence turns one PDF of a Greek or English public-sector supporting document (a certificate, a
solemn declaration) into one JSON file of labelled, traceable data. Every value points back to the page
region it came from. It runs on a plain CPU machine, with no network access during processing.

The pipeline has nine stages, each a separate command over a shared JSON working document:
intake, text and layout, classification, entities, fields and tables, personal data, rules,
vocabulary mapping and assembly.

## Quick start

```sh
make sync                     # install the locked environment (Python 3.15, uv)
ai4evidence --help
make check                    # lint, type check, licence checks, commit checks, tests
```

Contribution rules are in `CONTRIBUTING.md`; installation details will be in `docs/`.

## Licence

Code is licensed under the [EUPL-1.2](LICENSE). Data, templates and documentation are licensed under
CC-BY-4.0. Every file carries an SPDX header; see `REUSE.toml` and `LICENSES/`.
