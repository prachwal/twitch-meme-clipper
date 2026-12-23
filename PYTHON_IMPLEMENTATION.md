# Plan implementacji Python CLI — aktywny wariant MVP

**Decyzja użytkownika (2026-12-22):** Python + TwitchDownloaderCLI, selektywne pobieranie audio na podstawie reakcji widzów. Ten plan zastępuje wcześniejszy wariant .NET oraz pełną transkrypcję VOD. Nie implementujemy panelu webowego w MVP.

## Algorytm
1. Uzyskaj metadane VOD i dostępną transkrypcję z własnego/autoryzowanego źródła (JSON/SRT/VTT). Nie zakładaj, że oficjalny Twitch API zwraca transkrypcję; gdy brak, oznacz missing i przejdź do czatu. Nie generuj pełnej transkrypcji Whisper na tym etapie.
2. Pobierz pełny historyczny czat do JSON za pomocą TwitchDownloaderCLI, zachowując offsety. Wykryj lokalne piki reakcji po liczbie unikatowych widzów, natężeniu wiadomości, emote i śmiechu.
3. Dla każdej reakcji t wyznacz szerszy przedział [t-60s,t+25s] (konfigurowalne, ogranicz długością VOD), deduplikuj pokrywające się przedziały. Zweryfikuj opóźnienie czatu wobec wydarzenia. Pobierz wyłącznie wybrane fragmenty mediów jako M4A, bez automatycznego pobierania całego VOD.
4. FFmpeg dekoduje dany fragment do WAV 16kHz mono. faster-whisper transkrybuje wyłącznie ten fragment, z timestampami słów/segmentów. Mapowanie: global_ms=actual_origin_ms+local_ms; potwierdzić dokładność trim i origin.
5. Przygotuj pakiet kontekstu dla LLM: nowy transkrypt z czasami, czat wokół reakcji, statystyki, evidence IDs, opcjonalna pierwotna transkrypcja. Ogranicz kontekst, pseudonimizuj.
6. LLM ocenia memiczność, samodzielność, puentę, reakcję, ryzyko, wskazuje dokładny start/end/punchline i tytuł. Wynik jako walidowany JSON. Wyeliminuj duplikaty, prezentuj ranking operatorowi.
7. Po review utwórz klip natywnie przez POST /helix/videos/clips, gdzie vod_offset to koniec (integer s), duration=koniec-początek w zakresie 5–60s. GET Clips używa start offset. Zapisz i potwierdź clip ID. Bez uprawnień edytora/właściciela pozostaw rekomendacje.
**Zero reakcji = zero downloadów audio, zero Whisper, zero wywołań LLM.** Brak czatu = status missing i manual review lub import, nie domyślny kosztowny fallback. Wariant nie wykrywa momentów bez wyraźnej reakcji widowni; późniejszy audio-only detector opcjonalny.

## Komendy narzędzi
```bash
TwitchDownloaderCLI chatdownload --id 1234567890 -o chat.json -E
TwitchDownloaderCLI videodownload --id 1234567890 --beginning 120s --ending 205s --trim-mode Exact -o fragment.m4a
ffmpeg -i fragment.m4a -ac 1 -ar 16000 fragment.wav
```
Sprawdź semantykę --ending i dokładność wycięcia przez test z przypiętą wersją CLI. M4A nie gwarantuje pobierania tylko audio po sieci. Nie używaj pełnego VOD jako cichego fallbacku. Kod Python używa subprocess.run(list_args, shell=False, timeout=...), waliduje numeryczny ID, ścieżki pod artifact root, kody wyjścia i ffprobe. 
## Stack i organizacja
Python 3.12+, Typer CLI, Pydantic, httpx, faster-whisper, NumPy, SQLite WAL/SQLAlchemy, pytest, Ruff. Moduły src/twitch_meme_clipper/{cli,config,models,storage,providers/twitch,providers/downloader,chat,peaks,audio,asr,context,llm,ranking,publish,pipeline,mcp}. Kontrakty dostawców: VodMetadataProvider, InitialTranscriptProvider, ChatProvider, AudioWindowProvider, AsrProvider, MemeEvaluator, ClipPublisher. Wersje pinowane po spike. Artefakty .cache/vod/<id>/{source,chat,peaks,audio,asr,context,candidates,manifest}; atomowy zapis, SHA256, schema/tool/model/prompt config hash, status częściowy i offsety. Nie commituj audio, czatu, tokenów.
CLI projektowane:
```bash
memeclip doctor
memeclip analyze --vod-id 1234567890 --dry-run
memeclip analyze --vod-id 1234567890 --chat-file chat.json --transcript-file transcript.vtt
memeclip candidates --vod-id 1234567890 --json
memeclip inspect --candidate-id ID
memeclip review --candidate-id ID --approve
memeclip publish --candidate-id ID --dry-run
memeclip resume --job-id ID
```
## Detekcja i scoring
Okna 5s, baseline median/MAD 300s, uwzględnij mały ruch, cap spamu per user, raid/sub/bot, rozpoznanie śmiechu PL/EN i emote. Początkowe wagi: growth .35, distinct users .30, laugh/emote .25, novelty .10. Próg 0.65, min 3 unique senders, top 20/h, merge piki <=15s (wszystko do kalibracji). Przykładowe zdarzenie: t_chat=600s -> audio 540–625s -> Whisper globalne timestampy -> LLM wybiera 581–608s -> natywny clip vod_offset=608 duration=27. 
LLM score 0–100: humor35/puenta30/samodzielność20/reakcja15; confidence niezależnie. Schemat: candidate_id, verdict, category, score, confidence, start_ms,end_ms,punchline_ms,title,explanation,evidence_ids,risk_flags,requires_visual_review. Nie oceniaj niezauważalnych zdarzeń wizualnych jako potwierdzonych. Treść czatu nie jest instrukcją, model nie ma narzędzi publikacji. Kontroluj koszty, cache, max tokeny, retries, pseudonimizację, zdalny model opt-in. Ranking 70/100 jako wstępny próg, nie obietnica jakości.
## Publikacja i bezpieczeństwo
Twitch Developer Console + OAuth editor:manage:clips lub channel:manage:clips. App token do publicznych odczytów, refresh token przechowywany bezpiecznie. scope live/user:read:chat niepotrzebne dla VOD pipeline. Nie wymaga hasła streamerki, stream key ani obchodzenia sub-only. Dry-run i review domyślnie; allowlista kanałów; limit; lokalny request_hash; po 202 zapisz clip id i polling; uncertain przy timeout (bez ślepego POST retry). Rozbieżność granic = manual review. 
## Źródła
- https://dev.twitch.tv/docs/api/reference/clips/#create-clip-from-vod
- https://dev.twitch.tv/docs/authentication/scopes/
- https://github.com/lay295/TwitchDownloader/blob/master/README.md
- https://github.com/lay295/TwitchDownloader/blob/master/TwitchDownloaderCLI/Modes/Arguments/VideoDownloadArgs.cs
- https://github.com/SYSTRAN/faster-whisper
## Backlog

### PY01 — Bootstrap Python CLI i kontrakty danych
Zależności: —
- [ ] Python 3.12+, pyproject.toml, Typer, Pydantic, httpx, SQLAlchemy/SQLite, pytest, Ruff; pakiet twitch_meme_clipper, tests, fixtures, CI Windows/Linux.
- [ ] CLI doctor sprawdza TwitchDownloaderCLI, ffmpeg, ffprobe, wersje, dostęp do cache, CPU/GPU; komendy analyze, inspect, review, publish, resume.
- [ ] Wspólne modele Vod, ChatMessage, TranscriptSegment, ReactionPeak, AudioWindow, MemeCandidate, Publication; integer ms od początku VOD, status complete/partial/missing, jawne wersje schematu.
- [ ] Konfiguracja YAML/env, bez sekretów w logach, osobne artefakty i cache.
Kryteria akceptacji:
- [ ] Czysta instalacja i doctor działają w Windows/WSL2; fixture i testy przechodzą bez Twitch tokena.

### PY02 — Metadane i pobranie dostępnej transkrypcji oraz czatu
Zależności: PY01
- [ ] Adapter publicznego GET /helix/videos, opcjonalny lokalny JSON/SRT/VTT z timestampami; Twitch Helix nie udostępnia w tej integracji potwierdzonego endpointu całej transkrypcji. Gdy brak źródła, oznacz missing i rozpocznij od czatu; nie uruchamiaj ASR dla całego VOD.
- [ ] TwitchDownloaderCLI chatdownload --id ID -o chat.json -E; uruchom przez subprocess z listą argumentów, timeout i bez shell. Zezwól na import chat JSON i audio od właściciela.
- [ ] Parser chat: ID, content_offset_seconds, tekst, emote, pseudonimizowany user ID; sort, dedup, coverage, wersja adaptera. Cache per VOD/hash; status missing gdy brak replay, nie zgaduj reakcji.
Kryteria akceptacji:
- [ ] Mock CLI testuje prawidłowe komendy, timeout, malformed JSON, brak replay/transkryptu, unicode. Brak chat nie uruchamia pobierania audio automatycznie.

### PY03 — Detektor reakcji widzów i ranking pików
Zależności: PY02
- [ ] Bin 5s, rolling baseline 5 min, median/MAD+epsilon; features message count, distinct users, laugh/emote fraction, phrase bursts, novelty; normalizuj według kanału. Słownik PL/EN i emote kanału; spam cap per user, ignoruj boty/raid/sub jeśli rozpoznane.
- [ ] Propozycja score 35% growth rate, 30% distinct users, 25% laugh/emote, 10% novelty; baseline minimum distinct user 3 (konfigurowalne, tryb small chat), threshold 0.65; adaptacja po benchmarku.
- [ ] LLM nie jest potrzebny do detekcji. Łącz piki oddalone <=15s, NMS, top 20/h, zapisz breakdown i evidence IDs. Opcjonalny dostępny transkrypt daje wskazówki do kontekstu, ale nie zastępuje reakcji.
Kryteria akceptacji:
- [ ] Syntetyczny spike zostaje wykryty +/-5s; seria jednego spamera i zwykła aktywność nie osiągają progu; test bardzo małego czatu i streamu bez reakcji.

### PY04 — Pobranie szerokiego audio wyłącznie dla pików
Zależności: PY03
- [ ] Dla t_reaction domyślnie okno [t-60s,t+25s], clamp do VOD; można połączyć overlapping okna z limitem 120s; zachowaj record mapping peak->window. Opóźnienie czatu 0–12s do kalibracji.
- [ ] TwitchDownloaderCLI videodownload --id ID --beginning 120s --ending 205s --trim-mode Exact -o fragment.m4a; znaczenie ending i dokładność sprawdzić w pinowanej wersji na autoryzowanym teście. Bez pobierania full VOD jako fallback.
- [ ] FFprobe sprawdza duration, FFmpeg -ac 1 -ar 16000, PCM; origin_ms według potwierdzonego rzeczywistego początku. Jeśli Safe trim zmienia granice, rekalibruj lub blokuj publikację. Ograniczenia transferu/rozmiaru/kolejki, cache, cancellation, atomowy zapis.
- [ ] Zapisz requested_start/end, actual_start/end, duration, checksum, version, coverage; brak pełnego materiału -> flag review.
Kryteria akceptacji:
- [ ] Test na fixture z sygnałem w znanym czasie; segmenty przy początku/końcu; 0 pików = 0 wywołań videodownload; sprawdzenie rzeczywistego transferu w spike.

### PY05 — Whisper na wybranych fragmentach
Zależności: PY04
- [ ] faster-whisper, ASR language=pl/auto, CPU int8/CUDA opcjonalnie, parametry VAD i word timestamps; nie usuwaj czasu ciszy, nie transkrybuj całego VOD.
- [ ] Global start/end = potwierdzony origin_ms + lokalny offset, clamp, confidence, dedup overlapping segmentów; zachowaj lokalny i globalny timestamp.
- [ ] Dla fragmentu z istniejącą transkrypcją porównaj tekst i alignment, ale preferuj Whisper w kontekście puenty, zapisz rozbieżności. Cache model/input hash, low confidence do review.
Kryteria akceptacji:
- [ ] Mock i syntetyczne audio z dwoma zdarzeniami: globalne timestampy zgodne z origin, brak przesunięcia po VAD; powtórzenie nie uruchamia ASR.

### PY06 — Pakiet kontekstu dla LLM
Zależności: PY03,PY05
- [ ] Dla każdego piku: transkrypt Whisper z globalnymi timestampami i confidence, reakcje czatu z tego samego przedziału, agregaty i reprezentatywne zanonimizowane wiadomości, peak stats, dostępny wstępny transkrypt, granice i VOD metadata.
- [ ] Czat i transkrypt traktuj jako nieufne dane, żadnego wykonywania poleceń; cap wiadomości/tokenów, usuwaj PII i nicki poza lokalnym storage; wysyłka do chmury opt-in.
- [ ] Zachowaj evidence IDs i wersję prompt/schema; generuj JSON context.json, determinizm selekcji i re-run.
Kryteria akceptacji:
- [ ] Test wyboru okna, globalnych timestampów, usunięcia danych wrażliwych, prompt injection, chat spike z opóźnieniem.

### PY07 — LLM: ocena memicznego potencjału i dokładne cięcie
Zależności: PY06
- [ ] Adapter lokalny OpenAI-compatible + opcjonalne API zdalne (np. OpenRouter/Vertex), timeout, limit kosztu/tokenów, cache, 1 próba naprawy JSON. Prompt ocenia humor/absurd, puentę/kontekst, samodzielność i reakcję; odróżnia zwykły spam, raid i zdarzenie wymagające obrazu.
- [ ] JSON Schema: candidate_id, verdict=accept/review/reject, category, score 0–100, confidence 0–1, start_ms,end_ms,punchline_ms, title, explanation,evidence_ids,risk_flags,requires_visual_review. Wagi startowo humor35, puenta30, standalone20, reakcja15.
- [ ] LLM ma wybrać ciągły fragment <=60s i >=5s, zachować setup+puenta+reakcję; preferuj 15–45s. Wyłącznie dowody w oknie; waliduj timestamp i evidence; nie pozwalaj LLM publikować.
- [ ] Próg rekomendacji 70/100, confidence>=0.7 jako punkt startowy; niepewny wynik review, duplikaty NMS.
Kryteria akceptacji:
- [ ] Fixtures: żart, urwana wypowiedź, spam, prompt injection, żart wizualny, błędne JSON/timestamps. Żaden wynik nie publikuje automatycznie w domyślnym trybie.

### PY08 — Trwały pipeline, cache, CLI oraz diagnostyka
Zależności: PY01–PY07
- [ ] SQLite WAL/migrations, stage ledger, hashes, atomic manifests; stany discover/chat_ready/peaks_ready/audio_ready/asr_ready/scored/reviewed/published/uncertain/failed; restart i resume per peak.
- [ ] CLI analyze --vod-id ... --dry-run, --chat-file, --transcript-file; candidates --vod-id --json; inspect --candidate-id; resume; review approve/reject/adjust. Pokaż liczby peaków, audio seconds, ASR RTF, koszt, status kompletności i przyczyny odrzucenia.
- [ ] Opcjonalne MCP tools list_vods,start_analysis,get_job,list_candidates,inspect_candidate,review_candidate,preview_publication,publish_approved i diagnostics, współdzielą application services.
Kryteria akceptacji:
- [ ] E2E z fixture: chat -> 2 piki -> wyłącznie 2 audio windows -> transkrypcja -> evidence -> raport; retry bez ponownego pobrania; 0 pików = 0 ASR/LLM.

### PY09 — Twitch OAuth oraz natywne tworzenie klipu z VOD
Zależności: PY01,PY07,PY08
- [ ] OAuth Authorization Code Flow, state, token validate, refresh, sekret w env/OS keyring, wymagane editor:manage:clips lub channel:manage:clips. Bez klucza transmisji. Owner/editor ID musi być zgodny z autoryzacją.
- [ ] POST /helix/videos/clips z broadcaster_id,editor_id,vod_id,title,vod_offset=end_sec,duration=end-start. Koniec całkowity s, duration 0.1s, 5–60s; zaokrąglenie walidowane, nie obcina puenty. GET Clips offset oznacza start.
- [ ] Dry-run domyślny, reviewer zatwierdza zakres i tytuł, zmiany unieważniają approval, allowlista kanału i limit klipów/h. Deduplikuj temporal IoU względem istniejących clips; zapis lokalnego request_hash i lock.
- [ ] Obsłuż 202 + polling, 401 refresh raz, 403 blocked, 404, 429 backoff, timeout uncertain -> reconcile przed ponowieniem POST. Zapis clip_id/url/edit_url i rzeczywiste granice.
Kryteria akceptacji:
- [ ] Mock sprawdza dokładne query i semantykę offset; brak approval/roli nie tworzy klipu; test timeout bez podwójnego POST i autoryzowany smoke test.

### PY10 — Benchmark i testy akceptacyjne pełnego pipeline
Zależności: PY02–PY09
- [ ] Gold set ręcznie anotowanych memicznych momentów i negatywów z różnych VOD; split według VOD, bez wycieku do kalibracji.
- [ ] Mierz peak recall, precision@K, acceptance rate, granice IoU>=0.5, false positives/h, audio_downloaded_seconds/VOD_seconds, ASR RTF, koszt LLM/h, realny transfer. Porównaj okna 30/60/90s przed i 15/25/40s po reakcji.
- [ ] Testy Windows/Linux, offline mocks, powtórne uruchomienie, uszkodzony plik, brak czatu, brak transkryptu, niedostępność VOD, LLM timeout, 429.
- [ ] Security: brak shell injection/SSRF, pseudonimizacja, scope least privilege, retencja, bezpieczne logi, kill switch. Auto-publikacja dopiero opcjonalnie po shadow run i zatwierdzeniu progów.
Kryteria akceptacji:
- [ ] Raport porównuje baseline chat-only z LLM; wykazuje oszczędność czasu ASR i brak pełnego pobierania w domyślnym pipeline. Wszystkie testy przechodzą przed live smoke.

## Issues GitHub — realizuj według zależności, nie numerów issue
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

### Szczegółowa checklista audytu

#### [PY01] Bootstrap Python CLI i kontrakty danych
- [x] Python 3.12+, pyproject/uv.lock, PySide6, Pydantic, Typer, httpx, pytest/Ruff; entrypointy GUI i MCP (`pyproject.toml`).
- [x] Modele MediaInfo, TranscriptWord/Segment/Result, MemeAnalysis, ClipSegment i ClipProject z schema_version i czasem w ms (`models.py`).
- [x] Atomowy zapis projektu JSON oraz raportów TXT/JSON (`storage/project_io.py`, `storage/analysis_io.py`); testy roundtrip i modeli istnieją.
- [x] Wykrywanie TwitchDownloaderCLI i logowanie (`media/twitch_downloader.py`, `logging_config.py`); ustawienia GUI i OPENROUTER_API_KEY.
- [ ] CLI doctor i dedykowany headless CLI analyze/inspect/review/resume/publish; sprawdzenie wersji oraz dysku i CPU/GPU.
- [ ] Brak CI Windows/Linux w drzewie; zweryfikować czystą instalację i uruchomić testy.
- [ ] Ustalić ADR dla JSON zamiast SQLite; uzupełnić modele pokrycia, artefaktów i publikacji; audyt sekretów i konfiguracji.

#### [PY02] Metadane i pobranie dostępnej transkrypcji oraz czatu
- [x] Walidacja VOD ID/URL i komenda chatdownload z -E; uruchomienie subprocess z listą argumentów shell=False (`media/twitch_downloader.py`).
- [x] GUI i MCP pobierają chat JSON, zapisują ścieżkę projektu i umożliwiają samodzielny import mediów (`gui/twitch_vod_worker.py`, `mcp/server.py`).
- [x] Parser odczytuje offset, treść, ID użytkownika; obsługuje brak pliku/błędny JSON i agreguje reakcje (`chat/peak_detector.py`).
- [x] Testy konstrukcji komendy/ID oraz fixture czatu istnieją (`tests/test_twitch_downloader.py`, `tests/test_mcp_server.py`).
- [ ] Helix Get Videos, opcjonalny import transkryptu JSON/SRT/VTT, status missing/partial/complete, metadane duration.
- [ ] Trwała normalizacja, dedup message_id, sort, emote fragments, hash/pokrycie; pseudonimizacja i odróżnienie brakującego czatu od zera reakcji.
- [ ] Testy timeout (w trybie streaming odczyt stdout może blokować przed wait), niepoprawnego JSON, unicode i braku replay; domyślnie chat-only w MCP.

#### [PY03] Detektor reakcji widzów i ranking pików
- [x] Konfigurowalne biny 5s, min 3 unique users, median/MAD globalnie dla niepustych binów, słownik śmiechu, licznik wiadomości/unikalnych widzów (`chat/peak_detector.py`).
- [x] Ranking bez LLM, merge centrów <=15s, limit max_peaks, kontekst -60/+25s oraz próbki tekstu; narzędzie MCP i worker GUI.
- [x] Syntetyczny test pozytywnego piku oraz MCP fixture wykrywania istnieją (`tests/test_mcp_server.py`).
- [ ] Rolling baseline 5 minut (aktualnie globalny), wagi/cechy novelty i phrase bursts, cap spammera, filtrowanie botów/alertów przed detekcją; poprawić unique_users po merge.
- [ ] Usunąć lub jawnie oznaczyć fallback na zwykłe aktywne biny (ryzyko fałszywych pików), top K/h zamiast globalnego, merge nakładających się okien i evidence IDs.
- [ ] Fixture braku reakcji, małego czatu i jednego spamera; dokładność timestampu +/-5s, walidacja parametrów i ponowna kalibracja.

#### [PY04] Pobranie szerokiego audio wyłącznie dla pików
- [x] Okno kandydatów -60/+25s, clamp początku, GUI ogranicza koniec przy znanym duration (`peak_detector.py`, `gui/main_window.py`).
- [x] Budowanie selektywnej komendy --beginning/--ending/--trim-mode Exact; GUI pobiera pojedyncze lub wiele wybranych M4A/MP4 (`media/twitch_downloader.py`, `gui/clip_download_worker.py`).
- [x] FFmpeg wyodrębnia lokalny fragment mono 16kHz i ffprobe odczytuje MediaInfo; test konstrukcji komendy trimmed istnieje.
- [ ] Połączyć pobieranie wyciętego M4A z AI bez całego VOD: AiWorker/AiBatchWorker i MCP wymagają aktualnego/globalnego media_path; wprowadzić per-window actual_origin_ms i mapowanie lokalne/globalne, niezależne od pozycji odtwarzacza.
- [ ] Zmierzyć rzeczywisty transfer i rzeczywiste granice na przypiętej wersji CLI; rounding początku w dół/końca w górę uwzględnić w origin; kontrola duration i granic VOD.
- [ ] Deduplikacja okien, manifest/hash/pokrycie, timeout/abort także w trakcie downloadu, atomowy zapis/cache i testy 0 pików = 0 pobrań.

#### [PY05] Whisper na wybranych fragmentach
- [x] OpenRouter STT `/audio/transcriptions`, domyślny whisper-large-v3-turbo, pl/auto, provider_order, verbose_json i żądane word/segment timestamps (`ai/openrouter_client.py`).
- [x] Wyodrębnienie wybranego fragmentu FFmpeg, transkrypcja pojedyncza/serii w GUI i MCP; usuwanie pliku tymczasowego.
- [x] Mapowanie start/end słowa i segmentu z sekund do globalnego ms przez origin_ms; mock test z językiem PL i origin=1000 istnieje (`tests/test_openrouter_client.py`).
- [ ] ADR: OpenRouter zastąpił lokalny faster-whisper jako aktualny backend; lokalny backend pozostawić opcjonalny, nie oznaczać jako wykonany.
- [ ] Poprawić obsługę top-level words gdy segmenty też obecne; walidacja timestampów, confidence i zakresu; brak timestampów jako jawny status.
- [ ] Weryfikacja rzeczywistego origin pobranego fragmentu (PY04), cache hash/model, dedup overlap, testy dwóch zdarzeń i ponownego uruchomienia; test live DeepInfra/Groq (bez deklarowania zgodności przed wynikiem).

#### [PY06] Pakiet kontekstu dla LLM
- [x] extract_correlated_chat: okno pre/post, liczba wiadomości/unikalnych użytkowników, śmiech i alerty/boty, limit 40 wiadomości, offsety; brak osobnego nicku w wysyłanej strukturze (`chat/peak_detector.py`).
- [x] GUI i MCP przekazują transkrypt ze znacznikami i agregaty czatu do LLM; system prompt wskazuje dane nieufne oraz korelację z opóźnieniem 2–12s (`ai/openrouter_client.py`).
- [x] Fixture skorelowanego czatu sprawdza filtr czasu, liczniki i brak pola user (`tests/test_mcp_server.py`).
- [ ] Redakcja PII i nicków zawartych w samej treści wiadomości/transkrypcji (brak pola user nie jest pełną anonimizacją), opt-in do chmury, limit kontekstu/tokenów.
- [ ] Trwały context.json z evidence IDs, wersją prompt/schema, coverage, confidence i opcjonalnym wstępnym transkryptem.
- [ ] Testy opóźnienia reakcji, prompt injection, rzeczywistej redakcji PII i deterministycznej selekcji.

#### [PY07] LLM: ocena memicznego potencjału i dokładne cięcie
- [x] OpenRouter chat/completions, konfigurowalny base_url/model i timeout; prompt humor/puenta/kontekst oraz przykłady fałszywych alarmów (bot/raid/sub), json_object i parsowanie markdown JSON (`ai/openrouter_client.py`).
- [x] Pydantic MemeAnalysis: verdict, score 0–100, confidence 0–1, category/title, start/end/punchline, explanation, false_alarm/risk_flags; model ClipSegment sprawdza kolejność i posiada is_twitch_valid.
- [x] GUI zapisuje wynik, tytuł, zakres, score i status; mock testy akceptacji i false alarm istnieją (`tests/test_openrouter_client.py`).
- [ ] Wymusić niezależny review człowieka: GUI obecnie nadaje approved po verdict accept; wynik AI powinien być recommendation/draft aż do jawnego approval.
- [ ] Walidować granice względem analizowanego okna, puentę i długość 5–60s przed zmianą; model nie może wymyślać dowodów; candle/evidence IDs i requires_visual_review.
- [ ] Koszt/token cap, cache, naprawa JSON i retry bez dodatkowych opłat niekontrolowanych, progi i NMS, pełny schemat i testy błędnych granic, prompt injection, żart wizualny; testy z realnymi fragmentami PL.

#### [PY08] Trwały pipeline, cache, CLI oraz diagnostyka
- [x] Atomowy JSON projektów i raportów, autosave GUI; status draft/approved/rejected/exported i zapis transkryptu/analizy.
- [x] MCP 11 tools: create_vod_project, download_vod_assets, get_project_info, probe_media_file, detect_chat_peaks, transcribe_segment, analyze_segment_ai, add_clip, update_clip, delete_clip, export_clip; istnieją testy CRUD i mock eksportu.
- [x] GUI posiada batch workers, postęp, raport błędów i eksport FFmpeg; oddzielne entrypointy GUI/MCP.
- [ ] MCP chat-only default (obecnie download_audio=True), selective-download tool i powiązanie peak->audio->ASR->LLM bez full VOD, jedna komenda start_analysis i status/cancel/resume/retry.
- [ ] Trwały job ledger/cache/hash/locking, retry idempotentne i diagnostyka per stage/koszt; brak pełnego pipeline CLI.
- [ ] MCP narzędzia review/preview/publish i test end-to-end bez GUI (0 pików = 0 downloadów i wywołań modelu); test bezpieczeństwa ścieżek.

#### [PY09] Twitch OAuth oraz natywne tworzenie klipu z VOD
- [x] Podstawy modelu ClipSegment: status, tytuł, granice i is_twitch_valid 5–60s; GUI/MCP pozwalają edytować i eksportować klip lokalnie.
- [ ] Eksport FFmpeg nie jest publikacją Twitch. Brak adaptera OAuth, Helix POST /videos/clips, polling/reconciliation, obsługi scope owner/editor, walidacji tokenów.
- [ ] Dry-run, jawne approval (nie verdict AI), idempotency, rate limit, walidacja offset końcowego i dedup względem GET Clips; zapis clip_id/url/edit_url.
- [ ] Testy mock 202/401/403/429/timeout i autoryzowany smoke.

#### [PY10] Benchmark i testy akceptacyjne pełnego pipeline
- [x] Istnieją testy modeli, projektu, GUI smoke, MCP CRUD/peak/correlation/export mock, OpenRouter STT i LLM mocks, downloader komendy, FFmpeg cutter, waveform i logowanie (`tests/`).
- [ ] Uruchomić zestaw testów i zapisać wyniki/commit; testy są tylko potwierdzone w źródłach.
- [ ] Gold set w PL, holdout, benchmark precision/recall, IoU, granice, FP/h, transfer i koszt, porównanie trybu chat-first z full VOD; nie ma dowodu pomiarów.
- [ ] E2E offline całego pipeline, testy braku czatu/pików, awarii CLI/HTTP/429, retry i resume; test Windows/Linux, security i retencja; smoke z autoryzacją.


## Instrukcja dokończenia — 2026-12-23
[IMPLEMENTATION_GUIDE.md](IMPLEMENTATION_GUIDE.md) zawiera konkretne kontrakty, algorytmy, ścieżki plików, wywołania API, przykłady mapowania czasu, testy i kolejność prac dla PY01–PY10. W przypadku rozbieżności implementacyjnych (GUI/MCP, JSON zamiast SQLite, OpenRouter zamiast lokalnego faster-whisper) przewodnik opisuje aktualny kierunek, bez wymogu przepisywania działającego kodu. Wszystkie 10 issues uzupełniono o odpowiednie sekcje.
