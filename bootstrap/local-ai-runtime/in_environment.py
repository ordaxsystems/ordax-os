#!/usr/bin/env python3
"""Runs one command inside the exact environment the local AI engine is built in.

system/services/local-ai/source-lock.json says which one: a base image by digest,
an Ubuntu archive as it was at one moment, and the version of each package. The
engine is linked statically, so a glibc update in a live archive changes its
bytes; here nothing changes until the lock does.

    in_environment.py --work DIR -- python3 build.py build ...

The command sees this repository and DIR at their own paths, as the same user.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SOURCE_LOCK = ROOT / "system/services/local-ai/source-lock.json"
HOST_CA = "/etc/ssl/certs/ca-certificates.crt"
BOOTSTRAP_CA = "/run/ordax-host-ca.pem"
CA_CONFIG = Path("/etc/apt/apt.conf.d/49ordax-ca-bootstrap")
KEYRING = "/usr/share/keyrings/ubuntu-archive-keyring.gpg"
PASSED = ("ORDAX_SOURCE_COMMIT",)


def environment() -> dict:
    return json.loads(SOURCE_LOCK.read_text(encoding="utf-8"))["engine"]["linux_build_environment"]


def docker_command(pinned: dict, work: Path, command: list[str], uid: int, gid: int) -> list[str]:
    mounts = [f"type=bind,src={HOST_CA},dst={BOOTSTRAP_CA},readonly", f"type=bind,src={ROOT},dst={ROOT},readonly",
              f"type=bind,src={work},dst={work}"]
    return ["docker", "run", "--rm", "--platform", "linux/amd64", "--workdir", str(ROOT),
            *(part for mount in mounts for part in ("--mount", mount)),
            *(part for name in PASSED if name in os.environ for part in ("--env", name)),
            pinned["base_image"], "/bin/bash", "-c", BOOTSTRAP, "in-environment", pinned["apt_snapshot"],
            f"python3={pinned['packages']['python3']}", str(Path(__file__).resolve()), "--inside", f"{uid}:{gid}",
            "--", *command]


# The base image has neither Python nor certificates. The host's certificates only
# fetch the image's own; apt checks Ubuntu's signature on every package either way.
BOOTSTRAP = f"""
set -euo pipefail
snapshot=$1 python=$2; shift 2
rm -f /etc/apt/sources.list /etc/apt/sources.list.d/*
printf '%s\\n' 'Types: deb' "URIs: https://snapshot.ubuntu.com/ubuntu/$snapshot" \\
  'Suites: noble noble-updates noble-security' 'Components: main universe' \\
  'Signed-By: {KEYRING}' > /etc/apt/sources.list.d/ordax.sources
echo 'Acquire::https::CaInfo "{BOOTSTRAP_CA}";' > {CA_CONFIG}
for attempt in 1 2 3; do
  apt-get -o Acquire::Retries=2 -o Acquire::https::Timeout=30 update --error-on=any >&2 && break
  [ "$attempt" != 3 ] || exit 1
  sleep $((attempt * 5))
done
export DEBIAN_FRONTEND=noninteractive
apt-get install -y --no-install-recommends ca-certificates "$python" >&2
rm {CA_CONFIG}
exec python3 "$@"
"""


def install(packages: dict[str, str]) -> None:
    command = ["apt-get", "install", "-y", "--no-install-recommends", "--allow-downgrades",
               *(f"{name}={version}" for name, version in packages.items())]
    for attempt in (1, 2, 3):
        if subprocess.run(command).returncode == 0:
            return
        time.sleep(attempt * 5)
    # Every wrong version at once, instead of apt's first complaint.
    policy = subprocess.run(["apt-cache", "policy", *packages], capture_output=True, text=True).stdout
    raise SystemExit(f"LOCAL_AI_BUILD_ENVIRONMENT=FAIL the pinned packages did not install\n{policy}")


def verify(packages: dict[str, str]) -> None:
    listed = subprocess.run(["dpkg-query", "-W", "-f=${Package} ${Version}\n", *packages],
                            check=True, capture_output=True, text=True).stdout
    found = dict(line.split() for line in listed.splitlines())
    if found != packages:
        raise SystemExit(f"LOCAL_AI_BUILD_ENVIRONMENT=FAIL found={found} pinned={packages}")
    print(f"LOCAL_AI_BUILD_ENVIRONMENT=PASS packages={len(found)}", file=sys.stderr, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--inside", help=argparse.SUPPRESS)
    parser.add_argument("command", nargs="+")
    arguments = parser.parse_args()
    pinned = environment()
    if arguments.inside is None:
        if arguments.work is None:
            parser.error("--work is required")
        work = arguments.work.resolve(strict=True)
        sys.exit(subprocess.run(docker_command(pinned, work, arguments.command, os.getuid(), os.getgid())).returncode)
    # What the command prints is its result; what apt prints is not.
    result = os.dup(1)
    os.dup2(2, 1)
    install(pinned["packages"])
    verify(pinned["packages"])
    os.dup2(result, 1)
    uid, gid = map(int, arguments.inside.split(":"))
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    os.environ["HOME"] = "/tmp"
    os.execvp(arguments.command[0], arguments.command)


if __name__ == "__main__":
    main()
