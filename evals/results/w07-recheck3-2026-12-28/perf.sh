set -eu
for shape in quoted plain; do
  if test "$shape" = quoted; then order="base head"; else order="head base"; fi
  for tree in $order; do
    "$PY" out/timing.py "$tree" "$shape"
  done
done
