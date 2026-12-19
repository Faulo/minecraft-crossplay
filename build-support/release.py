"""Verify an archived paired build and optionally publish its JARs to GitHub."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "Faulo/minecraft-crossplay"
MODS = {"Geyser-Fabric.jar": "geyser-fabric", "floodgate-fabric.jar": "floodgate"}


def prepare(bundle, tag, build_url):
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    runtime = manifest["runtime"]
    candidate_version = runtime["minecraft"]
    if candidate_version.count(".") == 1:
        candidate_version += ".0"
    if not re.fullmatch(r"v" + re.escape(candidate_version) + r"-rc\.[1-9]\d*", tag):
        raise ValueError(f"Use a candidate tag matching Minecraft: v{candidate_version}-rc.1.")
    for name in ("workspace", "geyser", "floodgate"):
        state = manifest["sources"][name]
        if state["dirty"] or not re.fullmatch(r"[0-9a-f]{40}", state["sha"]):
            raise ValueError(f"{name} must have a clean, recorded source revision.")
    if any(line.lstrip().startswith(("+", "-", "U")) for line in manifest["recursive_submodules"]):
        raise ValueError("Nested submodules must match their recorded revisions.")

    # Verify the complete tested mod set, including the upstream dependency.
    for name, metadata in manifest["artifacts"].items():
        if Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("Artifact names must be plain file names.")
        jar = bundle / "mods" / name
        if hashlib.sha256(jar.read_bytes()).hexdigest() != metadata["sha256"]:
            raise ValueError(f"Checksum mismatch: {name}")
        with zipfile.ZipFile(jar) as archive:
            embedded = json.loads(archive.read("fabric.mod.json"))
        if any(embedded[key] != metadata[key] for key in ("id", "version", "depends")):
            raise ValueError(f"Embedded metadata mismatch: {name}")
    for name, mod_id in MODS.items():
        if manifest["artifacts"][name]["id"] != mod_id:
            raise ValueError(f"Unexpected mod ID: {name}")

    parent = ROOT / ".work/publication"
    parent.mkdir(parents=True, exist_ok=True)
    destination = Path(tempfile.mkdtemp(prefix=tag + "-", dir=parent))
    for name in MODS:
        shutil.copy2(bundle / "mods" / name, destination / name)
    for name in ("manifest.json", "runtime.env", *(path.name for path in sorted(bundle.glob("LICENSE-*")))):
        shutil.copy2(bundle / name, destination / name)
    checksums = "".join(
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
        for path in sorted(destination.iterdir())
    )
    (destination / "SHA256SUMS").write_text(checksums, encoding="utf-8")
    notes = [
        f"Paired Fabric build for Minecraft {runtime['minecraft']}.",
        f"Built and tested by {build_url}",
        "",
        "Source revisions:",
        *(f"- {name}: `{state['sha']}`" for name, state in manifest["sources"].items()),
        "",
        f"Fabric Loader: `{runtime['fabric_loader']}`.",
        f"Fabric API: `{runtime['fabric_api']['version']}` (download separately from upstream).",
        f"Upstream Fabric API: {runtime['fabric_api']['url']}",
        "",
        "These are fork builds; upstream project versions remain embedded in the JARs.",
        "Java/Bedrock joins, required global linking, UUID/player-data continuity, and",
        "NetherNet gameplay remain unverified. This candidate is for integration testing.",
        "Source and license information accompany the binaries via this tag's recorded submodules.",
    ]
    for name, dependency in manifest.get("built_dependencies", {}).items():
        notes.extend([
            "", f"Built dependency {name}: `{dependency['version']}`.",
            f"Source: {dependency['repository']} at `{dependency['revision']}`.",
            *(f"- Applied `{patch['revision']}` from {patch['source']}" for patch in dependency["patches"]),
        ])
    for name, dependency in manifest.get("upstream_dependencies", {}).items():
        notes.extend(["", f"Upstream dependency {name}: `{dependency['version']}`.",
                      f"Source: {dependency['repository']} at `{dependency['revision']}`."])
    (destination / "RELEASE_NOTES.md").write_text("\n".join(notes) + "\n", encoding="utf-8")
    return destination, manifest["sources"]["workspace"]["sha"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="Complete archived bundle from a successful paired build.")
    parser.add_argument("tag", help="New candidate tag, e.g. v26.4.1-rc.1.")
    parser.add_argument("--build-url", required=True, help="Successful Jenkins build providing this bundle.")
    parser.add_argument("--publish", action="store_true", help="Publish from Jenkins using its GH_TOKEN credential.")
    parser.add_argument("--promote-version-alias", action="store_true", help="After publication, designate this RC for its Minecraft version URL.")
    args = parser.parse_args()
    if args.promote_version_alias and not args.publish:
        parser.error("--promote-version-alias requires --publish.")
    destination, revision = prepare(args.bundle, args.tag, args.build_url)
    print(f"Verified release assets: {destination}", flush=True)
    if args.publish:
        publish(destination, revision, args.tag)
        if args.promote_version_alias:
            promote_version_alias(destination, revision, args.tag)


def require_jenkins():
    if not all(os.environ.get(name) for name in ("BUILD_URL", "BUILD_NUMBER", "JOB_NAME", "GH_TOKEN")):
        raise ValueError("Publication requires Jenkins and its GH_TOKEN credential.")


def github_request(method, url, data=None, content_type="application/json"):
    if data is not None and not isinstance(data, bytes):
        data = json.dumps(data).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": content_type,
    }
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=300) as response:
        return json.load(response) if getattr(response, "status", 200) != 204 else None


def upload_asset(release, path, name=None):
    data = path.read_bytes()
    url = release["upload_url"].split("{")[0] + "?" + urllib.parse.urlencode({"name": name or path.name})
    uploaded = github_request("POST", url, data, "application/octet-stream")
    if uploaded["size"] != len(data) or uploaded.get("digest") != "sha256:" + hashlib.sha256(data).hexdigest():
        raise ValueError(f"Uploaded asset verification failed: {path.name}.")
    return uploaded


def publish(destination, revision, tag):
    require_jenkins()
    base = f"https://api.github.com/repos/{REPOSITORY}"

    # Never move an existing tag or overwrite a previous candidate's assets.
    try:
        github_request("GET", f"{base}/git/ref/tags/{tag}")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        error.close()
    else:
        raise ValueError(f"Tag {tag} already exists. Select a new candidate version.")
    release = github_request("POST", f"{base}/releases", {
        "tag_name": tag, "target_commitish": revision, "name": tag,
        "body": (destination / "RELEASE_NOTES.md").read_text(encoding="utf-8"),
        "draft": True, "prerelease": True,
    })
    # Upload as a draft; expose download URLs only after all assets are uploaded.
    for path in sorted(destination.iterdir()):
        if path.name == "RELEASE_NOTES.md":
            continue
        upload_asset(release, path)
    published = github_request("PATCH", f"{base}/releases/{release['id']}", {
        "draft": False, "prerelease": True, "make_latest": "false",
    })
    print(f"Published {published['html_url']}", flush=True)


def promote_version_alias(destination, revision, candidate):
    """Stage a verified pair before replacing this exact Minecraft version's alias."""
    require_jenkins()
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    alias = "v" + manifest["runtime"]["minecraft"]
    base = f"https://api.github.com/repos/{REPOSITORY}"
    marker = "Managed Minecraft version alias."
    body = (f"{marker}\n\nDesignated candidate: [{candidate}](https://github.com/{REPOSITORY}/releases/tag/{candidate}).\n"
            f"Source revision: `{revision}`.\n\n"
            "Downloads at this version URL can change. Use the candidate tag for immutable downloads.\n"
            "This designation does not establish client gameplay compatibility.\n")
    try:
        channel = github_request("GET", f"{base}/releases/tags/{alias}")
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        error.close()
        # Refuse to take over an existing tag without our managed release.
        try:
            github_request("GET", f"{base}/git/ref/tags/{alias}")
        except urllib.error.HTTPError as ref_error:
            if ref_error.code != 404:
                raise
            ref_error.close()
        else:
            raise ValueError(f"Unmanaged alias tag {alias} already exists.")
        channel = github_request("POST", f"{base}/releases", {
            "tag_name": alias, "target_commitish": revision, "name": alias,
            "body": body, "draft": True, "prerelease": True,
        })
    if channel.get("tag_name") != alias or not channel.get("body", "").startswith(marker):
        raise ValueError(f"Refusing to overwrite unmanaged release {alias}.")
    previous_revision = None
    if not channel["draft"]:
        previous_revision = github_request("GET", f"{base}/git/ref/tags/{alias}")["object"]["sha"]
    assets = github_request("GET", f"{base}/releases/{channel['id']}/assets?per_page=100")
    if len(assets) >= 100:
        raise ValueError("Alias has too many assets; inspect previous failed promotions first.")
    old = {asset["name"]: asset for asset in assets}
    paths = [path for path in sorted(destination.iterdir(), key=lambda path: (path.name not in MODS, path.name))
             if path.name != "RELEASE_NOTES.md"]
    prefix = f"_next-{candidate}-"
    staged = {}
    # A failed upload leaves the currently designated public filenames untouched.
    for path in paths:
        name = prefix + path.name
        if name in old or f"_previous-{candidate}-{path.name}" in old:
            raise ValueError("A previous attempt left staged assets; inspect it before retrying.")
        staged[path.name] = upload_asset(channel, path, name)
    switched = []
    try:
        for path in paths:
            name = path.name
            if name in old:
                github_request("PATCH", f"{base}/releases/assets/{old[name]['id']}", {"name": f"_previous-{candidate}-{name}"})
            switched.append(name)
            github_request("PATCH", f"{base}/releases/assets/{staged[name]['id']}", {"name": name})
        # Unlike immutable candidate tags, this managed alias follows the pair.
        if previous_revision:
            github_request("PATCH", f"{base}/git/refs/tags/{alias}", {"sha": revision, "force": True})
        published = github_request("PATCH", f"{base}/releases/{channel['id']}", {
            "name": alias, "body": body, "draft": False, "prerelease": True, "make_latest": "false",
        })
    except Exception:
        # Keep the old binaries available if a filename switch fails.
        for name in reversed(switched):
            github_request("PATCH", f"{base}/releases/assets/{staged[name]['id']}", {"name": prefix + name})
            if name in old:
                github_request("PATCH", f"{base}/releases/assets/{old[name]['id']}", {"name": name})
        if previous_revision:
            github_request("PATCH", f"{base}/git/refs/tags/{alias}", {"sha": previous_revision, "force": True})
            github_request("PATCH", f"{base}/releases/{channel['id']}", {
                "body": channel["body"], "draft": False, "prerelease": True, "make_latest": "false",
            })
        raise
    for name in switched:
        if name in old:
            github_request("DELETE", f"{base}/releases/assets/{old[name]['id']}")
    print(f"Designated {candidate}: {published['html_url']}", flush=True)


if __name__ == "__main__":
    main()
