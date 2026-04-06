import re
import time

import aqt.editor
from aqt import mw
from aqt.utils import showInfo

from .. import wiktionary
from ..ai.explain_word import ExplainWordResponse, explain_phrase_with_ai, explain_word_with_ai
from ..card_html import (
    GENDER_TO_ARTICLE,
    GENDER_TO_TEXT,
    SPEECH_PART_TO_TEXT,
    bold,
    get_speech_part_from_text,
    italic,
)
from ..enums import SpeechPart


def insert_word_description(editor: aqt.editor.Editor) -> None:
    start_time = time.time()
    config = mw.addonManager.getConfig(__name__)
    if config is None:
        showInfo("Config is not available")
        return

    if editor.note is None:
        showInfo("No note found in editor")
        return

    clipboard = editor.mw.app.clipboard()
    if clipboard is None:
        showInfo("Clipboard is not available")
        return

    text = clipboard.text().strip()

    if not text:
        showInfo("No word found in clipboard")
        return

    is_phrase = len(text.split()) > 1

    if is_phrase:
        _insert_phrase_description(editor, text)
    else:
        _insert_word_description(editor, text, clipboard)

    print(f"Total time: {time.time() - start_time:.2f} seconds")


def _insert_phrase_description(editor: aqt.editor.Editor, phrase: str) -> None:
    editor.note["Front"] = ""
    editor.note["Example"] = ""

    ai_response: ExplainWordResponse = explain_phrase_with_ai(phrase)

    # Add translation.
    editor.note["Back"] = _generate_back(ai_response)

    # Build Example field.
    _append_ai_details(editor, ai_response)

    editor.set_note(editor.note)

    # Insert phrase
    html = f"<h2>{phrase}</h2>"
    editor.web.eval(f"setFormat('insertHTML', '{html}')")


def _insert_word_description(editor: aqt.editor.Editor, word: str, clipboard: object) -> None:
    word_to_translate = word

    page = wiktionary.find_word_page(word)
    if not page:
        showInfo(f"Page not found for word '{word}'")
        return

    wikitext = wiktionary.get_page_wikitext(page.page_id)
    if not wikitext:
        showInfo(f"No wikitext found for: {word}")
        return

    # Set speech part into Info.
    speech_part = get_speech_part_from_text(editor.note["Info"])
    if not speech_part:
        speech_part = wiktionary.get_speech_part_from_wikitext(wikitext)
        if speech_part in SPEECH_PART_TO_TEXT:
            editor.note["Info"] = SPEECH_PART_TO_TEXT[speech_part]

    editor.note["Front"] = ""
    editor.note["Example"] = ""
    ai_response: ExplainWordResponse = explain_word_with_ai(word, speech_part)

    # Add translation.
    editor.note["Back"] = _generate_back(ai_response)

    # NOUN
    article_text = ""
    if speech_part == SpeechPart.NOUN:
        # Set article.
        gender = wiktionary.get_gender_from_wikitext(wikitext)
        if gender:
            article_text = GENDER_TO_TEXT[gender]
            word_to_translate = f"{GENDER_TO_ARTICLE[gender]} {word_to_translate}"

        # Set Example field.
        plural = wiktionary.get_plural_from_wikitext(wikitext)
        genitive = wiktionary.get_genitive_from_wikitext(wikitext)
        editor.note["Example"] = (
            f'<span class="plural-label">plural:</span>'
            f'&nbsp;<span class="plural-value">{plural or "-"}</span>'
            f'&nbsp;<span class="genitive-label">genitive:</span>'
            f'&nbsp;<span class="genitive-value">{genitive}</span>'
        )

    if speech_part == SpeechPart.VERB:
        # Add word forms.
        prateritum = wiktionary.get_prateritum_from_wikitext(wikitext)
        partizip2 = wiktionary.get_partizip2_from_wikitext(wikitext)
        editor.note["Example"] = (
            f'<span class="prateritum-label">Präteritum:</span>'
            f'&nbsp;<span class="prateritum-value">{prateritum}</span>'
            f'&nbsp;<span class="partizip2-label">Partizip II:</span>'
            f'&nbsp;<span class="partizip2-value">{partizip2}</span>'
        )

        # Add help verb.
        help_verb = wiktionary.get_help_verb_from_wikitext(wikitext)
        if help_verb == "sein":
            editor.note["Example"] += (
                f'&nbsp;<span class="hilfsverb-label">Hilfsverb:</span>'
                f'&nbsp;<span class="hilfsverb-value">{help_verb}</span>'
            )

    _append_ai_details(editor, ai_response)

    # Add Wiktionary URL.
    editor.note["Example"] += f'<a href="{page.full_url}">{page.full_url}</a>'

    editor.set_note(editor.note)

    # Load IPA
    ipa = wiktionary.get_ipa_from_wikitext(wikitext)

    # Insert word
    html = f"<h2>{article_text}{word.strip()}</h2>[{ipa}]"
    editor.web.eval(f"setFormat('insertHTML', '{html}')")

    # Insert audio
    audio_url = wiktionary.get_audio_url_from_wikitext(wikitext)
    if audio_url:
        audio_url = f"\n{audio_url}"
        clipboard.setText(audio_url)
        # Trigger audio paste, so Anki can replace with proper tag.
        editor.onPaste()
        clipboard.setText(word)
    else:
        showInfo(f"Audio file was not found for: {word}")


def _append_ai_details(editor: aqt.editor.Editor, ai_response: ExplainWordResponse) -> None:
    if ai_response.additional_context:
        if editor.note["Example"]:
            editor.note["Example"] += "<br><br>"
        editor.note["Example"] += italic(ai_response.additional_context)

    # Add examples.
    editor.note["Example"] += '<ul class="examples">'
    for usage_example in ai_response.usage_examples:
        editor.note["Example"] += f"<li>{usage_example}</li>"
    editor.note["Example"] += "</ul>"

    # Add synonyms.
    if ai_response.synonyms:
        editor.note["Example"] += (
            '<span class="synonyms-label">Синоніми:</span><ul class="synonyms-list">'
        )
        for synonym in ai_response.synonyms:
            editor.note["Example"] += (
                f"<li>{bold(synonym.word)} - {italic(synonym.difference)}</li>"
            )
        editor.note["Example"] += "</ul>"

    # Add additional info.
    if ai_response.additional_info:
        editor.note["Example"] += (
            '<span class="additional-info-label">Додаткова інформація:</span>'
            '<ul class="additional-info-list">'
        )
        for info in ai_response.additional_info:
            editor.note["Example"] += f"<li>{info}</li>"
        editor.note["Example"] += "</ul>"


def _generate_back(explain_word_with_ai_response: ExplainWordResponse) -> str:
    back = _format_text_with_parentheses(explain_word_with_ai_response.ukrainian_translation)
    return back


def _format_text_with_parentheses(text: str) -> str:
    parts = re.split(r"(\([^)]+\))", text)

    result = []
    for part in parts:
        if part.startswith("("):
            result.append(part)
        elif part.strip():
            result.append(bold(part))

    return "".join(result)
