#!/usr/bin/env bash
# setup.sh - build the fork (jspyo-keti/mpquic-ns3) and run a 3-seed quick check of the 1-2 week sweep.
#
# Layout (new workspace, container from image mpquic-ns3:1.2, see README.md):
#   /workspace/mpquic          clone of the fork, this folder = /workspace/mpquic/1w-2w
#   /workspace/files           read-only viewing copies of the files read most (edit under mpquic/ only)
# Run inside the container:
#   cd /workspace/mpquic/1w-2w && ./setup.sh
#
# Steps
#   1. repository settings (Windows bind mount: no exec-bit / CRLF noise), tag upstream-base = 99df419
#   2. check the GCC 11 <limits> include (present at 99df419; nothing to patch)
#   3. ./waf configure --enable-examples --enable-tests && ./waf build   (all CPUs)
#   4. refresh /workspace/files
#   5. quick check: run_sweep.py --group w1 --seeds 1-3 (7 schedulers), then analyze.py
#
# Options
#   --skip-build     skip step 3          --skip-check   skip step 5
#   --reconfigure    force ./waf configure  --seeds 1-3   seeds for the quick check
set -euo pipefail

WS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"          # <repo>/1w-2w
REPO="${MPQUIC_REPO:-$(cd "$WS/.." && pwd)}"
ROOT="$(cd "$REPO/.." && pwd)"                              # /workspace
UPSTREAM_COMMIT="${MPQUIC_COMMIT:-99df419}"
SKIP_BUILD=0; SKIP_CHECK=0; RECONF=0; CHECK_SEEDS="1-3"

while [ $# -gt 0 ]; do
  case "$1" in
    --skip-build) SKIP_BUILD=1 ;;
    --skip-check) SKIP_CHECK=1 ;;
    --reconfigure) RECONF=1 ;;
    --seeds) CHECK_SEEDS="$2"; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option $1" >&2; exit 2 ;;
  esac
  shift
done

log() { echo -e "\n=== [setup] $*"; }

log "0. environment"
for t in git g++ python3; do command -v "$t" >/dev/null || { echo "missing $t (run inside the mpquic-ns3 image)"; exit 1; }; done
python3 -c "import pandas, numpy, matplotlib" || { echo "missing python3 pandas/numpy/matplotlib"; exit 1; }
test -x "$REPO/waf" || { echo "$REPO is not the mpquic-ns3 tree (no ./waf)"; exit 1; }
echo "repo: $REPO ($(git -C "$REPO" rev-parse --abbrev-ref HEAD) $(git -C "$REPO" rev-parse --short HEAD))   cpus: $(nproc)   $(g++ --version | head -1)"

log "1. repository settings"
git -C "$REPO" config core.fileMode false
git -C "$REPO" config core.autocrlf false
git -C "$REPO" tag -f upstream-base "$UPSTREAM_COMMIT" >/dev/null
echo "upstream-base = $(git -C "$REPO" rev-parse --short upstream-base)"

log "2. GCC 11 build fix"
grep -q '#include <limits>' "$REPO/src/core/helper/csv-reader.cc" && echo "already present" \
  || { echo "src/core/helper/csv-reader.cc lacks #include <limits> (GCC 11 build fails)"; exit 1; }

if [ "$SKIP_BUILD" = 0 ]; then
  log "3. build (waf, all CPUs)"
  cd "$REPO"
  if [ "$RECONF" = 1 ] || [ ! -f build/c4che/_cache.py ]; then
    # on a Windows bind mount a freshly built configure test program can stay locked for a moment
    # ("PermissionError: ... 'testprog'"); retry instead of failing the whole setup
    for try in 1 2 3; do
      ./waf configure --enable-examples --enable-tests && break
      [ $try = 3 ] && { echo "waf configure failed 3 times"; exit 1; }
      echo "waf configure failed (try $try), retrying in 5 s"; sleep 5
    done
  fi
  ./waf build
  for p in wns3-mpquic-two-path wns3-mpquic-two-path-flip; do
    test -x "build/scratch/$p" || { echo "build/scratch/$p missing"; exit 1; }
  done
  cd "$WS"
fi

log "4. files/ (read-only viewing copies; edit under mpquic/ only)"
FILES="$ROOT/files"
chmod -R u+w "$FILES" 2>/dev/null || true
rm -rf "$FILES"; mkdir -p "$FILES"
for f in src/quic/model/mp-quic-scheduler.h src/quic/model/mp-quic-scheduler.cc \
         src/quic/model/mp-quic-path-manager.cc src/quic/model/mp-quic-subflow.h \
         src/quic/model/quic-socket-base.h src/quic/model/quic-socket-base.cc \
         scratch/wns3-mpquic-two-path.cc scratch/wns3-mpquic-two-path-flip.cc scratch/wns3-mpquic-four-path.cc \
         exp-wns3-two-path-scheduler.sh exp-wns3-two-path-scheduler-unstable.sh exp-wns3-two-path-scheduler-flip.sh; do
  mkdir -p "$FILES/$(dirname "$f")"; cp "$REPO/$f" "$FILES/$f"
done
git -C "$REPO" log -1 --format='copied from %H (%D) on '"$(date -Iseconds)" > "$FILES/SOURCE.txt"
chmod -R a-w "$FILES"
echo "$(find "$FILES" -type f | wc -l) files"

python3 "$WS/run_sweep.py" --list

if [ "$SKIP_CHECK" = 0 ]; then
  log "5. quick check: 3 scenarios x 7 schedulers x seeds $CHECK_SEEDS"
  OUT="$WS/results/setup-check/$(date +%F_%H%M%S)"
  set +e
  python3 "$WS/run_sweep.py" --group w1 --schedulers all --seeds "$CHECK_SEEDS" --tag setup-check --out "$OUT"
  rc=$?
  set -e
  python3 "$WS/analyze.py" "$OUT" --out "$OUT/summary.csv" --no-figs
  [ $rc = 0 ] || { echo "run_sweep reported failed/timeout runs (see $OUT/raw)"; exit $rc; }
fi
log "done"
