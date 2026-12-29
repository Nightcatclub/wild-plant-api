#!/usr/bin/env bash
set -euo pipefail
dir=model/bioclip2
file=bioclip2-image-int8.onnx
rev=aedd6fb54160bdca757abb027993744604f55323
sha=fb59cbb9c2b6118b47d74105dad9532151945fc00d02462767c58456534f9f35
cd "$dir"
check() { printf '%s  %s\n' "$sha" "$1" | sha256sum -c -; }
if [[ -f "$file" ]] && check "$file"; then exit 0; fi
part=$(mktemp "./$file.XXXXXX")
trap 'rm -f -- "$part"' EXIT
for host in hf-mirror.com huggingface.co; do
    url="https://$host/chichama/bioclip-2-onnx-int8/resolve/$rev/$file"
    if curl -fsSL --proto '=https' --retry 2 --connect-timeout 15 --max-time 600 -o "$part" "$url" && check "$part"; then
        chmod 644 "$part"
        mv -f -- "$part" "$file"
        exit 0
    fi
done
echo "BioCLIP 2 download or checksum failed" >&2
exit 1
