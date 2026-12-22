import os
import tempfile
from pathlib import Path

from twitch_meme_clipper.models import MemeAnalysis, TranscriptResult


def save_analysis_bundle(
    output_path: Path,
    source_path: str,
    start_ms: int,
    end_ms: int,
    transcript: TranscriptResult | None,
    analysis: MemeAnalysis | None,
) -> Path:
    """Saves transcript and analysis bundle atomically to .txt or .json."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if output_path.suffix.lower() == ".txt":
        lines = [
            "=== RAPORT ANALIZY MEM CLIPA ===",
            f"Plik źródłowy: {source_path}",
            f"Zakres czasu: {start_ms} ms - {end_ms} ms ({(end_ms - start_ms) / 1000.0:.2f}s)",
            "",
        ]
        if analysis:
            lines.extend([
                f"Tytuł: {analysis.title}",
                f"Werdykt: {analysis.verdict.upper()} (Wynik: {analysis.score}/100, Pewność: {analysis.confidence:.2f})",
                f"Kategoria: {analysis.category}",
                f"Model AI: {analysis.model}",
                f"Wyjaśnienie: {analysis.explanation}",
                "",
            ])

        lines.append("--- TRANSKRYPT ---")
        if transcript and transcript.segments:
            for seg in transcript.segments:
                lines.append(f"[{seg.start_ms}ms - {seg.end_ms}ms] {seg.text}")
        elif transcript and transcript.text:
            lines.append(transcript.text)
        else:
            lines.append("(Brak transkryptu)")

        content = "\n".join(lines)
    else:
        # Structured JSON
        bundle = {
            "source_path": source_path,
            "start_ms": start_ms,
            "end_ms": end_ms,
            "transcript": transcript.model_dump() if transcript else None,
            "analysis": analysis.model_dump() if analysis else None,
        }
        import json
        content = json.dumps(bundle, ensure_ascii=False, indent=2)

    # Atomic write
    fd, tmp_path = tempfile.mkstemp(dir=output_path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, output_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    return output_path
