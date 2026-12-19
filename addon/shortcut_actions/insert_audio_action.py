import json

import aqt.editor
import requests
from aqt.utils import showInfo

from .. import wiktionary


def insert_audio(editor: aqt.editor.Editor) -> None:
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

    insert_audio_from_wikitext(editor, word, wikitext)


def insert_audio_from_wikitext(
    editor: aqt.editor.Editor,
    word: str,
    wikitext: str,
    *,
    prefix: str = "",
) -> bool:
    audio_file_name = wiktionary.get_audio_file_name_from_wikitext(wikitext)
    if not audio_file_name:
        showInfo(f"Audio file was not found for: {word}")
        return False

    audio_url = wiktionary.get_file_url(audio_file_name)
    if not audio_url:
        showInfo(f"Audio file URL was not found for: {word}")
        return False

    try:
        audio_data = wiktionary.download_audio_file(audio_url)
    except requests.RequestException as exc:
        showInfo(f"Failed to download audio for '{word}': {exc}")
        return False

    insert_downloaded_audio(editor, audio_file_name, audio_data, prefix=prefix)
    return True


def insert_downloaded_audio(
    editor: aqt.editor.Editor, audio_file_name: str, audio_data: bytes, *, prefix: str = ""
) -> None:
    web = editor.web
    if web is None:
        return
    stored_audio_file_name = editor.mw.col.media.write_data(audio_file_name, audio_data)
    sound_tag = f"[sound:{stored_audio_file_name}]"
    if prefix:
        sound_tag = f"{prefix} {sound_tag}"
    web.eval(f"setFormat('inserthtml', {json.dumps(sound_tag)});")
