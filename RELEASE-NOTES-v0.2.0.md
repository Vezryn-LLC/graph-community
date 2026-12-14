# Graph Community v0.2.0

These notes describe the v0.2.0 source. Consult the
[public releases](https://github.com/Vezryn-LLC/graph-community/releases)
for publication status and the exact tag, commit and assets. Earlier versions
retain their own notes and installation instructions.

## Changes since the v0.1.2 source

- Enrollment records GitHub repository identities. A legacy name, a moved
  repository or an unreadable identity requires
  [explicit reconciliation](QUICKSTART.md#verify-an-enrollment-or-upgrade-an-older-profile).
- The watcher checks local runtime and effective guidance identity. Use
  `graph version --json` to compare installed and running source. Local
  `status` and `report` distinguish recovery evidence from delivery.
- [Native profiles](docs/INFERENCE.md) can pin the provider, model and
  execution settings. Opt-in native checks can contact the provider.
  Existing installations must preserve their original selection and custody.
- The [engineering library](docs/LIBRARY.md) supports selective reading and
  private assignment packets. Review local replacements before restarting.
- The package now identifies its source version after payload verification.
  Native work requires a clean, pinned Git checkout. A verified archive is
  sufficient for the offline example.

## Upgrade deliberately

Stop new dispatch, drain and reconcile every existing owner. Keep the complete
private profile, journals, claims, source, worktrees and native settings.
Read the [upgrade sequence](QUICKSTART.md#preserve-work-across-upgrades)
and [profile instructions](docs/INFERENCE.md) **before** starting a newer
reader. A durable save can write v2 history that older readers refuse. Never
restore stale state over later work. Updates remain manual.

## Verify the assets or build an offline candidate

For a published release follow the [Quickstart](QUICKSTART.md). To reproduce
the local package without a download, start in a clean, reviewed checkout
with the independent Community history. On Linux or macOS run the following
commands one at a time, stopping on any error. Use a new sibling directory.

```sh
python3 -B ci/check.py
mkdir ../assets
python3 -B ci/archive.py ../assets/graph-community-v0.2.0.tar
cp MANIFEST.json ../assets/
cd ../assets
shasum -a 256 graph-community-v0.2.0.tar MANIFEST.json > SHA256SUMS
```

The builder checks a fresh extraction and prints archive and manifest digests.
Compare both with `SHA256SUMS`. Follow the Quickstart's local verification
steps with these files. Use the reviewed Git checkout for comparison in place
of a public tag during offline qualification. Record its exact commit, both
digests and the test environment privately. The archive contains the manifest.
The checksum list remains external so neither file needs its own digest.

The checks use synthetic fixtures and local processes. They cannot establish
publisher authenticity, release authority, native sign-in, trusted hook
delivery, worker execution or live upgrade safety. See [host evidence](PLATFORMS.md)
and [notice review](LICENSE-REVIEW.md). Verify downloads, the matching Git
commit and real host behavior separately.
