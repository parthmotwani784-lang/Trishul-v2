"""Real offline TLS handshake over a local socketpair, through pinned connect.

Uses the already installed Git OpenSSL only to generate disposable synthetic
certificate fixtures. Nothing is installed or fetched, and keys never enter
reports or the review archive. Hosts without that fixture tool report a skip.
"""

import shutil
import socket
import ssl
import subprocess
import threading
from pathlib import Path

import pytest

from trishul.notification_system.providers.webhook import _ResolvedDestination


@pytest.fixture
def certificate(tmp_path):
    executable = shutil.which("openssl")
    bundled = Path("C:/Program Files/Git/usr/bin/openssl.exe")
    if executable is None and bundled.is_file():
        executable = str(bundled)
    if executable is None:
        pytest.skip("preexisting OpenSSL fixture generator unavailable; no installation authorized")
    key, cert = tmp_path / "synthetic-key.pem", tmp_path / "synthetic-cert.pem"
    version = subprocess.check_output([executable, "version"], text=True).strip()
    result = subprocess.run(
        [
            executable,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=alerts.example.test",
            "-addext",
            "subjectAltName=DNS:alerts.example.test",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        capture_output=True,
        timeout=10,
    )
    assert result.returncode == 0, "synthetic TLS fixture generation failed"
    print(f"Fixture generator: {executable}; {version}")
    return key, cert


@pytest.mark.parametrize("host", ["alerts.example.test", "wrong.example.test"])
def test_native_pinned_tls_verifies_real_certificate_hostname(monkeypatch, certificate, host):
    key, cert = certificate
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    observed = []
    context.set_servername_callback(lambda sock, name, ctx: observed.append(name))
    raw_client, raw_server = socket.socketpair()
    errors = []

    def server():
        try:
            with context.wrap_socket(raw_server, server_side=True):
                pass
        except ssl.SSLError:
            pass  # Expected when the verified client rejects the certificate.
        except Exception as error:
            errors.append(type(error).__name__)
        finally:
            raw_server.close()

    thread = threading.Thread(target=server, daemon=True)
    thread.start()
    original_context = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda: original_context(cafile=cert))
    connections = []

    def connect(address, timeout):
        connections.append(address)
        return raw_client

    monkeypatch.setattr(socket, "create_connection", connect)
    destination = _ResolvedDestination(host, 443, "/hook", "1.1.1.1")
    try:
        if host == "alerts.example.test":
            connection = destination.connect(2)
            connection.close()
        else:
            with pytest.raises(ssl.SSLCertVerificationError):
                destination.connect(2)
        assert connections == [("1.1.1.1", 443)]
        assert observed == [host]
        assert not errors
    finally:
        raw_client.close()
        thread.join(3)
        assert not thread.is_alive()
