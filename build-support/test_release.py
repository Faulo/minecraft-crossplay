"""Publication checks using disposable bundles and a mocked GitHub API."""

import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import zipfile

import release


JENKINS_ENV = {"BUILD_URL": "https://ci.example.test/job/test/1/", "BUILD_NUMBER": "1", "JOB_NAME": "test", "GH_TOKEN": "test"}


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.bundle = self.root / "bundle"
        (self.bundle / "mods").mkdir(parents=True)
        self.manifest = {
            "sources": {name: {"sha": "a" * 40, "dirty": False} for name in ("workspace", "geyser", "floodgate")},
            "recursive_submodules": [" " + "b" * 40 + " sources/Geyser"],
            "runtime": {"minecraft": "26.3", "fabric_loader": "0.20.1", "fabric_api": {"version": "0.169.0+26.3", "url": "https://example.test/api.jar"}},
            "artifacts": {},
        }
        for name, mod_id in {**release.MODS, "fabric-api.jar": "fabric-api"}.items():
            jar = self.bundle / "mods" / name
            metadata = {"id": mod_id, "version": "test", "depends": {"minecraft": "~26.3"}}
            with zipfile.ZipFile(jar, "w") as archive:
                archive.writestr("fabric.mod.json", json.dumps(metadata))
            self.manifest["artifacts"][name] = {**metadata, "sha256": hashlib.sha256(jar.read_bytes()).hexdigest()}
        for name in ("runtime.env", "LICENSE-geyser", "LICENSE-floodgate"):
            (self.bundle / name).write_text("test", encoding="utf-8")
        self.addCleanup(patch.stopall)
        patch.object(release, "ROOT", self.root).start()

    def prepare(self):
        (self.bundle / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        return release.prepare(self.bundle, "v26.3.0-rc.1", "https://ci.example.test/1/")

    def test_assets_exclude_upstream_api_and_checksums_match(self):
        destination, revision = self.prepare()
        self.assertEqual("a" * 40, revision)
        self.assertFalse((destination / "fabric-api.jar").exists())
        for line in (destination / "SHA256SUMS").read_text().splitlines():
            checksum, name = line.split("  ")
            self.assertEqual(checksum, hashlib.sha256((destination / name).read_bytes()).hexdigest())

    def test_rejects_dirty_sources_and_mismatched_submodules(self):
        original = copy.deepcopy(self.manifest)
        for name in self.manifest["sources"]:
            self.manifest = copy.deepcopy(original)
            self.manifest["sources"][name]["dirty"] = True
            with self.assertRaisesRegex(ValueError, "clean, recorded"):
                self.prepare()
        self.manifest = original
        self.manifest["recursive_submodules"] = ["+" + "b" * 40 + " sources/Geyser"]
        with self.assertRaisesRegex(ValueError, "submodules"):
            self.prepare()

    def test_includes_rebuilt_dependency_license_and_provenance(self):
        (self.bundle / "LICENSE-mcprotocollib").write_text("dependency license", encoding="utf-8")
        self.manifest["built_dependencies"] = {"mcprotocollib": {
            "version": "26.3-test-SNAPSHOT", "repository": "https://example.test/protocol.git",
            "revision": "c" * 40, "patches": [{"revision": "d" * 40, "source": "https://example.test/pull/1"}],
        }}
        destination, _ = self.prepare()
        self.assertEqual("dependency license", (destination / "LICENSE-mcprotocollib").read_text())
        notes = (destination / "RELEASE_NOTES.md").read_text()
        self.assertIn("c" * 40, notes)
        self.assertIn("d" * 40, notes)

    def test_rejects_tampered_jar(self):
        (self.bundle / "mods/Geyser-Fabric.jar").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            self.prepare()

    def test_publishes_only_after_upload_verification(self):
        destination, revision = self.prepare()
        methods = []

        def respond(request, timeout):
            methods.append(request.method)
            if request.method == "GET":
                raise urllib.error.HTTPError(request.full_url, 404, "missing", {}, io.BytesIO())
            if request.method == "PATCH":
                result = {"html_url": "https://github.com/example/release"}
            elif "uploads.github.com" in request.full_url:
                result = {"size": len(request.data), "digest": "sha256:" + hashlib.sha256(request.data).hexdigest()}
            else:
                self.assertTrue(json.loads(request.data)["draft"])
                result = {"id": 1, "upload_url": "https://uploads.github.com/test{?name}"}
            return io.BytesIO(json.dumps(result).encode())

        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release.urllib.request, "urlopen", side_effect=respond):
            release.publish(destination, revision, "v26.3.0-rc.1")
        self.assertEqual("PATCH", methods[-1])
        self.assertEqual(10, len(methods))

    def test_failed_upload_does_not_publish_draft(self):
        destination, revision = self.prepare()
        methods = []

        def respond(request, timeout):
            methods.append(request.method)
            if request.method == "GET":
                raise urllib.error.HTTPError(request.full_url, 404, "missing", {}, io.BytesIO())
            if "uploads.github.com" in request.full_url:
                result = {"size": 0, "digest": "sha256:wrong"}
            else:
                result = {"id": 1, "upload_url": "https://uploads.github.com/test{?name}"}
            return io.BytesIO(json.dumps(result).encode())

        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release.urllib.request, "urlopen", side_effect=respond):
            with self.assertRaisesRegex(ValueError, "verification failed"):
                release.publish(destination, revision, "v26.3.0-rc.1")
        self.assertNotIn("PATCH", methods)

    def test_refuses_existing_tag(self):
        destination, revision = self.prepare()
        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release.urllib.request, "urlopen", return_value=io.BytesIO(b"{}")) as api:
            with self.assertRaisesRegex(ValueError, "already exists"):
                release.publish(destination, revision, "v26.3.0-rc.1")
        self.assertEqual(1, api.call_count)

    def test_requires_build_context_and_credential_before_api_access(self):
        destination, revision = self.prepare()
        for missing in JENKINS_ENV:
            environment = {name: value for name, value in JENKINS_ENV.items() if name != missing}
            with self.subTest(missing=missing), patch.dict("os.environ", environment, clear=True), patch.object(release.urllib.request, "urlopen") as api:
                with self.assertRaisesRegex(ValueError, "requires Jenkins"):
                    release.publish(destination, revision, "v26.3.0-rc.1")
                api.assert_not_called()

    def test_patch_version_candidate_tag_and_upstream_provenance(self):
        self.manifest["runtime"]["minecraft"] = "26.4.1"
        self.manifest["upstream_dependencies"] = {"mcprotocollib": {
            "version": "26.4.1-pinned", "repository": "https://example.test/protocol", "revision": "c" * 40,
        }}
        (self.bundle / "manifest.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        destination, _ = release.prepare(self.bundle, "v26.4.1-rc.1", "https://ci.example.test/1/")
        self.assertIn("26.4.1-pinned", (destination / "RELEASE_NOTES.md").read_text())
        for wrong in ("v26.4.0-rc.1", "v26.4.1.0-rc.1", "v26.4.1"):
            with self.subTest(tag=wrong), self.assertRaisesRegex(ValueError, "matching Minecraft"):
                release.prepare(self.bundle, wrong, "https://ci.example.test/1/")

    def alias_api(self, existing=True, corrupt_upload=False, fail_switch=False, fail_finalize=False):
        """Stateful fake exercising staged upload, activation, rollback and tag movement."""
        old = [{"id": index, "name": name} for index, name in enumerate(
            ["Geyser-Fabric.jar", "floodgate-fabric.jar", "manifest.json"], 10)]
        assets = copy.deepcopy(old) if existing else []
        operations = []
        failed = False
        channel = {"id": 2, "tag_name": "v26.3", "body": "Managed Minecraft version alias.",
                   "draft": not existing, "upload_url": "https://uploads.github.com/alias{?name}"}

        def respond(method, url, data=None, content_type=None):
            nonlocal failed
            operations.append((method, url, copy.deepcopy(data)))
            if "/releases/tags/" in url or "/git/ref/" in url:
                if existing:
                    if "/git/ref/" in url:
                        return {"object": {"sha": "b" * 40}}
                    return copy.deepcopy(channel)
                raise urllib.error.HTTPError(url, 404, "missing", {}, io.BytesIO())
            if method == "GET" and "/assets?" in url:
                return copy.deepcopy(assets)
            if method == "POST" and "uploads.github.com" in url:
                name = release.urllib.parse.parse_qs(release.urllib.parse.urlparse(url).query)["name"][0]
                if existing:
                    self.assertTrue(all(any(asset == previous for asset in assets) for previous in old))
                asset = {"id": len(assets) + 100, "name": name, "size": len(data),
                         "digest": "sha256:" + hashlib.sha256(data).hexdigest()}
                if corrupt_upload:
                    asset["digest"] = "invalid"
                assets.append(asset)
                return copy.deepcopy(asset)
            if "/releases/assets/" in url:
                asset_id = int(url.rsplit("/", 1)[1])
                asset = next(item for item in assets if item["id"] == asset_id)
                if method == "DELETE":
                    assets.remove(asset)
                    return None
                if fail_switch and not failed and asset_id >= 100 and data["name"] == "floodgate-fabric.jar":
                    failed = True
                    raise RuntimeError("activation failed")
                self.assertFalse(any(item["id"] != asset_id and item["name"] == data["name"] for item in assets))
                asset["name"] = data["name"]
                return copy.deepcopy(asset)
            if method == "PATCH" and "/git/refs/" in url:
                self.assertTrue(existing)
                self.assertTrue(data["force"])
                return {}
            if method == "PATCH":
                if fail_finalize and not failed:
                    failed = True
                    raise RuntimeError("finalization failed")
                channel.update(data)
                return {**channel, "html_url": "https://github.com/example/v26.3"}
            if method == "POST":
                channel.update(data)
                return copy.deepcopy(channel)
            self.fail(f"Unexpected API operation: {method} {url}")

        return respond, assets, old, operations

    def test_alias_creation_and_replacement_stage_verified_assets_first(self):
        destination, revision = self.prepare()
        for existing in (False, True):
            respond, assets, _, operations = self.alias_api(existing=existing)
            with self.subTest(existing=existing), patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release, "github_request", side_effect=respond):
                release.promote_version_alias(destination, revision, "v26.3.0-rc.1")
            self.assertEqual({path.name for path in destination.iterdir() if path.name != "RELEASE_NOTES.md"}, {asset["name"] for asset in assets})
            self.assertEqual(existing, any("/git/refs/tags/v26.3" in url for _, url, _ in operations))

    def test_alias_upload_failure_preserves_current_public_assets(self):
        destination, revision = self.prepare()
        respond, assets, old, operations = self.alias_api(corrupt_upload=True)
        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release, "github_request", side_effect=respond):
            with self.assertRaisesRegex(ValueError, "verification failed"):
                release.promote_version_alias(destination, revision, "v26.3.0-rc.1")
        self.assertTrue(all(previous in assets for previous in old))
        self.assertFalse(any(method in ("PATCH", "DELETE") for method, _, _ in operations))

    def test_alias_activation_failure_restores_old_filenames(self):
        destination, revision = self.prepare()
        respond, assets, old, operations = self.alias_api(fail_switch=True)
        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release, "github_request", side_effect=respond):
            with self.assertRaisesRegex(RuntimeError, "activation failed"):
                release.promote_version_alias(destination, revision, "v26.3.0-rc.1")
        self.assertTrue(all(previous in assets for previous in old))
        self.assertTrue(all(data["sha"] == "b" * 40 for _, url, data in operations if "/git/refs/" in url))

    def test_alias_finalization_failure_restores_old_pair_and_revision(self):
        destination, revision = self.prepare()
        respond, assets, old, operations = self.alias_api(fail_finalize=True)
        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release, "github_request", side_effect=respond):
            with self.assertRaisesRegex(RuntimeError, "finalization failed"):
                release.promote_version_alias(destination, revision, "v26.3.0-rc.1")
        self.assertTrue(all(previous in assets for previous in old))
        moves = [data["sha"] for _, url, data in operations if "/git/refs/" in url]
        self.assertEqual([revision, "b" * 40], moves)

    def test_alias_refuses_unmanaged_release(self):
        destination, revision = self.prepare()
        with patch.dict("os.environ", JENKINS_ENV, clear=True), patch.object(release, "github_request", return_value={"tag_name": "v26.3", "body": "User release"}) as api:
            with self.assertRaisesRegex(ValueError, "unmanaged release"):
                release.promote_version_alias(destination, revision, "v26.3.0-rc.1")
        self.assertEqual(1, api.call_count)


if __name__ == "__main__":
    unittest.main()
