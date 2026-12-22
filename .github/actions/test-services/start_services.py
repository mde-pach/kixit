"""Start the containers declared in $SERVICES with `docker run`, then wait for their health checks."""

import json
import os
import subprocess
import time
from typing import NotRequired, TypedDict


class Service(TypedDict):
    image: str
    ports: NotRequired[list[str | int]]
    env: NotRequired[dict[str, str]]
    options: NotRequired[list[str]]


def start(name: str, spec: Service) -> None:
    cmd = ["docker", "run", "-d", "--name", name]
    for port in spec.get("ports", []):
        cmd += ["-p", str(port)]
    for key, value in spec.get("env", {}).items():
        cmd += ["-e", f"{key}={value}"]
    cmd += spec.get("options", [])
    subprocess.run([*cmd, spec["image"]], check=True)


def wait_healthy(name: str) -> None:
    for _ in range(120):
        state = subprocess.run(
            ["docker", "inspect", "-f", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name],
            capture_output=True,
            text=True,
            check=True,
            encoding="utf-8",
        ).stdout.strip()
        if state in ("", "healthy"):  # no health check declared, or passing
            return
        time.sleep(1)
    raise SystemExit(f"::error::{name} never became healthy")


def main() -> None:
    services: dict[str, Service] = json.loads(os.environ["SERVICES"])
    for name, spec in services.items():
        start(name, spec)
    for name in services:
        wait_healthy(name)


if __name__ == "__main__":
    main()
