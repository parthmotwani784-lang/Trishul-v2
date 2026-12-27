"""Importable offline worker operations: synthetic effects only."""

import io
import json
import os
import socket
import ssl
import sys
import time
from pathlib import Path
from unittest.mock import patch


def operation(payload, accepted):
    mode = payload.get("mode", "success")
    if mode == "accepted_cleanup":
        accepted({"status": 200})
    if mode == "invalid_binding":
        os._exit(3)
    if mode == "stale_identity":
        sys.__stdout__.buffer.write(
            b'{"binding":{},"event":"accepted","evidence":{"status":200}}\n'
        )
        sys.__stdout__.buffer.flush()
        while True:
            time.sleep(0.02)
    if mode in {"blocked", "accepted_cleanup"}:
        while True:
            time.sleep(0.02)
    return {"outcome": "success", "evidence": {"status": 200}}


def synthetic_provider(payload, accepted):
    """Run actual providers/native HTTP with synthetic sockets inside the child."""
    from trishul.notification_system.providers.external import run_provider

    from .test_nd_v_counterexamples import Wire

    wire = Wire()
    if payload["provider"] == "email":

        class SmtpStream(io.BytesIO):
            def close(self):
                pass

        replies = SmtpStream(
            b"220 synthetic SMTP\r\n250-synthetic\r\n250 STARTTLS\r\n220 TLS ready\r\n250 synthetic\r\n250 sender\r\n250 recipient\r\n354 data\r\n250 accepted\r\n221 bye\r\n"
        )
        wire.makefile = lambda *args, **kwargs: replies
    wire.body = json.dumps(
        {"ok": True, "result": {"message_id": 7, "chat": {"id": 12345}}}
    ).encode()
    if payload["provider"] == "telegram" and payload.get("recipient") is not None:
        target = payload["recipient"].address
        wire.body = json.dumps(
            {"ok": True, "result": {"message_id": 7, "chat": {"id": int(target)}}}
        ).encode()
    stage = payload.get("stage")
    effect = payload.get("effect")

    def block():
        if payload.get("entered"):
            Path(payload["entered"]).write_text("synthetic barrier", encoding="utf-8")
        while True:
            time.sleep(0.02)

    def connect(address, *args, **kwargs):
        if stage == "connect":
            block()
        return wire

    def dns(host, port, **kwargs):
        if stage == "dns":
            block()
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("1.1.1.1", port))]

    def tls(context, sock, **kwargs):
        assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
        if stage == "tls":
            block()
        return sock

    original_send = wire.sendall

    def send(data):
        if stage == "partial_send":
            if effect:
                Path(effect).write_text("synthetic partial transmission", encoding="utf-8")
            wire.sent.append(bytes(data[: max(1, len(data) // 2)]))
            block()
        if stage == "send":
            block()
        if effect and not wire.sent:
            Path(effect).write_text("synthetic transmission", encoding="utf-8")
        original_send(data)

    original_file = wire.makefile

    def makefile(*args, **kwargs):
        if stage == "ack":
            block()
        return original_file(*args, **kwargs)

    def close():
        if stage == "cleanup":
            block()
        wire.closed.set()

    wire.sendall = send
    wire.makefile = makefile
    wire.close = close
    with (
        patch("socket.create_connection", connect),
        patch("socket.getaddrinfo", dns),
        patch("socket.getfqdn", lambda *args: "synthetic.local"),
        patch.object(ssl.SSLContext, "wrap_socket", tls),
    ):
        if stage == "credential":
            from trishul.notification_system.providers.credentials import (
                SyntheticCredentialResolver,
            )

            payload["config"].auth_credential_reference = "credential"
            payload["resolver"] = SyntheticCredentialResolver({"credential": "synthetic-only"})
            with patch.object(SyntheticCredentialResolver, "resolve", lambda *args: block()):
                return run_provider(payload, accepted)
        return run_provider(payload, accepted)
