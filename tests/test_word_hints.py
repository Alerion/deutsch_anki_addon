import json
import re
import unittest
from unittest.mock import Mock, patch

from addon import wiktionary
from addon.ai.explain_word import (
    ExplainResponse,
    explain_phrase_with_ai,
    explain_word_with_ai,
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
WORD_CONTENT = RESPONSE.model_dump(exclude={"synonyms"})
WORD_STUDY = {"synonyms": [], "base_noun": None, "memory_hint": ""}


def word_generator(content, synonyms=None, *synonym_retries, **memory_aids):
    study = WORD_STUDY | {"synonyms": synonyms or []} | memory_aids
    return Mock(
        side_effect=[json.dumps(content), json.dumps(study)]
        + [json.dumps({"synonyms": batch}) for batch in synonym_retries]
    )


class WordHintTests(unittest.TestCase):
    def test_retries_empty_erforderlich_content_before_requesting_synonyms(self):
        empty = WORD_CONTENT | {
            "ukrainian_translation": "",
            "usage_examples": [],
            "additional_info": [],
        }
        examples = [
            "Für die Anmeldung ist ein gültiger Ausweis erforderlich.",
            "Die erforderlichen Unterlagen können Sie online hochladen.",
            "Eine vorherige Anmeldung ist nicht erforderlich.",
        ]
        complete = empty | {"ukrainian_translation": "необхідний", "usage_examples": examples}
        generate = Mock(
            side_effect=[json.dumps(empty), json.dumps(complete), json.dumps(WORD_STUDY)]
        )

        word = explain_word_with_ai("erforderlich", SpeechPart.ADJECTIVE, generate)

        self.assertIn("необхідний", action._generate_back(word))
        self.assertEqual(word.usage_examples, examples)
        first, retry, study = [call.args[0] for call in generate.call_args_list]
        self.assertTrue(first.rstrip().endswith("- Wort: erforderlich\n- Wortart: ADJECTIVE"))
        self.assertTrue(retry.startswith(first.rstrip()))
        self.assertIn("Antwort war unvollständig", retry)
        self.assertIn("необхідний", study)
        self.assertIn(examples[0], study)

    def test_rejects_missing_translation_or_examples_after_one_retry(self):
        for fields in ({"ukrainian_translation": " \t"}, {"usage_examples": [" "]}):
            with self.subTest(fields=fields):
                generate = Mock(return_value=json.dumps(WORD_CONTENT | fields))
                with self.assertRaisesRegex(ValueError, "incomplete card"):
                    explain_word_with_ai("beauftragen", SpeechPart.VERB, generate)
                self.assertEqual(generate.call_count, 2)

    def test_renders_only_recall_hints_on_back(self):
        output = WORD_CONTENT | {
            "ukrainian_translation": "доручити (офіційно), уповноважити",
            "back_contrasts": ["übertragen & zuweisen"],
        }
        generate = word_generator(
            output,
            [
                {"word": "übertragen & zuweisen", "difference": "Передати чи призначити завдання."},
                {"word": "bestellen", "difference": "замовити"},
            ],
            memory_hint="Уяви <завдання> на папері.",
            base_noun={"article": "der", "noun": "Auftrag", "ukrainian_translation": "доручення"},
        )
        word = explain_word_with_ai("beauftragen", SpeechPart.VERB, generate)
        self.assertEqual(generate.call_count, 2)
        study_prompt = generate.call_args.args[0]
        self.assertIn('Pflichtsynonyme: ["übertragen & zuweisen"]', study_prompt)
        self.assertIn("доручити (офіційно), уповноважити", study_prompt)
        self.assertIn("Klangassoziation", study_prompt)
        self.assertNotIn("memory_hint", generate.call_args_list[0].args[0])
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
        self.assertIn("übertragen &amp; zuweisen", example)
        self.assertIn("Передати чи призначити завдання.", example)
        memory_block = example.split('<div class="memory-hint">', 1)[1]
        self.assertIn("Як запам’ятати:", memory_block)
        self.assertIn("der Auftrag — доручення", memory_block)
        self.assertIn("Уяви &lt;завдання&gt; на папері.", memory_block)

        editor.note["Example"] = ""
        action._append_ai_details(editor, word.model_copy(update={"memory_hint": ""}))
        self.assertIn("der Auftrag — доручення", editor.note["Example"])
        self.assertNotIn("Уяви", editor.note["Example"])

        editor.note["Example"] = ""
        action._append_ai_details(editor, word.model_copy(update={"base_noun": None}))
        self.assertIn(
            'Уяви &lt;завдання&gt; на папері.</div><br><span class="additional-info-label">',
            editor.note["Example"],
        )

    def test_renders_reflexive_marker_only_next_to_the_matching_translation(self):
        generate = word_generator(
            WORD_CONTENT
            | {
                "ukrainian_translation": "помилятися(sich), блукати (без мети)",
                "back_contrasts": ["sich täuschen"],
                "usage_examples": ["Du irrst dich.", "Er irrte durch die Straßen."],
            },
            [{"word": "sich täuschen", "difference": "помилятися в оцінці чи припущенні"}],
        )
        word = explain_word_with_ai("irren", SpeechPart.VERB, generate)
        back = re.sub(r"<[^>]+>", "", action._generate_back(word))
        self.assertEqual(back, "помилятися(sich), блукати (без мети)[синонім: sich täuschen]")

    def test_examples_precede_related_words_and_memory_hint(self):
        output = WORD_CONTENT | {
            "ukrainian_translation": "завтрашній",
            "usage_examples": ["Die gestrige Sitzung fiel aus, aber die morgige findet statt."],
            "related_words": [
                {"word": "gestrig", "relation": "antonym", "explanation": "вчорашній"},
                {
                    "word": "zukünftig",
                    "relation": "comparison",
                    "explanation": "майбутній, не лише <завтра>",
                },
            ],
        }
        generate = word_generator(output, memory_hint="morgig = morgen (завтра) + -ig.")
        word = explain_word_with_ai("morgig", None, generate)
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
        result = WORD_CONTENT | {
            "related_words": [
                {"word": word, "relation": "comparison", "explanation": "майбутній"}
                for word in ("zukünftig", "künftig", "kommend")
            ],
        }
        with self.assertRaisesRegex(ValueError, "valid card JSON"):
            explain_word_with_ai("morgig", None, word_generator(result))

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
        generate = word_generator(
            WORD_CONTENT | {"back_contrasts": ["Aufschieben", "verschieben", " vertagen "]},
            [
                {"word": "verschieben", "difference": "перенести на інший час"},
                {"word": "Vertagen", "difference": "перенести засідання чи обговорення"},
            ],
        )
        word = explain_word_with_ai("aufschieben", None, generate)
        self.assertIn('Pflichtsynonyme: ["vertagen"]', generate.call_args.args[0])
        self.assertEqual(word.back_contrasts, ["vertagen"])
        self.assertEqual([synonym.word for synonym in word.synonyms], ["vertagen", "verschieben"])

    def test_retries_only_missing_hint_explanations_without_losing_other_synonyms(self):
        generate = word_generator(
            WORD_CONTENT | {"back_contrasts": ["kündigen", "feuern", "rauswerfen"]},
            [
                {"word": "kündigen", "difference": "розірвати трудовий договір"},
                {"word": "feuern", "difference": "  "},
                {"word": "freisetzen", "difference": "евфемізм для звільнення"},
            ],
            [
                {"word": "feuern", "difference": "розмовне: звільнити з роботи"},
                {"word": "rauswerfen", "difference": "розмовне: вигнати, звільнити"},
            ],
            memory_hint="lassen — відпускати, ent- вказує на усунення.",
        )
        word = explain_word_with_ai("entlassen", None, generate)
        self.assertEqual(generate.call_count, 3)
        self.assertIn('Pflichtsynonyme: ["feuern", "rauswerfen"]', generate.call_args.args[0])
        self.assertIn("Höchstzahl zusätzlicher Synonyme: 0", generate.call_args.args[0])
        self.assertNotIn("memory_hint", generate.call_args.args[0])
        self.assertEqual(word.memory_hint, "lassen — відпускати, ent- вказує на усунення.")
        self.assertEqual(word.back_contrasts, ["kündigen", "feuern", "rauswerfen"])
        self.assertEqual(
            [synonym.word for synonym in word.synonyms],
            ["kündigen", "feuern", "rauswerfen", "freisetzen"],
        )

    def test_reports_missing_explanation_after_retry_instead_of_dropping_hint(self):
        generate = word_generator(WORD_CONTENT | {"back_contrasts": ["vertagen"]}, [], [])
        with self.assertRaisesRegex(ValueError, "did not explain.*vertagen"):
            explain_word_with_ai("aufschieben", None, generate)
        self.assertEqual(generate.call_count, 3)

    def test_caps_back_contrasts(self):
        result = WORD_CONTENT | {"back_contrasts": ["a", "b", "c", "d"]}
        with self.assertRaisesRegex(ValueError, "valid card JSON"):
            explain_word_with_ai("beauftragen", None, word_generator(result))

    def test_word_without_hints_and_phrase_render_unchanged(self):
        word = explain_word_with_ai("beauftragen", None, word_generator(WORD_CONTENT))
        payload = RESPONSE.model_dump()
        payload["back_contrasts"] = ["übertragen"]
        payload["related_words"] = [
            {"word": "ausführen", "relation": "comparison", "explanation": "виконати"}
        ]
        generate = Mock(return_value=json.dumps(payload))
        phrase = explain_phrase_with_ai("einen Auftrag erteilen", generate)
        generate.assert_called_once()
        self.assertEqual(action._generate_back(word), action._generate_back(phrase))
        self.assertEqual(phrase.model_dump(), RESPONSE.model_dump())
        word_editor, phrase_editor = Mock(note={"Example": ""}), Mock(note={"Example": ""})
        action._append_ai_details(word_editor, word)
        action._append_ai_details(phrase_editor, phrase)
        self.assertEqual(word_editor.note["Example"], phrase_editor.note["Example"])
        self.assertNotIn('class="related-words"', word_editor.note["Example"])
        self.assertNotIn("Як запам’ятати:", word_editor.note["Example"])
