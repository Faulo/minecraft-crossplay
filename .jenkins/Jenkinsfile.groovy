pipeline {
    agent {
        label 'linux && docker'
    }
    options {
        disableConcurrentBuilds()
    }
    parameters {
        string(name: 'RELEASE_TAG', defaultValue: '', description: 'Optional new candidate release, e.g. v26.3.0-rc.1. Blank builds without publishing.')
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
                    sh 'python3 build-support/release.py "$(cat .work/bundle-path.txt)" "$RELEASE_TAG" --build-url "$BUILD_URL" --publish'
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
