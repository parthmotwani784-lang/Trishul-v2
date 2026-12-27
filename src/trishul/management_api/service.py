"""Explicit offline composition owns fresh disposable domain stores."""

import hashlib
import hmac
import secrets
import socket
import ssl
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event

from trishul.configuration.store import ConfigurationStore
from trishul.contracts.config_management import (
    ApplicationConfirmation,
    ApplicationIntent,
    CredentialConfigPayload,
    SyntheticApplicationDelegate,
    SyntheticApprovalAuthority,
)
from trishul.contracts.credential import (
    CredentialRevocationEvidence,
    RotationHandoverEvidence,
    SyntheticProtectionAuthority,
)
from trishul.credentials.correlation import CredentialCorrelation
from trishul.credentials.persistence import CredentialOperationRecord, SQLiteCredentialMetadataStore
from trishul.credentials.synthetic import SyntheticAuthorizationVerifier, SyntheticCredentialService

from .commands import Dispatcher
from .domain import Configurations, Credentials
from .http import serve_request
from .receipts import Journal, Resource
from .routes import PageResponse, Request, Response, Routes
from .sessions import LoginRecord, Sessions
from .tls import contexts, verify_assets
from .workspace import own_workspace

RouteFactory = Callable[
    [Path, Sessions, Dispatcher, Configurations, Credentials, dict[str, str]], Routes
]


@contextmanager
def _storage(identifier: str | None, accounts: tuple[str, ...], key: bytes) -> Iterator[Path]:
    if identifier is None:
        with TemporaryDirectory(prefix="trishul-dm3-fixture-") as work:
            yield Path(work)
    else:
        with own_workspace(identifier, accounts, key) as work_path:
            yield work_path


@contextmanager
def disposable_routes(
    principals: Mapping[str, LoginRecord],
    accounts: tuple[str, ...],
    *,
    lookup: Callable[[ApplicationIntent], ApplicationConfirmation | None] = lambda _: None,
    protection: SyntheticProtectionAuthority | None = None,
    handover: Callable[[CredentialOperationRecord], RotationHandoverEvidence | None] = lambda _: (
        None
    ),
    revocation: Callable[[Resource], CredentialRevocationEvidence | None] = lambda _: None,
    workspace_id: str | None = None,
    workspace_key: bytes | None = None,
    route_factory: RouteFactory | None = None,
) -> Iterator[tuple[Routes, dict[str, str]]]:
    """Create exclusively owned stores with no external path or writer injection."""
    if len(set(accounts)) != len(accounts) or any(
        account != account.strip().lower() or not account for account in accounts
    ):
        raise ValueError("fixture accounts must use distinct normalized identities")
    if (workspace_id is None) != (workspace_key is None):
        raise ValueError("workspace identity and ownership key must be supplied together")
    secret = workspace_key if workspace_key is not None else secrets.token_bytes(32)
    with _storage(workspace_id, accounts, secret) as root:
        comparison = hmac.digest(secret, b"dm3/receipt/v1", hashlib.sha256)
        journal = Journal(root / "security.db", comparison)
        approval = SyntheticApprovalAuthority()
        delegate = SyntheticApplicationDelegate(delegate_id="shiva")
        store = ConfigurationStore(
            database_path=str(root / "configuration.db"),
            approval_authority=approval,
            application_delegate=delegate,
        )
        verifier = SyntheticAuthorizationVerifier()
        metadata = SQLiteCredentialMetadataStore(database_path=str(root / "credentials.db"))
        credential = SyntheticCredentialService(
            metadata_store=metadata,
            verifier=verifier,
            protection_authority=protection,
        )
        active = Event()
        active.set()
        handles = {
            hmac.digest(secret, b"dm3/account/v1/" + account.encode(), hashlib.sha256).hex()[
                :32
            ]: account
            for account in accounts
        }
        correlation = CredentialCorrelation(root / "correlation.db", metadata, verifier, credential)
        credentials = Credentials(credential, metadata, verifier, correlation, handover, revocation)

        def valid_reference(payload: CredentialConfigPayload, module: str) -> bool:
            return not journal.lane_held(
                f"credentials:{payload.account_key}"
            ) and credentials.valid_reference(payload, module)

        try:
            sessions = Sessions(principals, login_check=journal.login_check)
            dispatcher = Dispatcher(journal, active.is_set)
            configs = Configurations(store, approval, delegate, lookup, valid_reference)
            routes = (
                Routes(sessions, dispatcher, configs, credentials, handles, "shiva")
                if route_factory is None
                else route_factory(root, sessions, dispatcher, configs, credentials, handles)
            )
            yield routes, dict(handles)
        finally:
            active.clear()
            metadata.close()
            store.close()
            journal.close()


class OfflineHTTPS:
    def __init__(
        self,
        port: int,
        monitoring_port: int,
        cert: Path,
        key: Path,
        ca: Path,
        routes: Routes,
        *,
        presentation: Callable[[Request], Response | PageResponse | None] | None = None,
    ) -> None:
        if type(port) is not int or not 1024 <= port <= 65535 or port == monitoring_port:
            raise ValueError("explicit non-monitoring port required")
        self._tls, self._client_check = contexts(cert, key, ca)
        self._routes = routes
        self._presentation = presentation
        self._host = f"127.0.0.1:{port}"
        self._stop = Event()
        self._admission = BoundedSemaphore(8)
        self._handshakes = BoundedSemaphore(2)
        self._dispatch = BoundedSemaphore(2)
        self._commands = ThreadPoolExecutor(max_workers=2)
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if exclusive is not None:
                self._listener.setsockopt(socket.SOL_SOCKET, exclusive, 1)
            self._listener.bind(("127.0.0.1", port))
            self._listener.listen(16)
            self._listener.settimeout(0.25)
        except BaseException:
            self._listener.close()
            self._commands.shutdown()
            raise

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        try:
            with ThreadPoolExecutor(max_workers=8) as workers:
                while not self._stop.is_set():
                    try:
                        peer, address = self._listener.accept()
                    except TimeoutError:
                        continue
                    if address[0] != "127.0.0.1" or not self._admission.acquire(blocking=False):
                        peer.close()
                        continue
                    workers.submit(self._connection, peer)
        finally:
            self._listener.close()
            self._commands.shutdown(wait=True)

    def _connection(self, peer: socket.socket) -> None:
        try:
            with peer:
                if not self._handshakes.acquire(blocking=False):
                    return
                try:
                    verify_assets(self._tls, self._client_check)
                    peer.settimeout(3)
                    secured = self._tls.wrap_socket(peer, server_side=True)
                except OSError, ssl.SSLError:
                    return
                finally:
                    self._handshakes.release()
                with secured:

                    def dispatch(request: Request) -> Response | PageResponse:
                        if self._stop.is_set() or not self._dispatch.acquire(blocking=False):
                            return Response(503, {"code": "service_busy"})

                        def execute() -> Response | PageResponse:
                            try:
                                if self._stop.is_set():
                                    return Response(503, {"code": "service_stopping"})
                                if self._presentation is not None:
                                    page = self._presentation(request)
                                    if page is not None:
                                        return page
                                return self._routes.handle(request)
                            finally:
                                self._dispatch.release()

                        future = self._commands.submit(execute)
                        try:
                            return future.result(timeout=10 if request.method == "POST" else 2)
                        except TimeoutError:
                            if future.cancel():
                                self._dispatch.release()
                                return Response(503, {"code": "request_cancelled"})
                            return Response(503, {"code": "request_outcome_unknown"})

                    serve_request(secured, self._host, dispatch)
        finally:
            self._admission.release()
