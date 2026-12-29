#!/usr/bin/env bash
set -euo pipefail
src=${PLANT_MODEL_DIR:-/data/xiyin/plant_model}
dest=model/local_vit
mkdir -p "$dest"
stage() {
    local file=$1 sha=$2
    if [[ -f "$dest/$file" ]] && echo "$sha  $dest/$file" | sha256sum -c --status; then
        echo "Verified cached $file"
        return
    fi
    if [[ ! -r "$src/$file" ]]; then
        echo "Missing $src/$file. Check Jenkins host /data/jenkins/data/xiyin/plant_model/ and volume mapping." >&2
        exit 1
    fi
    tmp=$(mktemp "$dest/.vit-XXXXXXXX")
    trap 'rm -f -- "$tmp"' EXIT
    cp -- "$src/$file" "$tmp"
    echo "$sha  $tmp" | sha256sum -c -
    chmod 644 "$tmp"
    mv -f -- "$tmp" "$dest/$file"
    trap - EXIT
    echo "Verified $file"
}
stage config.json 9efba5cac89d7c98b19b4f990c48bce55c068ce60a3683099dd28ea8a290f80f
stage preprocessor_config.json a34861a24e781942424ad790b82bc99348404a2e64ea882de88c40905851698d
stage model.safetensors d02b1982e5082f268bef1843a1799d8abaea588627ef50c9e2afe0ef55173244
