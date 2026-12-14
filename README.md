# Graph Community v0.2.0
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

Graph Community is the canonical Apache-2.0 Graph engine. It watches the GitHub repositories you enroll for open issues marked
`status:ready`. A native Codex coordinator checks ownership and prerequisites,
claims an issue and gives a worker an isolated checkout. Review the resulting
pull request, tests and remaining work in GitHub.

**[Get started](QUICKSTART.md)** · [v0.2.0 notes](RELEASE-NOTES-v0.2.0.md) ·
[Public releases](https://github.com/Vezryn-LLC/graph-community/releases) ·
[Platform limits](PLATFORMS.md) · [Architecture](ARCHITECTURE.md)

## Try it without an account

Use Python 3.11+ and Git. From the root of a
[verified package](QUICKSTART.md#acquire-source-and-make-a-fresh-runtime-copy),
run these local checks on Linux or macOS. Use `python.exe` on native Windows.

```sh
python3 -B ci/check.py
python3 -B graph_update.py version
python3 -B examples/first-issue/greet.py Ada
```

Look for `"local_check": "PASS"`, source version `0.2.0` and `Hello, Ada!`.
The [first issue](examples/first-issue/README.md) gives you a failing test
and a request to add uppercase greetings in a disposable copy. No sign-in,
model call, service installation or GitHub write is needed.

## Run one real issue

1. Follow the [native setup](QUICKSTART.md#prepare-for-native-work). Use a
   clean Git checkout pinned to the confirmed release commit. An extracted tar
   can pass local checks and still be rejected by the native client.
2. Keep the runtime unchanged. Choose a private profile and a separate
   durable work area that your native sandbox permits. Qualify your own
   GitHub CLI, Codex account, project trust, hooks and worker capacity.
3. [Try the greeting issue in a private test repository](QUICKSTART.md#one-real-issue-only-after-native-hostaccount-authorization).
   Check the repository identity and queue before starting. **`watch --once`
   can launch workers and change GitHub.** Enrollment limits discovery.
   Your tools, repository rules and operator authorization govern actions.
4. Compare the claim and PR with the original request. Check both greeting
   tests and the actual merge or blocker. Use [status and report](QUICKSTART.md#inspect-local-activity)
   for private local evidence. Preserve uncertain work through
   [recovery or upgrade](QUICKSTART.md#preserve-work-across-upgrades).

Graph runs locally without a hosted control plane or graphical client. It
includes no accounts, permissions or model entitlement. Protect private
configuration, worktrees and journals. Review what your authenticated tools
send to GitHub and the selected provider.

## Choose a host

Linux supports foreground execution and optional systemd user control.
macOS arm64 has a user LaunchAgent. Native Windows 11 x64 has an experimental
manual runner. Earlier host trials have [specific limits](PLATFORMS.md).
Verify the exact runtime, client and trusted hooks on your host before unattended
work. Automatic updates are unavailable.

## Learn and contribute

- [Wiki](https://github.com/Vezryn-LLC/graph-community/wiki) and
  [reviewed tutorial source](docs/wiki/Home.md)
- [Engineering library](docs/LIBRARY.md), [native profiles](docs/INFERENCE.md)
  and [assignment instructions](AGENTS.md)
- [Contributing](CONTRIBUTING.md), [security reporting](SECURITY.md),
  [smoke checks](SMOKE-MATRIX.md) and [independent history](IMPORT.md)
- [Apache-2.0 license](LICENSE), [notice review](LICENSE-REVIEW.md)
  and [guidance inventory](docs/GUIDANCE-REVIEW.md)
- Earlier notes for [v0.1.2](RELEASE-NOTES-v0.1.2.md),
  [v0.1.1](RELEASE-NOTES-v0.1.1.md) and [v0.1.0](RELEASE-NOTES-v0.1.0.md)

The version names this source. Confirm publication, tag and files at the
[public repository](https://github.com/Vezryn-LLC/graph-community/releases).
Local checks establish consistency only. They cannot authenticate the publisher
or clear rights for redistribution.
