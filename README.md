# Minecraft Crossplay

Development workspace and paired Fabric builds for
[Faulo/org.geysermc.geyser](https://github.com/Faulo/org.geysermc.geyser) and
[Faulo/org.geysermc.floodgate](https://github.com/Faulo/org.geysermc.floodgate).
Java changes belong in those forks. This repository owns build orchestration,
development containers, Jenkins configuration, packaging, and integration setup.

The current source pair targets Minecraft **26.4.1**. Earlier candidates remain
available as `v26.3.0-rc.1` and `v26.4.0-rc.1`. Change the source pins and build-support/build.json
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

The pair now uses upstream's published, timestamp-pinned MCProtocolLib 26.4.1
artifact. Its source revision and artifact version are recorded in
build-support/build.json and the manifest. The earlier temporary protocol source
build and patch application are no longer needed. Both forks use upstream
MiniCloudModded instead of the temporary native command adapters. JDK 25 builds
both forks; the builder also supplies JDK 21 for upstream toolchains.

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
a new version such as `v26.4.1-rc.1`. Leave it blank for an ordinary build.
The publication stage uses the existing Jenkins username/password credential
`Faulo-GitHub`, whose password must be a GitHub token with repository contents
write access. Credentials are bound only during publication. No deployment runs.

`build-support/release.py` verifies clean recorded source revisions, JAR metadata,
and checksums before publishing the pair to a GitHub prerelease in
`Faulo/minecraft-crossplay`. It creates a draft, uploads and verifies every asset,
then publishes it without selecting it as the latest stable release. Existing
candidate tags are never moved or overwritten; a failed upload leaves a draft for diagnosis.
The release contains only our Geyser and Floodgate JARs, manifest.json, runtime.env,
SHA256SUMS, and the upstream licenses for the forks and protocol dependency.
Fabric API remains an upstream download.
For local verification without publication:

```powershell
python build-support/release.py <bundle> v26.4.1-rc.1 --build-url <successful-Jenkins-build-URL>
```

Set Jenkins' PROMOTE_VERSION_ALIAS parameter when publishing to designate the RC
for its exact Minecraft version. For example, `v26.4.1-rc.1` can be designated at
`https://github.com/Faulo/minecraft-crossplay/releases/download/v26.4.1/Geyser-Fabric.jar`
and the matching `floodgate-fabric.jar` URL. The `v26.4.1` alias is mutable; `v26.4`
is a different target and is never advanced to a patch version automatically.
Ordinary builds and RC publication without this parameter do not update aliases.
Candidate URLs remain immutable for rollback and diagnosis. Only Jenkins publishes
or promotes; the alias release identifies its designated RC and source revision.

For an existing alias, all new assets are uploaded under staging names and their
digests verified before changing public filenames. Old files are retained during
activation for rollback if a rename fails. The alias tag is explicitly moved to
the designated source revision. GitHub has no atomic multi-asset replacement:
downloads during promotion can briefly fail or observe different generations.
Redeploy only after the Jenkins promotion finishes; use immutable candidate URLs
when a deployment must be reproducible during concurrent promotions. A failed
promotion can leave staged/backup assets requiring inspection before retrying.
Existing unmanaged tags/releases are never taken over. The managed aliases are
prereleases and do not change GitHub's global latest release selection.

The deployment repositories select both JAR URLs from the same version alias
or immutable candidate in MODS, with Minecraft, Fabric Loader, and upstream Fabric API pinned to the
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
The 26.4.1 update merges Geyser `feature/26.4` at
`2dc8dec2dc6b8d638cd046d6377df5ecbb0715c4` and Floodgate-Modded `master` at
`edb7191ecb0a8afd651c8692e47e0c65829b7bb3`, including merged PR #173.
It also retains the review corrections from Geyser PR #6998 at
`59a6e242aec24a639911ab52d8309e412d9d8738`, with its original author.
Upstream MCProtocolLib's published 26.4.1 build now contains its biome palette
and dispense-behavior fixes, replacing our temporary applications of PRs #944/#945.
Both forks now use GeyserMC's MiniCloudModded 1.0.5-SNAPSHOT. Upstream Incendo's
Cloud modded port remains behind, but it no longer blocks this pair.
NeoForge is enabled upstream but remains outside this Fabric candidate's validation.

Geyser's AI policy requires human testing before an upstream PR, disclosure of AI
assistance, and human-authored GitHub discussions and PR descriptions. Review the
current policy before contributing.

Policy reference https://github.com/GeyserMC/.github/blob/master/AI_POLICY.md

## Validation status

On 2026-12-19, the 26.4.1 pair passed the Docker builder in a disposable Linux
workspace: 302 Geyser core tests, no failures or skips, and both Fabric builds.
Floodgate's selected test task reported NO-SOURCE. All 14 release-helper tests
passed, including alias creation/replacement, upload failure, activation rollback,
and finalization rollback. Jenkins Declarative syntax and Compose checks passed.
Clean published builds and isolated server checks are recorded by Jenkins and
the corresponding RC/alias manifests. Real 26.4.1 client validation remains pending.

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
to creative with a successful Java login reported by the user. The deployed 26.4
RC subsequently recorded both Java and NetherNet Bedrock joins as Faulo with the
same Java UUID, `db45af08-d043-43fc-911c-d662a216675a`, at nearby saved positions.
Inventory continuity and rejection of unlinked players were not verified.
Real 26.4.1 client joins and gameplay remain pending. A startup smoke test does
not establish those.
