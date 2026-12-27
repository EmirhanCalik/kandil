#!/bin/bash
# Copies the page's libraries from node_modules, so the window needs nothing from the internet.
set -eu
cd "$(dirname "$0")/.."
N=node_modules V=web/vendor
mkdir -p $V/fonts $V/katex/fonts
cp $N/marked/lib/marked.umd.js $N/dompurify/dist/purify.min.js $V/
cp $N/@highlightjs/cdn-assets/highlight.min.js $V/
cp $N/katex/dist/katex.min.js $N/katex/dist/katex.min.css $V/katex/
cp $N/katex/dist/fonts/*.woff2 $V/katex/fonts/
for s in latin latin-ext; do
  cp $N/@fontsource-variable/atkinson-hyperlegible-mono/files/atkinson-hyperlegible-mono-$s-wght-normal.woff2 $V/fonts/mono-$s.woff2
  for f in onest unbounded; do cp $N/@fontsource-variable/$f/files/$f-$s-wght-normal.woff2 $V/fonts/$f-$s.woff2; done
done
mkdir -p $V/licenses
for p in marked dompurify katex @highlightjs/cdn-assets @fontsource-variable/onest @fontsource-variable/unbounded @fontsource-variable/atkinson-hyperlegible-mono; do
  name=${p#@}
  cp "$N/$p/LICENSE" "$V/licenses/${name//\//-}.txt"
done
