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


if __name__ == "__main__":
    unittest.main()
