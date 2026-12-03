#!/bin/bash
# helper for running pipeline steps off the agents box (not part of the product)
set -o pipefail
mkdir -p out
# data/ is gitignored, so the runner does not upload it: read the checkout's copy in place (same machine)
[ -f data/build/reaches.json ] || { rm -rf data; ln -s "${SRC:-/home/ubuntu/work/personal/hackathons/entries/devpost-relate}/data" data; }
for step in "$@"; do
  echo "== $step $(date -u +%T)" >> out/job.log
  /usr/bin/time -v python scripts/$step.py >> out/job.log 2> out/$step.err; rc=$?
  grep -E "Maximum resident|Elapsed" out/$step.err >> out/job.log
  tail -5 out/$step.err >> out/job.log
  echo "rc=$rc" >> out/job.log
  [ $rc -ne 0 ] && exit $rc
done
exit 0
