"""Язык интерфейса на стороне Qt: локаль (разряды в полях ввода) и перевод стандартных кнопок Qt."""

from __future__ import annotations

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication

from .. import i18n

_qt_translator: QTranslator | None = None


def system_language() -> str:
    return i18n.detect(QLocale.system().uiLanguages())


def apply_language(lang: str) -> None:
    """Включает язык. Уже созданные окна сами не перерисуются: их нужно построить заново."""
    global _qt_translator
    i18n.set_language(lang)
    en = i18n.is_en()
    QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates) if en
                       else QLocale(QLocale.Language.Russian, QLocale.Country.Russia))
    app = QApplication.instance()
    if app is None:
        return
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if not en:  # «Да» и «Нет» в окнах-вопросах, меню полей ввода; без файла перевода Qt пишет по-английски
        translator = QTranslator(app)
        if translator.load(QLocale(), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(translator)
            _qt_translator = translator
