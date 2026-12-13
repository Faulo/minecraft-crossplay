"""Build source-pinned protocol dependencies while their upstream fixes are pending."""

import hashlib
import json
import os
from pathlib import Path
import subprocess


def build_protocol(root, run, repository, config, environment):
    specification = config["mcprotocollib"]
    source = run / "sources/MCProtocolLib"
    source.mkdir(parents=True)

    def git(*arguments, **kwargs):
        return subprocess.check_output(["git", "-C", str(source), *arguments], **kwargs)

    git("init", "--quiet")
    git("remote", "add", "origin", specification["repository"])
    revisions = {specification["revision"]}
    for patch in specification["patches"]:
        revisions.update((patch["base"], patch["revision"]))
    git("fetch", "--quiet", "--depth=1", "origin", *sorted(revisions))
    git("checkout", "--quiet", "--detach", specification["revision"])
    for patch in specification["patches"]:
        diff = git("diff", "--binary", patch["base"], patch["revision"])
        subprocess.run(["git", "-C", str(source), "apply", "--check", "-"], input=diff, check=True)
        subprocess.run(["git", "-C", str(source), "apply", "-"], input=diff, check=True)

    fingerprint = hashlib.sha256(json.dumps(specification, sort_keys=True).encode()).hexdigest()[:12]
    version = f"{config['minecraft']}-slothsoft.{fingerprint}-SNAPSHOT"
    # This upstream wrapper is Gradle 8.5, which runs on JDK 21, not JDK 25.
    java_home = environment.get("CROSSPLAY_JAVA21_HOME", "/opt/java/jdk21")
    java = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
    dependency_environment = {**environment, "JAVA_HOME": java_home, "CROSSPLAY_PROTOCOL_VERSION": version}
    subprocess.run([
        str(java), "-classpath", str(source / "gradle/wrapper/gradle-wrapper.jar"),
        "org.gradle.wrapper.GradleWrapperMain", "--no-daemon", "--console=plain", "--build-cache", "--max-workers=4",
        "--init-script", str(root / "build-support/gradle/protocol.init.gradle"),
        ":protocol:test", ":protocol:publishAllPublicationsToCrossplayRepository",
        "-x", ":protocol:requireClean", "-x", ":text-serializer-nbt:requireClean",
    ], cwd=source, env=dependency_environment, check=True)
    return version, source
