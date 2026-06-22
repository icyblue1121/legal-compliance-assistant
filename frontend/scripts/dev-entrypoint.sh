#!/bin/sh
set -eu

runtime_key="$(node -p "process.platform + '-' + process.arch + '-' + (process.report.getReport().header.glibcVersionRuntime ? 'glibc' : 'musl')")"
deps_hash="$(sha256sum package.json package-lock.json; printf '%s\n' "$runtime_key")"

if [ ! -d node_modules/vite ] || \
  [ ! -d node_modules/@rollup ] || \
  [ "$deps_hash" != "$(cat node_modules/.deps.hash 2>/dev/null)" ]; then
  npm ci
  printf "%s" "$deps_hash" > node_modules/.deps.hash
fi

exec npm run dev -- --host 0.0.0.0
