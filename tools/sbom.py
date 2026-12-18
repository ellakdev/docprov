# SPDX-License-Identifier: EUPL-1.2
"""Complete a syft SPDX JSON scan into the release SBOM.

Usage: sbom.py SYFT_SPDX_JSON [--out reports/sbom.spdx.json] [--allowlist config/licence-allowlist.yaml]

syft reads package names, versions and origins from uv.lock but cannot see licences there. This adds:
- for every Python package, the licence declared in its installed metadata (License-Expression, else the
  License field or trove classifiers mapped to SPDX identifiers); lock entries for other platforms that
  are not installed here (e.g. pywin32) are left out and counted in the document comment;
- the model files of models.lock, one package per model, with the weights licence as declared licence
  and the code licence in the package comment;
- Tesseract, the one native runtime dependency of the image;
- the project itself (EUPL-1.2).
Fails when a licence stays unknown or is AGPL, non-commercial or source-available (tools/check_licences.py),
unless the package is in the allow-list.
"""

import argparse
import hashlib
import json
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
from check_licences import classify, load_allowlist  # noqa: E402

CLASSIFIERS = {
    "MIT License": "MIT",
    "MIT No Attribution License (MIT-0)": "MIT-0",
    "Apache Software License": "Apache-2.0",
    "BSD License": "BSD-3-Clause",
    "ISC License (ISCL)": "ISC",
    "Python Software Foundation License": "PSF-2.0",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0",
    "GNU Lesser General Public License v2 or later (LGPLv2+)": "LGPL-2.1-or-later",
    "GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "GNU Lesser General Public License v3 or later (LGPLv3+)": "LGPL-3.0-or-later",
    "GNU General Public License v2 or later (GPLv2+)": "GPL-2.0-or-later",
    "GNU General Public License v3 or later (GPLv3+)": "GPL-3.0-or-later",
    "The Unlicense (Unlicense)": "Unlicense",
    "Historical Permission Notice and Disclaimer (HPND)": "HPND",
    "European Union Public Licence 1.2 (EUPL 1.2)": "EUPL-1.2",
    "zlib/libpng License": "Zlib",
    "CC0 1.0 Universal (CC0 1.0) Public Domain Dedication": "CC0-1.0",
    "Universal Permissive License (UPL)": "UPL-1.0",
}
ALIASES = {
    "mit": "MIT",
    "mit license": "MIT",
    "the mit license": "MIT",
    "bsd": "BSD-3-Clause",
    "bsd license": "BSD-3-Clause",
    "new bsd": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "3-clause bsd license": "BSD-3-Clause",
    "modified bsd": "BSD-3-Clause",
    "apache 2.0": "Apache-2.0",
    "apache-2": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "apache 2": "Apache-2.0",
    "psf": "PSF-2.0",
    "mpl 2.0": "MPL-2.0",
    "mpl-2.0": "MPL-2.0",
    "lgpl": "LGPL-2.1-or-later",
    "lgplv3": "LGPL-3.0-only",
    "lgpl-2.1-or-later": "LGPL-2.1-or-later",
    "isc": "ISC",
    "isc license": "ISC",
    "hpnd": "HPND",
    "dual license": "",
}
APACHE2 = re.compile(r"apache[ -]?(license)?[ -]?(v|version)?[ -]?2(\.0)?[ -]?(license)?")
SPDX_ID = re.compile(r"^[A-Za-z0-9.+-]+$")
SPDX_EXPR = re.compile(r"^[A-Za-z0-9.+\- ()]+$")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _from_metadata(dist: metadata.Distribution) -> str:
    md = dist.metadata
    expr = (md.get("License-Expression") or "").strip()
    if expr and SPDX_EXPR.match(expr):
        return expr
    field = (md.get("License") or "").strip().split("\n")[0].strip()
    if field and len(field) < 80:
        alias = ALIASES.get(field.lower())
        if alias is None and APACHE2.fullmatch(field.lower()):
            alias = "Apache-2.0"
        if alias:
            return alias
        if SPDX_ID.match(field) and any(c.isdigit() for c in field) or field in ("MIT", "ISC", "Unlicense", "HPND"):
            return field
        if " OR " in field or " AND " in field:
            if SPDX_EXPR.match(field):
                return field
    ids = []
    for c in md.get_all("Classifier") or []:
        if c.startswith("License ::"):
            leaf = c.split("::")[-1].strip()
            if leaf in CLASSIFIERS and CLASSIFIERS[leaf] not in ids:
                ids.append(CLASSIFIERS[leaf])
    if ids:
        return " OR ".join(ids) if len(ids) > 1 else ids[0]
    if field and len(field) < 80:
        return "LicenseRef-" + re.sub(r"[^A-Za-z0-9.-]+", "-", field).strip("-")
    return "NOASSERTION"


def installed() -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            out[_norm(name)] = (dist.version, _from_metadata(dist))
    return out


def _spdxid(kind: str, name: str) -> str:
    h = hashlib.sha256(name.encode()).hexdigest()[:12]
    return f"SPDXRef-{kind}-{re.sub(r'[^A-Za-z0-9.-]+', '-', name)}-{h}"


def model_packages(lock_path: Path) -> list[dict[str, Any]]:
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    pkgs = []
    for m in lock.get("models", []):
        pkgs.append(
            {
                "name": m["name"],
                "SPDXID": _spdxid("Model", m["name"]),
                "versionInfo": m["revision"],
                "downloadLocation": m["source"],
                "filesAnalyzed": False,
                "licenseConcluded": m["weights_licence"],
                "licenseDeclared": m["weights_licence"],
                "copyrightText": "NOASSERTION",
                "primaryPackagePurpose": "OTHER",
                "comment": f"model weights; weights licence {m['weights_licence']}; "
                f"code licence ({m['component']}) {m['code_licence']}",
                "checksums": [{"algorithm": "SHA256", "checksumValue": f["sha256"]} for f in m.get("files", [])[:1]],
            }
        )
    return pkgs


def build(scan: dict[str, Any], lock_path: Path, version: str) -> tuple[dict[str, Any], list[str]]:
    env = installed()
    pkgs: list[dict[str, Any]] = []
    skipped = []
    refs: dict[str, str] = {}
    for p in scan.get("packages", []):
        purl = next((r["referenceLocator"] for r in p.get("externalRefs", []) if r["referenceType"] == "purl"), "")
        if _norm(p.get("name", "")) in ("ai4evidence", "grnet-ai4evidence"):
            continue
        if purl.startswith("pkg:pypi/"):
            key = _norm(p["name"])
            if key not in env:
                skipped.append(p["name"])
                continue
            lic = env[key][1]
        elif purl.startswith("pkg:github/actions/"):
            lic = "MIT"  # GitHub's own actions (CI only), MIT-licensed
        elif not purl:
            continue
        else:
            lic = p.get("licenseDeclared", "NOASSERTION")
        p = dict(p)
        p["licenseConcluded"] = lic
        p["licenseDeclared"] = lic
        if lic.startswith("LicenseRef-"):
            refs[lic] = p["name"]
        pkgs.append(p)
    pkgs.insert(
        0,
        {
            "name": "grnet-ai4evidence",
            "SPDXID": "SPDXRef-Package-ai4evidence",
            "versionInfo": version,
            "downloadLocation": "NOASSERTION",
            "filesAnalyzed": False,
            "licenseConcluded": "EUPL-1.2",
            "licenseDeclared": "EUPL-1.2",
            "copyrightText": "NOASSERTION",
            "primaryPackagePurpose": "APPLICATION",
        },
    )
    pkgs.append(
        {
            "name": "tesseract-ocr",
            "SPDXID": _spdxid("Deb", "tesseract-ocr"),
            "versionInfo": "5",
            "downloadLocation": "https://packages.debian.org/trixie/tesseract-ocr",
            "filesAnalyzed": False,
            "licenseConcluded": "Apache-2.0",
            "licenseDeclared": "Apache-2.0",
            "copyrightText": "NOASSERTION",
            "comment": "Debian package installed in the release image",
        }
    )
    pkgs.extend(model_packages(lock_path))
    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"grnet-ai4evidence-{version}",
        "documentNamespace": f"https://spdx.org/spdxdocs/grnet-ai4evidence-{version}",
        "creationInfo": scan.get("creationInfo") or {"created": "1970-01-01T00:00:00Z", "creators": ["Tool: sbom.py"]},
        "comment": f"{len(skipped)} lock entr{'y' if len(skipped) == 1 else 'ies'} for other platforms left out "
        f"(not installed on linux/x86_64): {', '.join(sorted(skipped))}",
        "packages": pkgs,
        "relationships": [
            {
                "spdxElementId": "SPDXRef-DOCUMENT",
                "relationshipType": "DESCRIBES",
                "relatedSpdxElement": pkgs[0]["SPDXID"],
            }
        ]
        + [
            {"spdxElementId": pkgs[0]["SPDXID"], "relationshipType": "DEPENDS_ON", "relatedSpdxElement": p["SPDXID"]}
            for p in pkgs[1:]
        ],
    }
    if refs:
        doc["hasExtractedLicensingInfos"] = [
            {"licenseId": r, "extractedText": f"Licence text as shipped by {n}", "name": r[len("LicenseRef-") :]}
            for r, n in sorted(refs.items())
        ]
    return doc, skipped


def problems(doc: dict[str, Any], allow: dict[str, str]) -> list[str]:
    out = []
    for p in doc["packages"]:
        lic = p["licenseDeclared"]
        reason = "unknown" if lic in ("NOASSERTION", "NONE", "") else classify(lic.replace("LicenseRef-", ""))
        if reason and p["name"].lower() not in allow:
            out.append(f"{p['name']} {p.get('versionInfo', '')}: {lic} ({reason})")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scan", type=Path)
    ap.add_argument("--out", type=Path, default=REPO / "reports" / "sbom.spdx.json")
    ap.add_argument("--lock", type=Path, default=REPO / "models.lock")
    ap.add_argument("--allowlist", type=Path, default=REPO / "config" / "licence-allowlist.yaml")
    a = ap.parse_args(argv)
    version = re.search(r'^version = "(.*)"', (REPO / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    doc, _ = build(json.loads(a.scan.read_text(encoding="utf-8")), a.lock, version.group(1) if version else "0")
    bad = problems(doc, load_allowlist(a.allowlist))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for b in bad:
        print(f"FAIL {b}")
    print(f"wrote {a.out}: {len(doc['packages'])} packages, {len(bad)} not acceptable")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
