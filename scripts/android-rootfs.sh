#!/usr/bin/env bash
# Monta a imagem "kodaq-android": somente o sistema Android (AOSP), sem pacotes de terceiros.
set -euo pipefail
base=redroid/redroid:13.0.0-latest
root=work/android-root
sudo rm -rf "$root"; mkdir -p "$root"
id=$(docker create "$base")
docker export "$id" | sudo tar -x -C "$root" system
docker rm "$id" >/dev/null
sudo mkdir -p "$root"/{apex,linkerconfig,data,tmp,dev,proc,sys}
for name in com.android.runtime com.android.i18n; do
  src=$(sudo find "$root/system/apex" -maxdepth 1 -name "$name*" | head -1)
  [ -n "$src" ] || { echo "APEX ausente: $name"; exit 1; }
  dest="$root/apex/$name"; sudo mkdir -p "$dest"
  if [ -d "$src" ]; then sudo cp -a "$src/." "$dest/"; continue; fi
  tmp=$(mktemp -d)
  if unzip -l "$src" | grep -q original_apex; then unzip -q "$src" original_apex -d "$tmp"; src="$tmp/original_apex"; fi
  unzip -q "$src" apex_payload.img -d "$tmp"
  mkdir "$tmp/mnt"; sudo mount -o loop,ro "$tmp/apex_payload.img" "$tmp/mnt"
  sudo cp -a "$tmp/mnt/." "$dest/"; sudo umount "$tmp/mnt"
done
sudo tar -C "$root" -c . | docker import - kodaq-android >/dev/null
