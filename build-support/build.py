"""Build the recorded Geyser/Floodgate pair using their own Gradle wrappers."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "geyser": ROOT / "sources/Geyser",
    "floodgate": ROOT / "sources/Floodgate-Modded",
}


def git(directory, *arguments):
    return subprocess.check_output(
        ["git", "-C", str(directory), *arguments], text=True, encoding="utf-8"
    ).strip()


def preflight(allow_dirty):
    config = json.loads((ROOT / "build-support/build.json").read_text(encoding="utf-8"))
    submodules = git(ROOT, "submodule", "status", "--recursive")
    if any(line.startswith(("-", "U")) for line in submodules.splitlines()):
        raise ValueError("Initialize all submodules with git submodule update --init --recursive.")
    states = {}
    for name, directory in {"workspace": ROOT, **SOURCES}.items():
        status = git(directory, "status", "--porcelain")
        if status and not allow_dirty:
            raise ValueError(f"{name} has local changes. Use --allow-dirty for development builds.")
        states[name] = {"sha": git(directory, "rev-parse", "HEAD"), "dirty": bool(status)}
    for name, directory in SOURCES.items():
        catalog = tomllib.loads((directory / "gradle/libs.versions.toml").read_text(encoding="utf-8"))
        key = "minecraft" if name == "geyser" else "minecraft-version"
        target = catalog["versions"][key]
        if target != config["minecraft"]:
            raise ValueError(f"{name} targets {target}, but build.json selects {config['minecraft']}.")
    return config, states, submodules


def gradle(name, tasks, environment, version):
    source = SOURCES[name]
    wrapper = [str(source / "gradlew.bat")] if os.name == "nt" else ["sh", str(source / "gradlew")]
    command = wrapper + [
        "--no-daemon", "--console=plain", "--stacktrace",
        "--init-script", str(ROOT / "build-support/gradle/crossplay.init.gradle"),
        f"-Pversion={version}",
    ] + tasks
    print(f"Building {name}", flush=True)
    subprocess.run(command, cwd=source, env=environment, check=True)


def build(config, states, submodules):
    release_root = ROOT / ".work/releases"
    release_root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=states["workspace"]["sha"][:12] + "-", dir=release_root))
    repository = run / "maven"
    repository.mkdir()
    version_suffix = f"slothsoft.{states['workspace']['sha'][:12]}.{states['geyser']['sha'][:12]}"
    if any(state["dirty"] for state in states.values()):
        version_suffix += ".dev." + run.name.rsplit("-", 1)[-1]
    geyser_properties = dict(
        line.split("=", 1) for line in (SOURCES["geyser"] / "gradle.properties").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    floodgate_properties = dict(
        line.split("=", 1) for line in (SOURCES["floodgate"] / "gradle.properties").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    geyser_version = geyser_properties["version"].removesuffix("-SNAPSHOT") + "-" + version_suffix
    floodgate_version = floodgate_properties["version"].removesuffix("-SNAPSHOT") + "-" + version_suffix
    environment = {
        **os.environ,
        "CROSSPLAY_MAVEN_REPOSITORY": str(repository),
        "CROSSPLAY_GEYSER_VERSION": geyser_version,
    }
    gradle("geyser", [
        ":core:test", ":fabric:build",
        ":mod:publishAllPublicationsToCrossplayRepository",
        ":core:publishAllPublicationsToCrossplayRepository",
    ], environment, geyser_version)
    gradle("floodgate", [":fabric:build", ":mod:test"], environment, floodgate_version)

    bundle = run / "bundle"
    mods = bundle / "mods"
    mods.mkdir(parents=True)
    shutil.copy2(SOURCES["geyser"] / "bootstrap/mod/fabric/build/libs/Geyser-Fabric.jar", mods)
    shutil.copy2(SOURCES["floodgate"] / "fabric/build/libs/floodgate-fabric.jar", mods)
    with urllib.request.urlopen(config["fabric_api"]["url"], timeout=120) as response:
        api_bytes = response.read()
    if hashlib.sha512(api_bytes).hexdigest() != config["fabric_api"]["sha512"]:
        raise ValueError("Fabric API checksum verification failed.")
    (mods / "fabric-api.jar").write_bytes(api_bytes)

    artifacts = {}
    for jar in sorted(mods.glob("*.jar")):
        with zipfile.ZipFile(jar) as archive:
            metadata = json.loads(archive.read("fabric.mod.json"))
        artifacts[jar.name] = {
            "sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
            "id": metadata["id"],
            "version": metadata["version"],
            "depends": metadata.get("depends", {}),
        }
    manifest = {
        "sources": states,
        "recursive_submodules": submodules.splitlines(),
        "runtime": config,
        "artifacts": artifacts,
    }
    (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (bundle / "runtime.env").write_text(
        f"VERSION={config['minecraft']}\nFABRIC_LOADER_VERSION={config['fabric_loader']}\n",
        encoding="utf-8",
    )
    for name, source in SOURCES.items():
        shutil.copy2(source / "LICENSE", bundle / f"LICENSE-{name}")
    dockerfile = (ROOT / ".devops/Dockerfile.server").read_text(encoding="utf-8")
    dockerfile += f"\nENV VERSION={config['minecraft']} FABRIC_LOADER_VERSION={config['fabric_loader']}\n"
    (bundle / "Dockerfile").write_text(dockerfile, encoding="utf-8")
    pointer = ROOT / ".work/latest.json"
    temporary_pointer = pointer.with_suffix(".tmp")
    temporary_pointer.write_text(json.dumps({"bundle": str(bundle.relative_to(ROOT))}) + "\n", encoding="utf-8")
    temporary_pointer.replace(pointer)
    print(f"Built bundle {bundle}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate source and runtime configuration.")
    parser.add_argument("--allow-dirty", action="store_true", help="Allow local changes for development.")
    parser.add_argument("--print-bundle", action="store_true", help="Print the last successful bundle path.")
    arguments = parser.parse_args()
    if arguments.print_bundle:
        pointer = json.loads((ROOT / ".work/latest.json").read_text(encoding="utf-8"))
        print(pointer["bundle"])
        return
    config, states, submodules = preflight(arguments.allow_dirty)
    if arguments.check:
        print(json.dumps({"minecraft": config["minecraft"], "sources": states}, indent=2))
        return
    build(config, states, submodules)


if __name__ == "__main__":
    main()
