#!/bin/bash

set -euo pipefail

BIN_DIR=$(cd "$(dirname "$0")/../skills/shared/ci-fix-loop/scripts" && pwd)
TEST_DIR=$(mktemp -d "${TMPDIR:-/tmp}/gh-ci-result-test.XXXXXX")
# Invoked by the EXIT trap.
# shellcheck disable=SC2329
cleanup() {
    rm -rf -- "$TEST_DIR"
}
trap cleanup EXIT

mkdir -p "$TEST_DIR/bin"
cat > "$TEST_DIR/bin/gh" <<'EOF'
#!/bin/bash
set -euo pipefail

if [ "$1 $2" = "pr view" ]; then
    if [ -n "${FAKE_GH_PR_VIEW_ERROR:-}" ]; then
        echo "$FAKE_GH_PR_VIEW_ERROR" >&2
        exit 1
    fi
    if [[ "$*" == *"--json mergeable"* ]]; then
        echo "${FAKE_GH_MERGEABLE:-MERGEABLE}"
        exit 0
    fi
    echo '{"headRefOid":"abc123"}'
    exit 0
fi

if [ "$1 $2" = "run list" ]; then
    if [ "${FAKE_GH_NO_RUNS:-0}" = "1" ]; then
        echo '[]'
        exit 0
    fi
    if [ -n "${FAKE_GH_RUN_LIST_JSON:-}" ]; then
        echo "$FAKE_GH_RUN_LIST_JSON"
        exit 0
    fi
    # Scripted responses, one line per call: in_progress | error | success
    if [ -n "${FAKE_GH_RUN_LIST_SCRIPT:-}" ]; then
        step=$(head -n 1 "$FAKE_GH_RUN_LIST_SCRIPT")
        [ "$(wc -l < "$FAKE_GH_RUN_LIST_SCRIPT")" -gt 1 ] && sed -i '' 1d "$FAKE_GH_RUN_LIST_SCRIPT"
        case "$step" in
            in_progress) echo '[{"databaseId":123456,"status":"in_progress","conclusion":""}]' ;;
            error) echo "HTTP 502: Bad Gateway" >&2; exit 1 ;;
            success) echo '[{"databaseId":123456,"status":"completed","conclusion":"success"}]' ;;
            failure) echo '[{"databaseId":123456,"status":"completed","conclusion":"failure"}]' ;;
        esac
        exit 0
    fi
    echo '[{"databaseId":123456,"status":"completed","conclusion":"failure"}]'
    exit 0
fi

if [ "$1 $2" = "run view" ]; then
    # Unfinished job count, one line per call (default: all finished)
    if [[ "$*" == *"--json jobs -q"* ]]; then
        if [ -n "${FAKE_GH_JOBS_SCRIPT:-}" ]; then
            head -n 1 "$FAKE_GH_JOBS_SCRIPT"
            [ "$(wc -l < "$FAKE_GH_JOBS_SCRIPT")" -gt 1 ] && sed -i '' 1d "$FAKE_GH_JOBS_SCRIPT"
        else
            echo 0
        fi
        exit 0
    fi
    for arg in "$@"; do
        if [ "$arg" = "--log-failed" ]; then
            if [ -z "${XDG_CACHE_HOME:-}" ]; then
                echo "cache directory was not set" >&2
                exit 1
            fi
            touch "$XDG_CACHE_HOME/fake-cache-entry"
            if [ -n "${FAKE_GH_CACHE_RECORD:-}" ]; then
                echo "$XDG_CACHE_HOME" > "$FAKE_GH_CACHE_RECORD"
            fi
            if [ "${FAKE_GH_LOG_FAIL:-0}" = "1" ]; then
                echo "simulated log download failure" >&2
                exit 1
            fi
            echo 'frontend Test failure detail'
            exit 0
        fi
    done
    if [ "${FAKE_GH_NO_FAILED_JOB:-0}" = "1" ]; then
        echo '{"name":"CI","displayTitle":"test","url":"https://example.test/run","conclusion":"failure","headBranch":"test","headSha":"abc123","jobs":[{"databaseId":98,"name":"changes","conclusion":"success"}]}'
        exit 0
    fi
    echo '{"name":"CI","displayTitle":"test","url":"https://example.test/run","conclusion":"failure","headBranch":"test","headSha":"abc123","jobs":[{"databaseId":99,"name":"frontend","conclusion":"failure"}]}'
    exit 0
fi

echo "unexpected gh invocation: $*" >&2
exit 1
EOF
chmod +x "$TEST_DIR/bin/gh"

run_tool() {
    local report_file="$1"
    local output_file="$2"
    shift 2
    if PATH="$TEST_DIR/bin:$PATH" "$@" "$BIN_DIR/gh-ci-result" \
        --interval 0 --report-file "$report_file" 535 > "$output_file" 2>&1; then
        echo "expected gh-ci-result to report a CI failure" >&2
        exit 1
    fi
    grep -F "CI_STATUS=failure" "$output_file" >/dev/null
}

report_file="$TEST_DIR/report.log"
output_file="$TEST_DIR/output.log"
cache_record="$TEST_DIR/cache-path"
run_tool "$report_file" "$output_file" env FAKE_GH_CACHE_RECORD="$cache_record"
grep -F "frontend Test failure detail" "$report_file" >/dev/null
cache_dir=$(cat "$cache_record")
if [ -e "$cache_dir" ]; then
    echo "expected temporary gh cache to be removed" >&2
    exit 1
fi

failed_report_file="$TEST_DIR/failed-report.log"
failed_output_file="$TEST_DIR/failed-output.log"
run_tool "$failed_report_file" "$failed_output_file" env FAKE_GH_LOG_FAIL=1
grep -F "simulated log download failure" "$failed_report_file" >/dev/null
grep -F "Error: failed to fetch logs for job 99." "$failed_report_file" >/dev/null

stdout_output_file="$TEST_DIR/stdout-output.log"
if PATH="$TEST_DIR/bin:$PATH" FAKE_GH_LOG_FAIL=1 "$BIN_DIR/gh-ci-result" \
    --interval 0 535 > "$stdout_output_file" 2>&1; then
    echo "expected gh-ci-result to report a CI failure" >&2
    exit 1
fi
grep -F "simulated log download failure" "$stdout_output_file" >/dev/null
grep -F "Error: failed to fetch logs for job 99." "$stdout_output_file" >/dev/null

## Zero registered runs must not be reported as success
no_runs_output_file="$TEST_DIR/no-runs-output.log"
set +e
PATH="$TEST_DIR/bin:$PATH" FAKE_GH_NO_RUNS=1 GH_CI_NO_RUNS_GRACE=0 "$BIN_DIR/gh-ci-result" \
    --interval 0 535 > "$no_runs_output_file" 2>&1
no_runs_exit=$?
set -e
if [ "$no_runs_exit" -ne 2 ]; then
    echo "expected exit 2 when no runs are registered, got $no_runs_exit" >&2
    exit 1
fi
grep -F "CI_STATUS=no_runs" "$no_runs_output_file" >/dev/null

## A PR with merge conflicts gets no runs: report the conflict as the reason
conflict_output_file="$TEST_DIR/conflict-output.log"
set +e
PATH="$TEST_DIR/bin:$PATH" FAKE_GH_NO_RUNS=1 FAKE_GH_MERGEABLE=CONFLICTING GH_CI_NO_RUNS_GRACE=5 \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$conflict_output_file" 2>&1
conflict_exit=$?
set -e
if [ "$conflict_exit" -ne 2 ]; then
    echo "expected exit 2 for a conflicting PR, got $conflict_exit" >&2
    exit 1
fi
grep -F "CI_FAILURE_SUMMARY=PR #535 has merge conflicts" "$conflict_output_file" >/dev/null

## A transient gh failure while polling must not be reported as no_runs
flaky_script="$TEST_DIR/flaky-run-list"
printf '%s\n' in_progress error success > "$flaky_script"
flaky_output_file="$TEST_DIR/flaky-output.log"
if ! PATH="$TEST_DIR/bin:$PATH" FAKE_GH_RUN_LIST_SCRIPT="$flaky_script" GH_CI_NO_RUNS_GRACE=0 \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$flaky_output_file" 2>&1; then
    cat "$flaky_output_file" >&2
    echo "expected success after a transient gh failure" >&2
    exit 1
fi
grep -F "CI_STATUS=success" "$flaky_output_file" >/dev/null

## Persistent gh failures surface as an error, not as no_runs
broken_script="$TEST_DIR/broken-run-list"
echo error > "$broken_script"
broken_output_file="$TEST_DIR/broken-output.log"
set +e
PATH="$TEST_DIR/bin:$PATH" FAKE_GH_RUN_LIST_SCRIPT="$broken_script" GH_CI_FAILURE_GRACE=0 \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$broken_output_file" 2>&1
broken_exit=$?
set -e
if [ "$broken_exit" -ne 3 ]; then
    cat "$broken_output_file" >&2
    echo "expected exit 3 when gh keeps failing, got $broken_exit" >&2
    exit 1
fi
grep -F "CI_STATUS=error" "$broken_output_file" >/dev/null
grep -F "HTTP 502" "$broken_output_file" >/dev/null

## A failed run must not turn into success when a later gh call fails
late_error_script="$TEST_DIR/late-error-run-list"
printf '%s\n' failure error > "$late_error_script"
late_error_output_file="$TEST_DIR/late-error-output.log"
set +e
PATH="$TEST_DIR/bin:$PATH" FAKE_GH_RUN_LIST_SCRIPT="$late_error_script" \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$late_error_output_file" 2>&1
late_error_exit=$?
set -e
if [ "$late_error_exit" -ne 1 ]; then
    cat "$late_error_output_file" >&2
    echo "expected CI failure, got exit $late_error_exit" >&2
    exit 1
fi
grep -F "CI_STATUS=failure" "$late_error_output_file" >/dev/null

## A failed run with no failed job says so and points at rerun
no_job_output_file="$TEST_DIR/no-job-output.log"
run_tool "$TEST_DIR/no-job-report.log" "$no_job_output_file" env FAKE_GH_NO_FAILED_JOB=1
grep -F "NO_FAILED_JOB" "$no_job_output_file" >/dev/null
grep -F "gh run rerun 123456" "$no_job_output_file" >/dev/null

## A cancelled run verified nothing and is not success
cancelled_output_file="$TEST_DIR/cancelled-output.log"
run_tool "$TEST_DIR/cancelled-report.log" "$cancelled_output_file" \
    env FAKE_GH_RUN_LIST_JSON='[{"databaseId":123456,"status":"completed","conclusion":"cancelled","workflowName":"CI","event":"pull_request","createdAt":"2026-10-19T15:00:00Z"}]'

## A run cancelled because a later run of the same workflow replaced it is not a failure
replaced_output_file="$TEST_DIR/replaced-output.log"
if ! PATH="$TEST_DIR/bin:$PATH" \
    FAKE_GH_RUN_LIST_JSON='[{"databaseId":2,"status":"completed","conclusion":"success","workflowName":"CI","event":"pull_request","createdAt":"2026-10-19T15:05:00Z"},{"databaseId":1,"status":"completed","conclusion":"cancelled","workflowName":"CI","event":"pull_request","createdAt":"2026-10-19T15:00:00Z"}]' \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$replaced_output_file" 2>&1; then
    cat "$replaced_output_file" >&2
    echo "expected success when the cancelled run was replaced by a later one" >&2
    exit 1
fi
grep -F "CI_STATUS=success" "$replaced_output_file" >/dev/null

## A run reported completed while its rerun jobs are still queued is not finished
rerun_jobs_script="$TEST_DIR/rerun-jobs"
printf '%s\n' 2 0 > "$rerun_jobs_script"
rerun_output_file="$TEST_DIR/rerun-output.log"
if ! PATH="$TEST_DIR/bin:$PATH" FAKE_GH_JOBS_SCRIPT="$rerun_jobs_script" \
    FAKE_GH_RUN_LIST_JSON='[{"databaseId":123456,"status":"completed","conclusion":"success","workflowName":"CI","event":"pull_request","createdAt":"2026-10-19T15:00:00Z"}]' \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$rerun_output_file" 2>&1; then
    cat "$rerun_output_file" >&2
    echo "expected success once the rerun jobs finished" >&2
    exit 1
fi
grep -F "some jobs are still running" "$rerun_output_file" >/dev/null
grep -F "CI_STATUS=success" "$rerun_output_file" >/dev/null

## Several targets in one call are rejected instead of checking only the first
if PATH="$TEST_DIR/bin:$PATH" "$BIN_DIR/gh-ci-result" --interval 0 535 536 \
    > "$TEST_DIR/multi-output.log" 2>&1; then
    echo "expected gh-ci-result to reject several targets" >&2
    exit 1
fi
grep -F "one target per call" "$TEST_DIR/multi-output.log" >/dev/null

## When the PR cannot be resolved, gh's reason is shown (e.g. the cwd is not a repo)
if PATH="$TEST_DIR/bin:$PATH" FAKE_GH_PR_VIEW_ERROR="fatal: not a git repository" \
    "$BIN_DIR/gh-ci-result" --interval 0 535 > "$TEST_DIR/pr-error-output.log" 2>&1; then
    echo "expected gh-ci-result to fail when the PR cannot be resolved" >&2
    exit 1
fi
grep -F "could not get HEAD commit for PR 535: fatal: not a git repository" "$TEST_DIR/pr-error-output.log" >/dev/null

echo "gh-ci-result tests passed"
