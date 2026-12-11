#!/usr/bin/env bash
# Switch Harbor's egress-control sidecar from `table inet` to `table ip` so it
# works on WSL kernels without nft_fib_inet. Keeps *.orig backups. Idempotent.
# Re-run after every `uv tool install/upgrade harbor`.
set -euo pipefail
dir=$(find "${HOME}/.local/share/uv/tools/harbor" -type d \
  -name harbor-docker-egress-control-sidecar | head -1)
[ -n "$dir" ] || { echo "harbor sidecar folder not found" >&2; exit 1; }
for f in bin/network-policy entrypoint.sh; do
  p="$dir/$f"
  [ -f "$p.orig" ] || cp "$p" "$p.orig"
  sed -i 's/table inet /table ip /g; /ip6 nexthdr icmpv6 accept/d' "$p"
done
grep -c 'table ip ' "$dir/bin/network-policy" "$dir/entrypoint.sh"
echo "patched: $dir"
