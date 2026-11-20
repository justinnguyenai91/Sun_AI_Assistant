#!/usr/bin/env bash
# content_drop_tests.sh - run historical test versions against a target tree
# and classify the red ones as superseded, held, or dropped.
#
# A "version" is one distinct blob of a Backend/tests/test_*.py file taken
# from a non-merge commit (whose subject has no standalone word "goc" or
# "base") in <from>..<ref> (git log --full-history). The file set comes
# from the per-commit file lists (git diff-tree --name-only) of those
# commits, never from a name glob, so a test file of any name counts
# (GS E832). <from> is --tu when given; otherwise it is the first commit
# dated on or after --tu-ngay (default 2026-11-15) across the refs. Refs
# default to muse/M1..M4-TICHHOP. A blob equal to the target blob is
# skipped; a blob whose file does not exist on the target is never run
# and is classified ABSENT-HELD when its commit is in the hold file,
# ABSENT-DELETED when a later commit on an ancestry path to a ref
# deletes the file, and ABSENT_DROPPED otherwise (counted in DROPPED).
# A superseding
# candidate "C" is likewise only a non-merge commit with no standalone
# "goc"/"base" subject word, and its blob must not equal the blob of any
# older version of the same file (before the version commit).
#
# SUPERSEDED_LATER (GS E840) is a narrower, post-run class: a version
# that ran RED on the target is superseded-later only when a later
# non-merge commit on an ancestry path from the version commit to the
# target touches exactly that test file (git log --ancestry-path
# --no-merges <version>..<target> -- <file>) with a genuinely new blob
# (not the version blob and not any older blob: a return to old content
# is not a new version, and when the target blob equals the version
# blob the version is not listed at all, exactly as in V1). A later
# commit that touches only app files never supersedes: the version
# stays DROPPED (the E619 trap). The line is printed as
# "SUPERSEDED_LATER <short commit> <file> by=<short later commit>"
# (the earliest qualifying later commit) and is not counted in
# DROPPED.
#
# Every other version runs on a throwaway copy of the target tree (git
# archive into a mktemp directory, run from that copy's Backend/). The
# target tree itself is never modified. Counts in the summary line:
# versions counts every listed blob (including ABSENT ones); pass/red
# count runs; superseded counts pre-run plus post-run superseded
# versions; superseded_later counts the red runs reclassified by the
# GS E840 rule above; held counts the held red runs; DROPPED is the
# red dropped runs (excluding superseded_later) plus absent_dropped;
# absent_dropped and absent_deleted split
# the unheld ABSENT versions; absent_held and absent_unheld are kept
# for compatibility (absent_unheld = absent_dropped + absent_deleted).
# After the per-version lines, one drop-list line is printed per dropped
# version: "<short commit> | <commit subject, 60 chars> | <file> |
# RED or ABSENT | <error count>".
#
# Usage:
#   Tools/content_drop_tests.sh <target> [refs...] [--tu <commit>]
#       [--tu-ngay <YYYY-MM-DD>] [--py <python>]
# Exit status is 1 when DROPPED > 0, else 0.
set -u

TU_NGAY_DEFAULT="2026-11-15"
TIMEOUT_SECONDS=900

usage() {
    echo "usage: content_drop_tests.sh <target> [refs...] [--tu <commit>] [--tu-ngay <YYYY-MM-DD>] [--py <python>]" >&2
}

TARGET=""
FROM=""
FROM_EXPLICIT=0
TU_NGAY="$TU_NGAY_DEFAULT"
PY="python3"
REFS=()
while [ $# -gt 0 ]; do
    case "$1" in
        --tu) [ $# -ge 2 ] || { usage; exit 2; }; FROM="$2"; FROM_EXPLICIT=1; shift 2 ;;
        --tu=*) FROM="${1#--tu=}"; FROM_EXPLICIT=1; shift ;;
        --tu-ngay) [ $# -ge 2 ] || { usage; exit 2; }; TU_NGAY="$2"; shift 2 ;;
        --tu-ngay=*) TU_NGAY="${1#--tu-ngay=}"; shift ;;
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
if [ "$FROM_EXPLICIT" -eq 0 ]; then
    printf '%s' "$TU_NGAY" | grep -qE '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' || { echo "error: bad --tu-ngay date '$TU_NGAY'" >&2; exit 2; }
fi
RESOLVED_REFS=()
for ref in "${REFS[@]}"; do
    if git rev-parse --verify "$ref^{commit}" >/dev/null 2>&1; then
        RESOLVED_REFS+=("$ref")
    else
        echo "warning: unknown ref '$ref', skipped" >&2
    fi
done
[ "${#RESOLVED_REFS[@]}" -gt 0 ] || { echo "error: no ref resolves" >&2; exit 2; }

# Resolve <from>: the explicit --tu commit when given; otherwise the
# earliest commit dated on or after --tu-ngay across the resolved refs
# (the range <from>..<ref> then starts just after that commit, the same
# convention as the old fixed default).
if [ "$FROM_EXPLICIT" -eq 1 ]; then
    FROM_HASH="$(git rev-parse --verify "$FROM^{commit}" 2>/dev/null)" || { echo "error: unknown --tu commit '$FROM'" >&2; exit 2; }
else
    FROM_HASH=""
    FROM_TIME=""
    for ref in "${RESOLVED_REFS[@]}"; do
        cand="$(git rev-list --reverse --since="$TU_NGAY" "$ref" 2>/dev/null | head -n 1)"
        [ -n "$cand" ] || continue
        cand_time="$(git log -1 --format='%ct' "$cand" 2>/dev/null)"
        if [ -z "$FROM_HASH" ] || [ "$cand_time" -lt "$FROM_TIME" ]; then
            FROM_HASH="$cand"
            FROM_TIME="$cand_time"
        fi
    done
    [ -n "$FROM_HASH" ] || { echo "error: no commit on or after $TU_NGAY in refs" >&2; exit 2; }
    FROM="$FROM_HASH"
fi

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

# later_superseding_commit <version-commit> <file>: print the earliest
# later commit on an ancestry path from the version commit to the
# target that touches exactly the file (GS E840), or nothing when there
# is none. Candidates are non-merge commits whose subject has no
# standalone "goc"/"base" word and whose blob of the file is genuinely
# new: a blob equal to the version blob or to any older blob of the
# file (at or before the version commit) is a return to old content,
# not a new version. Commits that touch only other (app) files are
# never candidates because the log is filtered by the file path.
later_superseding_commit() {
    local version_commit="$1" file="$2"
    local list old_list c blob subject
    list="$TMP_DIR/later_commits.txt"
    old_list="$TMP_DIR/later_old_blobs.txt"
    git log --ancestry-path --no-merges --reverse --format='%H' "$version_commit..$TARGET_HASH" -- "$file" 2>/dev/null > "$list" || true
    : > "$old_list"
    git log --format='%H' "$version_commit" -- "$file" 2>/dev/null | while IFS= read -r c; do
        blob="$(git rev-parse -q --verify "$c:$file" 2>/dev/null)" || continue
        printf '%s\n' "$blob" >> "$old_list"
    done
    sort -u "$old_list" -o "$old_list"
    while IFS= read -r c; do
        [ -n "$c" ] || continue
        subject="$(git log -1 --format='%s' "$c" 2>/dev/null)"
        if printf '%s' "$subject" | grep -qiE '(^|[^a-z])(goc|base)([^a-z]|$)'; then
            continue
        fi
        blob="$(git rev-parse -q --verify "$c:$file" 2>/dev/null)" || continue
        if grep -qx "$blob" "$old_list"; then
            continue
        fi
        printf '%s\n' "$c"
        return 0
    done < "$list"
    return 1
}

# file_deleted_after <commit> <file>: success when a later commit on an
# ancestry path from <commit> to a resolved ref deletes <file>
# (git log --diff-filter=D).
file_deleted_after() {
    local ref found
    for ref in "${RESOLVED_REFS[@]}"; do
        found="$(git log --ancestry-path --diff-filter=D --format='%H' "$1..$ref" -- "$2" 2>/dev/null | head -n 1)"
        if [ -n "$found" ]; then
            return 0
        fi
    done
    return 1
}

# Enumerate versions: one distinct blob per (commit, file), oldest first.
VERSIONS_FILE="$TMP_DIR/versions.tsv"
: > "$VERSIONS_FILE"
declare -A SEEN_BLOB=()
for ref in "${RESOLVED_REFS[@]}"; do
    git log --full-history --no-merges --reverse --format='%H' "$FROM_HASH..$ref" 2>/dev/null > "$TMP_DIR/commits.txt" || true
    while IFS= read -r commit <&3; do
        [ -n "$commit" ] || continue
        subject="$(git log -1 --format='%s' "$commit" 2>/dev/null)"
        if printf '%s' "$subject" | grep -qiE '(^|[^a-z])(goc|base)([^a-z]|$)'; then
            continue
        fi
        git diff-tree --no-commit-id --name-only -r "$commit" 2>/dev/null > "$TMP_DIR/files.txt" || true
        while IFS= read -r file <&4; do
            case "$file" in
                Backend/tests/test_*.py) ;;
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
SUPERSEDED_LATER=0
HELD=0
DROPPED=0
ABSENT=0
ABSENT_HELD=0
ABSENT_UNHELD=0
ABSENT_DROPPED=0
ABSENT_DELETED=0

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
        elif file_deleted_after "$commit" "$file"; then
            V_STATUS[$idx]="absent-deleted"
            V_DETAIL[$idx]="$(git log -1 --format='%s' "$commit" 2>/dev/null)"
            ABSENT_DELETED=$((ABSENT_DELETED + 1))
            ABSENT_UNHELD=$((ABSENT_UNHELD + 1))
        else
            V_STATUS[$idx]="absent-dropped"
            V_DETAIL[$idx]="$(git log -1 --format='%s' "$commit" 2>/dev/null)"
            V_ERRORS[$idx]=1
            ABSENT_DROPPED=$((ABSENT_DROPPED + 1))
            ABSENT_UNHELD=$((ABSENT_UNHELD + 1))
            DROPPED=$((DROPPED + 1))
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
# non-cherry-pick version of the same file passed on the target,
# superseded-later when a later commit on the target ancestry touches
# exactly its file with a new blob (GS E840), held when its commit is
# in the hold file, and dropped otherwise.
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
    later_commit="$(later_superseding_commit "${V_COMMIT[$idx]}" "${V_FILE[$idx]}")"
    if [ -n "$later_commit" ]; then
        V_STATUS[$idx]="superseded-later"
        V_DETAIL[$idx]="by=$(git rev-parse --short "$later_commit")"
        SUPERSEDED_LATER=$((SUPERSEDED_LATER + 1))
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
        superseded-later) echo "SUPERSEDED_LATER $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        held) echo "HELD $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        dropped)
            echo "DROPPED $short ${V_FILE[$idx]} errors=${V_ERRORS[$idx]}"
            printf '%s\n' "${V_SAI[$idx]}" | sed 's/^/  /'
            ;;
        absent-dropped) echo "ABSENT-DROPPED $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        absent-deleted) echo "ABSENT-DELETED $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
        absent-held) echo "ABSENT-HELD $short ${V_FILE[$idx]} ${V_DETAIL[$idx]}" ;;
    esac
done

# Drop list for review: one line per dropped version, in the form
# "<short commit> | <commit subject, 60 chars> | <file> | RED or
# ABSENT | <error count>".
for idx in "${!V_BLOB[@]}"; do
    case "${V_STATUS[$idx]}" in
        dropped) drop_kind="RED" ;;
        absent-dropped) drop_kind="ABSENT" ;;
        *) continue ;;
    esac
    short="$(git rev-parse --short "${V_COMMIT[$idx]}")"
    subject="$(git log -1 --format='%s' "${V_COMMIT[$idx]}" 2>/dev/null | cut -c1-60)"
    echo "$short | $subject | ${V_FILE[$idx]} | $drop_kind | ${V_ERRORS[$idx]}"
done
TARGET_SHORT="$(git rev-parse --short "$TARGET_HASH")"
FROM_SHORT="$(git rev-parse --short "$FROM_HASH")"
echo "CONTENT_DROP_TESTS target=$TARGET_SHORT from=$FROM_SHORT versions=$VERSIONS pass=$PASS red=$RED superseded=$SUPERSEDED superseded_later=$SUPERSEDED_LATER held=$HELD DROPPED=$DROPPED absent_dropped=$ABSENT_DROPPED absent_deleted=$ABSENT_DELETED ABSENT=$ABSENT absent_held=$ABSENT_HELD absent_unheld=$ABSENT_UNHELD"
[ "$DROPPED" -gt 0 ] && exit 1
exit 0
