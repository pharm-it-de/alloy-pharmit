#!/usr/bin/env python3
"""Warm up Alloy beside Promtail. Leave the final stop to the operator."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/config.alloy"
POSITIONS = "/var/lib/alloy/data/loki.source.docker.default/positions.yml"
FORWARD = "forward_to = [loki.write.default.receiver]"
DISCARD = "forward_to = [] // Temporary Promtail migration warm-up"
PROJECT = "alloy-pharmit"
COMPOSE = ("docker", "compose", "-p", PROJECT, "-f", "docker-compose.yml", "--env-file", ".env")
CURL = ("curl", "--disable", "--noproxy", "*", "--fail", "--silent", "--show-error", "--max-time", "10")
WEB = "http://127.0.0.1:12345"


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def replace_config(content):
    # The directory bind mount makes a renamed file visible to the running agent.
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, mode="w", delete=False) as out:
        out.write(content)
        os.fchmod(out.fileno(), 0o644)
    os.replace(out.name, CONFIG)


def positions(container, filename):
    # Files contain target metadata. Keep it private and out of the terminal.
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "positions"
        run("docker", "cp", f"{container}:{filename}", str(dest))
        return dest.read_text()


def read_cursors(content, legacy):
    # Promtail 3.4 serializes simple keys. Alloy 1.23 adds a target label set
    # to each key. Accept only the known Docker cursor layouts.
    if legacy:
        records = [line for line in content.splitlines() if line.strip().startswith("cursor-")]
        pattern = r'  cursor-([a-f0-9]{64}): "(\d+)"'
    else:
        records = content.split("\n  ? path: cursor-")[1:]
        pattern = r'([a-f0-9]{64})\n    labels: .*?\n  : "(\d+)"\s*'
    offsets = {}
    for record in records:
        match = re.fullmatch(pattern, record, re.DOTALL)
        require(match, "Unknown cursor format. Keep Promtail running.")
        key, timestamp = match.groups()
        require(key not in offsets, "Ambiguous Docker cursor. Keep Promtail running.")
        offsets[key] = int(timestamp)
    require(offsets, "No Docker cursors yet. Check discovery and try again.")
    return offsets


def check_offsets():
    old = read_cursors(positions("promtail", "/tmp/positions.yaml"), legacy=True)
    new = read_cursors(positions("alloy", POSITIONS), legacy=False)
    active = set(run("docker", "ps", "--no-trunc", "--quiet").splitlines())
    targets = (old.keys() | new.keys()) & active
    require(targets, "No matching running containers. Keep Promtail running.")
    # Offsets are Unix seconds, updated asynchronously. Allow for both flushes.
    cutoff = int(time.time()) - 30
    behind = [
        key[:12] for key in sorted(targets)
        if key not in old or key not in new or new[key] < min(old[key], cutoff)
    ]
    require(not behind, "Waiting for both collectors to catch up on " + ", ".join(behind))
    print(f"Checked {len(targets)} active Docker cursors (30s tolerance).")


def config_mount(name):
    template = ('{{range .Mounts}}{{if eq .Destination "/etc/' + name +
                '"}}{{.Source}}{{end}}{{end}}')
    source = run("docker", "inspect", "-f", template, name)
    require(source, f"Missing /etc/{name} bind mount.")
    return Path(source).resolve()


def check_host():
    endpoint = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(endpoint.startswith("unix://"), "Run on the Docker host with a local socket.")
    require(not CONFIG.is_symlink(), "Use a separate, unmodified Alloy checkout.")
    require(run("docker", "inspect", "-f", "{{.State.Running}}", "promtail") == "true",
            "Promtail must stay running throughout migration.")
    project = run("docker", "inspect", "-f",
                  '{{index .Config.Labels "com.docker.compose.project"}}', "promtail")
    legacy = config_mount("promtail")
    require((legacy / "config.yml").is_file(), "Restore the original Promtail config.yml first.")
    require(project and project != PROJECT and legacy != CONFIG.parent.resolve(),
            "Keep Promtail in its own Compose project and checkout.")


def migrate(step):
    check_host()
    live = run("git", "show", "HEAD:config/config.alloy") + "\n"
    require(live.count(FORWARD) == 1, "Unexpected committed Alloy configuration.")
    warm = live.replace(FORWARD, DISCARD)
    current = CONFIG.read_text()
    if step == "warmup":
        require(current in (live, warm), "Refusing to overwrite local configuration edits.")
        require(not run("docker", "ps", "-aq", "--filter", "name=^/alloy$"),
                "Alloy already exists. Do not warm up an existing installation.")
        run(*COMPOSE, "config", "--quiet")
        replace_config(warm)
        run(*COMPOSE, "up", "-d", "--no-deps", "alloy")
        print("Warm-up started. Keep Promtail running. Run check after discovery.")
        return

    require(current == warm, "Expected the temporary warm-up config. Check the migration state.")
    owner = run(*COMPOSE, "ps", "-q", "alloy")
    require(owner == run("docker", "inspect", "-f", "{{.Id}}", "alloy")
            and config_mount("alloy") == CONFIG.parent.resolve(),
            "Check the running Alloy project and mount.")
    run(*CURL, WEB + "/-/healthy")
    check_offsets()
    if step == "enable":
        replace_config(live)
        try:
            run(*CURL, "-X", "POST", WEB + "/-/reload")
        except subprocess.CalledProcessError:
            replace_config(warm)
            run(*CURL, "-X", "POST", WEB + "/-/reload")
            raise SystemExit("Restored warm-up. Keep Promtail running and check Alloy before retrying.")
        print("Forwarding enabled. Verify Loki delivery before stopping Promtail.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("warmup", "check", "enable"))
    os.environ.pop("CLIENT_URL", None)
    os.environ["COMPOSE_REMOVE_ORPHANS"] = "false"
    try:
        migrate(parser.parse_args().step)
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"{error.cmd[0]} failed. Keep Promtail running and inspect Alloy.") from None
    except OSError as error:
        raise SystemExit(f"Migration failed ({error}). Keep Promtail running.") from None
