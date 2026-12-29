pipeline {
    agent any
    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timeout(time: 60, unit: 'MINUTES')
    }
    parameters {
        gitParameter name: 'BRANCH', type: 'PT_BRANCH',
            branchFilter: 'origin/(.*)', defaultValue: 'main',
            description: '选择可信部署分支'
        string(name: 'HOST_PORT', defaultValue: '10086', description: '目标机本地端口')
    }
    stages {
        stage('Checkout') {
            steps {
                script {
                    if (!(params.HOST_PORT ==~ /[1-9][0-9]{3,4}/) ||
                        params.HOST_PORT.toInteger() < 1024 || params.HOST_PORT.toInteger() > 65535) {
                        error '端口须在 1024 到 65535 之间'
                    }
                    checkout([$class: 'GitSCM',
                        branches: [[name: "origin/${params.BRANCH}"]],
                        userRemoteConfigs: [[
                            url: 'https://github.com/Nightcatclub/wild-plant-api.git',
                            credentialsId: 'github-nightcatclub'
                        ]]
                    ])
                    def rev = sh(script: 'git rev-parse HEAD', returnStdout: true).trim().take(12)
                    env.RELEASE = "${rev}-${env.BUILD_NUMBER}"
                    env.IMAGE = "xiyin/wild-plant-api:${env.RELEASE}"
                    env.PACK = "wild-plant-api-${env.RELEASE}.tar"
                }
            }
        }
        stage('Build and test') {
            steps {
                sh '''
                    set -eu
                    bash deploy/model.sh
                    docker build -t "$IMAGE" .
                    docker run --rm --network none "$IMAGE" python -m unittest -v
                    mkdir -p /data/xiyin
                    docker save -o "/data/xiyin/$PACK" "$IMAGE"
                '''
            }
        }
        stage('Upload to COS') {
            steps {
                script {
                    env.SHA = sh(script: 'sha256sum "/data/xiyin/$PACK"', returnStdout: true).trim().split(' ')[0]
                    sshPublisher(failOnError: true, publishers: [
                        sshPublisherDesc(configName: 'test', transfers: [
                            sshTransfer(execTimeout: 1200000, usePty: false,
                                execCommand: """set -eu
cd /data/jenkins/data/xiyin
echo '${env.SHA}  ${env.PACK}' | sha256sum -c -
/usr/local/bin/coscmd upload ${env.PACK} /tar/test2/wild-plant-api/${env.PACK}""")
                        ])
                    ])
                }
            }
        }
        stage('Deploy to ali_test2') {
            steps {
                script {
                    def deploy = readFile(file: 'deploy/remote.sh', encoding: 'Base64')
                    sshPublisher(failOnError: true, publishers: [
                        sshPublisherDesc(configName: 'ali_test2', transfers: [
                            sshTransfer(execTimeout: 1200000, usePty: false,
                                execCommand: "echo '${deploy}' | base64 -d | bash -s -- ${env.RELEASE} ${env.SHA} ${params.HOST_PORT}")
                        ])
                    ])
                }
            }
        }
    }
    post {
        always {
            script {
                if (env.PACK) {
                    sh 'rm -f -- "/data/xiyin/$PACK"'
                }
            }
        }
    }
}
