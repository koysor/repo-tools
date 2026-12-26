#!/usr/bin/env bash
# Linux/macOS counterpart of sync-check.ps1: runs clone_repos (which asks before
# cloning missing GitHub repos), repo_status, then asks whether to run
# sync_repos, then install_workspace --update (all from this repo, repo-tools)
# against the folder that holds the sibling repos.
# Without an interactive terminal it skips the prompt and does not sync, unless
# -y/--yes is given, which is passed through to sync_repos so it rebases every
# eligible repo without asking.
set -uo pipefail

usage() {
    echo "Usage: $(basename "$0") [-y|--yes] [--ci] [--uv-sync] [--autostash]"
    echo "  -y, --yes     run sync_repos and rebase every eligible repo without asking"
    echo "  --ci          include GitHub Actions CI status in repo_status"
    echo "  --uv-sync     run uv sync in cloned or updated repos when dependencies changed"
    echo "  --autostash   pass --autostash to sync_repos"
}

yes=false
ci=false
uv_sync=false
autostash=false
for arg in "$@"; do
    case "$arg" in
        -y | --yes) yes=true ;;
        --ci) ci=true ;;
        --uv-sync) uv_sync=true ;;
        --autostash) autostash=true ;;
        -h | --help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

project="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(dirname "$project")"

if ! command -v uv > /dev/null; then
    echo "sync-check: uv was not found on PATH" >&2
    exit 2
fi

# Animate only on a real terminal; piped or redirected output gets plain text.
animate=false
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
    animate=true
    # Restore the cursor if the script is interrupted mid-animation.
    trap 'printf "\033[?25h"' EXIT
fi

# Truecolor terminals get a smooth 24-bit hue sweep; anything else falls back to
# the 6 basic ANSI colors.
truecolor=false
case "${COLORTERM:-}" in
    truecolor | 24bit) $animate && truecolor=true ;;
esac

# Sets REPLY to the 24-bit foreground escape for a hue in degrees.
hue_escape() {
    local h=$((($1 % 360 + 360) % 360))
    local sector=$((h / 60)) f=$((h % 60)) x r g b
    if ((sector % 2 == 0)); then x=$((255 * f / 60)); else x=$((255 * (60 - f) / 60)); fi
    case $sector in
        0) r=255 g=$x b=0 ;;
        1) r=$x g=255 b=0 ;;
        2) r=0 g=255 b=$x ;;
        3) r=0 g=$x b=255 ;;
        4) r=$x g=0 b=255 ;;
        *) r=255 g=0 b=$x ;;
    esac
    REPLY=$'\033'"[38;2;${r};${g};${b}m"
}

# Prints TEXT in rainbow colors (no newline), starting the sweep at OFFSET.
# With DELAY (seconds), types it out one character at a time.
rainbow() {
    local text=$1 i=${2:-0} delay=${3:-} out='' ch k piece
    local colors=(31 33 32 36 34 35)
    for ((k = 0; k < ${#text}; k++)); do
        ch=${text:k:1}
        if [ "$ch" = ' ' ]; then
            piece=' '
        else
            if $truecolor; then
                hue_escape $((i * 12))
                piece="$REPLY$ch"
            else
                piece=$'\033'"[${colors[i % 6]}m$ch"
            fi
            i=$((i + 1))
        fi
        if [ -n "$delay" ]; then
            printf '%s' "$piece"
            [ "$ch" != ' ' ] && sleep "$delay"
        else
            out+=$piece
        fi
    done
    printf '%s\033[0m' "$out"
}

# Prints a box of text in rainbow colors, then shimmers it in place: the colors
# slide along each row for FRAMES frames.
shimmer() {
    local frames=$1 frame r
    shift
    local art=("$@")
    for r in "${!art[@]}"; do
        rainbow "${art[r]}" "$r"
        echo
    done
    printf '\033[?25l'
    for ((frame = 1; frame <= frames; frame++)); do
        printf '\033[%dA\r' "${#art[@]}"
        for r in "${!art[@]}"; do
            rainbow "${art[r]}" $((frame * 2 + r))
            echo
        done
        sleep 0.02
    done
    printf '\033[?25h'
}

step_state=()
step_text=()
add_step() {
    step_state+=("$1")
    step_text+=("$2")
}

# Final screen: a filling progress bar and a shimmering "all done" box (or a red
# box if a step failed), then one line per step saying what it did.
show_completion() {
    local failed=false i n width=30 bar mark color
    for i in "${!step_state[@]}"; do
        [ "${step_state[i]}" = fail ] && failed=true
    done
    echo
    if $animate; then
        printf '\033[?25l'
        for ((n = 0; n <= width; n++)); do
            bar="  ["
            for ((i = 0; i < width; i++)); do
                if ((i < n)); then bar+='#'; else bar+='.'; fi
            done
            bar+=$(printf '] %3d%%' $((100 * n / width)))
            printf '\r'
            rainbow "$bar" "$n"
            sleep 0.025
        done
        printf '\033[?25h\n\n'
        if $failed; then
            printf '\033[31m%s\n%s\n%s\033[0m\n' \
                '  +------------------+' \
                '  | done, with errors|' \
                '  +------------------+'
        else
            shimmer 50 \
                '  +------------------+' \
                '  |    all done!     |' \
                '  +------------------+'
        fi
        echo
    fi
    for i in "${!step_state[@]}"; do
        case "${step_state[i]}" in
            ok) mark='[ok]' color=32 ;;
            fail) mark='[!!]' color=31 ;;
            *) mark='[--]' color=90 ;;
        esac
        if $animate; then
            printf '  \033[%sm%s %s\033[0m\n' "$color" "$mark" "${step_text[i]}"
            sleep 0.12
        else
            printf '  %s %s\n' "$mark" "${step_text[i]}"
        fi
    done
}

if $animate; then
    shimmer 40 \
        '  +------------------+' \
        '  |    sync-check    |' \
        '  +------------------+'
    rainbow '          repo status + sync' 0 0.008
    echo
else
    echo "== repo status + sync =="
fi
echo

# Clone any of the owner's GitHub repos that are missing here (it asks first),
# before the status report so new clones show up in it.
if command -v gh > /dev/null; then
    clone_args=(--root "$root")
    $uv_sync && clone_args+=(--uv-sync)
    uv run --project "$project" "$project/clone_repos.py" "${clone_args[@]}"
    clone_exit=$?
    case "$clone_exit" in
        0) add_step ok "every GitHub repo is cloned" ;;
        1) add_step skip "some GitHub repos are not cloned (see above)" ;;
        *) add_step fail "clone_repos could not check GitHub (exit $clone_exit)" ;;
    esac
else
    add_step skip "clone check skipped: gh is not installed"
fi
echo

# repo_status exits 1 when something needs attention, which is a report, not a failure.
status_args=(--fetch --root "$root")
$ci && status_args+=(--ci)
uv run --project "$project" "$project/repo_status.py" "${status_args[@]}"
if [ $? -eq 2 ]; then
    echo "warning: repo_status could not inspect one or more repos." >&2
    add_step fail "repo status: some repos could not be inspected"
else
    add_step ok "repo status checked"
fi

echo
run=false
if $yes; then
    run=true
elif [ -t 0 ] && [ -t 1 ]; then
    read -r -p "Run sync_repos? [y/N] " answer
    case "$answer" in
        [yY] | [yY][eE][sS]) run=true ;;
    esac
else
    echo "No interactive terminal; skipping sync_repos (use --yes to run it)."
fi

if $run; then
    sync_args=(--root "$root" --no-fetch)
    $yes && sync_args+=(--yes)
    $uv_sync && sync_args+=(--uv-sync)
    $autostash && sync_args+=(--autostash)
    uv run --project "$project" "$project/sync_repos.py" "${sync_args[@]}"
    sync_exit=$?
    if [ "$sync_exit" -eq 0 ]; then
        add_step ok "repos synced"
    else
        add_step fail "sync_repos did not finish cleanly (exit $sync_exit)"
    fi
else
    add_step skip "sync skipped"
fi

# Refresh the shared CLAUDE.md copy and install/update the koysor-skills plugin.
echo
uv run --project "$project" "$project/install_workspace.py" --update --root "$root"
install_exit=$?
if [ "$install_exit" -eq 0 ]; then
    add_step ok "workspace CLAUDE.md and koysor-skills plugin updated"
else
    add_step fail "install_workspace failed (exit $install_exit)"
fi

show_completion

# Keep the window open when it was launched by double-clicking or a launcher.
if $animate && [ -t 0 ]; then
    echo
    printf '  \033[90mPress any key to close...\033[0m'
    read -r -s -n 1 _
    echo
fi
exit "$install_exit"
