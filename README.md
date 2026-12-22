# Twitch Meme Clipper

Projekt automatu do wykrywania memicznych momentów z Twitch VOD. Aktualnie faza planowania; implementacja jeszcze nie rozpoczęta.

**Aktywna architektura: Python CLI, chat-first, selektywne audio.**

Dostępny transkrypt + pełny czat → reakcje widowni → szersze fragmenty audio → Whisper → LLM (transkrypt + czat) → review → natywny klip przez Twitch API.

- [Aktualna pełna specyfikacja Python](PYTHON_IMPLEMENTATION.md)
- [Projekt GUI (PySide6 + FFmpeg)](GUI_DESIGN.md)
- [Pierwotna architektura referencyjna — nieaktywna](PROJECT.md)
- [Issues](https://github.com/prachwal/twitch-meme-clipper/issues)

## Plan realizacji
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
