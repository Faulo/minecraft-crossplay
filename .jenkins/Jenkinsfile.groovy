pipeline {
    agent {
        label 'linux && docker'
    }
    options {
        disableConcurrentBuilds()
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
                sh 'python3 build-support/build.py'
                sh 'python3 build-support/build.py --print-bundle > .work/bundle-path.txt'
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
