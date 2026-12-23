import logging
import tempfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from twitch_meme_clipper.ai.asr_service import transcribe_with_cache
from twitch_meme_clipper.ai.meme_evaluator import validate_llm_evaluation
from twitch_meme_clipper.ai.openrouter_client import OpenRouterClient
from twitch_meme_clipper.chat.peak_detector import extract_correlated_chat
from twitch_meme_clipper.media.audio_extract import extract_audio_snippet
from twitch_meme_clipper.models import ClipSegment

logger = logging.getLogger(__name__)


class AiWorker(QThread):
    status_changed = Signal(str)
    progress_step = Signal(int, int, str)  # step, total_steps, message
    transcribed = Signal(object)  # TranscriptResult
    analyzed = Signal(object)     # MemeAnalysis
    error = Signal(str)
    finished_ok = Signal()

    def __init__(
        self,
        input_path: Path,
        start_ms: int,
        end_ms: int,
        api_key: str | None,
        stt_model: str,
        llm_model: str,
        language: str = "pl",
        provider_order: list[str] | None = None,
        run_analysis: bool = True,
        chat_path: Path | None = None,
        clip_id: str | None = None,
        cache_dir: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.input_path = input_path
        self.start_ms = start_ms
        self.end_ms = end_ms
        self.api_key = api_key
        self.stt_model = stt_model
        self.llm_model = llm_model
        self.language = language
        self.provider_order = provider_order
        self.run_analysis = run_analysis
        self.chat_path = chat_path
        self.clip_id = clip_id
        self.cache_dir = cache_dir

    def run(self) -> None:
        logger.info("Starting AiWorker for %s (%dms - %dms)", self.input_path, self.start_ms, self.end_ms)
        tmp_path: Path | None = None
        try:
            self.status_changed.emit("Wyodrębnianie audio...")
            total = 3 if self.run_analysis else 2
            self.progress_step.emit(1, total, f"Krok 1/{total}: Wycinanie fragmentu audio (FFmpeg)...")
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                tmp_path = Path(tf.name)

            extract_audio_snippet(self.input_path, tmp_path, self.start_ms, self.end_ms)

            self.status_changed.emit("Rozpoznawanie mowy (STT)...")
            self.progress_step.emit(2, total, f"Krok 2/{total}: Rozpoznawanie mowy ({self.stt_model})...")
            client = OpenRouterClient(api_key=self.api_key)
            if self.cache_dir is not None:
                transcript = transcribe_with_cache(
                    tmp_path,
                    self.cache_dir,
                    client,
                    model=self.stt_model,
                    language=self.language,
                    origin_ms=self.start_ms,
                    provider_order=self.provider_order,
                    cloud_processing_allowed=True,
                )
            else:
                transcript = client.transcribe_audio(
                    tmp_path,
                    model=self.stt_model,
                    language=self.language,
                    origin_ms=self.start_ms,
                    provider_order=self.provider_order,
                )
            self.transcribed.emit(transcript)

            if self.run_analysis:
                self.status_changed.emit("Analiza AI (LLM)...")
                self.progress_step.emit(3, total, f"Krok 3/{total}: Korelacja z czatem i analiza AI ({self.llm_model})...")
                chat_context = None
                if self.chat_path and self.chat_path.exists():
                    try:
                        chat_context = extract_correlated_chat(self.chat_path, self.start_ms, self.end_ms)
                    except Exception:
                        logger.exception("Failed to extract correlated chat for AI analysis")

                analysis = client.analyze_transcript(
                    transcript,
                    model=self.llm_model,
                    range_start_ms=self.start_ms,
                    range_end_ms=self.end_ms,
                    chat_context=chat_context,
                )
                valid, eval_warnings = validate_llm_evaluation(
                    analysis, window_start_ms=self.start_ms, window_end_ms=self.end_ms
                )
                if not valid:
                    logger.warning("LLM evaluation validation warnings: %s", eval_warnings)
                self.analyzed.emit(analysis)

            self.status_changed.emit("Gotowe.")
            logger.info("AiWorker completed successfully")
            self.finished_ok.emit()
        except Exception as exc:
            logger.exception("AiWorker failed")
            self.error.emit(str(exc))
        finally:
            if tmp_path and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)


class AiBatchWorker(QThread):
    progress = Signal(int, int, str)          # current_idx_1based, total, clip_title
    clip_analyzed = Signal(str, object, object)  # clip_id, TranscriptResult, MemeAnalysis
    clip_error = Signal(str, str)              # clip_id, error_message
    finished_batch = Signal(int, int)          # succeeded_count, failed_count

    def __init__(
        self,
        clips: list[ClipSegment],
        input_path: Path,
        api_key: str | None,
        stt_model: str,
        llm_model: str,
        language: str = "pl",
        provider_order: list[str] | None = None,
        chat_path: Path | None = None,
        cache_dir: Path | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.clips = clips
        self.input_path = input_path
        self.api_key = api_key
        self.stt_model = stt_model
        self.llm_model = llm_model
        self.language = language
        self.provider_order = provider_order
        self.chat_path = chat_path
        self.cache_dir = cache_dir
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        logger.info("Starting AiBatchWorker for %d clips", len(self.clips))
        client = OpenRouterClient(api_key=self.api_key)
        succeeded = 0
        failed = 0
        total = len(self.clips)

        for idx, clip in enumerate(self.clips, start=1):
            if self._cancelled:
                logger.info("AiBatchWorker cancelled by user")
                break

            self.progress.emit(idx, total, f"{clip.title} — [1/3 audio]")
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                    tmp_path = Path(tf.name)

                extract_audio_snippet(self.input_path, tmp_path, clip.start_ms, clip.end_ms)

                self.progress.emit(idx, total, f"{clip.title} — [2/3 transkrypcja]")
                if self.cache_dir is not None:
                    transcript = transcribe_with_cache(
                        tmp_path,
                        self.cache_dir,
                        client,
                        model=self.stt_model,
                        language=self.language,
                        origin_ms=clip.start_ms,
                        provider_order=self.provider_order,
                        cloud_processing_allowed=True,
                    )
                else:
                    transcript = client.transcribe_audio(
                        tmp_path,
                        model=self.stt_model,
                        language=self.language,
                        origin_ms=clip.start_ms,
                        provider_order=self.provider_order,
                    )

                chat_context = None
                if self.chat_path and self.chat_path.exists():
                    try:
                        chat_context = extract_correlated_chat(self.chat_path, clip.start_ms, clip.end_ms)
                    except Exception:
                        logger.exception("Failed to extract correlated chat for clip %s", clip.id)

                self.progress.emit(idx, total, f"{clip.title} — [3/3 analiza AI]")
                analysis = client.analyze_transcript(
                    transcript,
                    model=self.llm_model,
                    range_start_ms=clip.start_ms,
                    range_end_ms=clip.end_ms,
                    chat_context=chat_context,
                )
                valid, eval_warnings = validate_llm_evaluation(
                    analysis, window_start_ms=clip.start_ms, window_end_ms=clip.end_ms
                )
                if not valid:
                    logger.warning("LLM evaluation validation warnings for clip %s: %s", clip.id, eval_warnings)

                self.clip_analyzed.emit(clip.id, transcript, analysis)
                succeeded += 1
            except Exception as exc:
                logger.exception("AiBatchWorker failed for clip %s (%s)", clip.id, clip.title)
                self.clip_error.emit(clip.id, str(exc))
                failed += 1
            finally:
                if tmp_path and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

        logger.info("AiBatchWorker finished batch: %d succeeded, %d failed", succeeded, failed)
        self.finished_batch.emit(succeeded, failed)
