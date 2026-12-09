#!/bin/bash
# Keeps one open issue per title: tools/issue.sh "Title" report.txt
# An empty report closes it. The text goes into a code block, because it holds
# names from a directory anyone can edit: no links, no mentions.
set -euo pipefail
title="$1"; report="$2"
number=$(gh issue list --state open --limit 200 --json number,title --jq ".[] | select(.title == \"$title\") | .number" | head -1)
if [ ! -s "$report" ]; then
  if [ -n "$number" ]; then gh issue close "$number" --comment "Everything opens again."; fi
  exit 0
fi
body=$(mktemp)
{ echo '```'; tr -d '`' < "$report" | head -c 60000; echo; echo '```'; } > "$body"
if [ -n "$number" ]; then gh issue edit "$number" --body-file "$body"; else gh issue create --title "$title" --body-file "$body"; fi
