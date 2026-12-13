# Minecraft Crossplay

Development workspace and paired Fabric builds for
[Faulo/org.geysermc.geyser](https://github.com/Faulo/org.geysermc.geyser) and
[Faulo/org.geysermc.floodgate](https://github.com/Faulo/org.geysermc.floodgate).
Java changes belong in those forks. This repository owns build orchestration,
development containers, Jenkins configuration, packaging, and integration setup.

The current source pair targets Minecraft **26.4**. The prior 26.3 candidate is
available as `v26.3.0-rc.1`. Change the source pins and build-support/build.json
together when selecting another compatible pair. See the validation status below.

## Checkout and IDEA

```sh
git clone --recurse-submodules https://github.com/Faulo/minecraft-crossplay.git
```

Open the workspace directory in IntelliJ IDEA. Link the Gradle projects at
sources/Geyser and sources/Floodgate-Modded using each project's own wrapper.
Use JDK 25 as the Gradle JVM and make JDK 21 available to Gradle toolchains.
The container builder supplies both JDKs. Python 3.11 or newer is required for
the workspace orchestration script, which uses the standard library.

Before editing a submodule, inspect its current branch and local changes, then
select the development branch with the user. Recursive submodule checkout normally
produces detached HEADs. Keep each fork's upstream remote pointed at GeyserMC's
corresponding repository when preparing upstream contributions. Read the upstream
contribution instructions, including Geyser's AGENTS.md and linked AI policy.

Submodule SHAs are the build inputs. Push source commits to the forks before
committing and pushing the parent pointers. A fresh clone must be able to resolve
all recorded commits, including Geyser's nested mappings and languages submodules.

## Build the pair

From the workspace root on Windows with the local Linux Docker context available,
use the following PowerShell commands.

```powershell
docker --context linux build -f .devops/Dockerfile.build -t minecraft-crossplay-builder:local .
docker --context linux run --rm -v "${PWD}:/workspace" minecraft-crossplay-builder:local --check
docker --context linux run --rm -v "${PWD}:/workspace" minecraft-crossplay-builder:local
```

On Linux, use the same commands with the selected Docker context,
`-v "$PWD:/workspace"`, `--user "$(id -u):$(id -g)"`, and
`-e GRADLE_USER_HOME=/workspace/.work/gradle` on each run command.
The build container must run against a checkout on the
Docker daemon's machine. Docker bind mounts use paths on that machine.

For native development, the entry point is `python build-support/build.py`.
Use `--check` for a preflight and `--allow-dirty` for local development changes.
The normal build requires a clean recorded workspace. Keep dirty development
bundles out of production releases. First builds download Gradle and dependencies.

The build first compiles and tests the source-pinned MCProtocolLib 26.4 dependency,
including the pending upstream fixes recorded in build-support/build.json, and
publishes it to the per-run file Maven repository. Its Gradle 8.5 wrapper runs on
JDK 21; native builds must set CROSSPLAY_JAVA21_HOME to that JDK's installation.
The container uses /opt/java/jdk21. The manifest records the base and patch
revisions so the integrated dependency can be reproduced without a private Maven
repository. No dependency source changes are pushed by this build.

The build runs Geyser core tests and its Fabric build, publishes Geyser's core/mod
development artifacts to a per-run file Maven repository, and builds Floodgate
against that exact Geyser version. The Gradle initialization script performs these
overrides outside the forks. Each local version incorporates the workspace and
Geyser source commits. Missing local artifacts fail dependency resolution.

For these file-repository publications, the workspace preflight performs the
cleanliness check. The upstream mod/core requireClean tasks are excluded so that
explicitly requested dirty development builds also work. Kotlin caches are directed
into this workspace's ignored .work/kotlin directory.

Successful builds write a bundle below .work/releases/ containing the paired
production JARs, checksum-verified Fabric API, licenses, runtime settings, a
generated Dockerfile, and manifest.json. The manifest records source SHAs, dirty
state, nested submodules, runtime selections, mod dependencies, and JAR checksums.
Packaging verifies each mod's embedded version against the requested build version.
The .work/latest.json pointer is replaced only after a complete build.

The wrappers and direct runtime artifacts are selected explicitly. Upstream
snapshot dependencies and the integrated resource pack can still change remotely.
Reproducing every byte requires archiving those resolved inputs as well.

## Package and run an integration server

After a successful build, use these PowerShell commands.

```powershell
$bundle = python build-support/build.py --print-bundle
docker --context linux build -t minecraft-crossplay:test $bundle
$env:CROSSPLAY_BUNDLE = (Resolve-Path $bundle).Path
$env:CROSSPLAY_HOST = 'localhost'
docker --context linux compose -f .devops/compose.test.yml up -d
docker --context linux compose -f .devops/compose.test.yml logs -f world
```

For a Bedrock client on another machine, set CROSSPLAY_HOST to the test host's
reachable address. The server exposes Java TCP 25567 and Bedrock TCP/UDP 19134.
Its debug socket is published on localhost TCP 5005. The shared IDEA run
configuration attaches to that socket. The Compose project owns a separate world
volume and generates its own Floodgate keys.

On first start, inspect the generated Geyser and Floodgate configurations. Set
Geyser's auth-type to floodgate and enable Floodgate global linking with required
links to match the production account policy. Restart after configuration changes.
Keep production authentication keys out of this checkout and test volume.

The generated server image contains Minecraft/Loader selections and the complete
managed mod set. Its startup replaces existing mod JARs in its data volume.
Use this image with volumes whose mod set it owns. Production deployment remains
managed by the existing server-minecraft.slothsoft.net repository.

Validate the following before promoting a release.

- Java login, normal gameplay, and reconnects on the selected Minecraft version.
- Bedrock NetherNet signaling and gameplay with the current supported client.
- Global linking, the expected Java UUID, and continuity of existing player data.
- Rejection of unlinked players when links are required.
- Inventory interactions, crafting, entities, dimensions, and new-version content.
- Clean shutdown, save, restart, and reconnect without mixin/authentication errors.

Client gameplay checks need real Java and Bedrock clients. A compilation result
or a successful server startup is only part of that validation. Preserve the prior
release image and take world backups before production promotion.

## Jenkins and release ownership

The pipeline file is .jenkins/Jenkinsfile.groovy. It targets the existing Garl Linux
agent label (`linux && docker`) and uses Jenkins Docker Pipeline for container workspace mounts. Configure
the Jenkins SCM job for this repository and that script path separately. Enable
recursive submodule checkout in the job's SCM configuration, with tracking of
submodule branch tips disabled so recorded commits are used. The pipeline uses
Jenkins' default checkout, builds the pair, archives the bundle,
and packages a local image tagged with the workspace commit.
Before publishing, Jenkins starts that image with a disposable world and test-only
keys, no published ports, and a separate data volume. It checks Minecraft,
Floodgate, NetherNet signaling, native command registration, Geyser help/version,
and clean shutdown. The smoke log is archived and the test volume is removed.

To publish an integration candidate, run the Jenkins job with RELEASE_TAG set to
a new version such as `v26.3.0-rc.1`. Leave it blank for an ordinary build.
The publication stage uses the existing Jenkins username/password credential
`Faulo-GitHub`, whose password must be a GitHub token with repository contents
write access. Credentials are bound only during publication. No deployment runs.

`build-support/release.py` verifies clean recorded source revisions, JAR metadata,
and checksums before publishing the pair to a GitHub prerelease in
`Faulo/minecraft-crossplay`. It creates a draft, uploads and verifies every asset,
then publishes it without selecting it as the latest stable release. Existing
tags are never moved or overwritten; a failed upload leaves a draft for diagnosis.
The release contains only our Geyser and Floodgate JARs, manifest.json, runtime.env,
SHA256SUMS, and the upstream licenses for the forks and rebuilt dependency.
Fabric API remains an upstream download.
For local verification without publication:

```powershell
python build-support/release.py <bundle> v26.3.0-rc.1 --build-url <successful-Jenkins-build-URL>
```

The deployment repositories select both JAR URLs from the same explicit release
tag in MODS, with Minecraft, Fabric Loader, and upstream Fabric API pinned to the
manifest's runtime selections. Remove the upstream Floodgate download when using
our pair. Configuration and world volumes stay in the deployment repositories'
existing workflow. Publication of a candidate does not establish client gameplay
compatibility; record the Java/Bedrock validation before production promotion.

## Upstream contributions

Keep infrastructure, private artifact coordinates, IDE workspace files, and release
packaging in this repository. Preserve upstream Java namespaces. Source changes
and portable build fixes should be small, focused commits in the appropriate fork.
Retain attribution when incorporating existing upstream port work.

The 26.4 integration retains Geyser's `feature/26.4` history, Geyser PRs
[#6982](https://github.com/GeyserMC/Geyser/pull/6982) and
[#6998](https://github.com/GeyserMC/Geyser/pull/6998), Floodgate-Modded PR
[#172](https://github.com/GeyserMC/Floodgate-Modded/pull/172), and the public
mappings revision from PR [#133](https://github.com/GeyserMC/mappings/pull/133).
The protocol dependency uses the current upstream 26.4 source plus PRs
[#944](https://github.com/GeyserMC/MCProtocolLib/pull/944) and
[#945](https://github.com/GeyserMC/MCProtocolLib/pull/945). These changes remain
pending upstream. Cloud Fabric 2.1 still references the removed 26.3 shared
suggestion interface. The forks use native Fabric server command adapters with
Cloud core/services 2.1, Cloud Brigadier 2.0.1, and Fabric Permissions API 0.7.2.
The adapters retain attribution to Incendo's registration and permission code.
NeoForge remains disabled in Geyser's upstream port and is outside this Fabric
candidate's validation.

Geyser's AI policy requires human testing before an upstream PR, disclosure of AI
assistance, and human-authored GitHub discussions and PR descriptions. Review the
current policy before contributing.

Policy reference https://github.com/GeyserMC/.github/blob/master/AI_POLICY.md

## Validation status

On 2026-12-13, the 26.4 paired development build passed through the documented
Docker builder in a disposable Linux workspace: 30 MCProtocolLib tests and 272
Geyser core tests, with no failures. Floodgate's selected test tasks reported
NO-SOURCE. Seven release-helper regression tests also passed. The wrappers use
JDK 21 for MCProtocolLib and JDK 25 for Geyser and Floodgate.

Both JAR versions and Fabric API's checksum were verified. The generated 26.4
server image reached Minecraft startup completion, Floodgate boot, and built-in
NetherNet signaling startup. Native Geyser and Floodgate admin help, Geyser help
and version, NetherNet status, and clean shutdown were checked with a fresh test
world and keys. These development runs used --allow-dirty; published candidate
manifests record the clean Jenkins source revisions and build URL.

Python syntax, Compose configuration, and Jenkins Declarative syntax checks passed.
IDE inspections exclude the submodule Java roots in the connected project, so
Java validation comes from the actual Gradle builds. Upstream compiler and Gradle
deprecation warnings remain. Validation covers the paired Fabric server artifacts;
NeoForge and the gametest launcher are not validated.

The earlier 26.3 candidate, v26.3.0-rc.1, passed Jenkins build #5 and was deployed
to creative with a successful Java login reported by the user. Real 26.4 Java and
Bedrock joins, linked UUID/player-data continuity, required-link rejection, and
gameplay validation remain pending. A startup smoke test does not establish those.
