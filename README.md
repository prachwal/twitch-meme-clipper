# Twitch Meme Clipper

Projekt automatu do wykrywania memicznych momentów z Twitch VOD. Implementacja częściowa: GUI, MCP, pobieranie czatu/mediów, detekcja pików, OpenRouter STT/LLM i lokalny eksport klipów.

**Aktywny cel: Python, chat-first, selektywne audio; aktualne interfejsy GUI i MCP.**

Dostępny transkrypt + pełny czat → reakcje widowni → szersze fragmenty audio → Whisper → LLM (transkrypt + czat) → review → natywny klip przez Twitch API.

- **[Pełna instrukcja obsługi, instalacji oraz konfiguracji TwitchDownloaderCLI i FFmpeg](USER_GUIDE.md)**
- [Aktualna pełna specyfikacja Python](PYTHON_IMPLEMENTATION.md)
- [Instrukcja dokończenia implementacji — szczegóły wszystkich issues](IMPLEMENTATION_GUIDE.md)
- [Projekt GUI (PySide6 + FFmpeg)](GUI_DESIGN.md)
- [Pierwotna architektura referencyjna — nieaktywna](PROJECT.md)
- [Issues](https://github.com/prachwal/twitch-meme-clipper/issues)

## Stan implementacji — audyt 2026-12-23

Potwierdzono 28 elementów implementacji/testów w kodzie na main; nie uruchamiano testów ani wywołań produkcyjnych. Żadne issue nie spełnia jeszcze wszystkich pierwotnych kryteriów. Aktualna implementacja używa GUI PySide6, OpenRouter STT/LLM, JSON project persistence oraz MCP. SQLite, lokalny faster-whisper i CLI pozostają propozycjami do weryfikacji/ADR. Natywna publikacja Twitch nie jest jeszcze zaimplementowana; lokalny eksport FFmpeg jej nie zastępuje.

| Etap | Status | Potwierdzone / pozostało |
|---|---|---:|
| [[PY01] Bootstrap Python CLI i kontrakty danych](https://github.com/prachwal/twitch-meme-clipper/issues/4) | Częściowo | 4 / 3 |
| [[PY02] Metadane i pobranie dostępnej transkrypcji oraz czatu](https://github.com/prachwal/twitch-meme-clipper/issues/1) | Częściowo | 4 / 3 |
| [[PY03] Detektor reakcji widzów i ranking pików](https://github.com/prachwal/twitch-meme-clipper/issues/9) | Częściowo | 3 / 3 |
| [[PY04] Pobranie szerokiego audio wyłącznie dla pików](https://github.com/prachwal/twitch-meme-clipper/issues/5) | Częściowo | 3 / 3 |
| [[PY05] Whisper na wybranych fragmentach](https://github.com/prachwal/twitch-meme-clipper/issues/8) | Częściowo | 3 / 3 |
| [[PY06] Pakiet kontekstu dla LLM](https://github.com/prachwal/twitch-meme-clipper/issues/2) | Częściowo | 3 / 3 |
| [[PY07] LLM: ocena memicznego potencjału i dokładne cięcie](https://github.com/prachwal/twitch-meme-clipper/issues/10) | Częściowo | 3 / 3 |
| [[PY08] Trwały pipeline, cache, CLI oraz diagnostyka](https://github.com/prachwal/twitch-meme-clipper/issues/6) | Częściowo | 3 / 3 |
| [[PY09] Twitch OAuth oraz natywne tworzenie klipu z VOD](https://github.com/prachwal/twitch-meme-clipper/issues/7) | Brak natywnej publikacji | 1 / 3 |
| [[PY10] Benchmark i testy akceptacyjne pełnego pipeline](https://github.com/prachwal/twitch-meme-clipper/issues/3) | Częściowo | 1 / 3 |

**Priorytet:** wyeliminować wymóg pełnego VOD w selektywnej analizie, mapować offsety per fragment, dodać MCP do pobierania fragmentu i orkiestracji, oddzielić rekomendację AI od zatwierdzenia przez operatora. Następnie OAuth/Helix publikacja i test E2E.

## Plan realizacji (pełne kryteria pozostają otwarte)
- [ ] [PY01 — Bootstrap Python CLI i kontrakty danych](https://github.com/prachwal/twitch-meme-clipper/issues/4) — zależności: —
- [ ] [PY02 — Metadane i pobranie dostępnej transkrypcji oraz czatu](https://github.com/prachwal/twitch-meme-clipper/issues/1) — zależności: PY01
- [ ] [PY03 — Detektor reakcji widzów i ranking pików](https://github.com/prachwal/twitch-meme-clipper/issues/9) — zależności: PY02
- [ ] [PY04 — Pobranie szerokiego audio wyłącznie dla pików](https://github.com/prachwal/twitch-meme-clipper/issues/5) — zależności: PY03
- [ ] [PY05 — Whisper na wybranych fragmentach](https://github.com/prachwal/twitch-meme-clipper/issues/8) — zależności: PY04
- [ ] [PY06 — Pakiet kontekstu dla LLM](https://github.com/prachwal/twitch-meme-clipper/issues/2) — zależności: PY03,PY05
- [ ] [PY07 — LLM: ocena memicznego potencjału i dokładne cięcie](https://github.com/prachwal/twitch-meme-clipper/issues/10) — zależności: PY06
- [ ] [PY08 — Trwały pipeline, cache, CLI oraz diagnostyka](https://github.com/prachwal/twitch-meme-clipper/issues/6) — zależności: PY01–PY07
- [ ] [PY09 — Twitch OAuth oraz natywne tworzenie klipu z VOD](https://github.com/prachwal/twitch-meme-clipper/issues/7) — zależności: PY01,PY07,PY08
- [ ] [PY10 — Benchmark i testy akceptacyjne pełnego pipeline](https://github.com/prachwal/twitch-meme-clipper/issues/3) — zależności: PY02–PY09
