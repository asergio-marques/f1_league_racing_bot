#!/bin/sh
# Stands where the bot looks for Inkscape in a run: runs the real one, E2E_INKSCAPE, just as the bot asked, and
# adds a line to E2E_TIMES with when it began, when it ended, in nanoseconds, and what it ended with. The drawing
# a picture was made from is kept in E2E_DRAWINGS, under what tells the picture from any other, its SHA-256.
began=$(date +%s%N)
"$E2E_INKSCAPE" "$@"
code=$?
echo "$began $(date +%s%N) $code" >> "$E2E_TIMES"
for each in "$@"; do
    case $each in --export-filename=*) picture=${each#--export-filename=} ;; esac
done
if [ -f "$picture" ]; then
    named=$(sha256sum < "$picture")
    cp "$1" "$E2E_DRAWINGS/${named%% *}.svg"
fi
exit "$code"
