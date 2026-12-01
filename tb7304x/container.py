"""Run the kernel step's tools inside a Debian 12 container (kernel/Containerfile).

The repo is mounted at the same path inside the container, so commands and paths are the same
as on the host, and files are created as the calling user.
"""
import os
import platform
import shutil

from .common import REPO, die, run

IMAGE = "tb7304x-kernel-build"
RUNTIMES = ("podman", "docker")
ARCHES = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}


def runtime():
    for name in RUNTIMES:
        if shutil.which(name):
            return name
    return None


def prepare():
    """Build (or reuse the cached) toolchain image and return the command prefix for running in it."""
    rt = runtime()
    if not rt:
        die("the kernel step needs podman or docker (or use --no-container to build with the host's tools)")
    # Ask for the host's own architecture: a cached debian image of another architecture
    # would otherwise be used and the whole build would run under emulation
    arch = ARCHES.get(platform.machine().lower())
    if not arch:
        die(f"no container toolchain for a {platform.machine()} host; use --no-container")
    plat = f"--platform=linux/{arch}"
    run([rt, "build", plat, "--tag", IMAGE, "--file", REPO / "kernel/Containerfile", REPO / "kernel"])
    prefix = [rt, "run", plat, "--rm", "--security-opt", "label=disable",
              "--volume", f"{REPO}:{REPO}", "--workdir", REPO]
    if rt == "podman":
        prefix += ["--userns=keep-id"]
    else:
        prefix += ["--user", f"{os.getuid()}:{os.getgid()}"]
    return prefix + [IMAGE]
