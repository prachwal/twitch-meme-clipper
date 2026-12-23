import logging
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)


def parse_twitch_vod_id(url_or_id: str) -> str:
    s = url_or_id.strip()
    match = re.match(r"^(?:https?://(?:www\.|m\.)?twitch\.tv/videos/)?(\d+)(?:[/?#].*)?$", s)
    if not match:
        raise ValueError("Nieprawidłowy adres URL lub ID Twitch VOD")
    return match.group(1)


def extract_progress_percent(line: str) -> int | None:
    match = re.search(r"(?<!\d)(\d{1,3})%", line)
    if not match:
        return None
    val = int(match.group(1))
    if val > 100:
        return 100
    if 0 <= val <= 100:
        return val
    return None


def resolve_twitch_downloader_cli(
    configured: str | None = None, extra_search_dirs: list[Path] | None = None
) -> str:
    if configured and Path(configured).is_file():
        resolved = str(Path(configured).resolve())
        logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
        return resolved

    if configured and shutil.which(configured):
        resolved = shutil.which(configured)
        logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
        return resolved

    for cand in ("TwitchDownloaderCLI", "TwitchDownloaderCLI.exe"):
        found = shutil.which(cand)
        if found:
            logger.info("Resolved TwitchDownloaderCLI: %s", found)
            return found

    # First check extra search dirs if provided
    if extra_search_dirs:
        for extra_dir in extra_search_dirs:
            if isinstance(extra_dir, Path):
                cand_file = extra_dir / "TwitchDownloaderCLI.exe"
                if cand_file.is_file():
                    resolved = str(cand_file.resolve())
                    logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
                    return resolved
                if extra_dir.is_file():
                    resolved = str(extra_dir.resolve())
                    logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
                    return resolved

    default_candidates = [
        Path.cwd() / "tools" / "TwitchDownloaderCLI.exe",
        Path.cwd() / "TwitchDownloaderCLI.exe",
        Path("C:/Tools/TwitchDownloaderCLI.exe"),
    ]
    search_dirs = (extra_search_dirs or []) + default_candidates + [Path.home() / "Downloads", Path.home() / "Desktop"]

    # First check direct paths
    for path in search_dirs:
        if isinstance(path, Path) and path.is_file():
            resolved = str(path.resolve())
            logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
            return resolved

    # Search up to depth 2 in search dirs
    for d in (Path.cwd() / "tools", Path.cwd(), Path("C:/Tools"), Path.home() / "Downloads", Path.home() / "Desktop") + tuple(extra_search_dirs or []):
        if not isinstance(d, Path) or not d.is_dir():
            continue
        try:
            for pattern in ("*TwitchDownloaderCLI*.exe", "*/*TwitchDownloaderCLI*.exe"):
                for p in d.glob(pattern):
                    if p.is_file():
                        resolved = str(p.resolve())
                        logger.info("Resolved TwitchDownloaderCLI: %s", resolved)
                        return resolved
        except OSError as exc:
            logger.debug("Skipping search dir %s: %s", d, exc)

    logger.warning("TwitchDownloaderCLI not found (configured=%r)", configured)
    return configured or "TwitchDownloaderCLI"


def build_chat_download_command(
    vod_id: str, output_path: Path, cli_bin: str = "TwitchDownloaderCLI"
) -> list[str]:
    if not vod_id.isdigit():
        raise ValueError("Nieprawidłowe ID VOD")
    resolved_bin = resolve_twitch_downloader_cli(cli_bin)
    return [
        resolved_bin,
        "chatdownload",
        "--id",
        vod_id,
        "-o",
        str(output_path),
        "-E",
        "--collision",
        "Overwrite",
    ]


def build_media_download_command(
    vod_id: str, output_path: Path, cli_bin: str = "TwitchDownloaderCLI"
) -> list[str]:
    if not vod_id.isdigit():
        raise ValueError("Nieprawidłowe ID VOD")
    resolved_bin = resolve_twitch_downloader_cli(cli_bin)
    return [
        resolved_bin,
        "videodownload",
        "--id",
        vod_id,
        "-o",
        str(output_path),
        "--collision",
        "Overwrite",
    ]


def build_trimmed_media_download_command(
    vod_id: str, output_path: Path, start_ms: int, end_ms: int, cli_bin: str = "TwitchDownloaderCLI"
) -> list[str]:
    if not vod_id.isdigit():
        raise ValueError("Nieprawidłowe ID VOD")
    if not (0 <= start_ms < end_ms):
        raise ValueError("Nieprawidłowy zakres czasu (start_ms musi być >= 0 i < end_ms)")
    start_s = f"{start_ms // 1000}s"
    end_s = f"{(end_ms + 999) // 1000}s"
    resolved_bin = resolve_twitch_downloader_cli(cli_bin)
    return [
        resolved_bin,
        "videodownload",
        "--id",
        vod_id,
        "--beginning",
        start_s,
        "--ending",
        end_s,
        "--trim-mode",
        "Exact",
        "-o",
        str(output_path),
        "--collision",
        "Overwrite",
    ]


def run_download_command(
    cmd: list[str], timeout: int = 1800, on_output: Callable[[str], None] | None = None
) -> None:
    if cmd:
        cmd[0] = resolve_twitch_downloader_cli(cmd[0])
    logger.info("Running download command: %s (streaming=%s)", cmd, on_output is not None)
    
    if on_output is None:
        try:
            proc = subprocess.run(
                cmd,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
            )
        except FileNotFoundError as e:
            logger.exception("FileNotFoundError while running download command: %s", cmd)
            raise RuntimeError(
                f"Nie znaleziono narzędzia: {cmd[0]}. Zainstaluj TwitchDownloaderCLI lub wskaż ścieżkę."
            ) from e
        except Exception as e:
            logger.exception("Exception while running download command: %s", cmd)
            raise RuntimeError(f"Błąd uruchamiania TwitchDownloaderCLI: {e}") from e

        if proc.returncode != 0:
            logger.error("Download command failed with returncode %d: %s\nStderr/stdout: %s", proc.returncode, cmd, proc.stderr or proc.stdout)
            raise RuntimeError(f"TwitchDownloaderCLI zakończył się błędem (kod {proc.returncode}): {(proc.stderr or proc.stdout or '').strip()}")
        return

    # Streaming mode via Popen
    output_lines: list[str] = []
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            shell=False,
        )
    except FileNotFoundError as e:
        logger.exception("FileNotFoundError while launching download command: %s", cmd)
        raise RuntimeError(
            f"Nie znaleziono narzędzia: {cmd[0]}. Zainstaluj TwitchDownloaderCLI lub wskaż ścieżkę."
        ) from e
    except Exception as e:
        logger.exception("Exception while launching download command: %s", cmd)
        raise RuntimeError(f"Błąd uruchamiania TwitchDownloaderCLI: {e}") from e

    try:
        if proc.stdout is not None:
            buffer = ""
            while True:
                chunk = proc.stdout.read(1)
                if not chunk and proc.poll() is not None:
                    break
                if chunk:
                    buffer += chunk
                    if chunk in ("\r", "\n"):
                        line = buffer.strip()
                        buffer = ""
                        if line:
                            output_lines.append(line)
                            if len(output_lines) > 50:
                                output_lines.pop(0)
                            on_output(line)
            # Flush remainder if any
            if buffer.strip():
                line = buffer.strip()
                output_lines.append(line)
                if len(output_lines) > 50:
                    output_lines.pop(0)
                on_output(line)

        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        logger.error("Download command timed out after %ds: %s", timeout, cmd)
        try:
            proc.kill()
        except OSError:
            pass
        raise RuntimeError(f"TwitchDownloaderCLI przekroczył limit czasu ({timeout}s).") from e
    except Exception as e:
        logger.exception("Error during streaming download process: %s", cmd)
        try:
            proc.kill()
        except OSError:
            pass
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError(f"Błąd podczas pobierania: {e}") from e

    if proc.returncode != 0:
        err_msg = "\n".join(output_lines[-20:]) if output_lines else "Brak szczegółów wyjścia"
        logger.error("Download command failed with returncode %d: %s\nOutput:\n%s", proc.returncode, cmd, err_msg)
        raise RuntimeError(f"TwitchDownloaderCLI zakończył się błędem (kod {proc.returncode}):\n{err_msg}")
