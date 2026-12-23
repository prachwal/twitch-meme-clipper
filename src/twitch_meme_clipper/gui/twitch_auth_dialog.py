from __future__ import annotations

import logging
import secrets
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from twitch_meme_clipper.auth.twitch_oauth import (
    TokenInfo,
    build_authorize_url,
    exchange_code_for_token,
    generate_pkce_pair,
    validate_token,
)

logger = logging.getLogger(__name__)

DEFAULT_REDIRECT_URI = "http://localhost:8765/callback"


class _OAuthCallbackWaiter(QThread):
    """Runs a temporary localhost HTTP server to capture the Twitch OAuth redirect code."""

    code_received = Signal(str, str)  # code, state
    error = Signal(str)

    def __init__(self, expected_state: str, port: int = 8765, parent=None) -> None:
        super().__init__(parent)
        self.expected_state = expected_state
        self.port = port
        self._stop_event = threading.Event()

    def stop(self) -> None:
        # Do NOT call HTTPServer.shutdown() here — shutdown() blocks forever unless serve_forever() is used.
        # handle_request() respects socket timeout (0.25s), so setting _stop_event exits the loop cleanly.
        self._stop_event.set()
        self.requestInterruption()

    def run(self) -> None:
        waiter = self
        captured: dict[str, str] = {}

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                params = parse_qs(parsed.query)
                code = params.get("code", [""])[0]
                state = params.get("state", [""])[0]
                err = params.get("error_description", params.get("error", [""]))[0]

                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if err:
                    body = f"<h3>Błąd autoryzacji Twitch: {err}</h3><p>Możesz zamknąć tę kartę.</p>"
                    captured["error"] = err
                elif code:
                    body = "<h3>Autoryzacja Twitch zakończona!</h3><p>Możesz zamknąć tę kartę i wrócić do Twitch Meme Clipper.</p>"
                    captured["code"] = code
                    captured["state"] = state
                else:
                    body = "<p>Oczekiwanie na kod autoryzacji...</p>"
                self.wfile.write(body.encode("utf-8"))
                if code or err:
                    waiter._stop_event.set()

            def log_message(self, format: str, *args) -> None:
                return

        server: HTTPServer | None = None
        try:
            server = HTTPServer(("127.0.0.1", self.port), _Handler)
            server.timeout = 0.25
            while not self._stop_event.is_set() and not self.isInterruptionRequested():
                server.handle_request()
        except OSError as exc:
            if not self._stop_event.is_set():
                self.error.emit(
                    f"Nie udało się uruchomić lokalnego serwera OAuth (port {self.port}): {exc}"
                )
            return
        finally:
            if server is not None:
                try:
                    server.server_close()
                except OSError as exc:
                    logger.debug("OAuth server_close ignored: %s", exc)

        if self._stop_event.is_set() and "code" not in captured and "error" not in captured:
            return
        if "error" in captured:
            self.error.emit(captured["error"])
        elif "code" in captured:
            if captured.get("state") != self.expected_state:
                self.error.emit("Niezgodny parametr 'state' w odpowiedzi OAuth (możliwy CSRF).")
            else:
                self.code_received.emit(captured["code"], captured.get("state", ""))


class _TokenExchangeWorker(QThread):
    """Exchanges authorization code for access token and validates it off the GUI thread."""

    succeeded = Signal(object, str)  # TokenInfo, user_login
    failed = Signal(str)

    def __init__(
        self,
        *,
        client_id: str,
        code: str,
        redirect_uri: str,
        code_verifier: str,
        client_secret: str | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.client_id = client_id
        self.code = code
        self.redirect_uri = redirect_uri
        self.code_verifier = code_verifier
        self.client_secret = client_secret

    def run(self) -> None:
        try:
            token = exchange_code_for_token(
                client_id=self.client_id,
                code=self.code,
                redirect_uri=self.redirect_uri,
                code_verifier=self.code_verifier,
                client_secret=self.client_secret,
            )
            info = validate_token(token.access_token)
            token.user_id = str(info.get("user_id", ""))
            token.client_id = str(info.get("client_id", self.client_id))
            user_login = str(info.get("login", ""))
            if not self.isInterruptionRequested():
                self.succeeded.emit(token, user_login)
        except Exception as exc:
            logger.exception("Twitch OAuth exchange failed")
            if not self.isInterruptionRequested():
                self.failed.emit(str(exc))


class TwitchOAuthDialog(QDialog):
    """Interactive Twitch OAuth2 PKCE login dialog."""

    def __init__(
        self,
        client_id: str,
        client_secret: str | None = None,
        redirect_uri: str = DEFAULT_REDIRECT_URI,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Logowanie Twitch OAuth (PKCE)")
        self.setMinimumWidth(520)

        self.client_id = client_id.strip()
        self.client_secret = client_secret.strip() if client_secret else None
        self.redirect_uri = redirect_uri.strip() or DEFAULT_REDIRECT_URI
        self.code_verifier, self.code_challenge = generate_pkce_pair()
        self.state = secrets.token_urlsafe(16)
        self.token_info: TokenInfo | None = None
        self.user_login: str = ""
        self._waiter: _OAuthCallbackWaiter | None = None
        self._exchange_worker: _TokenExchangeWorker | None = None

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)

        info = QLabel(
            "1. Upewnij się, że w konsoli Twitch Developer dla aplikacji ustawiono Redirect URL:<br>"
            f"<code>{self.redirect_uri}</code><br>"
            "2. Kliknij <b>Otwórz logowanie w przeglądarce</b> i zatwierdź uprawnienie <code>editor:manage:clips</code>.",
            self,
        )
        info.setTextFormat(Qt.TextFormat.RichText)
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()
        self.manual_url_edit = QLineEdit(self)
        self.manual_url_edit.setPlaceholderText("Opcjonalnie: wklej pełny adres redirect lub sam parametr code=...")
        form.addRow("Ręczny kod / URL:", self.manual_url_edit)
        layout.addLayout(form)

        self.status_label = QLabel("Gotowy do autoryzacji.", self)
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        btn_row = QHBoxLayout()
        self.btn_open_browser = QPushButton("Otwórz logowanie w przeglądarce", self)
        self.btn_open_browser.clicked.connect(self._start_browser_flow)
        btn_row.addWidget(self.btn_open_browser)

        self.btn_manual = QPushButton("Zatwierdź ręczny kod", self)
        self.btn_manual.clicked.connect(self._finish_manual)
        btn_row.addWidget(self.btn_manual)

        btn_cancel = QPushButton("Anuluj", self)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        layout.addLayout(btn_row)

    def _start_browser_flow(self) -> None:
        if not self.client_id:
            QMessageBox.warning(self, "Brak Client ID", "Wpisz najpierw Twitch Client ID.")
            return

        parsed = urlparse(self.redirect_uri)
        port = parsed.port or 8765

        if self._waiter is None:
            self._waiter = _OAuthCallbackWaiter(self.state, port=port, parent=self)
            self._waiter.code_received.connect(self._on_code_received)
            self._waiter.error.connect(self._on_waiter_error)
            self._waiter.start()

        auth_url = build_authorize_url(
            client_id=self.client_id,
            redirect_uri=self.redirect_uri,
            state=self.state,
            code_challenge=self.code_challenge,
        )
        self.status_label.setText("Otwarto przeglądarkę. Oczekiwanie na callback z Twitch...")
        QDesktopServices.openUrl(QUrl(auth_url))

    def _finish_manual(self) -> None:
        raw = self.manual_url_edit.text().strip()
        if not raw:
            QMessageBox.information(self, "Brak danych", "Wklej URL przekierowania lub kod autoryzacji.")
            return
        code = raw
        if "code=" in raw:
            parsed = urlparse(raw)
            params = parse_qs(parsed.query)
            code = params.get("code", [""])[0]
        if not code:
            QMessageBox.warning(self, "Błędny format", "Nie znaleziono parametru 'code'.")
            return
        self._exchange_and_accept(code)

    def _on_code_received(self, code: str, _state: str) -> None:
        self._exchange_and_accept(code)

    def _on_waiter_error(self, msg: str) -> None:
        self.status_label.setText(f"Błąd callbacku: {msg}")

    def _exchange_and_accept(self, code: str) -> None:
        if self._exchange_worker is not None and self._exchange_worker.isRunning():
            return
        self.status_label.setText("Wymiana kodu na token dostępowy...")
        self.btn_open_browser.setEnabled(False)
        self.btn_manual.setEnabled(False)

        worker = _TokenExchangeWorker(
            client_id=self.client_id,
            code=code,
            redirect_uri=self.redirect_uri,
            code_verifier=self.code_verifier,
            client_secret=self.client_secret,
            parent=self,
        )
        self._exchange_worker = worker

        def on_ok(token: TokenInfo, login: str) -> None:
            self.token_info = token
            self.user_login = login
            self.accept()

        def on_err(err_msg: str) -> None:
            self.btn_open_browser.setEnabled(True)
            self.btn_manual.setEnabled(True)
            QMessageBox.critical(self, "Błąd autoryzacji Twitch", err_msg)
            self.status_label.setText(f"Błąd autoryzacji: {err_msg}")

        worker.succeeded.connect(on_ok)
        worker.failed.connect(on_err)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _stop_threads(self) -> None:
        if self._waiter is not None:
            self._waiter.stop()
            self._waiter.wait(1000)
            self._waiter = None
        if self._exchange_worker is not None and self._exchange_worker.isRunning():
            self._exchange_worker.requestInterruption()
            self._exchange_worker.wait(1000)

    def done(self, result: int) -> None:
        self._stop_threads()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._stop_threads()
        super().closeEvent(event)
