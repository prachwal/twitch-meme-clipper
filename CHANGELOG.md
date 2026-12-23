# Changelog

Wszystkie istotne zmiany w projekcie **Twitch Meme Clipper** są dokumentowane w tym pliku.
Format oparty o [Keep a Changelog](https://keepachangelog.com/pl/1.1.0/) i [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.1] - 2026-12-23

### Poprawki
- **Twitch OAuth PKCE (`dev.twitch.tv`)**:
  - Dodano opcjonalne pole **Twitch Client Secret** w zakładce *Setup* (przechowywane w OS Keyring) dla aplikacji typu **Confidential**.
  - Ulepszono raportowanie błędów `POST https://id.twitch.tv/oauth2/token` i `refresh_access_token` o pełną treść odpowiedzi JSON z Twitcha.
  - Usunięto deadlock przy zamykaniu `TwitchOAuthDialog` (usunięcie blokującego `HTTPServer.shutdown()`, obsługa `done()`/`closeEvent()`) oraz przeniesiono wymianę kodu na token do wątku tła (`_TokenExchangeWorker`).
- **Dokumentacja**:
  - Zaktualizowano [USER_GUIDE.md](USER_GUIDE.md) o instrukcję konfiguracji `dev.twitch.tv` (Public vs Confidential, Redirect URL, Keyring) oraz oczyszczono [README.md](README.md).

## [0.2.0] - 2026-12-23

### Dodane
- **#11 — Natywna publikacja Twitch OAuth (PKCE) w GUI**:
  - Okno logowania `TwitchOAuthDialog` (PKCE S256 z lokalnym callbackiem HTTP oraz trybem ręcznego kodu) w zakładce *Setup*.
  - Asynchroniczny worker `TwitchPublishWorker` powiązany z `ActiveTasksPanel` oraz akcja `Publikuj na Twitch...` w menu kontekstowym klipów.
  - Zapisywanie i wyświetlanie statusu publikacji oraz linków (`url`, `edit_url`) w szczegółach klipu.
- **#12 — Asynchroniczne `ffprobe` (`MediaProbeWorker`)**:
  - Pierwsze otwarcie pliku wideo/audio bez `cached_info` uruchamia `MediaProbeWorker` w wątku tła zamiast blokować główny wątek GUI.
- **#13 — Bezpieczne przechowywanie sekretów w OS Keyring**:
  - Moduł `storage/secret_store.py` oparty o `keyring` (Windows Credential Locker) dla klucza OpenRouter API oraz tokenów Twitch OAuth.
  - Automatyczna migracja istniejących sekretów z `QSettings` do OS Keyring z usunięciem wpisów jawnych z `QSettings`.

## [0.1.0] - 2026-12-23

### Dodane
- **GUI desktopowe (PySide6)**:
  - Ekran powitalny (*splash screen*) oraz okno **Pomoc → O programie** z wersją aplikacji (`v0.1.0`) i bezpośrednim dostępem do instrukcji (`USER_GUIDE.md`).
  - Panel projektów z tooltipami szczegółów VOD, możliwością usuwania oraz panelem aktywnych zadań w tle (`ActiveTasksPanel`).
  - Zsynchronizowany podgląd wideo/audio (`PlayerWidget`), oś czasu, skróty In/Out (`I`/`O`/`L`) i czat (`ChatPanel`).
  - Wyszukiwanie kandydatów na podstawie pików reakcji widowni (`ChatPeakWorker`).
  - Asynchroniczna i batchowa analiza AI (`OpenRouter` Whisper STT + LLM) z kolorowymi statusami w tabeli, animacją postępu oraz podglądem notatek AI i akceptacją operatora przed eksportem.
  - Zakładka `Setup` (klucz OpenRouter, modele STT/LLM, ścieżki `TwitchDownloaderCLI`, `FFmpeg`, domyślny katalog projektów).
- **Pipeline, CLI i MCP**:
  - Komendy CLI `memeclip` (`doctor --json`, `run`, `review`, `publish`).
  - Serwer MCP (`memeclip-mcp`) umożliwiający pełne sterowanie pobieraniem czatu/fragmentów i pipeline'em z poziomu LLM.
  - Moduł detekcji pików (`chat/peak_detector.py`), selektywnego wycinania okien audio (`media/window_service.py`), cache SHA256 oraz ewaluacji memiczności (`ai/meme_evaluator.py`).
  - Moduł `auth/twitch_oauth.py` (PKCE S256) i `pipeline/publication.py` (testowany offline/mockowo).
- **CI/CD i Release**:
  - Workflow GitHub Actions (`.github/workflows/ci.yml`) z testami (`pytest`) i linterem (`ruff`) na Ubuntu i Windows oraz budowaniem paczki Windows.
  - Workflow `.github/workflows/release.yml` oraz skrypt `scripts/build_release.ps1` generujący `.exe`, `.zip` i sumy kontrolne `SHA256SUMS.txt`.
