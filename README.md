# Twitch Meme Clipper

Automat do wykrywania memicznych momentów z Twitch VOD w podejściu **chat-first i selektywnego audio**:

`Pobranie czatu i metadanych → detekcja pików reakcji widowni → selektywne wycięcie okien audio → transkrypcja STT (Whisper) → kontekstowa ocena LLM (transkrypt + czat) → przegląd operatora w GUI/CLI → eksport lokalny FFmpeg lub publikacja na Twitch`

Aplikacja udostępnia trzy interfejsy:
- **GUI desktopowe (PySide6)** (`memeclip-gui`) — podgląd wideo/audio, zsynchronizowany czat, wyszukiwanie kandydatów, batchowa analiza AI z sygnalizacją postępu i statusów, edycja granic In/Out, podgląd notatek AI, zarządzanie projektami oraz panel aktywnych zadań w tle (`ActiveTasksPanel`).
- **CLI** (`memeclip`) — diagnostyka środowiska (`doctor --json`), uruchamianie pipeline (`run`), przegląd i akceptacja kandydatów (`review`) oraz publikacja (`publish`).
- **Serwer MCP** (`memeclip-mcp`) — pełne sterowanie pipeline'em, pobieraniem czatu/fragmentów i zadaniami z poziomu agentów LLM.

---

## Szybki start

### Wymagania
- **Python 3.12+**
- **FFmpeg / ffprobe** w `PATH` lub skonfigurowane w zakładce *Setup*
- **TwitchDownloaderCLI** w `PATH`, w katalogu `tools/` lub skonfigurowane w zakładce *Setup*
- Klucz API **OpenRouter** (do transkrypcji Whisper oraz analizy memiczności LLM)

Szczegółowa instrukcja instalacji narzędzi zewnętrznych i obsługi GUI znajduje się w **[USER_GUIDE.md](USER_GUIDE.md)**.

### Instalacja i uruchomienie

```powershell
# Instalacja zależności (uv lub pip)
uv sync --dev
# lub:
pip install -e .

# Uruchomienie aplikacji GUI
uv run memeclip-gui

# Diagnostyka CLI
uv run memeclip doctor --json

# Uruchomienie serwera MCP (stdio)
uv run memeclip-mcp
```

### Testy i linting

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
```

*(Stan na 2026-12-23, wersja `v0.2.0`: `86 passed`, `ruff check .` bez błędów.)*

---

## Dokumentacja

- **[Instrukcja obsługi, instalacji oraz konfiguracji TwitchDownloaderCLI i FFmpeg](USER_GUIDE.md)**
- [Protokół benchmarku i kalibracji](docs/benchmark.md)
- [ADR 0001 — Storage i cache](docs/adr/0001-storage.md)
- [Specyfikacja architektury Python](PYTHON_IMPLEMENTATION.md)
- [Szczegóły techniczne etapów PY01–PY10](IMPLEMENTATION_GUIDE.md)
- [Projekt GUI (PySide6 + FFmpeg)](GUI_DESIGN.md)
- [GitHub Issues](https://github.com/prachwal/twitch-meme-clipper/issues)

---

## Stan implementacji

### Core pipeline (PY01–PY10)

| Etap | Status | Zakres zrealizowany |
|---|---|---|
| [[PY01] Bootstrap Python CLI i kontrakty danych](https://github.com/prachwal/twitch-meme-clipper/issues/4) | Zamknięte | `cli.py` (`doctor`, `run`, `review`, `publish`), `models.py` v1.1, `config.py`, CI |
| [[PY02] Metadane i pobranie dostępnej transkrypcji oraz czatu](https://github.com/prachwal/twitch-meme-clipper/issues/1) | Zamknięte | `providers/twitch.py` (Helix), normalizacja czatu JSONL + HMAC `user_hash` |
| [[PY03] Detektor reakcji widzów i ranking pików](https://github.com/prachwal/twitch-meme-clipper/issues/9) | Zamknięte | `chat/peak_detector.py` (biny 5s, baseline MAD, anty-spam/bot/raid, łączenie okien) |
| [[PY04] Pobranie szerokiego audio wyłącznie dla pików](https://github.com/prachwal/twitch-meme-clipper/issues/5) | Zamknięte | `media/window_service.py` (okna ±90s, cache SHA256, `origin_ms`, brak fallbacku do pełnego VOD) |
| [[PY05] Whisper na wybranych fragmentach](https://github.com/prachwal/twitch-meme-clipper/issues/8) | Zamknięte | `ai/openrouter_client.py` + `ai/asr_service.py` (STT, remapowanie `origin_ms`, cache, retry) |
| [[PY06] Pakiet kontekstu dla LLM](https://github.com/prachwal/twitch-meme-clipper/issues/2) | Zamknięte | `ai/context_builder.py` (próbkowanie czatu, `evidence_ids`, redakcja PII, izolacja prompt injection) |
| [[PY07] LLM: ocena memicznego potencjału i dokładne cięcie](https://github.com/prachwal/twitch-meme-clipper/issues/10) | Zamknięte | `ai/meme_evaluator.py` (walidacja 5–60s i dowodów, NMS, oddzielenie oceny AI od akceptacji operatora) |
| [[PY08] Trwały pipeline, cache, CLI oraz diagnostyka](https://github.com/prachwal/twitch-meme-clipper/issues/6) | Zamknięte | `pipeline/service.py` (`PipelineJob`, wznawianie, stany błędów), MCP stdio, `ActiveTasksPanel` |
| [[PY09] Twitch OAuth oraz natywne tworzenie klipu z VOD](https://github.com/prachwal/twitch-meme-clipper/issues/7) | Otwarte (kod gotowy offline) | `auth/twitch_oauth.py` (PKCE S256) + `pipeline/publication.py` + testy mockowe; czeka na *live smoke test* |
| [[PY10] Benchmark i testy akceptacyjne pełnego pipeline](https://github.com/prachwal/twitch-meme-clipper/issues/3) | Otwarte (E2E offline gotowe) | `tests/test_pipeline_e2e.py` + `docs/benchmark.md`; czeka na *gold-set* 5+ VOD i kalibrację |

### Dalsze prace i zrealizowane rozszerzenia GUI / bezpieczeństwa

- [x] [#11 — GUI: Pełna publikacja natywna Twitch OAuth (PKCE) bezpośrednio z okna aplikacji](https://github.com/prachwal/twitch-meme-clipper/issues/11) — logowanie PKCE w zakładce *Setup*, asynchroniczny `TwitchPublishWorker` w `ActiveTasksPanel` oraz wyświetlanie linku opublikowanego klipu w szczegółach
- [x] [#12 — GUI: Przeniesienie ffprobe (`MediaProbeWorker`) do wątku tła przy pierwszym otwarciu pliku](https://github.com/prachwal/twitch-meme-clipper/issues/12) — brak zawieszania GUI podczas pierwszego skanowania wideo/audio
- [x] [#13 — Bezpieczeństwo: Przechowywanie klucza OpenRouter API i tokenów Twitch w OS Keyring zamiast QSettings](https://github.com/prachwal/twitch-meme-clipper/issues/13) — `storage/secret_store.py` (`keyring`) z automatyczną migracją istniejących sekretów z `QSettings`
- [x] [#14 — CI/CD & Release: Budowanie paczki Windows (`.exe`) przez PyInstaller/Nuitka i weryfikacja GitHub Actions](https://github.com/prachwal/twitch-meme-clipper/issues/14) — `packaging/twitch_meme_clipper.spec`, `scripts/build_release.ps1`, `.github/workflows/release.yml` (`.exe`, `.zip`, `SHA256SUMS.txt`)
