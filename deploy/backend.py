"""Persistent hosted entrypoint; share the pre-import hosted guard."""
import os
from urllib.parse import parse_qs, urlsplit

# Validate transport before the adapter imports application/environment code.
if os.environ.get("DATABASE_URL"):
    try:
        modes = parse_qs(urlsplit(os.environ["DATABASE_URL"]).query, keep_blank_values=True).get("sslmode", [])
    except ValueError:
        modes = []
    if modes != ["verify-full"]:
        raise RuntimeError("hosted DATABASE_URL requires sslmode=verify-full")

from api.index import app
from bri.api.server import resolve_server_bind
import uvicorn


def main() -> None:
    host, port = resolve_server_bind(os.environ)
    uvicorn.run(app, host=host, port=port, workers=1, access_log=False,
                proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
