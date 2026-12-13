pipeline {
    agent { label 'Garl' }
    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
    }
    stages {
        stage('Checkout recorded sources') {
            steps {
                checkout scm
                sh 'git submodule update --init --recursive'
            }
        }
        stage('Build paired Fabric mods') {
            steps {
                script {
                    def builder = docker.build("minecraft-crossplay-builder:${env.BUILD_NUMBER}", '-f .devops/Dockerfile.build .')
                    builder.inside('--entrypoint=') {
                        withEnv(["GRADLE_USER_HOME=${env.WORKSPACE}/.work/gradle"]) {
                            sh 'python3 build-support/build.py'
                            sh 'python3 build-support/build.py --print-bundle > .work/bundle-path.txt'
                        }
                    }
                }
            }
        }
        stage('Package server image') {
            steps {
                script {
                    def bundle = readFile('.work/bundle-path.txt').trim()
                    docker.build("minecraft-crossplay:${env.GIT_COMMIT}", bundle)
                    archiveArtifacts artifacts: "${bundle}/**", fingerprint: true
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
