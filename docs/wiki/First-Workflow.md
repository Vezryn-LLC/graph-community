# Your first workflow
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

You can try the greeting locally without an account. For the optional live trial, use a private test repository you control with no production data or active assignment. This walkthrough illustrates the steps. Results depend on your host, permissions and task.

## 1. Start without side effects

Follow the [Quickstart's acquisition and local checks](https://github.com/Vezryn-LLC/graph-community/blob/main/QUICKSTART.md#acquire-source-and-make-a-fresh-runtime-copy) in a fresh preview directory. For an extracted archive, expect `Native Git context: missing`. For an offline trial, continue with the greeting below and stop before creating a repository or issue.

Before a live trial, use the [clean, pinned Git checkout](https://github.com/Vezryn-LLC/graph-community/blob/main/QUICKSTART.md#prepare-for-native-work) with a separate writable work area and private profile. Verify the release commit, manifest and `native_git_context` value of `clean`. An archive-only directory can fail before session creation. Authenticate your own GitHub and native Codex tools interactively and qualify trusted hooks on the intended host. Graph does not grant permissions or perform that sign-in for you.

## 2. Write one bounded issue

Follow the [Graph Community v0.2.0 first-issue exercise](https://github.com/Vezryn-LLC/graph-community/tree/main/examples/first-issue) in a separate copy. Run `python3 -B greet.py Ada` from the copied fixture. Expect `Hello, Ada!` and a passing default test. The `--uppercase` test deliberately fails because that option is the feature the issue requests.

For an optional real trial, commit the unchanged fixture to an authorized disposable private test repository and use its `ISSUE.md` as one bounded request. Do not enroll production repositories. Describe the expected behavior and finite validation; avoid a broad request such as “improve the whole product.”

Check existing issues, PRs and worker ownership first. An authorized maintainer marks the issue `status:ready` only after its dependencies and scope are actionable. [Enrollment and readiness](https://github.com/Vezryn-LLC/graph-community/wiki/Enrollment-and-Readiness) explains why opening an issue is not enough.

## 3. Enroll, inspect, then run deliberately

Use the [Quickstart's foreground trial](https://github.com/Vezryn-LLC/graph-community/blob/main/QUICKSTART.md#one-real-issue-only-after-native-hostaccount-authorization) on Linux. For other hosts, check the [platform instructions and limits](https://github.com/Vezryn-LLC/graph-community/blob/main/PLATFORMS.md). Check that the trial profile lists only your test repository, `queue --json` reports its identity as `verified` with the greeting as the sole candidate, and the effective library is correct. **`watch --once` is live.** It can launch a coordinator and workers that write to GitHub.

Do not start a second watcher to accelerate a trial. Keep the same source, profile and native-host configuration throughout.

## 4. Follow the actual GitHub record

A selected issue should acquire a timestamped claim and `status:in-progress`, tied to one worker and isolated source. The worker implements and validates the original request, then creates an ordinary PR or records a concrete blocker. Review the diff, checks and evidence through the project's normal workflow.

A PR waiting for disposition is distinct from accepted delivery. A merged source change may still have operational acceptance left. Use the issue's recorded outcome and remaining gates; do not infer success from a process exit or a green local check.

## 5. Stop and retain evidence

Use the [documented platform stop/drain procedure](https://github.com/Vezryn-LLC/graph-community/blob/main/PLATFORMS.md). Let surviving workers finish or preserve their resumable source and claims. Do not kill workers, delete state or remove a worktree just to make a restart look clean. [Troubleshooting and recovery](https://github.com/Vezryn-LLC/graph-community/wiki/Troubleshooting-and-Recovery) covers what to inspect when ownership is uncertain.
