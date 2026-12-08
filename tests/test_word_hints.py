import json
import re
import unittest
from unittest.mock import Mock, patch

from addon import wiktionary
from addon.ai.explain_word import (
    ExplainResponse,
    explain_phrase_with_ai,
    explain_word_with_ai,
    get_generator,
)
from addon.shortcut_actions import insert_word_description_action as action

RESPONSE = ExplainResponse(
    ukrainian_translation="доручити (завдання)",
    additional_context="",
    usage_examples=["Wir beauftragen eine Firma."],
    synonyms=[],
    additional_info=["jemanden mit etwas beauftragen — доручити комусь щось"],
)


class WordHintTests(unittest.TestCase):
    def test_renders_only_recall_hints_on_back(self):
        output = RESPONSE.model_dump() | {
            "synonyms": [{"word": "bestellen", "difference": "замовити"}],
            "ukrainian_translation": "доручити (офіційно), уповноважити",
            "back_contrasts": ["übertragen & zuweisen"],
            "memory_hint": "Уяви <завдання> на папері.",
            "base_noun": {
                "article": "der",
                "noun": "Auftrag",
                "ukrainian_translation": "доручення",
            },
        }
        word = explain_word_with_ai("beauftragen", None, lambda _: json.dumps(output))
        back = action._generate_back(word)
        self.assertIn("доручити", back)
        self.assertTrue(
            re.sub(r"<[^>]+>", "", back).startswith("доручити (офіційно), уповноважити")
        )
        self.assertNotIn(" · ", back)
        self.assertIn("[синонім: <b>übertragen &amp; zuweisen</b>]", back)
        self.assertNotIn("bestellen", back)
        self.assertNotIn("Auftrag", back)
        self.assertNotIn("Уяви", back)

        editor = Mock(note={"Example": ""})
        action._append_ai_details(editor, word)
        example = editor.note["Example"]
        self.assertIn("bestellen", example)
        self.assertIn("der Auftrag — доручення", example)
        self.assertNotIn("Уяви", example)
        self.assertNotIn("zuweisen", example)

        editor.note["Example"] = ""
        action._append_ai_details(editor, word.model_copy(update={"base_noun": None}))
        self.assertIn(
            'Уяви &lt;завдання&gt; на папері.</div><br><span class="additional-info-label">',
            editor.note["Example"],
        )

    @patch.object(action, "showInfo")
    def test_word_example_has_blank_line_before_wiktionary_link(self, _show_info):
        editor = Mock(note={"Info": ""})
        url = "https://de.wiktionary.org/wiki/benachbart"
        details = action.WordDetails(wiktionary.Page(1, url), "", None, None)
        action._insert_word_description(editor, "benachbart", RESPONSE, details)
        self.assertTrue(
            editor.note["Example"].endswith(f'<div><br></div><a href="{url}">{url}</a>')
        )

    def test_drops_contrasts_that_reveal_the_spelling(self):
        output = RESPONSE.model_dump() | {
            "back_contrasts": ["Aufschieben", "verschieben", "vertagen"],
            "synonyms": [{"word": "verschieben", "difference": "перенести на інший час"}],
        }
        word = explain_word_with_ai("aufschieben", None, lambda _: json.dumps(output))
        self.assertEqual(word.back_contrasts, ["vertagen"])
        self.assertEqual(word.synonyms[0].word, "verschieben")

    def test_caps_back_contrasts(self):
        result = RESPONSE.model_dump()
        result["back_contrasts"] = ["a", "b", "c", "d"]
        with self.assertRaisesRegex(ValueError, "valid card JSON"):
            explain_word_with_ai("beauftragen", None, lambda _: json.dumps(result))

    def test_original_word_response_and_phrase_render_unchanged(self):
        word = explain_word_with_ai("beauftragen", None, lambda _: RESPONSE.model_dump_json())
        payload = RESPONSE.model_dump()
        payload["back_contrasts"] = ["übertragen"]
        phrase = explain_phrase_with_ai("einen Auftrag erteilen", lambda _: json.dumps(payload))
        self.assertEqual(action._generate_back(word), action._generate_back(phrase))
        self.assertEqual(phrase.model_dump(), RESPONSE.model_dump())

    @patch("addon.ai.explain_word._get_genai_client")
    def test_gemini_uses_the_matching_response_schema(self, get_client):
        generate_content = get_client.return_value.models.generate_content
        generate_content.return_value.text = "{}"
        config = {"AI_PROVIDER": "gemini", "GENAI_API_KEY": "unused"}
        get_generator(config)("word")
        word_schema = generate_content.call_args.kwargs["config"].response_json_schema
        get_generator(config, for_phrase=True)("phrase")
        phrase_schema = generate_content.call_args.kwargs["config"].response_json_schema
        self.assertIn("base_noun", word_schema["properties"])
        self.assertNotIn("base_noun", phrase_schema["properties"])
