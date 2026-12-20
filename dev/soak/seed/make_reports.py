"""Write the report files sfmon's two file-fed jobs read, for the soak.

    python make_reports.py <dir> [<dir> ...]

Scans the given SFDX source folders and writes into seed/reports/:

- minimal-perm-sets.json for monitor_minimal_perm_sets: counts the permission
  entries in each *.permissionset-meta.xml, the way a metadata pipeline would.
- pmd-report.xml and ruleset.xml for monitor_pmd_code_smells. This is a
  SAMPLE in PMD's XML report format, not a PMD scan: a few line-level
  heuristics standing in for PMD rules, so the parser and the PMD panels get
  real class names and line numbers. Run real PMD instead when Java is around:
  pmd check -d <dirs> -R seed/reports/ruleset.xml -f xml -r seed/reports/pmd-report.xml

docker-compose.reports.yml mounts the three files into the image.
"""

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import quoteattr

OUT = Path(__file__).resolve().parent / "reports"
MD = "{http://soap.sforce.com/2006/04/metadata}"
PERMISSION_TAGS = {
    "applicationVisibilities",
    "classAccesses",
    "customMetadataTypeAccesses",
    "customPermissions",
    "customSettingAccesses",
    "fieldPermissions",
    "flowAccesses",
    "objectPermissions",
    "pageAccesses",
    "recordTypeVisibilities",
    "tabSettings",
    "userPermissions",
}
THRESHOLD = 5

# rule -> (PMD category, line test). A test gets (line, previous lines).
RULES = {
    "DebugsShouldUseLoggingLevel": (
        "bestpractices",
        lambda ln, _p: "System.debug(" in ln and "LoggingLevel" not in ln,
    ),
    "IfStmtsMustUseBraces": (
        "codestyle",
        lambda ln, _p: re.search(r"\bif\s*\(.*\)\s*[^{\s]", ln) is not None and "{" not in ln,
    ),
    "ApexDoc": (
        "documentation",
        lambda ln, p: (
            re.search(r"\b(public|global)\b.*\b(class|interface)\b", ln) is not None
            and not any("*/" in x for x in p[-3:])
        ),
    ),
    "ApexCRUDViolation": (
        "security",
        lambda ln, _p: (
            re.search(r"\[\s*SELECT\b|^\s*(insert|update|delete|upsert)\s+\w", ln, re.I) is not None
            and "WITH USER_MODE" not in ln.upper()
            and "WITH SECURITY_ENFORCED" not in ln.upper()
        ),
    ),
    "ApexAssertionsShouldIncludeMessage": (
        "bestpractices",
        lambda ln, _p: (
            re.search(r"(System\.)?assert(Equals|NotEquals)?\s*\(", ln) is not None
            and ln.count(",") < 2
        ),
    ),
    "EmptyCatchBlock": (
        "errorprone",
        lambda ln, _p: re.search(r"catch\s*\([^)]*\)\s*\{\s*\}", ln) is not None,
    ),
}


def perm_sets(dirs):
    rows, total = [], 0
    for d in dirs:
        for f in sorted(Path(d).rglob("*.permissionset-meta.xml")):
            total += 1
            root = ET.parse(f).getroot()
            count = sum(1 for c in root if c.tag.removeprefix(MD) in PERMISSION_TAGS)
            if count <= THRESHOLD:
                label = root.findtext(f"{MD}label") or f.name.split(".")[0]
                rows.append({"name": label, "file_path": f.name, "permission_count": count})
    return {
        "scan_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_permission_sets": total,
        "threshold": THRESHOLD,
        "minimal_permission_sets": rows,
    }


def pmd_report(dirs):
    out = ['<?xml version="1.0" encoding="UTF-8"?>']
    out.append(
        '<pmd xmlns="http://pmd.sourceforge.net/report/2.0.0" version="7.0.0" '
        f'timestamp="{datetime.now(UTC).isoformat(timespec="milliseconds")}">'
    )
    found = 0
    for d in dirs:
        for f in sorted(Path(d).rglob("*.cls")):
            lines = f.read_text(encoding="utf-8").splitlines()
            hits = []
            for i, ln in enumerate(lines, 1):
                for rule, (cat, test) in RULES.items():
                    if test(ln, lines[: i - 1]):
                        hits.append((i, rule, cat))
            if not hits:
                continue
            out.append(f"<file name={quoteattr(str(f))}>")
            for i, rule, cat in hits:
                out.append(
                    f'<violation beginline="{i}" endline="{i}" begincolumn="1" endcolumn="1" '
                    f'rule="{rule}" ruleset="{cat}" priority="3">sample</violation>'
                )
            out.append("</file>")
            found += len(hits)
    out.append("</pmd>")
    return "\n".join(out) + "\n", found


def ruleset():
    refs = "\n".join(
        f'    <rule ref="category/apex/{cat}.xml/{rule}"/>' for rule, (cat, _t) in RULES.items()
    )
    # One rule nobody breaks, so the "0 violations" path is exercised too.
    refs += '\n    <rule ref="category/apex/performance.xml/OperationWithLimitsInLoop"/>'
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<ruleset name="sfmon soak" xmlns="http://pmd.sourceforge.net/ruleset/2.0.0">\n'
        "    <description>Apex rules for the soak PMD report.</description>\n"
        f"{refs}\n</ruleset>\n"
    )


def main(dirs):
    if not dirs:
        sys.exit(__doc__)
    OUT.mkdir(exist_ok=True)
    report = perm_sets(dirs)
    (OUT / "minimal-perm-sets.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    xml, found = pmd_report(dirs)
    (OUT / "pmd-report.xml").write_text(xml, encoding="utf-8")
    (OUT / "ruleset.xml").write_text(ruleset(), encoding="utf-8")
    print(
        f"{report['total_permission_sets']} permission sets, {len(report['minimal_permission_sets'])} minimal; "
        f"{found} sample PMD violations -> {OUT}"
    )


if __name__ == "__main__":
    main(sys.argv[1:])
