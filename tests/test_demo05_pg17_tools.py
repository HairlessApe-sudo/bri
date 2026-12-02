"""Opt-in, socket-only PG17 archive qualification; never reads application env."""
import ctypes
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.environ.get("DEMO05_PG17_TEST") == "1", "private PG17 qualification is opt-in")
class Pg17ToolsTests(unittest.TestCase):
    def test_versions_tls_and_private_archive_roundtrip(self):
        root = Path.home() / ".local/share/bri-tools/postgresql17/root"
        bins = root / "usr/lib/postgresql/17/bin"
        libs = root / "usr/lib/x86_64-linux-gnu"
        env = {"PATH": "/usr/bin:/bin", "HOME": str(Path.home()),
               "LANG": "C.UTF-8", "LD_LIBRARY_PATH": str(libs)}

        def run(tool, *args):
            result = subprocess.run([str(bins / tool), *map(str, args)],
                                    env=env, text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout.strip()

        for tool in ("pg_dump", "pg_restore", "initdb", "pg_ctl", "postgres", "psql"):
            version = run(tool, "--version")
            match = re.search(r"\) (17)\.(\d+)", version)
            self.assertIsNotNone(match, version)
            assert match is not None
            self.assertGreaterEqual(int(match.group(2)), 11)
            print(version)
        pq = ctypes.CDLL(str(libs / "libpq.so.5"))
        pq.PQlibVersion.restype = ctypes.c_int
        self.assertGreaterEqual(pq.PQlibVersion(), 170011)
        pq.PQsslAttributeNames.restype = ctypes.POINTER(ctypes.c_char_p)
        self.assertTrue(pq.PQsslAttributeNames(None))
        dependencies = subprocess.run(["ldd", str(libs / "libpq.so.5")],
                                      env=env, text=True, capture_output=True, check=True).stdout
        self.assertIn("libssl.so.3 =>", dependencies)
        self.assertNotIn("not found", dependencies)
        print("libpq", pq.PQlibVersion(), "OpenSSL linkage ready (no hosted TLS connection attempted)")
        scratch = Path.home() / ".hermes/cache/scratch"
        with tempfile.TemporaryDirectory(prefix="demo05-pg17-", dir=scratch) as name:
            work = Path(name)
            work.chmod(0o700)
            data, sock = work / "data", work / "socket"
            sock.mkdir(mode=0o700)
            run("initdb", "-D", data, "--no-locale", "--encoding=UTF8", "--auth-local=trust", "--auth-host=reject")
            started = False
            try:
                run("pg_ctl", "-D", data, "-l", work / "server.log", "-o",
                    f"-c listen_addresses='' -c unix_socket_directories='{sock}' -c unix_socket_permissions=0700 -c jit=off", "-w", "start")
                started = True
                def sql(database, statement):
                    return run("psql", "-X", "-h", sock, "-d", database, "-v", "ON_ERROR_STOP=1", "-Atc", statement)
                self.assertEqual(sql("postgres", "show listen_addresses"), "")
                self.assertEqual(sql("postgres", "show server_version_num"), "170012")
                sql("postgres", "CREATE DATABASE archive_source")
                sql("postgres", "CREATE DATABASE archive_restored")
                sql("archive_source", "CREATE TABLE proof(id integer PRIMARY KEY, payload text NOT NULL); INSERT INTO proof VALUES(1,'private pg17 recovery'),(2,'archive verified')")
                archive = work / "proof.dump"
                run("pg_dump", "-h", sock, "-d", "archive_source", "-Fc", "-f", archive)
                run("pg_restore", "--list", archive)
                run("pg_restore", "--exit-on-error", "--no-owner", "--no-privileges", "-h", sock, "-d", "archive_restored", archive)
                expected = "1|private pg17 recovery\n2|archive verified"
                self.assertEqual(sql("archive_restored", "SELECT * FROM proof ORDER BY id"), expected)
                print("PASS Unix-only initdb/create/custom pg_dump/pg_restore: exact two-row recovery")
            finally:
                if started:
                    run("pg_ctl", "-D", data, "-m", "immediate", "-w", "stop")
                    status = subprocess.run([str(bins / "pg_ctl"), "-D", str(data), "status"], env=env, capture_output=True)
                    self.assertEqual(status.returncode, 3)
                    print("PASS server stopped; disposable cluster removed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
