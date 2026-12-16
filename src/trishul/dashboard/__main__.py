"""Opt-in local synthetic viewer: python -m trishul.dashboard."""

from __future__ import annotations

import argparse
from os import getenv

from .service import ALL_SCOPES, DashboardService, Principal
from .synthetic import SyntheticSource
from .web import CredentialStore, make_server


def main() -> None:
    parser = argparse.ArgumentParser(description="TRISHUL read-only synthetic dashboard")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    token = getenv("TRISHUL_DASHBOARD_TOKEN", "")
    if len(token) < 16:
        parser.error("set an external TRISHUL_DASHBOARD_TOKEN of at least 16 characters")
    principal = Principal("local-reviewer", ALL_SCOPES, frozenset({"*"}))
    server = make_server(
        DashboardService(SyntheticSource()),
        CredentialStore({principal.name: (token, principal)}),
        port=args.port,
    )
    print(f"Synthetic read-only dashboard on http://127.0.0.1:{server.server_port}/")
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
