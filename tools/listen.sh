#!/usr/bin/env bash
# listen.sh "question" a.wav [b.wav ...] : Codex listens to the files and answers.
# It sees them as a, b, c... without names, so comparisons are blind. Repeat in another order.
# Needs ffmpeg and a logged in Codex CLI whose model accepts audio. The files are sent to OpenAI.
set -euo pipefail
export LC_ALL=C.UTF-8
[ $# -ge 2 ] || { echo 'usage: listen.sh "question" a.wav [b.wav ...]' >&2; exit 2; }
question=$1; shift
dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
names=""; i=0
for file in "$@"; do
  name=$(printf "\\$(printf %o $((97 + i)))").mp3; i=$((i + 1)); names="$names $name"
  ffmpeg -v error -i "$file" -vn -map_metadata -1 -ac 1 -ar 24000 -b:a 48k "$dir/$name" </dev/null
done
codex exec -m "${MODEL:-gpt-6.3-astra}" --effort "${EFFORT:-low}" -s read-only --ephemeral --skip-git-repo-check -C "$dir" -o "$dir/out" \
"Listen to these audio files in the current folder:$names. Load each one with your exec tool's audio() helper, as a data:audio/mpeg;base64 URL built from \`base64 -w0 FILE\`. Judge sound only by listening: no speech recognition programs and no signal analysis. If any file did not reach you as audio, answer exactly: CANNOT HEAR <file>.
Answer this:
$question" </dev/null >"$dir/log" 2>&1 || { tail -5 "$dir/log" >&2; exit 1; }
cat "$dir/out"; echo
! grep -q 'CANNOT HEAR' "$dir/out"
