> **ARCHIWUM — pierwotna architektura, nie jest aktywnym planem implementacji.**
> Obowiązuje [PYTHON_IMPLEMENTATION.md](PYTHON_IMPLEMENTATION.md), Python CLI, reakcje czatu przed selektywnym pobieraniem audio i Whisper. Poprzedni wariant .NET/pełne audio zachowano wyłącznie jako materiał referencyjny. Realizuj tylko aktywne issues PY01–PY10.

# Twitch Meme Clipper — specyfikacja techniczna i plan implementacji

Status: projekt do implementacji; 2026-12-22. Repozytorium prywatne. Nie uruchomiono publikacji.

## Cel i zakres
Automatyczne wykrywanie krótkich, zabawnych, absurdalnych lub angażujących momentów z Twitch VOD, ranking kandydatów, ustalenie kontekstu i puenty oraz publikacja natywnego klipu Twitch. MVP analizuje **audio i historyczny czat**, bez pobierania pełnego obrazu; wideo to opcjonalny etap dla kandydatów zależnych od obrazu. Obsługa polskiego, konfigurowalna dla innych języków. Wynik nie jest gwarancją viralowości.
Użytkownicy: właściciel kanału/edytor (publikacja), operator (analiza/review), obserwator (odczyt). Tryb bez uprawnień publikacji pozostaje przy rekomendacjach i linkach czasowych. Nie zbieramy prywatnych/niedostępnych materiałów.

## Architektura i stack
- .NET 10 ASP.NET Core, EF Core, BackgroundService + trwałe zadania PostgreSQL, integracja Twitch i MCP. Python worker (faster-whisper, FFmpeg/FFprobe, NumPy; CPU/GPU), wywoływany poprzez kontrakt JSON/manifest i proces bez shell. React/TypeScript panel review po MVP CLI/MCP.
- Docker Compose na Linux/WSL2; Windows CLI wspierany. PostgreSQL jako źródło prawdy, lokalny wolumen artefaktów z opcjonalnym adapterem S3. Brak Redis/Kafka w MVP.
- Moduły: src/{Domain,Application,Infrastructure,Api,Worker,Mcp}, analyzer/, web/, contracts/, tests/{unit,integration,e2e,fixtures}, docs/, deploy/. Abstrakcje IVodSource, IChatSource, ITranscriber, IFeatureExtractor, ICandidateGenerator, ILlmEvaluator, IClipPublisher, IArtifactStore.
- Jednolity przepływ: discover -> ingest(audio/chat równolegle) -> normalize -> transcribe + features -> fuse -> propose -> evaluate -> review -> publish -> reconcile -> feedback. Stan i wersje każdego etapu oddzielnie. Brak czatu oznacza pracę w trybie audio-only z niższą pewnością, nie zero sygnału.

## Integracja i dane wejściowe
Developer Console: https://dev.twitch.tv/console/apps. OAuth Authorization Code Flow; Client ID, Client Secret wyłącznie backend, redirect URI, state, szyfrowany refresh token, walidacja i rotacja. Do publicznego katalogu VOD/klipów app access token; do natywnego tworzenia z VOD user token z editor:manage:clips (edytor) lub channel:manage:clips (właściciel), editor_id zgodny z użytkownikiem tokena. Rola moderatora/VIP nie wystarcza. clips:edit dla innego endpointu live, niepotrzebny w MVP. user:read:chat jest opcjonalny dla przyszłego EventSub live, nie daje archiwalnego czatu. Nie potrzebujemy stream key ani danych finansowych.
Get Videos: GET /helix/videos?user_id=...&type=archive (pagination). Katalog VOD: ID, broadcaster_id, created_at, duration, language, URL, status dostępności. GET /helix/clips?broadcaster_id=... z paginacją i zakresem dat; dopasowanie video_id i offset.
TwitchDownloaderCLI (zewnętrzny, nieoficjalny adapter; przyszła kompatybilność niegwarantowana):
```powershell
$vodId = "1234567890"
.\TwitchDownloaderCLI.exe videodownload --id $vodId -o "${vodId}.m4a"
.\TwitchDownloaderCLI.exe chatdownload --id $vodId -o "${vodId}_chat.json" -E
ffmpeg -i "${vodId}.m4a" -ac 1 -ar 16000 "${vodId}.wav"
```
M4A to wynik audio, nie gwarancja audio-only transferu. Zmierzyć transfer i zgodność timeline; alternatywne wejście to pliki nagrania z prawem do przetwarzania. Replay chat może nie istnieć. Oznaczyć brakujące/muted fragmenty. Pobierać tylko materiały dostępne legalnie i zgodnie z uprawnieniami. Zero omijania ograniczeń. Duże VOD dzielić na chunki, nie trzymać wielogodzinnego WAV w pamięci, limity dysku i czasu. Pin wersji zależności po spike.
## Model danych
Wszystkie timestampy jako integer ms od faktycznego początku VOD; przedziały [start_ms,end_ms), UTC dla dat absolutnych. Manifest artifact: id,vod_id,stage,uri,sha256,bytes,format,tool_version,config_hash,coverage,status. 
- channels(id, login, allow_publish, config_version, timezone); vods(id, broadcaster_id, duration_ms, created_at, source_url, ingest_status).
- jobs(id,vod_id,stage,status,attempt,lease_until,heartbeat,error_code,progress,config_hash); artifacts jak wyżej. Unikalny klucz etapu i hash wejścia, leasing i retry z backoff.
- chat_messages(vod_id, message_id, offset_ms, user_hash, text, emote_ids); transcript_segments(vod_id, start_ms,end_ms,text,confidence,words,model_version); feature_windows(vod_id,start_ms,end_ms,feature_values,coverage,version).
- candidates(id,vod_id,start_ms,end_ms,punchline_ms,score,confidence,category,reason,evidence_ids,risk_flags,status,title,algorithm_version); publications(candidate_id,request_hash,clip_id,status,requested_bounds,observed_bounds,url,edit_url,error); feedback(candidate_id,rating,reason,corrected_bounds,created_at); audit_events(actor,action,entity,time,correlation_id).
- Unikatowa publikacja per request_hash; transakcja claim/outbox; stany queued/running/succeeded/failed/blocked/cancelled; review pending/approved/rejected; publish pending/submitted/confirmed/uncertain/failed. Zmiana granic/tutułu unieważnia approval.
## Analiza audio i czatu
Chat parser: content_offset_seconds -> ms, sort/dedup message_id; zachowaj emote fragments i pseudonimizuj user. Okna 5s/15s; rolling baseline 300s, odporne median/MAD (epsilon przy zerze). Cechy: message rate, unique senders, growth, laugh/emote fraction, phrase bursts, novelty, share of distinct responders. Zmniejsz wagę spammerów, botów, sub/raid alertów. Słownik kanału PL/EN np. xD, KEKW, LUL. Próg w małym czacie zależy od liczby unikatowych osób.
Audio: normalize PCM 16 kHz mono; ASR faster-whisper CPU int8 albo GPU po benchmarku. VAD z zachowaniem oryginalnego czasu; 10–20 min chunk + overlap, merge timestampów i tekstu. Cechy relatywnego RMS/peak, nagłe zmiany głośności, pauzy, tempo mowy, klasyfikator śmiechu/krzyku po walidacji. Muzyka i gameplay audio mogą być zakłóceniem; krzyk nie jest sam w sobie memicznością.
Alignment: sparuj eventy audio/ASR z pikami reakcji czatu w rozsądnym konfigurowalnym oknie (startowo 0–12s opóźnienia); zapisz offset, dane i jakość dopasowania, nie przesuwaj pierwotnych timestampów; niska pewność -> brak korekty.
## Ranking i segmentacja
Seed score 0–100, proponowane wagi: 40% chat, 35% acoustic, 25% semantic/lexical. Cechy normalizować w obrębie kanału/VOD; brakujące sygnały wyłączyć z mianownika i obniżyć confidence. Dodatkowa ścieżka audio/ASR oraz chat-only; NMS dla temporal IoU >0.5, łączenie pików w tej samej puencie. Początkowo max 20 kandydatów/h do LLM, max 5 rekomendacji/h, parametry konfigurowalne, weryfikowane eksperymentalnie. Rozszerz kontekst ±45s wokół piku, wybierz ciągłą wypowiedź, setup, puentę i reakcję. Preferuj 15–45s, twarde granice 5–60s i zakres VOD.
LLM (lokalny OpenAI-compatible lub zdalny adapter OpenRouter/Vertex/inna platforma): wyłącznie kandydaci, nie całe wielogodzinne nagranie, schemat JSON, wersja modelu/prompt, limit tokenów i kosztu, cache. Wejście timestampowane segmenty tekstu, agregaty czatu, cechy audio, evidence ID. Nieufna treść nie jest instrukcją, nie nadajemy modelowi uprawnień do publikacji. Ocena 0–100 za humor 35%, puentę/kontekst 25%, samodzielność 20%, reakcję 20%; final score 0.25 seed+0.75 LLM. Confidence oddzielnie. Zwróć category, explanation, title, start/end/punchline, evidence_ids, risk_flags, requires_visual_review; waliduj zakres i źródła, nie wymyślaj zdarzeń. Brak pewności -> manual review. Flagi np. prywatne informacje, nękanie, urwany kontekst, żart tylko wizualny. Żaden wynik nie wywołuje publikacji sam.
## Publikacja
POST https://api.twitch.tv/helix/videos/clips, parametry URL editor_id,broadcaster_id,vod_id,vod_offset,duration,title; nagłówki Authorization: Bearer, Client-Id. **vod_offset w CREATE oznacza koniec klipu**; w GET Clips początek. Przykład start=120s, end=152s -> vod_offset=152,duration=32. API przyjmuje koniec całkowity w sekundach, duration 5–60s, precyzja 0.1. Wylicz end_sec=ceil(end_ms/1000) ograniczone do pełnych sekund długości VOD, duration zaokrąglaj zgodnie z kontraktem; kontroluj utratę puenty i odrzuć niewykonalne granice zamiast je bezgłośnie obciąć. Tytuł krótki, adekwatny, bez wymyślonych cytatów. 
202 oznacza rozpoczęcie, nie potwierdzenie. Zapisz Clip ID i edit_url, sprawdzaj Get Clips z backoff i kontrolą limitów; status uncertain przy braku potwierdzenia, bez ślepego ponowienia POST. Reconcile na podstawie ID, VOD, granic, creator/title; niepewność = operator. 400 walidacja, 401 refresh raz, 403 brak roli/ograniczenia, 404 VOD niedostępny, 429 respektuj limit/reset, 5xx retry wyłącznie dla bezpiecznych odczytów lub po reconciliacji. Zapis actual bounds. Dry-run domyślny, approval per candidate, allowed channel, limit publikacji, kill switch. Opt-in auto tylko po ewaluacji i shadow run.
## Interfejsy
REST: POST /v1/jobs {vod_id,config_version}; GET /jobs/{id}, POST cancel/retry/resume, GET /vods/{id}/candidates, GET /candidates/{id}/evidence, PATCH /candidates/{id}, POST approve/reject/preview-publish/publish. Idempotency-Key dla mutacji; auth i RBAC. CLI: doctor, ingest, analyze, candidates, inspect, review, publish --dry-run (JSON stdout, log stderr). MCP: list_vods,start_analysis,get_job,inspect_artifacts,get_timeline,list_candidates,explain_candidate,review_candidate,preview_publication,publish_approved,get_diagnostics,retry_stage. MCP korzysta z Application services i nie ma wyjątków od approval. Wszystkie narzędzia mają schemat wejścia/wyjścia, błędy typowane, paginację i correlation ID. 
Panel React: ranking, źródłowe linki czasowe, timeline, transkrypt i czat, odtwarzanie audio, edycja granic/tytułu, akceptacja/odrzucenie, status publikacji. Brak czatu i brak obrazu wyraźnie oznaczone.
## Testy i operacje
Unit (parser, offset, scoring, NMS, granice, stany), integration (PostgreSQL, subprocess, mocked Helix/LLM: 401/403/429/timeout/invalid JSON), contract (JSON Schema i MCP), e2e na syntetycznym VOD fixture bez sieci, ręczny autoryzowany smoke. Fixtures bez realnych danych użytkowników. CI testy na Linux i CLI Windows. Golden set z ręcznie oznaczonymi pozytywami/negatywami; split VOD/time, precision@K, recall IoU>=0.5, błąd granic, acceptance rate, FP/h, real-time factor, koszt/h, procent pokrycia. Progi jakości po baseline, a nie arbitralna gwarancja. Przy views skorygować wiek klipu i ekspozycję; feedback nie jest dowodem przyczynowości.
Konfiguracja: TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET (secrets store), DB_CONNECTION, ARTIFACT_ROOT, DOWNLOADER_PATH, FFMPEG_PATH, ASR_MODEL, ASR_DEVICE, LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL, LLM_API_KEY, MAX_LLM_COST_PER_JOB, MAX_CANDIDATES_PER_HOUR, MAX_CLIPS_PER_HOUR, PUBLISH_MODE=review, RETENTION_DAYS. Bez prawdziwych tokenów w Git. Logi strukturalne/OTel, metryki RTF, retries, rate limit, costs, disk, queue age, stage latency; diagnostyka per job, backup i restore. Redakcja logów, minimalna retencja, pseudonimizacja chat user, zdalny LLM opt-in i tylko niezbędny kontekst, brak publikacji poufnych treści. 
## Źródła i otwarte ryzyka
- https://dev.twitch.tv/docs/api/reference/clips/#create-clip-from-vod
- https://dev.twitch.tv/docs/authentication/scopes/
- https://dev.twitch.tv/docs/api/reference/
- https://dev.twitch.tv/docs/chat/authenticating/
- https://github.com/lay295/TwitchDownloader/blob/master/README.md
- https://github.com/lay295/TwitchDownloader/blob/master/TwitchDownloaderCLI/Modes/Arguments/VideoDownloadArgs.cs
- https://github.com/SYSTRAN/faster-whisper
Dokumentacja Twitch potwierdza endpoint i offset; faktyczna autoryzacja, download replay, opóźnienie czatu, transfer M4A, koszt i jakość wymagają spike. Brak oficjalnego historycznego chat replay endpoint w opisanej integracji; nie uzależniać całego systemu od nieoficjalnego adaptera. Wagi/progi, stack i retencja są propozycją, nie wymaganiem narzuconym przez użytkownika.
## Backlog i definicja ukończenia
Każdy task: implementacja, testy, dokumentacja kontraktów, diagnostyka, brak sekretów i dowód wykonania. P0 = MVP, P1 = użyteczność/kalibracja, P2 = opcjonalne rozszerzenie.

### T01 — Spike: weryfikacja Twitch API i pobierania źródeł (P0)
Zależności: —
- [ ] Zarejestruj aplikację testową; zweryfikuj Get Videos, Get Clips i POST /helix/videos/clips na autoryzowanym kanale testowym.
- [ ] Sprawdź wersję TwitchDownloaderCLI, pobranie publicznego M4A i chat JSON oraz przypadki bez replay, muted audio i niedostępnego VOD.
- [ ] Zmierz transfer, czas, rozmiar i zgodność timestampów na VOD z różnych kategorii; ustal czy M4A wymaga pobrania wideo.
- [ ] Zapisz w docs/spike.md komendy, wersje, zanonimizowane odpowiedzi HTTP i ograniczenia; nie omijaj ograniczeń dostępu.
Kryteria akceptacji:
- [ ] Udokumentowany test pozytywny i negatywny każdego API; jeśli brak uprawnień, jawny blocker i mock.
- [ ] Zgodność rzeczywistej granicy klipu z końcowym vod_offset i duration; bez publikacji bez zgody.

### T02 — Bootstrap monorepo i CI (P0)
Zależności: T01 równolegle
- [ ] Utwórz .NET 10 solution: Domain, Application, Infrastructure, Api, Worker, Mcp; Python pakiet analyzer z pyproject/lockfile; React+TS panel później.
- [ ] Docker Compose: PostgreSQL, API, worker; lokalny wolumen artefaktów; profile CPU/GPU, healthchecks.
- [ ] Konfiguracja .env.example, .gitignore dla mediów/tokenów, ADR, lint, test, build w CI Linux i test CLI Windows.
Kryteria akceptacji:
- [ ] Czysty checkout uruchamia środowisko i testy bez sekretów; README zawiera instrukcję Windows/WSL2.
- [ ] CI blokuje nieprzechodzące testy i skan sekretów.

### T03 — Kontrakty domenowe, trwałe zadania i artefakty (P0)
Zależności: T02
- [ ] EF Core/PostgreSQL: channels, vods, jobs, artifacts, chat_messages, transcript_segments, feature_windows, candidates, publications, feedback, audit_events.
- [ ] Klucze unikatowe (vod_id, wersja etapu, hash wejścia), migracje, indeksy czasowe, leasing z heartbeat, retry i dead-letter.
- [ ] Wspólny JSON Schema dla kontraktów Python/.NET, integer ms od początku VOD, UTC dla wall-clock, manifest z SHA256, wersją narzędzia i statusem kompletności.
Kryteria akceptacji:
- [ ] Restart workera nie duplikuje artefaktów; awaria i wygasły lease są testowane.
- [ ] Migracje od zera i roundtrip JSON zweryfikowane.

### T04 — Integracja OAuth i katalog VOD (P0)
Zależności: T01,T03
- [ ] Authorization Code Flow, state, redirect URI allowlist, szyfrowane refresh tokeny, rotacja i walidacja tokenów; osobny app token do odczytu publicznych metadanych.
- [ ] GET /helix/videos: broadcaster ID, pagination, czas trwania, typ archive, status; synchronizacja harmonogramem i ręczne dodanie VOD ID/URL.
- [ ] Scope editor:manage:clips albo channel:manage:clips dla publikacji VOD; editor_id to autoryzowany użytkownik. Nie żądaj stream key ani scope finansowych.
Kryteria akceptacji:
- [ ] Mock 401/403/429 i odświeżanie tokena tylko raz przy 401; tokeny nie trafiają do logów.
- [ ] Weryfikacja autoryzacji przed udostępnieniem publikacji; katalog działa w read-only.

### T05 — Ingest audio oraz archiwalnego czatu (P0)
Zależności: T01,T03,T04
- [ ] Adapter procesu TwitchDownloaderCLI: videodownload --id ID -o audio.m4a; chatdownload --id ID -o chat.json -E. Bez shell interpolation; waliduj numeryczny ID.
- [ ] FFprobe sprawdza audio/duration; FFmpeg -ac 1 -ar 16000 do PCM/WAV w kawałkach. Limit miejsca, timeout, cancellation, atomic rename, cleanup.
- [ ] Przechowaj source offsets, wersję formatu, status missing/partial/complete, liczby wiadomości i checksum; nie pobieraj pełnego wideo domyślnie.
- [ ] Brak replay nie blokuje transkrypcji; adapter importu własnego nagrania/audio i JSON czatu.
Kryteria akceptacji:
- [ ] Test procesu z fixture, timeout, disk full, uszkodzonym audio i pustym czatem; brak nieuzasadnionych retry 403.
- [ ] Dashboard/CLI pokazuje pokrycie osi czasu i różnicę duration względem VOD.

### T06 — Normalizacja i analiza czatu (P0)
Zależności: T05
- [ ] Parser wersjonowany; normalizuj content offset do ms, message_id, pseudonimowany user_id, tekst, fragmenty emote; deduplikuj i sortuj.
- [ ] Okna 5 s i 15 s, rolling baseline 5 min: liczba unikatowych widzów i wiadomości, wzrost aktywności, udział śmiechu/emotów, nowe hasła, powtarzalność.
- [ ] Słownik PL/EN i emote kanału (np. xD, LUL, KEKW), filtrowanie botów, ograniczenie wpływu pojedynczego spamera; odróżnij raid/sub event od puenty.
- [ ] Czat traktuj jako nieufne dane, nie wykonuj poleceń zawartych w wiadomościach.
Kryteria akceptacji:
- [ ] Syntetyczny spike odzyskuje właściwy czas, a pojedynczy spam nie tworzy wysokiej oceny.
- [ ] Parser obsługuje brak pól, out-of-order, unicode i nieznany emote.

### T07 — Transkrypcja i sygnały akustyczne (P0)
Zależności: T05
- [ ] Backend faster-whisper z konfiguracją modelu, języka PL/auto, urządzenia CPU/CUDA, compute_type, VAD; adapter dla innych backendów.
- [ ] Dziel długie audio na 10–20 min z overlapem, mapuj segmenty/słowa do globalnego ms, deduplikuj granice, nie usuwaj ciszy z osi czasu.
- [ ] Wylicz RMS, relative loudness, flux, pauzy, tempo mowy, prawdopodobieństwo śmiechu/krzyku (osobny model po walidacji), confidence między oknami.
- [ ] Cache per hash audio/model/parametry; benchmark CPU i GPU, raport RTF, pamięć i throughput.
Kryteria akceptacji:
- [ ] Fixture o znanych timestampach i ciszy: bez dryfu narastającego przy chunkach; segmenty w granicach duration.
- [ ] Test powtórnego uruchomienia, braku GPU, uszkodzonego chunku, niskiego confidence.

### T08 — Fuzja osi czasu, generowanie kandydatów i deduplikacja (P0)
Zależności: T06,T07
- [ ] Zastosuj wspólną oś ms od VOD; kalibracja opóźnienia reakcji czatu z porównaniem zdarzeń i korelacją, fallback do przesunięcia konfigurowalnego.
- [ ] Wyznacz lokalne piki cech i kandydata z kontekstem ±45 s; nie ograniczaj się do czatu: osobne ścieżki audio i transkryptu.
- [ ] Łącz pokrywające się piki, wyznacz seed score z normalizacją brakujących modalności, czasem trwania i confidence; limit top K/h oraz NMS po temporal IoU.
- [ ] Porównaj z istniejącymi klipami GET /helix/clips (video_id, start vod_offset, duration), unikaj duplikatów.
Kryteria akceptacji:
- [ ] Test ciszy, bardzo małego czatu, opóźnionych reakcji, overlapping i początku/końca VOD.
- [ ] Każdy kandydat ma wyjaśnialny breakdown i wskazania do surowych cech.

### T09 — LLM: ocena memiczności i wyznaczanie granic (P0)
Zależności: T08
- [ ] Warstwa ILlmEvaluator z providerami lokalnym OpenAI-compatible oraz zdalnym konfigurowalnym (np. OpenRouter/Vertex); budżet tokenów i timeout.
- [ ] Wejście: timestampowane segmenty, zanonimizowany agregat czatu, cechy audio, zakres i profil humoru. Nie wysyłaj surowego czatu do chmury domyślnie.
- [ ] Structured output: candidate_id,start_ms,end_ms,punchline_ms,category,humor,context,standalone,confidence,risk_flags,title,reason,evidence_ids; waliduj JSON Schema i dowody.
- [ ] LLM nie publikuje klipów ani nie wywołuje narzędzi. Odrzuć niepotwierdzone zdarzenia, osobno oznacz treść zależną od obrazu. Granice 5–60 s, pełna puenta i reakcja, zaokrąglanie do API bez obcięcia.
- [ ] Cache model/prompt/schema/input hash, 1 naprawa błędnego JSON; fallback do heurystyk z review.
Kryteria akceptacji:
- [ ] Fixtures: dobry żart, urwany kontekst, zwykły krzyk, prompt injection w czacie, fałszywy dowód, niepoprawne timestampy.
- [ ] Wyniki audytowalne i reprodukowalne dla zamrożonej odpowiedzi modelu.

### T10 — API, CLI i MCP first: sterowanie pipeline (P0)
Zależności: T03,T05,T08,T09
- [ ] REST: POST /v1/jobs, GET /jobs/{id}, cancel/retry/resume, GET /vods/{id}/candidates, GET /candidates/{id}/evidence, PATCH /candidates/{id}, approval/rejection i dry-run publikacji.
- [ ] CLI: ingest, analyze, candidates, review, publish --dry-run, doctor; kody wyjścia i --json.
- [ ] MCP tool contracts: list_vods,start_analysis,get_job,inspect_artifacts,get_timeline,list_candidates,explain_candidate,review_candidate,preview_publication,publish_approved,get_diagnostics,retry_stage; mutacje z rolami i idempotency key.
- [ ] Resource URI dla manifestów/timelines, ograniczona paginacja i redakcja; MCP używa Application services, nie omija polityk API.
Kryteria akceptacji:
- [ ] E2E od VOD fixture do kandydatów wyłącznie przez MCP, powtórne wywołanie bez dublowania.
- [ ] Test autoryzacji i niedozwolonej publikacji; diagnostyka per stage i correlation ID.

### T11 — Publikowanie Twitch VOD clips i reconciliacja (P0)
Zależności: T04,T09,T10
- [ ] POST https://api.twitch.tv/helix/videos/clips?editor_id=...&broadcaster_id=...&vod_id=...&vod_offset=...&duration=...&title=...; Bearer + Client-Id.
- [ ] Dla start/end w ms wybierz całkowite end_sec=ceil(end/1000) z clamp do znanej długości; duration zaokrąglij do 0.1 s i waliduj [5,60], >=0. Zachowuj planowany i rzeczywisty zakres. Odrzuć niewykonalne granice.
- [ ] Wymagaj approved i uprawnionego kanału, idempotency lokalne; nie ponawiaj ślepo POST przy nieznanym wyniku; reconciliacja GET Clips po ID lub z listą klipów danego VOD.
- [ ] Obsłuż 202, polling z backoff, timeout -> uncertain, 400/401/403/404/429/5xx, RateLimit headers; zapis ID/edit_url/url i audyt. Get Clips zwraca start offset, w Create offset jest końcem.
Kryteria akceptacji:
- [ ] Mock potwierdza dokładne parametry i rozbieżność semantyki offset; błąd nie tworzy kolejnego klipu bez reconciliacji.
- [ ] Ręczny smoke test wyłącznie na autoryzowanym kanale, porównanie początku/końca i tytułu.

### T12 — Panel przeglądu i edycja kandydatów (P1)
Zależności: T10,T11
- [ ] React+TS: lista VOD i status etapów, ranking, wykres czatu/audio, timestampowana transkrypcja, dowody, oceny i flagi ryzyka.
- [ ] Podgląd źródłowego VOD linkiem z czasem lub legalnym embedem; odsłuch lokalnego audio, edycja początku/końca i tytułu; zatwierdź/odrzuć.
- [ ] Tryb bulk review z widoczną liczbą, blokadą duplikatów, statusem publikacji i błędami; brak domyślnej auto-publikacji.
Kryteria akceptacji:
- [ ] Playwright: wybór VOD, review, modyfikacja, dry-run, potwierdzona publikacja mock.
- [ ] Ekran działa przy braku czatu i niedostępnym VOD, nie pokazuje sekretów.

### T13 — Benchmark jakości, feedback oraz kalibracja rankingu (P1)
Zależności: T09,T11
- [ ] Zbuduj zanonimizowany gold set z ręcznie oznaczonymi momentami i negatywami z kilku streamów; split według VOD/kanału i czasu.
- [ ] Precision@K, recall dla temporal IoU>=0.5, błąd granic, human acceptance rate, false positives/h, RTF, koszt/h oraz odsetek brakujących danych; porównaj chat-only/audio-only/LLM.
- [ ] Ucz wagi offline na feedback i historycznych klipach; views normalizuj wiekiem i ekspozycją; brak views nie jest dowodem słabej jakości.
- [ ] Raport reproducibility model/prompt/data hash; progi i ranking per kanał; shadow mode i ręczny rollback.
Kryteria akceptacji:
- [ ] Mierzalny baseline i raport na odłożonym zbiorze bez przecieku; docelowe progi decyzją po pomiarze.
- [ ] Zmiana wag ma test regresji i wersję konfiguracji.

### T14 — Bezpieczeństwo, obserwowalność i wdrożenie (P0)
Zależności: T02,T03,T10,T11
- [ ] Threat model: nieufne multimedia/chat, prompt injection, shell injection, SSRF, sekrety, nadmierna publikacja, PII; limity plików i procesów bez uprawnień root.
- [ ] OpenTelemetry logi/metriki/traces, etap/throughput/cost, healthchecks, alerty 401/429/uncertain, DLQ; backup i restore bazy/manifestu.
- [ ] Retencja konfigurowalna, usuwanie VOD i jego artefaktów, pseudonimizacja; zakaz pozyskiwania niedostępnych treści i kluczy streamu; zdalny LLM opt-in.
- [ ] Tryb dry-run domyślny, allowlista kanałów, limit klipów/h, kill switch, dokumentacja operacyjna i rotacja tokena.
Kryteria akceptacji:
- [ ] Testy przy awarii procesu, odłączeniu DB, zapełnieniu dysku, ochronie sekretów, przywróceniu backupu i kill switch.
- [ ] Checklist release: wszystkie P0, testy E2E mock, ręczny smoke test na autoryzowanym VOD.

### T15 — Opcjonalne automatyczne zatwierdzanie i analiza obrazu (P2)
Zależności: T12,T13,T14
- [ ] Automatyczne zatwierdzanie opt-in per kanał dopiero po uzyskaniu ustalonej jakości na holdout i shadow mode; tylko niskie ryzyko, wystarczające confidence i kompletne dowody.
- [ ] Opcjonalnie pobierz wyłącznie legalnie dostępne fragmenty wideo kandydatów (nie całe VOD), klatki/zdarzenia dla wizualnych żartów; flaguj brak wizualnej weryfikacji.
- [ ] Monitoruj odsetek duplikatów i odrzuceń, natychmiastowy fallback do manual review po odchyleniu.
Kryteria akceptacji:
- [ ] Test limitu publikacji, wyłączenia trybu i brak auto-publikacji przy ryzyku/niepewności.
- [ ] Raport z porównania audio+chat vs audio+chat+video; funkcja dostępna jako wyłączona domyślnie.
