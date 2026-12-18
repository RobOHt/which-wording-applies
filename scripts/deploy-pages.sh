#!/usr/bin/env sh
# Publish site/ (page, resolver, built dataset, evaluation results) to the gh-pages branch as one orphan commit.
# Run after `python pipeline/build.py --out site/data`. Force-pushes, so the branch never accumulates old data.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
[ -f "$here/site/data/ita/meta.json" ] || { echo "build the dataset first (site/data/ita/meta.json missing)"; exit 1; }
current=$(python -c "import json,sys;print(json.load(open(sys.argv[1]))['current_to'])" "$here/site/data/ita/meta.json")
tmp=$(mktemp -d)
cp -R "$here/site/." "$tmp/"
touch "$tmp/.nojekyll"
cd "$tmp"
git init -q -b gh-pages
git add -A
git commit -q -m "Site and dataset, ITA consolidations current to $current"
git push -q -f "$(git -C "$here" remote get-url origin)" gh-pages
echo "published: current to $current ($(du -sh . | cut -f1))"
rm -rf "$tmp"
