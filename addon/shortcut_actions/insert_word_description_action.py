import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from weakref import WeakSet

import aqt.editor
from aqt import mw
from aqt.operations import QueryOp
from aqt.qt import QLabel
from aqt.utils import showInfo, showWarning, tooltip
from PyQt6 import sip
from requests import RequestException

from .. import wiktionary
from ..ai.explain_word import (
    ExplainResponse,
    ExplainWordResponse,
    Generate,
    explain_phrase_with_ai,
    explain_word_with_ai,
)
from ..ai.pi_backend import get_pi_generator
from ..card_html import (
    GENDER_TO_TEXT,
    SPEECH_PART_TO_TEXT,
    bold,
    get_speech_part_from_text,
    italic,
)
from ..enums import SpeechPart
from .insert_audio_action import insert_downloaded_audio

_generating: WeakSet[aqt.editor.Editor] = WeakSet()


@dataclass
class WordDetails:
    page: wiktionary.Page
    wikitext: str
    speech_part: SpeechPart | None
    audio: tuple[str, bytes] | None


def insert_word_description(editor: aqt.editor.Editor) -> None:
    if editor in _generating:
        tooltip("Already generating a card…", parent=editor.widget)
        return

    config = mw.addonManager.getConfig(__name__)
    if config is None:
        showInfo("Config is not available")
        return

    note = editor.note
    if note is None:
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
    try:
        generate = get_pi_generator(config)
    except ValueError as exc:
        showWarning(str(exc), parent=editor.widget, textFormat="plain")
        return

    status = QLabel("Preparing card…", editor.widget)
    editor.outerLayout.addWidget(status)
    status.show()

    def set_stage(text: str) -> None:
        if editor in _generating and not sip.isdeleted(status):
            status.setText(text)

    def report_stage(text: str) -> None:
        mw.taskman.run_on_main(lambda: set_stage(text))

    def finish() -> None:
        _generating.discard(editor)
        if not sip.isdeleted(status):
            status.hide()
            status.deleteLater()

    def failure(error: Exception) -> None:
        finish()
        if editor.note is note:
            showWarning(str(error), parent=editor.widget, textFormat="plain")

    original_fields = note.fields.copy()
    speech_part = None if is_phrase else get_speech_part_from_text(note["Info"])

    def generate_description() -> tuple[ExplainResponse, WordDetails | None]:
        if is_phrase:
            report_stage("Generating explanation with AI…")
            return explain_phrase_with_ai(text, generate), None
        return _prepare_word(text, speech_part, generate, report_stage)

    def success(result: tuple[ExplainResponse, WordDetails | None]) -> None:
        def apply() -> None:
            try:
                if editor.note is not note:
                    return
                if note.fields != original_fields:
                    showInfo("The note changed while generating the card. Run the shortcut again.")
                    return
                response, details = result
                if details is None:
                    _insert_phrase_description(editor, text, response)
                else:
                    _insert_word_description(editor, text, response, details)
            finally:
                finish()

        if editor.note is note:
            set_stage("Inserting card details…")
            editor.call_after_note_saved(apply, keepFocus=True)
        else:
            finish()

    _generating.add(editor)
    (
        QueryOp(parent=editor.widget, op=lambda _: generate_description(), success=success)
        .without_collection()
        .failure(failure)
        .run_in_background()
    )


def _insert_phrase_description(
    editor: aqt.editor.Editor, phrase: str, ai_response: ExplainResponse
) -> None:
    web = editor.web
    if web is None:
        return
    assert editor.note is not None
    editor.note["Front"] = ""
    editor.note["Example"] = ""

    # Add translation.
    editor.note["Back"] = _generate_back(ai_response)

    # Build Example field.
    _append_ai_details(editor, ai_response)

    editor.set_note(editor.note)

    # Insert phrase
    html = f"<h2>{escape(phrase)}</h2>"
    web.eval(f"setFormat('insertHTML', {json.dumps(html)})")


def _prepare_word(
    word: str,
    speech_part: SpeechPart | None,
    generate: Generate,
    report_stage: Callable[[str], None],
) -> tuple[ExplainWordResponse, WordDetails]:
    report_stage("Looking up the word in Wiktionary…")
    page = wiktionary.find_word_page(word)
    if not page:
        raise ValueError(f"Page not found for word '{word}'")

    wikitext = wiktionary.get_page_wikitext(page.page_id)
    if not wikitext:
        raise ValueError(f"No wikitext found for: {word}")

    speech_part = speech_part or wiktionary.get_speech_part_from_wikitext(wikitext)
    report_stage("Generating explanation with AI…")
    response = explain_word_with_ai(word, speech_part, generate)
    report_stage("Loading pronunciation audio…")
    audio = None
    try:
        audio_name = wiktionary.get_audio_file_name_from_wikitext(wikitext)
        if audio_name and (audio_url := wiktionary.get_file_url(audio_name)):
            audio = audio_name, wiktionary.download_audio_file(audio_url)
    except RequestException:
        pass
    return response, WordDetails(page, wikitext, speech_part, audio)


def _insert_word_description(
    editor: aqt.editor.Editor, word: str, ai_response: ExplainResponse, details: WordDetails
) -> None:
    web = editor.web
    if web is None:
        return
    assert editor.note is not None
    wikitext = details.wikitext
    speech_part = details.speech_part
    if speech_part in SPEECH_PART_TO_TEXT and not get_speech_part_from_text(editor.note["Info"]):
        editor.note["Info"] = SPEECH_PART_TO_TEXT[speech_part]

    editor.note["Front"] = ""
    editor.note["Example"] = ""

    # Add translation.
    editor.note["Back"] = _generate_back(ai_response)

    # NOUN
    article_text = ""
    if speech_part == SpeechPart.NOUN:
        # Set article.
        gender = wiktionary.get_gender_from_wikitext(wikitext)
        if gender:
            article_text = GENDER_TO_TEXT[gender]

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
    page_url = escape(details.page.full_url)
    editor.note["Example"] += f'<div><br></div><a href="{page_url}">{page_url}</a>'

    editor.set_note(editor.note)

    ipa = escape(wiktionary.get_ipa_from_wikitext(wikitext) or "")
    html = f"<h2>{article_text}{escape(word)}</h2>[{ipa}]"
    web.eval(f"setFormat('insertHTML', {json.dumps(html)})")

    if details.audio is None:
        showInfo(f"Audio file was not available for: {word}")
        return
    insert_downloaded_audio(editor, *details.audio, prefix="<br>")


def _append_ai_details(editor: aqt.editor.Editor, ai_response: ExplainResponse) -> None:
    assert editor.note is not None
    if ai_response.usage_examples:
        items = "".join(f"<li>{escape(example)}</li>" for example in ai_response.usage_examples)
        editor.note["Example"] += f'<ul class="examples">{items}</ul>'
    elif ai_response.additional_context and editor.note["Example"]:
        editor.note["Example"] += "<br><br>"

    if ai_response.additional_context:
        editor.note["Example"] += italic(escape(ai_response.additional_context))

    if isinstance(ai_response, ExplainWordResponse) and ai_response.related_words:
        editor.note["Example"] += (
            '<div class="related-words"><span class="related-words-label">'
            'Пов’язані слова:</span><ul class="related-words-list">'
        )
        for related in ai_response.related_words:
            label = "Протилежне" if related.relation == "antonym" else "Для порівняння"
            editor.note["Example"] += (
                f"<li>{label}: {bold(escape(related.word))} — {escape(related.explanation)}</li>"
            )
        editor.note["Example"] += "</ul></div>"

    # Add synonyms.
    if ai_response.synonyms:
        editor.note["Example"] += (
            '<span class="synonyms-label">Синоніми:</span><ul class="synonyms-list">'
        )
        for synonym in ai_response.synonyms:
            editor.note["Example"] += (
                f"<li>{bold(escape(synonym.word))} - {italic(escape(synonym.difference))}</li>"
            )
        editor.note["Example"] += "</ul>"

    if isinstance(ai_response, ExplainWordResponse):
        base_noun, memory_hint = ai_response.base_noun, ai_response.memory_hint.strip()
        if base_noun or memory_hint:
            editor.note["Example"] += f'<div class="memory-hint">{bold("Як запам’ятати:")}'
            if base_noun:
                noun = escape(f"{base_noun.article} {base_noun.noun}")
                meaning = escape(base_noun.ukrainian_translation)
                editor.note["Example"] += (
                    f'<div class="base-noun">{bold("Іменник в основі:")} {noun} — {meaning}</div>'
                )
            if memory_hint:
                editor.note["Example"] += f" {escape(memory_hint)}"
            editor.note["Example"] += "</div>"

    # Add additional info.
    if ai_response.additional_info:
        editor.note["Example"] += (
            '<br><span class="additional-info-label">Додаткова інформація:</span>'
            '<ul class="additional-info-list">'
        )
        for info in ai_response.additional_info:
            editor.note["Example"] += f"<li>{escape(info)}</li>"
        editor.note["Example"] += "</ul>"


def _generate_back(response: ExplainResponse) -> str:
    back = _format_text_with_parentheses(escape(response.ukrainian_translation))
    if isinstance(response, ExplainWordResponse):
        contrasts = [word.strip() for word in response.back_contrasts if word.strip()]
        if contrasts:
            label = "синонім" if len(contrasts) == 1 else "синоніми"
            highlighted = ", ".join(f"<b>{escape(word)}</b>" for word in contrasts)
            back += f"<br><br>[{label}: {highlighted}]"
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
