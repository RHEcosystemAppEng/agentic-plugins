#!/usr/bin/env python3
"""Register only completed evaluations from a revision-bound CLI batch summary.

Runtime errors and unexecuted skills retain their previous SHA. Completed trial
SUCCESS/WARNING/FAILURE outcomes remain registerable after static/publication
gates pass. The shared task makes one [skip-evaluation] bookkeeping commit.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from update_skill_shas import update_skill_shas


def eligible_skills(summary: dict, revision: str, changed_skills: list[str]) -> set[str]:
    """Fail closed on identity mismatches; correlate results by ID rather than array position."""
    if (
        summary["schema_version"] != "1.0"
        or summary["source_revision"] != revision
        or 2 not in summary["tiers"]
        or len(set(changed_skills)) != len(changed_skills)
        or set(summary["changed_skills"]) != set(changed_skills)
        or len(summary["changed_skills"]) != len(changed_skills)
    ):
        raise ValueError("Batch identity does not match registration request")
    if any(summary["results"][key]["result"] != "SUCCESS" for key in ("tier1", "publication")):
        raise ValueError("Static and publication gates must pass before registration")
    items = summary["items"]
    identifiers = [item["skill_id"] for item in items]
    if len(identifiers) != len(changed_skills) or set(identifiers) != set(changed_skills):
        raise ValueError("Batch must contain exactly one outcome per requested skill")
    states = {"SUCCESS", "WARNING", "FAILURE", "ERROR", "SKIPPED"}
    if any(item[key]["result"] not in states for item in items for key in ("tier1", "tier2", "publication")):
        raise ValueError("Unknown evaluation outcome")
    return {
        item["skill_id"]
        for item in items
        if item["tier2"]["result"] in {"SUCCESS", "WARNING", "FAILURE"}
        and item["publication"]["result"] == "SUCCESS"
        and item["tier1"]["result"] in {"SUCCESS", "SKIPPED"}
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-sha", required=True)
    parser.add_argument("--changed-skills", nargs="*", default=[])
    parser.add_argument("--batch-manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        summary = json.loads(args.batch_manifest.read_text())
        eligible = eligible_skills(summary, args.current_sha, args.changed_skills)
    except (OSError, ValueError, KeyError, TypeError):
        print("Invalid or mismatched evaluation batch; no SHAs registered", file=sys.stderr)
        return 2
    # Explicit inclusion is essential: never update skills absent from this batch.
    changed = update_skill_shas(args.current_sha, skills=eligible)
    print(f"Registered {len(changed)} skill manifest(s) at {args.current_sha}")
    for skill in sorted(set(args.changed_skills) - eligible):
        print(f"Left at previous SHA: {skill}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
