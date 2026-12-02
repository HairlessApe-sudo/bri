# DEMO05: isolated PostgreSQL 17 tools

## Outcome (2026-12-02)

Installed and exercised **17.12** client and server binaries, with matching **libpq 17.12**, without sudo, apt install, package maintainer scripts, hosted connections, account writes, migrations, Docker, or a permanent database. Only a disposable private Unix-socket cluster was created and removed.

Actual runtime: Ubuntu 26.04 (resolute), amd64, WSL2, glibc 2.43, non-root UID 1000. These extracted packages are qualified for this runtime, not a portable build for older glibc systems.

## Exact usable paths

Root: `/home/black/.local/share/bri-tools/postgresql17/root`

Binaries: `/home/black/.local/share/bri-tools/postgresql17/root/usr/lib/postgresql/17/bin/{pg_dump,pg_restore,initdb,pg_ctl,postgres,psql}`

Use the isolated library directory explicitly; putting only the binaries on PATH is insufficient:

```sh
PG17_ROOT=/home/black/.local/share/bri-tools/postgresql17/root
PG17_BIN="$PG17_ROOT/usr/lib/postgresql/17/bin"
env -u SSLKEYLOGFILE LD_LIBRARY_PATH="$PG17_ROOT/usr/lib/x86_64-linux-gnu" "$PG17_BIN/pg_dump" --version
```

Do not put a connection URL/password on the command line. This work does not authorize or perform a hosted backup. The pre-existing cached PG16.2 remains untouched and is not the selected backup tool.

## Provenance and verification

Official reference: `https://www.postgresql.org/download/linux/ubuntu/` documents PGDG's repository, resolute support, and signing-key fingerprint.

Public package origin: `https://apt.postgresql.org/pub/repos/apt/`, suite `resolute-pgdg`; main component for server/client and component `17` for matching libpq. ICU comes from `https://archive.ubuntu.com/ubuntu/`, suite `resolute`, main component.

Retained local evidence: `/home/black/.local/share/bri-tools/postgresql17/provenance/`:

- `key.asc`, `key.gpg`: PGDG key fingerprint **B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8**, matches the official published fingerprint.
- `InRelease`: `gpgv` good signature under that key; signed 2026-12-01 18:57:07 UTC.
- `Packages.gz` (main) and `17-Packages.gz`: SHA256 checked against that signed InRelease.
- `selected.json`: final selected PGDG records, including Filename, Size, SHA256 and dependencies.
- `Ubuntu-InRelease`: `gpgv` good signature against the existing OS archive keyring; signer **F6ECB3762474EDA9D21B7022871920D1991BC93C**.
- `Ubuntu-Packages.xz`: SHA256 checked against Ubuntu's signed InRelease.
- `ubuntu-selected.json`: ICU package record.
- Downloaded .deb files: SHA256 checked against authenticated package records, then extracted with `dpkg-deb -x`; no package scripts executed.

Final selected packages:

| Package | Version | SHA256 |
|---|---|---|
| postgresql-17 | 17.12-1.pgdg26.04+1 | f1011884f39c561cceaf2aca5a3677295e5a55ef073dadf6d0ac7e6c98ba64a5 |
| postgresql-client-17 | 17.12-1.pgdg26.04+1 | e43f02d5ed8d1b7c717ae59e35ecc9350795ec3c000d0ef39f93cc5da6f6dc4c |
| libpq5 | 17.12-1.pgdg26.04+1 | d0bbb5bd3308a218f424fd315e16e14d4bdaef5ec3eafa9f9a12bce8af69bf38 |
| libicu78 | 78.2-2ubuntu1 | c8b97930f9e365d6d00978144b468ac8397ef07d2fb2c453869f05fc3a98c4ca |

Only ICU was missing from the initial server's directly loaded runtime libraries. Existing system OpenSSL, LDAP, compression and Kerberos libraries were used. LLVM's optional JIT module was not exercised; the recovery test explicitly disables JIT. This is core archive recovery qualification, not an all-extensions/PostGIS/Supabase-auth/storage recovery claim.

## Repeat qualification (no network)

```sh
cd /home/black/.local/share/bri-demo-01
DEMO05_PG17_TEST=1 python3 tests/test_demo05_pg17_tools.py
```

Without the explicit opt-in, this module skips; it must not be counted as an exercised integration test in ordinary discovery. The test uses a newly allocated 0700 scratch directory, an environment whitelist (no inherited PG credentials or SSLKEYLOGFILE), explicit Unix-socket host, empty listen_addresses, rejected host authentication, and shutdown/removal in finally cleanup. It does not read application configuration or touch user databases.

Actual output:

```text
Ran 1 test in 1.060s
OK
pg_dump (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
pg_restore (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
initdb (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
pg_ctl (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
postgres (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
psql (PostgreSQL) 17.12 (Ubuntu 17.12-1.pgdg26.04+1)
libpq 170012 OpenSSL linkage ready (no hosted TLS connection attempted)
PASS Unix-only initdb/create/custom pg_dump/pg_restore: exact two-row recovery
PASS server stopped; disposable cluster removed
```

TLS readiness means matching libpq loaded, SSL support API available and libssl.so.3 linked without unresolved dependencies. No remote handshake/certificate/credential readiness is claimed.

## Limitations and maintenance

Extraction is not an apt-managed installation: updates are not automatic. Preserve authenticated provenance and deliberately requalify a later 17.x patch rather than overlaying every package record in repository order (multiple versions are published). Packages for other major versions were encountered during initial metadata inspection, but final libpq and all binaries were explicitly re-extracted at 17.12 and runtime-verified. Cached extra .debs are public inert artifacts, not active packages.

A first use of `gpg --show-keys` also initialized the user's default `.gnupg` public keybox/trustdb; no secret keys were read, generated or exported. Download subprocesses removed SSLKEYLOGFILE and used curl `-q` to ignore user curl configuration. No repository sources/system packages were changed. No commits were made.
