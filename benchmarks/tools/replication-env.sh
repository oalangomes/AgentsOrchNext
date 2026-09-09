#!/usr/bin/env bash

benchmark_is_git_worktree() {
  local path="$1"
  [[ -n "$path" ]] || return 1
  git -C "$path" rev-parse --is-inside-work-tree >/dev/null 2>&1
}

benchmark_resolve_python() {
  local root="$1"
  local requested="${2:-}"
  local candidate common_dir main_root

  if [[ -n "$requested" ]]; then
    if [[ -x "$requested" ]]; then
      printf '%s\n' "$requested"
      return 0
    fi
    echo "Python executable not found: $requested" >&2
    return 1
  fi

  candidate="$root/.venv/bin/python"
  if [[ -x "$candidate" ]]; then
    printf '%s\n' "$candidate"
    return 0
  fi

  common_dir="$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  if [[ -n "$common_dir" ]]; then
    main_root="$(dirname "$common_dir")"
    candidate="$main_root/.venv/bin/python"
    if [[ -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  fi

  candidate="$(command -v python3 2>/dev/null || true)"
  if [[ -n "$candidate" && -x "$candidate" ]]; then
    printf '%s\n' "$candidate"
    return 0
  fi

  echo "No usable Python found. Pass the AgentsOrch Python explicitly as the last argument." >&2
  return 1
}

benchmark_ensure_commit() {
  local repository="$1"
  local revision="$2"
  local remote="${3:-origin}"

  if git -C "$repository" cat-file -e "${revision}^{commit}" 2>/dev/null; then
    return 0
  fi

  echo "Frozen revision $revision is not available locally; fetching from $remote..." >&2
  git -C "$repository" fetch --no-tags "$remote" "$revision" >/dev/null 2>&1 || \
    git -C "$repository" fetch --no-tags "$remote" >/dev/null 2>&1 || true

  if git -C "$repository" cat-file -e "${revision}^{commit}" 2>/dev/null; then
    return 0
  fi

  echo "Frozen revision is unavailable after fetch: $revision" >&2
  return 1
}
