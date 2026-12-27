"""Disposable certificates exercise the normal verification path."""

import shutil
import socket
import ssl
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Thread

import pytest

from trishul.management_api.service import OfflineHTTPS, disposable_routes
from trishul.management_api.tls import contexts


def certificate(folder: Path, openssl: str, name: str, ip: str, *dates: str) -> tuple[Path, Path]:
    config = folder / f"{name}.cnf"
    config.write_text(
        "[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=extensions\n"
        "[dn]\nCN=DM3 test fixture\n[extensions]\n"
        f"subjectAltName=IP:{ip}\nbasicConstraints=critical,CA:TRUE\n"
        "keyUsage=critical,digitalSignature,keyCertSign\nextendedKeyUsage=serverAuth\n",
        encoding="ascii",
    )
    cert, key = folder / f"{name}.pem", folder / f"{name}.key"
    subprocess.run(
        [
            openssl,
            "req",
            "-new",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-config",
            str(config),
            "-out",
            str(cert),
            "-keyout",
            str(key),
            *dates,
        ],
        check=True,
        capture_output=True,
        timeout=20,
    )
    return cert, key


def test_actual_tls_and_strict_admission(tmp_path: Path) -> None:
    bundled = Path("C:/Program Files/Git/usr/bin/openssl.exe")
    openssl = shutil.which("openssl") or (str(bundled) if bundled.is_file() else None)
    assert openssl, "existing OpenSSL is required for disposable test certificates"
    valid, key = certificate(tmp_path, openssl, "valid", "127.0.0.1")
    foreign, wrong_key = certificate(tmp_path, openssl, "wrong", "127.0.0.2")
    with pytest.raises(ssl.SSLCertVerificationError):
        contexts(valid, key, foreign)
    with pytest.raises(ssl.SSLCertVerificationError):
        contexts(foreign, wrong_key, foreign)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    with disposable_routes({}, ()) as (routes, _):
        service = OfflineHTTPS(port, 18442, valid, key, valid, routes)
        with pytest.raises(OSError):
            OfflineHTTPS(port, 18442, valid, key, valid, routes)
        worker = Thread(target=service.run)
        worker.start()
        _, client = contexts(valid, key, valid)
        try:
            for host, extra, status in (
                (f"127.0.0.1:{port}", "", b"200"),
                ("foreign.invalid", "", b"400"),
                (f"127.0.0.1:{port}", "Origin: https://foreign.invalid\r\n", b"403"),
                (f"127.0.0.1:{port}", "Content-Length: 1\r\n", b"400"),
            ):
                with socket.create_connection(("127.0.0.1", port), timeout=3) as plain:
                    with client.wrap_socket(plain, server_hostname="127.0.0.1") as encrypted:
                        encrypted.sendall(
                            (
                                f"GET /management/v1/bootstrap HTTP/1.1\r\nHost: {host}\r\n{extra}\r\n"
                            ).encode("ascii")
                        )
                        response = encrypted.recv(4096)
                        assert response.startswith(b"HTTP/1.1 " + status)
                        assert b"Cache-Control: no-store" in response
        finally:
            service.stop()
            worker.join(5)
        assert not worker.is_alive()


@pytest.mark.parametrize("starts,ends", [(-3, -2), (2, 3)])
def test_tls_certificate_validity_window(tmp_path: Path, starts: int, ends: int) -> None:
    bundled = Path("C:/Program Files/Git/usr/bin/openssl.exe")
    openssl = shutil.which("openssl") or (str(bundled) if bundled.is_file() else None)
    assert openssl
    now = datetime.now(UTC)
    before = (now + timedelta(days=starts)).strftime("%Y%m%d%H%M%SZ")
    after = (now + timedelta(days=ends)).strftime("%Y%m%d%H%M%SZ")
    leaf, key = certificate(
        tmp_path, openssl, "time", "127.0.0.1", "-not_before", before, "-not_after", after
    )
    with pytest.raises(ssl.SSLCertVerificationError):
        contexts(leaf, key, leaf)
