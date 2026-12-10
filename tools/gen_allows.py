#!/usr/bin/env python3
"""Turn a permissive-boot dmesg capture into CIL allow rules.

Usage:
    tools/gen_allows.py <capture.log> [more.log ...] > rules.cil

The a52sxq port has to ship a policy that lets ColorOS's daemons and HALs work
on Samsung hardware; the practical way to build it is to boot permissive,
capture every `avc: denied` line the kernel would have enforced, and turn them
into allows. Rules are union-merged per (source, target, class) so a capture
that trips several times yields one rule.

App sandbox domains are dropped on purpose: widening them would defeat the
point of enabling SELinux in the first place.
"""

from __future__ import annotations

import re
import sys

# Domains that must never be granted anything: allowing these would let a
# system component inject into, or transition into, an app sandbox.
APP_DOMAINS = frozenset(
    {
        "untrusted_app",
        "platform_app",
        "priv_app",
        "system_app",
        "mediaprovider",
        "mediaprovider_app",
        "gmscore_app",
        "shared_relro",
    }
)
APP_DOMAIN_SUFFIXES = ("_app", "_app_36")
_APP_DOMAIN_RE = re.compile(r"_app(?:_\d+)?$")

# Classes where an allow would be an escape rather than a fix.
NEVER_GRANT_CLASSES = frozenset({"process", "process2"})

_AVC = re.compile(
    r"avc:\s+denied\s+\{\s*(?P<perms>[a-z0-9_ ]+?)\s*\}"
    r".*?scontext=u:r:(?P<source>[a-z_0-9]+):\S+"
    r"\s+tcontext=u:(?:object_r|r):(?P<target>[a-z_0-9]+):\S+"
    r"\s+tclass=(?P<tclass>[a-z_0-9]+)"
)

HEADER = """\
; a52sxq enforcing sepolicy: allow rules derived from a permissive-boot
; `dmesg` capture, restricted to non-app domains (daemons, HALs, system
; services). App-domain denials are intentionally excluded so the sandbox
; stays meaningful. Regenerate with `tools/gen_allows.py <capture>`.
"""


def is_grantable(source: str, tclass: str) -> bool:
    if (
        source in APP_DOMAINS
        or source.endswith(APP_DOMAIN_SUFFIXES)
        or _APP_DOMAIN_RE.search(source) is not None
    ):
        return False
    return tclass not in NEVER_GRANT_CLASSES


def parse_capture(
    text: str, rules: dict[tuple[str, str, str], set[str]]
) -> None:
    """Accumulate every grantable denial in `text` into `rules`."""
    for line in text.splitlines():
        if "avc:" not in line or "denied" not in line:
            continue
        match = _AVC.search(line)
        if not match:
            continue
        if not is_grantable(match.group("source"), match.group("tclass")):
            continue
        key = (match.group("source"), match.group("target"), match.group("tclass"))
        rules.setdefault(key, set()).update(match.group("perms").split())


def render(rules: dict[tuple[str, str, str], set[str]]) -> str:
    out = [HEADER]
    for (source, target, tclass) in sorted(rules):
        perms = " ".join(sorted(rules[(source, target, tclass)]))
        out.append(f"(allow {source} {target} ({tclass} ({perms})))")
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    rules: dict[tuple[str, str, str], set[str]] = {}
    for path in argv:
        with open(path, errors="surrogateescape") as f:
            parse_capture(f.read(), rules)
    sys.stdout.write(render(rules))
    print(f"{len(rules)} rules from {len(argv)} capture(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
