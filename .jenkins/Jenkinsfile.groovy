pipeline {
    agent {
        label 'linux && docker'
    }
    options {
        disableConcurrentBuilds()
    }
    parameters {
        string(name: 'RELEASE_TAG', defaultValue: '', description: 'Optional new candidate release, e.g. v26.4.1-rc.1. Blank builds without publishing.')
        booleanParam(name: 'PROMOTE_VERSION_ALIAS', defaultValue: false, description: 'Designate the published RC for its exact Minecraft version download URL.')
    }
    stages {
        stage('Build paired Fabric mods') {
            agent {
                dockerfile {
                    filename '.devops/Dockerfile.build'
                    args '--entrypoint='
                    reuseNode true
                }
            }
            environment {
                GRADLE_USER_HOME = "${env.WORKSPACE}/.work/gradle"
            }
            steps {
                script {
                    if (params.PROMOTE_VERSION_ALIAS && !params.RELEASE_TAG?.trim()) {
                        error('Version alias promotion requires RELEASE_TAG.')
                    }
                }
                writeFile file: '.work/build-run.txt', text: ''
                sh 'python3 -m unittest discover -s build-support -p test_release.py -v'
                sh 'python3 build-support/build.py'
                sh 'python3 build-support/build.py --print-bundle > .work/bundle-path.txt'
            }
        }
        stage('Package server image') {
            steps {
                script {
                    def bundle = readFile('.work/bundle-path.txt').trim()
                    def revision = readJSON(file: "${bundle}/manifest.json").sources.workspace.sha
                    docker.build("minecraft-crossplay:${revision}", bundle)
                    archiveArtifacts artifacts: "${bundle}/**", fingerprint: true
                }
            }
        }
        stage('Validate server startup') {
            steps {
                script {
                    def bundle = readFile('.work/bundle-path.txt').trim()
                    def manifest = readJSON(file: "${bundle}/manifest.json", returnPojo: true)
                    def revision = manifest.sources.workspace.sha
                    def volume = "crossplay-ci-${env.BUILD_NUMBER}-${revision.take(12)}"
                    writeFile file: '.work/server-smoke.log', text: ''
                    try {
                        docker.image("minecraft-crossplay:${revision}").withRun(
                            "--memory=4g -e EULA=TRUE -e MEMORY=2G -e 'JVM_OPTS=-DgeyserTransport=nethernet -DgeyserSignalingMode=builtin -DgeyserAdvertiseAddresses=localhost:19132' -v ${volume}:/data"
                        ) { server ->
                            timeout(time: 4, unit: 'MINUTES') {
                                waitUntil(initialRecurrencePeriod: 5000, quiet: true) {
                                    def log = sh(script: "docker logs ${server.id} 2>&1", returnStdout: true)
                                    writeFile file: '.work/server-smoke.log', text: log
                                    if (log.contains('Failed to load datapacks') || log.contains('Could not execute entrypoint')
                                        || log.contains('Encountered an unexpected exception')) {
                                        error('Isolated server startup failed; see server-smoke.log.')
                                    }
                                    if (sh(script: "docker inspect --format='{{.State.Running}}' ${server.id}", returnStdout: true).trim() != 'true') {
                                        error('Isolated server exited before becoming ready; see server-smoke.log.')
                                    }
                                    return (log.contains("Starting minecraft server version ${manifest.runtime.minecraft}")
                                        && log.contains('For help, type "help"') && log.contains('to boot Floodgate')
                                        && log.contains('Built-in signaling started on http://'))
                                }
                            }
                            def help = sh(script: "docker exec ${server.id} rcon-cli help geyser", returnStdout: true)
                            if (!help.contains('geyser') || help.contains('Unknown') || help.contains('Incorrect')) {
                                error("Native Geyser command registration failed: ${help}")
                            }
                            def floodgateHelp = sh(script: "docker exec ${server.id} rcon-cli help floodgate", returnStdout: true)
                            if (!floodgateHelp.contains('floodgate') || floodgateHelp.contains('Unknown') || floodgateHelp.contains('Incorrect')) {
                                error("Native Floodgate command registration failed: ${floodgateHelp}")
                            }
                            sh "docker exec ${server.id} rcon-cli geyser help"
                            sh "docker exec ${server.id} rcon-cli geyser version"
                            timeout(time: 30, unit: 'SECONDS') {
                                waitUntil(initialRecurrencePeriod: 1000, quiet: true) {
                                    def log = sh(script: "docker logs ${server.id} 2>&1", returnStdout: true)
                                    writeFile file: '.work/server-smoke.log', text: log
                                    return (log.contains('Showing Help For: Geyser')
                                        && log.contains('This server is running Geyser version')
                                        && log.contains("(Java: ${manifest.runtime.minecraft},"))
                                }
                            }
                            sh "docker exec ${server.id} rcon-cli stop"
                            timeout(time: 1, unit: 'MINUTES') {
                                waitUntil(initialRecurrencePeriod: 2000, quiet: true) {
                                    sh(script: "docker inspect --format='{{.State.Running}}' ${server.id}", returnStdout: true).trim() == 'false'
                                }
                            }
                            def log = sh(script: "docker logs ${server.id} 2>&1", returnStdout: true)
                            writeFile file: '.work/server-smoke.log', text: log
                            if (!log.contains('Geyser shutdown successfully')) {
                                error('Geyser did not report a clean shutdown; see server-smoke.log.')
                            }
                        }
                    } finally {
                        archiveArtifacts artifacts: '.work/server-smoke.log', allowEmptyArchive: true
                        sh "docker volume rm ${volume}"
                    }
                }
            }
        }
        stage('Publish paired JARs') {
            when {
                beforeAgent true
                expression { params.RELEASE_TAG?.trim() }
            }
            agent {
                dockerfile {
                    filename '.devops/Dockerfile.build'
                    args '--entrypoint='
                    reuseNode true
                }
            }
            steps {
                withCredentials([usernamePassword(credentialsId: 'Faulo-GitHub', usernameVariable: 'GH_USER', passwordVariable: 'GH_TOKEN')]) {
                    script {
                        def promotion = params.PROMOTE_VERSION_ALIAS ? ' --promote-version-alias' : ''
                        sh('python3 build-support/release.py "$(cat .work/bundle-path.txt)" "$RELEASE_TAG" --build-url "$BUILD_URL" --publish' + promotion)
                    }
                }
            }
        }
    }
    post {
        always {
            junit testResults: 'sources/Geyser/core/build/test-results/test/*.xml,sources/Floodgate-Modded/mod/build/test-results/test/*.xml', allowEmptyResults: true
        }
    }
}
