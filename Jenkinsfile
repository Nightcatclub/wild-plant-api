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
        string(name: 'HOST_PORT', defaultValue: '10086', description: '服务器端口')
    }
    stages {
        stage('拉取代码') {
            steps {
                script {
                    def branch = params.BRANCH ?: 'main'
                    if (!(branch ==~ /[A-Za-z0-9_][A-Za-z0-9_.\/-]*/)) {
                        error '分支名无效'
                    }
                    if (!(params.HOST_PORT ==~ /[1-9][0-9]{3,4}/) ||
                        params.HOST_PORT.toInteger() < 1024 ||
                        params.HOST_PORT.toInteger() > 65535) {
                        error '端口范围为 1024 到 65535'
                    }
                    env.SRC = '.'
                    env.REF_NAME = branch
                    def rev = ''
                    catchError(buildResult: 'SUCCESS', stageResult: 'SUCCESS', catchInterruptions: false) {
                        withEnv(['GIT_CONFIG_COUNT=1', 'GIT_CONFIG_KEY_0=http.version',
                                 'GIT_CONFIG_VALUE_0=HTTP/1.1']) {
                            retry(3) {
                                checkout([
                                    $class: 'GitSCM',
                                    branches: [[name: "origin/${branch}"]],
                                    userRemoteConfigs: [[
                                        url: 'https://github.com/Nightcatclub/wild-plant-api.git',
                                        refspec: "+refs/heads/${branch}:refs/remotes/origin/${branch}"
                                    ]],
                                    extensions: [[$class: 'CloneOption', shallow: true,
                                        depth: 1, noTags: true, honorRefspec: true, timeout: 3]]
                                ])
                            }
                        }
                        rev = sh(script: 'git rev-parse HEAD', returnStdout: true).trim()
                    }
                    if (!rev) {
                        echo 'Git 拉取失败，改用 GitHub 官方源码包'
                        rev = sh(returnStdout: true, script: '''
                            set -eu
                            curl -fsSL --http1.1 --retry 2 --connect-timeout 15 --max-time 45 -H 'Accept: application/vnd.github.sha' "https://api.github.com/repos/Nightcatclub/wild-plant-api/commits/$REF_NAME"
                        ''').trim()
                        if (!(rev ==~ /[0-9a-f]{40}/)) { error '无法确认远端版本' }
                        env.SNAPSHOT = rev
                        env.SRC = sh(script: 'mktemp -d snapshot.XXXXXXXX', returnStdout: true).trim()
                        sh '''
                            set -eu
                            archive="$SRC/source.tar.gz"
                            curl -fsSL --http1.1 --retry 2 --connect-timeout 15 --max-time 240 -o "$archive" "https://codeload.github.com/Nightcatclub/wild-plant-api/tar.gz/$SNAPSHOT"
                            actual=$(gzip -dc "$archive" | git get-tar-commit-id)
                            test "$actual" = "$SNAPSHOT"
                            tar -xzf "$archive" --strip-components=1 -C "$SRC"

                        '''
                    }
                    env.RELEASE = "${rev.take(12)}-${env.BUILD_NUMBER}"
                    env.IMAGE = "xiyin/wild-plant-api:${env.RELEASE}"
                    env.PACK = "wild-plant-api-${env.RELEASE}.tar"
                    echo "部署版本 ${env.RELEASE}"
                }
            }
        }
        stage('构建和测试') {
            steps {
                sh '''
                    set -eu
                    cd "$SRC"
                    bash deploy/model.sh
                    digest=sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
                    base="public.ecr.aws/docker/library/python@$digest"
                    if ! docker image inspect "$base" >/dev/null 2>&1 && ! docker pull "$base"; then
                        base="python@$digest"
                        docker image inspect "$base" >/dev/null 2>&1 || docker pull "$base"
                    fi
                    grep -Fxq 'FROM python:3.14-slim' Dockerfile
                    sed "s|^FROM python:3[.]14-slim$|FROM $base|" Dockerfile | docker build -f - -t "$IMAGE" .
                    docker run --rm --network none "$IMAGE" python -m unittest -v
                    mkdir -p /data/xiyin
                    docker save -o "/data/xiyin/$PACK" "$IMAGE"
                '''
            }
        }
        stage('上传 COS') {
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
        stage('部署并验证') {
            steps {
                script {
                    def deploy = readFile(file: "${env.SRC}/deploy/remote.sh", encoding: 'Base64')
                    sshPublisher(failOnError: true, publishers: [
                        sshPublisherDesc(configName: 'ali_test2', transfers: [
                            sshTransfer(execTimeout: 1200000, usePty: false,
                                execCommand: "echo '${deploy}' | base64 -d | bash -s -- ${env.RELEASE} ${env.SHA} ${params.HOST_PORT}")
                        ])
                    ])
                    echo "服务器本机验证通过，公网待验证 http://<服务器IP>:${params.HOST_PORT}/docs"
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
                if (env.SRC ==~ /snapshot[.][a-zA-Z0-9]{8}/) {
                    dir(env.SRC) { deleteDir() }
                }
            }
        }
    }
}
