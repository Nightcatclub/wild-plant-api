#!/usr/bin/env bash
set -euo pipefail
tag=$1
sha=$2
port=$3
[[ $tag =~ ^[0-9a-f]{12}-[0-9]+$ && $sha =~ ^[0-9a-f]{64}$ && $port =~ ^[1-9][0-9]{3,4}$ ]]
((port >= 1024 && port <= 65535))
app=xiyin-wild-plant-api
image=xiyin/wild-plant-api:$tag
root=/data/service/$app
tarfile=wild-plant-api-$tag.tar
mkdir -p "$root"
exec 9>"$root/deploy.lock"
flock -n 9 || { echo "Deployment already in progress"; exit 1; }
tmp=$(mktemp -d "$root/deploy.XXXXXXXX")
trap 'rm -f -- "$tmp/$tarfile" "$tmp/test.jpg"; rmdir "$tmp"' EXIT
/usr/local/bin/coscmd download "/tar/test2/wild-plant-api/$tarfile" "$tmp/$tarfile"
printf '%s  %s\n' "$sha" "$tmp/$tarfile" | sha256sum -c -
docker load -i "$tmp/$tarfile"
docker image inspect "$image" >/dev/null
if [[ ! -d "$root/cache" ]]; then
    install -d -m 0750 -o 10001 -g 10001 "$root/cache"
fi
mount="$root/cache:/app/cache"
docker run --rm --network none -v "$mount" "$image" test -w /app/cache
names=$(docker ps -a --format '{{.Names}}')
old=
if grep -Fxq "$app" <<< "$names"; then
    [[ $(docker inspect -f '{{index .Config.Labels "service"}}' "$app") == "$app" ]] || {
        echo "Refusing to replace unrelated container $app"; exit 1;
    }
    old="$app-previous-$tag"
    if grep -Fxq "$old" <<< "$names"; then echo "Rollback name occupied"; exit 1; fi
fi
next=$(docker create --name "$app-next-$tag" --label "service=$app" --restart always \
    -p "0.0.0.0:$port:8000" -v "$mount" "$image")
rollback() {
    docker logs --tail 40 "$next" || true
    docker rm -f "$next" >/dev/null || true
    if [[ -n "$old" ]]; then
        if docker inspect "$old" >/dev/null 2>&1; then docker rename "$old" "$app"; fi
        docker start "$app"
    fi
}
trap rollback ERR
docker cp "$next:/app/samples/Sunflower.jpg" "$tmp/test.jpg"
if [[ -n "$old" ]]; then
    docker stop -t 30 "$app"
    docker rename "$app" "$old"
fi
docker rename "$next" "$app"
docker start "$next"
verify() {
    local url="http://127.0.0.1:$port"
    for i in {1..45}; do
        if curl --noproxy '*' -fs --max-time 3 "$url/openapi.json" >/dev/null; then
            [[ $(docker port "$next" 8000/tcp) == "0.0.0.0:$port" ]] || return 1
            curl --noproxy '*' -fsS --max-time 5 "$url/docs" >/dev/null || return 1
            result=$(curl --noproxy '*' -fsS --max-time 30 -F "file=@$tmp/test.jpg" "$url/predict") || return 1
            echo "$result"
            docker exec -i "$next" python -c '
import json, sys
p = json.load(sys.stdin)
score = p["confidence"]
ok = (p["label"] == "向日葵" and p["scientific_name"] == "Helianthus annuus"
      and type(score) in (int, float) and 0 < score <= 1)
sys.exit(0 if ok else 1)
' <<< "$result" || return 1
            return 0
        fi
        sleep 2
    done
    return 1
}
verify
trap - ERR
if [[ -n "$old" ]]; then docker rm "$old"; fi
echo "$image published on 0.0.0.0:$port, local checks passed"
