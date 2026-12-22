# Twitch Meme Clipper — Projekt GUI (Windows / Python)

Natywna aplikacja desktopowa w Pythonie (`PySide6` + `FFmpeg`/`ffprobe`) do wygodnego przeglądania nagrań (MP4/MKV/M4A/WAV), wskazywania fragmentów na osi czasu, podglądu wycinków w pętli oraz eksportu klipów.

## 1. Stack i uzasadnienie (Windows)
- **GUI:** `PySide6` (Qt 6) — natywny wygląd na Windows, bezpośrednia integracja z Pythonem 3.12+ (ten sam proces co backend `twitch_meme_clipper`, brak serwera HTTP/IPC).
- **Podgląd wideo/audio:** `PySide6.QtMultimedia` (`QMediaPlayer` + `QVideoWidget` + `QAudioOutput`) — działa od razu po `pip install PySide6` bez ręcznego pobierania zewnętrznych bibliotek DLL; obsługuje pętlę A–B (`[in_ms, out_ms]`) do podglądu klipu bez jego wycinania.
- **Analiza i cięcie:** `ffprobe` (metadane/czas trwania), `ffmpeg` (ekstrakcja obwiedni audio do waveform + wycinanie klipów w trybie szybkim `-c copy` lub dokładnym `libx264`/`aac`).
- **Modele i zapis projektu:** `Pydantic v2` + atomowy zapis JSON (`.clipproj.json`), kompatybilny z kontraktami `start_ms` / `end_ms` / `punchline_ms` z `PYTHON_IMPLEMENTATION.md`.

## 2. Struktura pakietu
```text
pyproject.toml
src/twitch_meme_clipper/
  __init__.py
  models.py                 # MediaInfo, ClipSegment, ClipProject
  media/
    __init__.py
    ffprobe.py              # probe_media()
    waveform.py             # extract_waveform()
    ffmpeg_cutter.py        # build_cut_command(), cut_clip()
  storage/
    __init__.py
    project_io.py           # save_project(), load_project()
  gui/
    __init__.py
    app.py                  # entrypoint memeclip-gui
    main_window.py          # okno główne, toolbar, skróty klawiszowe
    player_widget.py        # QMediaPlayer + QVideoWidget + pętla A-B
    timeline_widget.py      # oś czasu QPainter: waveform, playhead, uchwyty In/Out
    clips_panel.py          # panel fragmentów, walidacja 5-60s, eksport
    export_worker.py        # QThread do asynchronicznego cięcia FFmpeg
tests/
  test_models.py
  test_ffmpeg_cutter.py
  test_waveform.py
  test_project_io.py
  test_gui_smoke.py
```

## 3. Kontrakty danych (`models.py`)
Wszystkie czasy są w **milisekundach (`int`)** od początku pliku wejściowego.
- `MediaInfo`: `path: str`, `duration_ms: int`, `width: int | None`, `height: int | None`, `fps: float | None`, `has_video: bool`, `has_audio: bool`, `codec_video: str | None`, `codec_audio: str | None`.
- `ClipSegment`: `id: str`, `title: str`, `start_ms: int`, `end_ms: int`, `punchline_ms: int | None`, `status: Literal["draft", "approved", "exported"]`, `export_path: str | None`, `notes: str`.
  - Właściwości: `duration_ms = end_ms - start_ms`, `is_twitch_valid = (5000 <= duration_ms <= 60000)`.
- `ClipProject`: `schema_version: str = "1.0"`, `source_media_path: str`, `media_info: MediaInfo | None`, `clips: list[ClipSegment]`.

## 4. Metody cięcia i podglądu
1. **Podgląd bez cięcia:** `PlayerWidget` włącza pętlę A–B dla aktywnego zakresu `[in_ms, out_ms]` (po przekroczeniu `out_ms` cofa pozycję do `in_ms`).
2. **Tryb szybki (`accurate=False`):** `ffmpeg -y -ss <start> -to <end> -i <in> -c copy -avoid_negative_ts make_zero <out>` — natychmiastowy eksport bez rekompresji (cięcie na klatce kluczowej).
3. **Tryb dokładny (`accurate=True`):** `ffmpeg -y -ss <start> -i <in> -t <dur> -c:v libx264 -preset veryfast -crf 18 -c:a aac -b:a 192k -movflags +faststart <out>` — precyzyjne cięcie co do klatki.

## 5. Ergonomia i skróty klawiszowe
- `Spacja` — Play / Pause
- `I` — Ustaw początek (`In`) w miejscu głowicy
- `O` — Ustaw koniec (`Out`) w miejscu głowicy
- `L` — Przełącz podgląd w pętli `[In, Out]`
- `←` / `→` — Przesuń o ±1 s (`Shift` ±5 s)
- Przeciąganie uchwytów `In`/`Out` bezpośrednio na osi czasu z falą audio.
