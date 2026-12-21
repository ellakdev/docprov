<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0013: Synthetic test data in the repo; real documents outside it

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
No real citizen documents may enter the repository. Real LOGIC documents exist but contain personal data.

## Decision
- The repo holds only synthetic or public documents: a deterministic generator (fictional companies and
  people, identifiers with valid or deliberately invalid check digits, digital and scanned variants,
  edge cases) that writes labels (type, fields, personal data, boxes) beside each file. Generated files are
  rebuilt by `make fixtures`; the dev/test split and label hashes are frozen in a committed manifest.
- `data/sources.yaml` registers every source (origin, method, licence or legal basis, personal data, uses,
  storage, retention, owner).
- Real documents live outside the repo, read-only, via `AI4E_PRIVATE_SET`; tests that need them skip when
  unset and report scores only, never text, values or images.
- Synthetic pages carry a "synthetic" footer and fake codes; classifiers drop them before features.
- Reference company for end-to-end cases: «ΣΥΝΘΕΤΙΚΗ ΕΤΑΙΡΕΙΑ ΔΟΚΙΜΩΝ Α.Ε.», AFM 998877666.

## Consequences
Synthetic scores overstate real quality; realism is checked on the private set by hand.

## Alternatives considered
- Anonymised real documents — re-identification risk and licence questions for little gain.
