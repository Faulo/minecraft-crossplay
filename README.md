# Minecraft Crossplay

Development workspace and paired Fabric builds for
[Faulo/org.geysermc.geyser](https://github.com/Faulo/org.geysermc.geyser) and
[Faulo/org.geysermc.floodgate](https://github.com/Faulo/org.geysermc.floodgate).
Java changes belong in those forks. This repository owns build orchestration,
development containers, Jenkins configuration, packaging, and integration setup.

The initial recorded fork commits target Minecraft **26.3**. The intended next
port is **26.4**. Change the source pins and build-support/build.json together
when a compatible pair is ready. Building this workspace does not implement that
port. See the validation status below.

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

On Linux, use the same commands with the selected Docker context and
`-v "$PWD:/workspace"`. The build container must run against a checkout on the
Docker daemon's machine. Docker bind mounts use paths on that machine.

For native development, the entry point is `python build-support/build.py`.
Use `--check` for a preflight and `--allow-dirty` for local development changes.
The normal build requires a clean recorded workspace. Keep dirty development
bundles out of production releases. First builds download Gradle and dependencies.

The build runs Geyser core tests and its Fabric build, publishes Geyser's core/mod
development artifacts to a per-run file Maven repository, and builds Floodgate
against that exact Geyser version. The Gradle initialization script performs these
overrides outside the forks. Each local version incorporates the workspace and
Geyser source commits. Missing local artifacts fail dependency resolution.

Successful builds write a bundle below .work/releases/ containing the paired
production JARs, checksum-verified Fabric API, licenses, runtime settings, a
generated Dockerfile, and manifest.json. The manifest records source SHAs, dirty
state, nested submodules, runtime selections, mod dependencies, and JAR checksums.
The .work/latest.json pointer is replaced only after a complete build.

The wrappers and direct runtime artifacts are selected explicitly. Upstream
snapshot dependencies and the integrated resource pack can still change remotely.
The initial setup does not provide byte-for-byte reproducibility or archive every
resolved transitive dependency.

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

The pipeline file is .jenkins/Jenkinsfile. It targets the existing Garl Linux
agent/cloud label and expects a usable local Docker context named default. Configure
the Jenkins SCM job for this repository and that script path separately. The job
checks out recorded recursive submodules, builds the pair, archives the bundle,
and packages an image tagged with the workspace commit. It uses no publishing or
deployment credentials. Registration and a first Jenkins run remain separate from
checking in the pipeline file.

Release promotion should publish the tested image to the selected registry and
record its digest, manifest, and client validation result. The production server
repository selects that digest for survival and creative stacks. Keep publication
credentials in Jenkins and supply them only to the publication stage when added.

## Upstream contributions

Keep infrastructure, private artifact coordinates, IDE workspace files, and release
packaging in this repository. Preserve upstream Java namespaces. Source changes
and portable build fixes should be small, focused commits in the appropriate fork.
Retain attribution when incorporating existing upstream port work.

Geyser's AI policy requires human testing before an upstream PR, disclosure of AI
assistance, and human-authored GitHub discussions and PR descriptions. Review the
current policy before contributing.

Policy reference https://github.com/GeyserMC/.github/blob/master/AI_POLICY.md

## Validation status

The paired build and real-client checks are pending initial execution.
