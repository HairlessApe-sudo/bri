"""Read-only HTTP contract qualification with injected disposable storage.

No network provider, hosted database, migration, source bytes or grant writes.
"""
from datetime import datetime, timezone
import unittest
from typing import Any, cast

from fastapi.testclient import TestClient
from bri.api.app import ApiSettings, create_app
from test_api import FakeDatabase, FakeKnowledgeConnection, FakeReadConnection


class JourneyConnection(FakeKnowledgeConnection):
    def execute(self, query, params=()):
        if any(table in query for table in ("FROM bri.tenants WHERE", "FROM bri.org_nodes WHERE", "FROM bri.org_relationships WHERE")):
            return FakeReadConnection().execute(query, params)
        return super().execute(query, params)


class Demo03ProtectedKnowledgeJourney(unittest.TestCase):
    def setUp(self):
        self.connection = JourneyConnection()
        tenant = "tenant-synth-noordlicht"
        extraction = "extract-synth-noordlicht-retention-v1"
        source = self.connection.sources[(tenant, extraction)]
        row = ("read-journey", tenant, source[0], "fixture-author", datetime.now(timezone.utc),
               source[1], source[2], source[3], source[4], source[5], source[6], source[7], source[8], source[9], source[10])
        self.connection.proposals[(tenant, "read-journey")] = row
        self.connection.validated.add((tenant, "read-journey"))
        self.client = TestClient(create_app(
            settings=ApiSettings(environment="development", dev_auth_enabled=True),
            database=cast(Any, FakeDatabase(connection=self.connection))), client=("127.0.0.1", 51000))
        self.identity = {"X-Dev-Identity": "user-noordlicht-workspace-reader"}

    def get(self, path):
        return self.client.get(path, headers=self.identity)

    def test_exact_nodes_search_detail_and_provenance_match_without_source_bytes(self):
        structure = self.get("/v1/organizations/structure")
        self.assertEqual(structure.status_code, 200)
        nodes = {node["node_id"] for node in structure.json()["nodes"]}
        search = self.get("/v1/knowledge/search?q=employee%20files")
        self.assertEqual(search.status_code, 200)
        self.assertEqual(search.json()["status"], "supported")
        citation, = search.json()["citations"]
        record = self.get(f'/v1/knowledge/{citation["record_id"]}')
        source = self.get(f'/v1/sources/{citation["record_id"]}')
        self.assertEqual((record.status_code, source.status_code), (200, 200))
        self.assertIn(record.json()["scope_id"], nodes)
        for field in ("source_id", "source_version_id", "source_version", "extraction_id", "content_sha256", "source_location"):
            self.assertEqual(citation[field], record.json()[field])
            self.assertEqual(citation[field], source.json()[field])
        self.assertNotIn("content", source.json())
        self.assertFalse({"download_url", "object_key", "storage_path", "bytes"} & source.json().keys())
        self.assertEqual(source.headers["cache-control"], "private, no-store")
        self.assertEqual(self.get("/v1/knowledge/proposals").status_code, 403)

    def test_current_version_access_is_rechecked_at_every_follow_through(self):
        self.assertEqual(self.get("/v1/knowledge/search?q=employee%20files").json()["status"], "supported")
        self.connection.readable_versions.clear()
        self.assertEqual(self.get("/v1/knowledge/read-journey").status_code, 404)
        self.assertEqual(self.get("/v1/sources/read-journey").status_code, 404)
        self.assertEqual(self.get("/v1/knowledge/search?q=employee%20files").json(),
                         {"status": "insufficient", "answer": None, "citations": []})


if __name__ == "__main__":
    unittest.main()
