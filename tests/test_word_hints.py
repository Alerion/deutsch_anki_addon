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
from addon.enums import SpeechPart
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

    def test_examples_precede_related_words_and_memory_hint(self):
        output = RESPONSE.model_dump() | {
            "ukrainian_translation": "завтрашній",
            "usage_examples": ["Die gestrige Sitzung fiel aus, aber die morgige findet statt."],
            "memory_hint": "morgig = morgen (завтра) + -ig.",
            "related_words": [
                {"word": "gestrig", "relation": "antonym", "explanation": "вчорашній"},
                {
                    "word": "zukünftig",
                    "relation": "comparison",
                    "explanation": "майбутній, не лише <завтра>",
                },
            ],
        }
        word = explain_word_with_ai("morgig", None, lambda _: json.dumps(output))
        back = action._generate_back(word)
        self.assertNotIn("gestrig", back)
        self.assertNotIn("zukünftig", back)

        editor = Mock(note={"Example": ""})
        action._append_ai_details(editor, word)
        example = editor.note["Example"]
        plain = re.sub(r"<[^>]+>", "", example)
        self.assertIn("Протилежне: gestrig — вчорашній", plain)
        self.assertIn("Для порівняння: zukünftig — майбутній, не лише &lt;завтра&gt;", plain)
        self.assertTrue(example.startswith('<ul class="examples"><li>Die gestrige Sitzung'))
        self.assertLess(
            example.index('class="related-words"'), example.index('class="memory-hint"')
        )
        self.assertNotIn("Синоніми:", example)

    def test_caps_related_words(self):
        result = RESPONSE.model_dump() | {
            "related_words": [
                {"word": word, "relation": "comparison", "explanation": "майбутній"}
                for word in ("zukünftig", "künftig", "kommend")
            ],
        }
        with self.assertRaisesRegex(ValueError, "valid card JSON"):
            explain_word_with_ai("morgig", None, lambda _: json.dumps(result))

    @patch.object(action, "showInfo")
    def test_noun_forms_precede_examples(self, _show_info):
        editor = Mock(note={"Info": ""})
        url = "https://de.wiktionary.org/wiki/Erbrechen"
        wikitext = "Genus=n\nNominativ Plural=-\nGenitiv Singular=Erbrechens"
        details = action.WordDetails(wiktionary.Page(1, url), wikitext, SpeechPart.NOUN, None)
        response = RESPONSE.model_copy(update={"usage_examples": ["Das Erbrechen hat aufgehört."]})
        action._insert_word_description(editor, "Erbrechen", response, details)
        example = editor.note["Example"]
        self.assertTrue(example.startswith('<span class="plural-label">plural:</span>'))
        self.assertIn('<span class="plural-value">-</span>', example)
        self.assertIn(
            '<span class="genitive-value">Erbrechens</span><ul class="examples">', example
        )
        self.assertTrue(example.endswith(f'<div><br></div><a href="{url}">{url}</a>'))

    @patch.object(action, "showInfo")
    def test_verb_forms_precede_examples(self, _show_info):
        editor = Mock(note={"Info": ""})
        url = "https://de.wiktionary.org/wiki/ankommen"
        wikitext = "Präteritum_ich=kam an\nPartizip II=angekommen\nHilfsverb=sein"
        details = action.WordDetails(wiktionary.Page(1, url), wikitext, SpeechPart.VERB, None)
        response = RESPONSE.model_copy(update={"usage_examples": ["Der Zug kommt gleich an."]})
        action._insert_word_description(editor, "ankommen", response, details)
        example = editor.note["Example"]
        self.assertTrue(example.startswith('<span class="prateritum-label">Präteritum:</span>'))
        self.assertIn('<span class="partizip2-value">angekommen</span>', example)
        self.assertIn('<span class="hilfsverb-value">sein</span><ul class="examples">', example)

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
        payload["related_words"] = [
            {"word": "ausführen", "relation": "comparison", "explanation": "виконати"}
        ]
        phrase = explain_phrase_with_ai("einen Auftrag erteilen", lambda _: json.dumps(payload))
        self.assertEqual(action._generate_back(word), action._generate_back(phrase))
        self.assertEqual(phrase.model_dump(), RESPONSE.model_dump())
        word_editor, phrase_editor = Mock(note={"Example": ""}), Mock(note={"Example": ""})
        action._append_ai_details(word_editor, word)
        action._append_ai_details(phrase_editor, phrase)
        self.assertEqual(word_editor.note["Example"], phrase_editor.note["Example"])
        self.assertNotIn('class="related-words"', word_editor.note["Example"])

    @patch("addon.ai.explain_word._get_genai_client")
    def test_gemini_uses_the_matching_response_schema(self, get_client):
        generate_content = get_client.return_value.models.generate_content
        generate_content.return_value.text = "{}"
        config = {"AI_PROVIDER": "gemini", "GENAI_API_KEY": "unused"}
        get_generator(config)("word")
        word_schema = generate_content.call_args.kwargs["config"].response_json_schema
        get_generator(config, for_phrase=True)("phrase")
        phrase_schema = generate_content.call_args.kwargs["config"].response_json_schema
        for field in ("base_noun", "related_words"):
            self.assertIn(field, word_schema["properties"])
            self.assertNotIn(field, phrase_schema["properties"])
