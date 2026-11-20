#!/usr/bin/env bash
# content_drop_tests.sh - run historical test versions against a target tree
# and classify the red ones as superseded, held, or dropped.
#
# A "version" is one distinct blob of Backend/tests/test_e[6-9]*.py taken
# from a non-merge commit (whose subject has no standalone word "goc" or
# "base") in <from>..<ref> (git log --full-history), where <from> defaults
# to 5a134879 and refs default to muse/M1..M4-TICHHOP. A blob equal to the
# target blob is skipped; a blob whose file does not exist on the target
# is reported ABSENT-HELD when its commit is in the hold file and ABSENT
# otherwise (with the commit subject), and is never run. A superseding
# candidate "C" is likewise only a non-merge commit with no standalone
# "goc"/"base" subject word, and its blob must not equal the blob of any
# older version of the same file (before the version commit).
#
# Every other version runs on a throwaway copy of the target tree (git
# archive into a mktemp directory, run from that copy's Backend/). The
# target tree itself is never modified. Counts in the summary line:
# versions counts every listed blob (including ABSENT ones); pass/red
# count runs; superseded counts pre-run plus post-run superseded
# versions; held/dropped partition the remaining red runs; absent_held
# and absent_unheld partition the ABSENT versions.
#
# Usage:
#   Tools/content_drop_tests.sh <target> [refs...] [--tu <commit>] [--py <python>]
# Exit status is 1 when DROPPED > 0, else 0.
set -u

FROM_DEFAULT="5a134879"
TIMEOUT_SECONDS=900

usage() {
    echo "usage: content_drop_tests.sh <target> [refs...] [--tu <commit>] [--py <python>]" >&2
}

TARGET=""
FROM="$FROM_DEFAULT"
PY="python3"
REFS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tu) [ $# -ge 2 ] || { usage; exit 2; }; FROM="$2"; shift 2 ;;
        --tu=*) FROM="${1#--tu=}"; shift ;;
        --py) [ $# -ge 2 ] || { usage; exit 2; }; PY="$2"; shift 2 ;;
        --py=*) PY="${1#--py=}"; shift ;;
        -h|--help) usage; exit 0 ;;
        *)
            if [ -z "$TARGET" ]; then TARGET="$1"; else REFS+=("$1"); fi
            shift
            ;;
    esac
done
[ -n "$TARGET" ] || { usage; exit 2; }
if [ "${#REFS[@]}" -eq 0 ]; then
    REFS=(muse/M1-TICHHOP muse/M2-TICHHOP muse/M3-TICHHOP muse/M4-TICHHOP)
fi

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || { echo "error: not inside a git repository" >&2; exit 2; }
cd "$REPO_ROOT" || exit 2
TARGET_HASH="$(git rev-parse --verify "$TARGET^{commit}" 2>/dev/null)" || { echo "error: unknown target '$TARGET'" >&2; exit 2; }
FROM_HASH="$(git rev-parse --verify "$FROM^{commit}" 2>/dev/null)" || { echo "error: unknown --tu commit '$FROM'" >&2; exit 2; }
RESOLVED_REFS=()
for ref in "${REFS[@]}"; do
    if git rev-parse --verify "$ref^{commit}" >/dev/null 2>&1; then
        RESOLVED_REFS+=("$ref")
    else
        echo "warning: unknown ref '$ref', skipped" >&2
    fi
done
[ "${#RESOLVED_REFS[@]}" -gt 0 ] || { echo "error: no ref resolves" >&2; exit 2; }

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
WORK="$TMP_DIR/work"
mkdir -p "$WORK"
git archive "$TARGET_HASH" | tar -x -C "$WORK" || { echo "error: cannot archive target" >&2; exit 2; }
[ -d "$WORK/Backend" ] || { echo "error: target tree has no Backend/" >&2; exit 2; }

# Held versions: Tools/content_drop_hold.txt holds one "<commit> <reason>"
# per line ("#" lines are comments). A red version whose commit is listed
# there is HELD, not DROPPED.
HOLD_FILE="$REPO_ROOT/Tools/content_drop_hold.txt"
HOLD_COMMITS=()
HOLD_REASONS=()
if [ -f "$HOLD_FILE" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in ""|\#*) continue ;; esac
        HOLD_COMMITS+=("${line%% *}")
        HOLD_REASONS+=("${line#* }")
    done < "$HOLD_FILE"
fi

# held_reason <commit>: print the hold reason when the commit (or its
# abbreviation) is listed in the hold file.
held_reason() {
    local i
    for i in "${!HOLD_COMMITS[@]}"; do
        case "$1" in "${HOLD_COMMITS[$i]}"*)
            printf '%s' "${HOLD_REASONS[$i]}"
            return 0
            ;;
        esac
    done
    return 1
}

# patch_id_of <commit> <file>: stable patch-id of that commit's diff for
# the file, or empty when there is no diff.
patch_id_of() {
    git show "$1" -- "$2" 2>/dev/null | git patch-id --stable 2>/dev/null | awk '{print $1}'
}

# successor_blobs <version-commit> <file>: print "blob commit" for every
# later non-merge commit on an ancestry path from the version commit to a
# resolved ref that touches the file, except cherry-picks / APs of an older
# commit (a successor whose patch-id equals the patch-id of any commit of
# the file before the version commit is a cherry-pick and is skipped),
# except commits whose subject has a standalone word "goc" or "base"
# (same rule as version enumeration), and except successors whose blob
# equals the blob of any older version of the same file (before the
# version commit): that is a return to old content (revert / cherry-pick
# / merge carrying an old version), not a newer version.
successor_blobs() {
    local version_commit="$1" file="$2"
    local succ_list earlier_list older_list c pid blob subject
    succ_list="$TMP_DIR/succ_commits.txt"
    earlier_list="$TMP_DIR/earlier_patchids.txt"
    older_list="$TMP_DIR/older_blobs.txt"
    : > "$succ_list"
    for ref in "${RESOLVED_REFS[@]}"; do
        git log --ancestry-path --no-merges --format='%H' "$version_commit..$ref" -- "$file" 2>/dev/null >> "$succ_list" || true
    done
    sort -u "$succ_list" -o "$succ_list"
    : > "$earlier_list"
    {
        git log --format='%H' "$version_commit" -- "$file" 2>/dev/null || true
        for ref in "${RESOLVED_REFS[@]}"; do
            git log --format='%H' "$ref" -- "$file" 2>/dev/null || true
        done
    } | sort -u | while IFS= read -r c; do
        if [ "$c" = "$version_commit" ]; then continue; fi
        if grep -qx "$c" "$succ_list"; then continue; fi
        pid="$(patch_id_of "$c" "$file")"
        [ -n "$pid" ] && printf '%s\n' "$pid" >> "$earlier_list"
    done
    sort -u "$earlier_list" -o "$earlier_list"
    # Blobs of older versions: every blob of the file at a commit before
    # the version commit (git log lists the version commit first).
    : > "$older_list"
    git log --format='%H' "$version_commit" -- "$file" 2>/dev/null | tail -n +2 | while IFS= read -r c; do
        blob="$(git rev-parse -q --verify "$c:$file" 2>/dev/null)" || continue
        printf '%s\n' "$blob" >> "$older_list"
    done
    sort -u "$older_list" -o "$older_list"
    while IFS= read -r c; do
        subject="$(git log -1 --format='%s' "$c" 2>/dev/null)"
        if printf '%s' "$subject" | grep -qiE '(^|[^a-z])(goc|base)([^a-z]|$)'; then
            continue
        fi
        pid="$(patch_id_of "$c" "$file")"
        if [ -n "$pid" ] && grep -qx "$pid" "$earlier_list"; then
            continue
        fi
        blob="$(git rev-parse -q --verify "$c:$file" 2>/dev/null)" || continue
        if [ -s "$older_list" ] && grep -qx "$blob" "$older_list"; then
            continue
        fi
        printf '%s %s\n' "$blob" "$c"
    done < "$succ_list"
}

# Enumerate versions: one distinct blob per (commit, file), oldest first.
VERSIONS_FILE="$TMP_DIR/versions.tsv"
: > "$VERSIONS_FILE"
declare -A SEEN_BLOB=()
for ref in "${RESOLVED_REFS[@]}"; do
    git log --full-history --no-merges --reverse --format='%H' "$FROM_HASH..$ref" -- 'Backend/tests/test_e[6-9]*.py' 2>/dev/null > "$TMP_DIR/commits.txt" || true
    while IFS= read -r commit <&3; do
        [ -n "$commit" ] || continue
        subject="$(git log -1 --format='%s' "$commit" 2>/dev/null)"
        if printf '%s' "$subject" | grep -qiE '(^|[^a-z])(goc|base)([^a-z]|$)'; then
            continue
        fi
        git diff-tree --no-commit-id --name-only -r "$commit" 2>/dev/null > "$TMP_DIR/files.txt" || true
        while IFS= read -r file <&4; do
            case "$file" in
                Backend/tests/test_e[6-9]*.py) ;;
                *) continue ;;
            esac
            blob="$(git rev-parse -q --verify "$commit:$file" 2>/dev/null)" || continue
            target_blob="$(git rev-parse -q --verify "$TARGET_HASH:$file" 2>/dev/null)" || target_blob=""
            if [ -n "$target_blob" ] && [ "$blob" = "$target_blob" ]; then continue; fi
            if [ -n "${SEEN_BLOB[$blob]:-}" ]; then continue; fi
            SEEN_BLOB[$blob]=1
            printf '%s\t%s\t%s\n' "$blob" "$commit" "$file" >> "$VERSIONS_FILE"
        done 4< "$TMP_DIR/files.txt"
    done 3< "$TMP_DIR/commits.txt"
done
VERSIONS="$(wc -l < "$VERSIONS_FILE")"
VERSIONS="$(printf '%s' "$VERSIONS" | tr -d ' ')"

# Run and classify every version.
declare -a V_BLOB=() V_COMMIT=() V_FILE=() V_STATUS=() V_DETAIL=() V_ERRORS=() V_SAI=()
declare -A PASS_SET=()
PASS=0
RED=0
SUPERSEDED=0
HELD=0
DROPPED=0
ABSENT=0
ABSENT_HELD=0
ABSENT_UNHELD=0

while IFS=$'\t' read -r blob commit file; do
    idx="${#V_BLOB[@]}"
    V_BLOB+=("$blob"); V_COMMIT+=("$commit"); V_FILE+=("$file")
    V_STATUS+=(""); V_DETAIL+=(""); V_ERRORS+=(0); V_SAI+=("")
    target_blob="$(git rev-parse -q --verify "$TARGET_HASH:$file" 2>/dev/null)" || target_blob=""
    if [ -z "$target_blob" ]; then
        ABSENT=$((ABSENT + 1))
        reason="$(held_reason "$commit")" || reason=""
        if [ -n "$reason" ]; then
            V_STATUS[$idx]="absent-held"
            V_DETAIL[$idx]="reason=$reason"
            ABSENT_HELD=$((ABSENT_HELD + 1))
        else
            V_STATUS[$idx]="absent"
            V_DETAIL[$idx]="$(git log -1 --format='%s' "$commit" 2>/dev/null)"
            ABSENT_UNHELD=$((ABSENT_UNHELD + 1))
        fi
        continue
    fi
    successor_blobs "$commit" "$file" > "$TMP_DIR/succ.txt"
    superseded_by=""
    while read -r sblob scommit; do
        if [ "$sblob" = "$target_blob" ]; then
            superseded_by="$scommit"
            break
        fi
    done < "$TMP_DIR/succ.txt"
    if [ -n "$superseded_by" ]; then
        V_STATUS[$idx]="superseded"
        V_DETAIL[$idx]="superseded-by=$(git rev-parse --short "$superseded_by")"
        SUPERSEDED=$((SUPERSEDED + 1))
        continue
    fi
    base="$(basename "$file")"
    log="$TMP_DIR/run_$idx.log"
    git cat-file blob "$blob" > "$WORK/Backend/tests/$base"
    (cd "$WORK/Backend" && timeout "$TIMEOUT_SECONDS" "$PY" "tests/$base" > "$log" 2>&1 </dev/null) || true
    result="$(grep -E '^(DAT|HONG)' "$log" 2>/dev/null | tail -n 1)"
    case "$result" in
        DAT*)
            V_STATUS[$idx]="pass"
            PASS_SET["$file|$blob"]=1
            PASS=$((PASS + 1))
            ;;
        *)
            V_STATUS[$idx]="red"
            RED=$((RED + 1))
            errors=1
            case "$result" in
                HONG*) errors="$(printf '%s' "$result" | sed -E 's/^HONG[^0-9]*([0-9]+).*/\1/')" ;;
                *) errors="$(grep -c '^Traceback' "$log" 2>/dev/null || true)" ;;
            esac
            case "$errors" in ''|*[!0-9]*|0) errors=1 ;; esac
            V_ERRORS[$idx]="$errors"
            sai="$(grep '^SAI: ' "$log" 2>/dev/null | head -n 3)"
            if [ -z "$sai" ]; then
                sai="$(grep -E 'Traceback \(most recent call last\)|Error' "$log" 2>/dev/null | head -n 3)"
            fi
            if [ -z "$sai" ]; then
                sai="$(tail -n 3 "$log" 2>/dev/null)"
            fi
            V_SAI[$idx]="$sai"
            ;;
    esac
    git cat-file blob "$target_blob" > "$WORK/Backend/tests/$base"
done < "$VERSIONS_FILE"

# Classify the red runs: a red version is superseded when a later
# non-cherry-pick version of the same file passed on the target, held
# when its commit is in the hold file, and dropped otherwise.
for idx in "${!V_BLOB[@]}"; do
    [ "${V_STATUS[$idx]}" = "red" ] || continue
    successor_blobs "${V_COMMIT[$idx]}" "${V_FILE[$idx]}" > "$TMP_DIR/succ.txt"
    superseded_by=""
    while read -r sblob scommit; do
        if [ -n "${PASS_SET[${V_FILE[$idx]}|$sblob]:-}" ]; then
            superseded_by="$scommit"
            break
        fi
    done < "$TMP_DIR/succ.txt"
    if [ -n "$superseded_by" ]; then
        V_STATUS[$idx]="superseded"
        V_DETAIL[$idx]="superseded-by=$(git rev-parse --short "$superseded_by")"
        SUPERSEDED=$((SUPERSEDED + 1))
        continue
    fi
    reason="$(held_reason "${V_COMMIT[$idx]}")" || reason=""
    if [ -n "$reason" ]; then
        V_STATUS[$idx]="held"
        V_DETAIL[$idx]="reason=$reason"
        HELD=$((HELD + 1))
        continue
    fi
    V_STATUS[$idx]="dropped"
    DROPPED=$((DROPPED + 1))
done

for idx in "${!V_BLOB[@]}"; do
    short="$(git rev-parse --short "${V_COMMIT[$idx]}")"
    case "${V_STATUS[$idx]}" in
        pass) echo "PASS $short ${V_FILE[$idx]}" ;;
        superseded) echo "SUPERSEDED $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        held) echo "HELD $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        dropped)
            echo "DROPPED $short ${V_FILE[$idx]} errors=${V_ERRORS[$idx]}"
            printf '%s\n' "${V_SAI[$idx]}" | sed 's/^/  /'
            ;;
        absent) echo "ABSENT $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        absent-held) echo "ABSENT-HELD $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
    esac
done
TARGET_SHORT="$(git rev-parse --short "$TARGET_HASH")"
echo "CONTENT_DROP_TESTS target=$TARGET_SHORT versions=$VERSIONS pass=$PASS red=$RED superseded=$SUPERSEDED held=$HELD DROPPED=$DROPPED ABSENT=$ABSENT absent_held=$ABSENT_HELD absent_unheld=$ABSENT_UNHELD"
[ "$DROPPED" -gt 0 ] && exit 1
exit 0
