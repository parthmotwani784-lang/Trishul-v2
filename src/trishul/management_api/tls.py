"""Verified TLS assets for the explicit loopback origin."""

import ssl
from pathlib import Path


def contexts(cert: Path, key: Path, ca: Path) -> tuple[ssl.SSLContext, ssl.SSLContext]:
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.minimum_version = ssl.TLSVersion.TLSv1_2
    server.set_alpn_protocols(["http/1.1"])
    server.load_cert_chain(cert, key)
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.minimum_version = ssl.TLSVersion.TLSv1_2
    client.hostname_checks_common_name = False
    client.load_verify_locations(cafile=ca)
    client.set_alpn_protocols(["http/1.1"])
    verify_assets(server, client)
    return server, client


def verify_assets(server: ssl.SSLContext, client: ssl.SSLContext) -> None:
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    client_in, client_out = ssl.MemoryBIO(), ssl.MemoryBIO()
    left = server.wrap_bio(incoming, outgoing, server_side=True)
    right = client.wrap_bio(client_in, client_out, server_hostname="127.0.0.1")
    done: set[ssl.SSLObject] = set()
    for _ in range(24):
        for endpoint in (right, left):
            if endpoint in done:
                continue
            try:
                endpoint.do_handshake()
                done.add(endpoint)
            except ssl.SSLWantReadError:
                pass
        incoming.write(client_out.read())
        client_in.write(outgoing.read())
        if len(done) == 2:
            return
    raise ssl.SSLError("local certificate verification did not complete")
