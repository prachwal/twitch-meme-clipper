import logging
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMessageBox, QWidget

logger = logging.getLogger("twitch_meme_clipper.errors")


def format_user_error(error: BaseException | str) -> str:
    text = str(error)
    if "404" in text and "no longer available on OpenRouter" in text:
        text = f"Wybrany model AI nie jest już dostępny na OpenRouter (404). Zmień model w zakładce Setup.\n\nSzczegóły: {text}"
    elif "401" in text and "OpenRouter" in text:
        text = f"Błąd autoryzacji OpenRouter (401). Sprawdź klucz API w zakładce Setup.\n\nSzczegóły: {text}"
    
    if len(text) > 1200:
        text = text[:1200] + "\n... (obcięto)"
    return text


class CentralErrorHandler(QObject):
    error_reported = Signal(str, str)  # title, formatted_message

    def __init__(self, parent_widget: QWidget | None = None) -> None:
        super().__init__(parent_widget)
        self._parent_widget = parent_widget
        self._suppress_dialogs = os.environ.get("QT_QPA_PLATFORM") == "offscreen"

    def set_suppress_dialogs(self, suppress: bool) -> None:
        self._suppress_dialogs = suppress

    def report(
        self,
        title: str,
        error: BaseException | str,
        *,
        show_dialog: bool = True,
        level: int = logging.ERROR,
    ) -> str:
        if isinstance(error, BaseException):
            import sys
            if sys.exc_info()[1] is error:
                logger.exception("%s: %s", title, error)
            else:
                logger.log(level, "%s: %s", title, error, exc_info=(type(error), error, error.__traceback__))
        else:
            logger.log(level, "%s: %s", title, error)

        msg = format_user_error(error)
        self.error_reported.emit(title, msg)

        if show_dialog and not self._suppress_dialogs:
            from PySide6.QtWidgets import QApplication
            if QApplication.instance() is not None:
                QMessageBox.warning(self._parent_widget, title, msg)

        return msg

    def report_batch_summary(self, title: str, ok_count: int, errors: list[str]) -> str:
        logger.warning("%s: ok=%d, errors=%d", title, ok_count, len(errors))
        if not errors:
            return ""

        unique_errors = []
        seen = set()
        for e in errors:
            if e not in seen:
                seen.add(e)
                unique_errors.append(e)

        first_few = unique_errors[:5]
        bullets = "\n".join(f"• {e}" for e in first_few)
        remainder = len(unique_errors) - len(first_few)
        if remainder > 0:
            summary = f"Sukcesów: {ok_count}, błędów: {len(errors)}.\n\nPierwsze błędy:\n{bullets}\n... i {remainder} więcej."
        else:
            summary = f"Sukcesów: {ok_count}, błędów: {len(errors)}.\n\nBłędy:\n{bullets}"

        return self.report(title, summary, show_dialog=True)
