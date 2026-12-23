# Instrukcja obsługi i instalacji — Twitch Meme Clipper

Kompletny przewodnik instalacji, konfiguracji zewnętrznych narzędzi (`TwitchDownloaderCLI`, `FFmpeg`) oraz obsługi aplikacji desktopowej (`memeclip-gui`), CLI (`memeclip`) i serwera MCP (`memeclip-mcp`).

---

## 1. Wymagania systemowe i programowe

- **System operacyjny:**
  - **Windows 10 / 11 (x64)** — pełne wsparcie dla GUI (`PySide6`), CLI i MCP.
  - **Linux / macOS** — wsparcie dla CLI, MCP, pipeline oraz testów (`QT_QPA_PLATFORM=offscreen`).
- **Python:** **3.12+** (zalecane `3.12` lub `3.13`).
- **Menedżer pakietów:** [`uv`](https://docs.astral.sh/uv/) (zalecany) lub `pip`.
- **Narzędzia zewnętrzne (binaria):**
  - **`TwitchDownloaderCLI`** (`1.56.7+`) — pobieranie czatu, audio i wideo z Twitch VOD.
  - **`FFmpeg` i `ffprobe`** (`7.1+`) — odczyt metadanych mediów, ekstrakcja wycinków audio i eksport klipów MP4.
- **Klucz API OpenRouter** (`OPENROUTER_API_KEY`) — opcjonalny dla samego podglądu i ręcznego cięcia, **wymagany** do transkrypcji mowy (`openai/whisper-large-v3-turbo`) oraz oceny memiczności przez LLM.
- *(Opcjonalnie do natywnej publikacji klipów na Twitchu przez CLI/MCP):* `TWITCH_CLIENT_ID` oraz token OAuth użytkownika ze scope `editor:manage:clips` lub `channel:manage:clips`.

---

## 2. Instalacja aplikacji

1. Sklonuj repozytorium i wejdź do katalogu projektu:
   ```powershell
   git clone https://github.com/prachwal/twitch-meme-clipper.git
   cd twitch-meme-clipper
   ```

2. Zainstaluj zależności Pythona w lokalnym środowisku `.venv`:
   ```powershell
   uv sync --group dev
   ```

3. Zweryfikuj środowisko i wykryte narzędzia:
   ```powershell
   .\.venv\Scripts\memeclip.exe doctor --json
   ```

---

## 3. Jak dodać `TwitchDownloaderCLI` i `FFmpeg`

### A. Instalacja `TwitchDownloaderCLI` (Windows)
> **Ważne:** Pobierz wersję **`CLI`** (`TwitchDownloaderCLI`), a nie okienkową (`WPF`).

1. Wejdź na stronę wydań: https://github.com/lay295/TwitchDownloader/releases
2. Pobierz najnowsze archiwum `TwitchDownloaderCLI-...-Windows-x64.zip`.
3. Rozpakuj plik `TwitchDownloaderCLI.exe` na jeden z dwóch sposobów:
   - **Opcja 1 (zalecana — wykrywanie automatyczne):** skopiuj `TwitchDownloaderCLI.exe` do folderu `tools\` wewnątrz repozytorium:
     ```text
     twitch-meme-clipper\tools\TwitchDownloaderCLI.exe
     ```
     Aplikacja wykrywa tę ścieżkę automatycznie (folder `tools/` jest ignorowany w `.gitignore`).
   - **Opcja 2 (dowolna ścieżka / `PATH`):** wypakuj np. do `C:\Tools\TwitchDownloaderCLI.exe` i:
     - dodaj `C:\Tools` do zmiennej środowiskowej `PATH`, **lub**
     - w aplikacji wejdź w zakładkę **Setup** → kliknij **Przeglądaj...** przy `TwitchDownloaderCLI:` i wskaż plik `.exe`.

Sprawdzenie w PowerShell:
```powershell
.\tools\TwitchDownloaderCLI.exe --version
```

### B. Instalacja `FFmpeg` i `ffprobe`

**Windows — przez `winget` (najprościej):**
```powershell
winget install Gyan.FFmpeg
```
*(Po instalacji uruchom ponownie terminal / VS Code, aby odświeżyć `PATH`.)*

**Windows — przez Chocolatey:**
```powershell
choco install ffmpeg
```

**Windows — ręcznie (ZIP):**
1. Pobierz `ffmpeg-release-essentials.zip` ze strony https://www.gyan.dev/ffmpeg/builds/
2. Wypakuj zawartość i skopiuj pliki `ffmpeg.exe` oraz `ffprobe.exe` z podfolderu `bin\` do folderu w `PATH` (np. `C:\Tools\`) albo wskaż `ffmpeg.exe` w zakładce **Setup**.

**Linux (Ubuntu / Debian):**
```bash
sudo apt update && sudo apt install -y ffmpeg
```

Sprawdzenie w terminalu:
```powershell
ffmpeg -version
ffprobe -version
.\.venv\Scripts\memeclip.exe doctor --json
```
W raporcie `doctor --json` pola `"available"` dla `TwitchDownloaderCLI`, `ffmpeg` i `ffprobe` powinny mieć wartość `true`.

---

## 4. Obsługa aplikacji GUI (`memeclip-gui`)

### Uruchamianie
- Z terminala:
  ```powershell
  .\.venv\Scripts\memeclip-gui.exe
  ```
- Z VS Code: uruchom domyślne zadanie budowania (`Ctrl+Shift+B`) — **Run Twitch Meme Clipper GUI**.

### Krok 1: Konfiguracja początkowa (zakładka `Setup`)
1. Przejdź do zakładki **Setup** (lub `Plik -> Konfiguracja (Setup)`).
2. Wpisz **Klucz API OpenRouter** (lub ustaw zmienną środowiskową `OPENROUTER_API_KEY`).
3. Wybierz modele:
   - **Model VoiceToText (STT):** domyślnie `openai/whisper-large-v3-turbo`
   - **Język STT:** `pl` / `en` / `auto`
   - **Dostawca STT:** `auto` (lub `groq` / `deepinfra`)
   - **Model analityczny LLM:** domyślnie `google/gemini-helium`
4. Sprawdź ścieżki **TwitchDownloaderCLI**, **FFmpeg** oraz **Domyślny katalog projektów** (domyślnie `projects\` w repozytorium).
5. *(Opcjonalnie do publikacji klipów na Twitch)* Skonfiguruj sekcję **Twitch OAuth (Publikacja klipów)**:
   - Zarejestruj aplikację w konsoli Twitch: https://dev.twitch.tv/console/apps
   - Ustaw **OAuth Redirect URLs** na dokładnie: `http://localhost:8765/callback`
   - Jeśli **Client Type** aplikacji to **Confidential** (domyślne dla aplikacji web/server), wklej zarówno **Twitch Client ID**, jak i **Twitch Client Secret** (dla typu **Public** pole *Client Secret* zostaw puste).
   - Kliknij **Zaloguj przez Twitch (OAuth PKCE)** i zatwierdź uprawnienie `editor:manage:clips`.
   - Zarządzanie nadanymi uprawnieniami / odwołanie dostępu na koncie Twitch: https://www.twitch.tv/settings/connections
6. Kliknij **Zapisz konfigurację** — sekrety (klucz OpenRouter, Twitch Client Secret, tokeny OAuth) są zapisywane bezpiecznie w **OS Keyring** (Menedżer poświadczeń Windows), a nie jawnym tekstem w rejestrze.

### Krok 2: Utworzenie projektu z Twitch VOD
1. Kliknij **Twitch VOD** na pasku narzędzi (lub `Plik -> Nowy projekt z Twitch VOD...`).
2. Wklej adres URL streama (np. `https://www.twitch.tv/videos/1234567890`) lub samo ID VOD.
3. Zaznacz, co pobrać lokalnie:
   - **Pobierz czat (`chat.json`)** — wymagane do wyszukiwania reakcji widzów,
   - **Pobierz audio (`audio.m4a`)** — lekkie audio wystarczające do odtwarzania i analizy AI,
   - **Pobierz wideo (`video.mp4`)** — opcjonalne (duży plik; zamiast pełnego wideo możesz później pobierać krótkie wycinki `.mp4` tylko dla wybranych klipów).
4. Kliknij **Utwórz projekt i pobierz** — postęp pobierania zobaczysz na pasku postępu i w logu modala.

### Krok 3: Lista projektów (lewy panel `Projekty VOD`)
- Wyświetla wszystkie projekty (`.clipproj.json`) z **Domyślnego katalogu projektów**.
- Najechanie myszką na element wyświetla **tooltip ze szczegółami streama**: `VOD ID`, `URL`, `Broadcaster ID`, czas trwania, rozdzielczość/FPS, liczbę klipów, status czatu oraz ścieżkę pliku.
- Kliknięcie wczytuje projekt; przycisk **Usuń** (lub prawy klik → `Usuń projekt...`) pozwala usunąć sam plik `.clipproj.json` albo cały folder projektu z dysku.

### Krok 4: Odtwarzacz, kontrolki i skorelowany czat (środek)
- **Pasek przewijania i transport:** `Play`/`Pauza`, skoki `-10s`..`+10s`, suwak głośności, `Pętla A–B`.
- **Zakres klipu (`In` / `Out`):** pola czasu `HH:mm:ss` oraz przyciski `Ustaw In (I)` / `Ustaw Out (O)`. Etykieta `Czas:` świeci na zielono dla zakresu `5–60 s` (limit klipu Twitch) i na pomarańczowo poza tym zakresem.
- **Skorelowany czat (pod odtwarzaczem):**
  - Zaznaczone **Śledź czas** automatycznie przewija czat za bieżącą sekundą odtwarzania.
  - Kliknięcie dowolnej wiadomości w czacie od razu przewija odtwarzacz do tego momentu VOD.
  - Pole **Szukaj w czacie** filtruje wiadomości po treści lub autorze (np. `xD`, `KEKW`).

**Skróty klawiszowe:**
- `Spacja` — Play / Pauza
- `I` — Ustaw początek (`In`) w miejscu głowicy
- `O` — Ustaw koniec (`Out`) w miejscu głowicy
- `L` — Włącz / wyłącz podgląd w pętli A–B
- `←` / `→` — Przewiń o ±1 s (`Shift + ←` / `Shift + →` o ±5 s)

### Krok 5: Wyszukiwanie kandydatów, ocena AI i eksport (zakładka `Klipy`)
1. **Automatyczne wyszukiwanie z czatu:**
   - W sekcji **Wyszukiwanie rokujących fragmentów (Czat)** ustaw `Okno (s)`, `Min. osób`, `Maks. wyników` i kliknij **Szukaj rokujących fragmentów (Czat)**.
   - Wykryte piki trafią do tabeli klipów (z próbkami czatu w kolumnie `Podgląd / Notatki`).
2. **Podgląd notatki i kolory statusów:**
   - Kliknięcie wiersza wyświetla pełną treść notatki, oceny AI i transkryptu w polu **Podgląd notatki i szczegółów klipu** pod tabelą.
   - Legenda kolorów kółek w kolumnie `Status`:
     - 🟢 **Zielony** (`approved`) — zatwierdzony (gotowy do eksportu)
     - 🟡 **Żółty** (`draft`) — szkic / do przeglądu
     - 🔴 **Czerwony** (`rejected`) — odrzucony (fałszywy alarm)
     - 🔵 **Niebieski** (`exported`) — już wyeksportowany
   - Podczas analizy AI wiersz wyświetla **animowany trójkolorowy wiatraczek** (zielony / żółty / czerwony).
3. **Analiza AI i korelacja z czatem:**
   - Zaznacz jeden lub wiele wierszy (`Ctrl+klik` / `Shift+klik`) i kliknij **Oceń AI (wybrane)** lub **Oceń AI (wszystkie)** (albo użyj zakładki **OpenRouter AI** dla bieżącego zakresu `In`/`Out`).
   - AI transkrybuje wycinek przez Whisper, koreluje mowę z reakcjami czatu, wyznacza tytuł oraz granice i flaguje fałszywe alarmy (`rejected`).
   - Przycisk **Odsiej** usuwa z listy wszystkie odrzucone fragmenty.
4. **Menu pod prawym przyciskiem myszy na tabeli:**
   - **Odtwórz fragment (Play)** / **Odtwórz w pętli A–B**
   - **Pobierz fragment wideo (`.mp4`) i podgląd** / **Pobierz fragment audio (`.m4a`) i podgląd** — pobiera krótki wycinek z Twitcha i od razu odtwarza w oknie podglądu (przycisk **Powrót do pełnego VOD** przywraca pełny plik).
   - **Rozpoznaj + Korelacja + Analiza AI**
   - **Zatwierdź (`approved`)** / **Odrzuć**
   - **Publikuj na Twitch...** — podgląd skwantyzowanych parametrów (`vod_offset`, `duration`) i natywna publikacja klipu przez Twitch Helix API (dla zatwierdzonych klipów po zalogowaniu OAuth PKCE)
   - **Eksport szybki** / **Eksport dokładny** / **Usuń**
5. **Eksport klipów do MP4:**
   - **Eksportować można wyłącznie zatwierdzone klipy (🟢 zielone / `approved`).**
   - **Eksport szybki** używa `-c copy` (błyskawiczny, cięcie na klatkach kluczowych).
   - **Eksport dokładny** rekompresuje (`libx264` + `aac`) z precyzją co do milisekundy.
   - Gotowe pliki trafiają do podfolderu `clips\` projektu (przycisk **Otwórz folder eksportu** na górnym pasku).

### Diagnostyka i logi
- Logi aplikacji zapisywane są rotacyjnie w `logs\memeclip.log` (maks. 5 MB, 3 kopie zapasowe; klucze API są maskowane).
- W menu `Plik -> Otwórz plik logów` szybko otworzysz folder z logami.

---

## 5. Obsługa z CLI (`memeclip`) i przez MCP (`memeclip-mcp`)

### Przykładowe komendy CLI
```powershell
.\.venv\Scripts\memeclip.exe doctor --json
.\.venv\Scripts\memeclip.exe create --vod-url https://www.twitch.tv/videos/1234567890
.\.venv\Scripts\memeclip.exe download-chat --project projects\vod_1234567890\project.clipproj.json
.\.venv\Scripts\memeclip.exe detect --project projects\vod_1234567890\project.clipproj.json
.\.venv\Scripts\memeclip.exe run --project projects\vod_1234567890\project.clipproj.json --plan-only
.\.venv\Scripts\memeclip.exe review --project projects\vod_1234567890\project.clipproj.json --clip-id <ID> --approve
.\.venv\Scripts\memeclip.exe preview-publish --project projects\vod_1234567890\project.clipproj.json --clip-id <ID>
```

### Serwer MCP (VS Code / Antigravity / Claude / Cursor)
Konfiguracja znajduje się w [`.vscode/mcp.json`](.vscode/mcp.json) (`twitch-meme-clipper` po `stdio`, komenda `.venv/Scripts/python.exe -m twitch_meme_clipper.mcp.server`). Udostępnia pełny zestaw narzędzi do tworzenia projektów, pobierania czatu/mediów, detekcji pików, analizy OpenRouter, zatwierdzania kandydatów, lokalnego eksportu oraz publikacji na Twitch.
