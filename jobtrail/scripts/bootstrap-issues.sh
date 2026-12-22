#!/usr/bin/env bash
# One-time: create the 6 ticket issues and a project board from docs/tickets/.
#   ./scripts/bootstrap-issues.sh
set -euo pipefail
cd "$(dirname "$0")/.."

owner=$(gh api user -q .login)
repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)

gh label create ticket --color 1d76db --description "Epic ticket" 2>/dev/null || true

project=$(gh project create --owner "$owner" --title "jobtrail" --format json -q .number)
gh project link "$project" --owner "$owner" --repo "$repo" >/dev/null 2>&1 || true

for f in docs/tickets/*.md; do
  title=$(head -n1 "$f")
  url=$(tail -n +3 "$f" | gh issue create --title "$title" --body-file - --label ticket)
  gh project item-add "$project" --owner "$owner" --url "$url" >/dev/null
  echo "created: $title -> $url"
done

echo "Board: https://github.com/users/$owner/projects/$project"
