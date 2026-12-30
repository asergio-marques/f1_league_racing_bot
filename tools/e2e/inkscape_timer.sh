#!/bin/sh
# Stands where the bot looks for Inkscape in a run: runs the real one, E2E_INKSCAPE, just as the bot asked, and
# adds a line to E2E_TIMES with when it began, when it ended, in nanoseconds, and what it ended with.
began=$(date +%s%N)
"$E2E_INKSCAPE" "$@"
code=$?
echo "$began $(date +%s%N) $code" >> "$E2E_TIMES"
exit "$code"
