from html import escape

import aqt.editor
import requests
from aqt.utils import showInfo

from .. import wiktionary
from .editor_fields import apply_field_changes


def insert_audio(editor: aqt.editor.Editor) -> None:
    note = editor.note
    if note is None or editor.web is None:
        return
    if "Front" not in note:
        showInfo("This note has no Front field")
        return

    clipboard = editor.mw.app.clipboard()
    if clipboard is None:
        showInfo("Clipboard is not available")
        return
    word = clipboard.text().strip()

    if not word:
        showInfo("No word found in clipboard")
        return

    page = wiktionary.find_word_page(word)
    if not page:
        showInfo(f"Page not found for word '{word}'")
        return

    wikitext = wiktionary.get_page_wikitext(page.page_id)
    if not wikitext:
        showInfo(f"No wikitext found for: {word}")
        return

    audio_file_name = wiktionary.get_audio_file_name_from_wikitext(wikitext)
    if not audio_file_name:
        showInfo(f"Audio file was not found for: {word}")
        return

    audio_url = wiktionary.get_file_url(audio_file_name)
    if not audio_url:
        showInfo(f"Audio file URL was not found for: {word}")
        return

    try:
        audio_data = wiktionary.download_audio_file(audio_url)
    except requests.RequestException as exc:
        showInfo(f"Failed to download audio for '{word}': {exc}")
        return

    def append_to_front() -> None:
        if editor.note is not note or editor.web is None or "Front" not in note:
            return
        sound_tag = store_audio(editor, audio_file_name, audio_data)
        separator = "<br>" if note["Front"] else ""
        note["Front"] += separator + sound_tag
        apply_field_changes(editor, note)

    editor.call_after_note_saved(append_to_front, keepFocus=True)


def store_audio(editor: aqt.editor.Editor, audio_file_name: str, audio_data: bytes) -> str:
    stored_audio_file_name = editor.mw.col.media.write_data(audio_file_name, audio_data)
    return f"[sound:{escape(stored_audio_file_name, quote=False)}]"
