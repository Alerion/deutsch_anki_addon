import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from addon.ai.explain_word import ExplainResponse
from addon.ai.pi_backend import TIMEOUT_SECONDS, get_pi_generator
from addon.shortcut_actions import editor_fields, insert_audio_action
from addon.shortcut_actions import insert_word_description_action as action

CARD = ExplainResponse(
    ukrainian_translation="це залежить",
    additional_context="",
    usage_examples=["Das kommt darauf an."],
    synonyms=[],
    additional_info=[],
)


class PiGeneratorTests(unittest.TestCase):
    @patch("addon.ai.pi_backend.subprocess.run")
    def test_sends_prompt_on_stdin_without_tools_or_sessions(self, run):
        run.return_value = subprocess.CompletedProcess(
            [], 0, stdout=CARD.model_dump_json(), stderr=""
        )
        generate = get_pi_generator({"PI_COMMAND": ["node", "launcher.js"], "PI_DEBUG_LOG": False})

        self.assertEqual(generate("Das kommt darauf an"), CARD.model_dump_json())
        args = run.call_args.args[0]
        self.assertEqual(args[:2], ["node", "launcher.js"])
        self.assertIn("--no-tools", args)
        self.assertIn("--no-session", args)
        self.assertNotIn("Das kommt darauf an", args)
        self.assertEqual(run.call_args.kwargs["input"], "Das kommt darauf an")
        self.assertEqual(run.call_args.kwargs["timeout"], TIMEOUT_SECONDS)

    @patch("addon.ai.pi_backend.subprocess.run")
    def test_reports_timeout(self, run):
        run.side_effect = subprocess.TimeoutExpired("pi", TIMEOUT_SECONDS)
        generate = get_pi_generator({"PI_COMMAND": ["pi"], "PI_DEBUG_LOG": False})
        with self.assertRaisesRegex(RuntimeError, "Pi did not finish"):
            generate("prompt")

    @patch("addon.ai.pi_backend.subprocess.run")
    def test_records_raw_reply_and_timeout_in_separate_files(self, run):
        reply = "not JSON — відповідь"
        run.side_effect = [
            subprocess.CompletedProcess([], 0, stdout=reply, stderr="warning"),
            subprocess.TimeoutExpired("pi", TIMEOUT_SECONDS, output="частково".encode()),
        ]
        with TemporaryDirectory() as temp:
            directory = Path(temp) / ".pi-debug"
            with patch("addon.ai.pi_backend._get_log_dir", return_value=directory):
                generate = get_pi_generator({"PI_COMMAND": ["pi"]})
            self.assertEqual(generate("Wort: Aufzug\n"), reply)
            with self.assertRaisesRegex(RuntimeError, "Pi did not finish"):
                generate("Wort: fallen")
            paths = sorted(directory.glob("*.json"))
            self.assertEqual(len(paths), 2)
            self.assertRegex(paths[0].name, r"^\d{4}-\d{2}-\d{2}T")
            ok, timeout = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
            self.assertEqual(ok["prompt"], "Wort: Aufzug\n")
            self.assertEqual(ok["response"], reply)
            self.assertEqual(ok["stderr"], "warning")
            self.assertEqual(ok["exit_code"], 0)
            self.assertEqual(timeout["response"], "частково")
            self.assertIsNone(timeout["exit_code"])
            self.assertIn("Pi did not finish", timeout["error"])


class FrontFieldTests(unittest.TestCase):
    def setUp(self):
        self.editor = Mock(addMode=True)
        self.editor.note = {"Front": "", "Back": "", "Example": "", "Info": ""}
        self.media = self.editor.mw.col.media
        self.media.write_data.return_value = "De-schwingen-renamed.ogg"
        self.update_note = self.enterContext(patch.object(editor_fields, "update_note"))

    def test_generated_word_has_audio_after_word_and_ipa_before_reload(self):
        details = action.WordDetails(
            page=action.wiktionary.Page(1, "https://example.com/schwingen"),
            wikitext="entry",
            speech_part=None,
            audio=("De-schwingen.ogg", b"audio"),
        )
        expected = "<h2>schwingen</h2>[ˈʃvɪŋən]<br>[sound:De-schwingen-renamed.ogg]"
        self.editor.loadNoteKeepingFocus.side_effect = lambda: self.assertEqual(
            self.editor.note["Front"], expected
        )
        with patch.object(action.wiktionary, "get_ipa_from_wikitext", return_value="ˈʃvɪŋən"):
            action._insert_word_description(self.editor, "schwingen", CARD, details)

        self.media.write_data.assert_called_once_with("De-schwingen.ogg", b"audio")
        self.editor.loadNoteKeepingFocus.assert_called_once_with()
        self.editor.web.eval.assert_not_called()
        self.update_note.assert_not_called()

    def start_audio_insert(self):
        self.editor.mw.app.clipboard.return_value.text.return_value = "schwingen"
        with (
            patch.object(action.wiktionary, "find_word_page", return_value=Mock(page_id=1)),
            patch.object(action.wiktionary, "get_page_wikitext", return_value="entry"),
            patch.object(
                action.wiktionary,
                "get_audio_file_name_from_wikitext",
                return_value="De-schwingen.ogg",
            ),
            patch.object(action.wiktionary, "get_file_url", return_value="https://example.com"),
            patch.object(action.wiktionary, "download_audio_file", return_value=b"audio"),
        ):
            insert_audio_action.insert_audio(self.editor)
        return self.editor.call_after_note_saved.call_args.args[0]

    def test_audio_shortcut_appends_after_pending_front_edit_and_persists(self):
        self.editor.addMode = False
        self.editor.note["Back"] = "untouched"
        callback = self.start_audio_insert()
        self.media.write_data.assert_not_called()
        self.editor.note["Front"] = "<h2>schwingen</h2>[ˈʃvɪŋən]"
        callback()

        self.assertEqual(
            self.editor.note["Front"],
            "<h2>schwingen</h2>[ˈʃvɪŋən]<br>[sound:De-schwingen-renamed.ogg]",
        )
        self.assertEqual(self.editor.note["Back"], "untouched")
        self.update_note.assert_called_once_with(parent=self.editor.widget, note=self.editor.note)
        self.update_note.return_value.run_in_background.assert_called_once_with(
            initiator=self.editor
        )
        self.editor.loadNoteKeepingFocus.assert_called_once_with()
        self.editor.web.eval.assert_not_called()

    def test_audio_shortcut_does_not_modify_a_different_note(self):
        callback = self.start_audio_insert()
        original_note = self.editor.note
        self.editor.note = original_note.copy()
        callback()

        self.assertEqual(self.editor.note["Front"], "")
        self.assertEqual(original_note["Front"], "")
        self.media.write_data.assert_not_called()
        self.editor.loadNoteKeepingFocus.assert_not_called()


class BackgroundGenerationTests(unittest.TestCase):
    def setUp(self):
        self.editor = Mock()
        self.editor.note.fields = ["original"]
        self.editor.mw.app.clipboard.return_value.text.return_value = "Das kommt darauf an"
        self.editor.call_after_note_saved.side_effect = lambda callback, **_: callback()
        mw = self.enterContext(patch.object(action, "mw"))
        mw.addonManager.getConfig.return_value = {}
        mw.taskman.run_on_main.side_effect = lambda callback: callback()
        self.status = self.enterContext(patch.object(action, "QLabel")).return_value
        self.enterContext(patch.object(action, "sip")).isdeleted.return_value = False
        self.addCleanup(action._generating.discard, self.editor)

    def start_generation(self, output):
        with (
            patch.object(action, "get_pi_generator", return_value=lambda _: output),
            patch.object(action, "QueryOp") as query_op,
        ):
            action.insert_word_description(self.editor)
        return query_op.call_args.kwargs, query_op.return_value.without_collection.return_value

    @patch.object(action, "showWarning")
    @patch.object(action, "_insert_phrase_description")
    def test_invalid_json_does_not_apply_to_note(self, insert, warn):
        callbacks, op = self.start_generation("not JSON")
        with self.assertRaisesRegex(ValueError, "valid card JSON") as error:
            callbacks["op"](None)
        op.failure.call_args.args[0](error.exception)
        self.assertEqual(self.editor.note.fields, ["original"])
        self.assertNotIn(self.editor, action._generating)
        warn.assert_called_once()
        self.status.deleteLater.assert_called_once()
        insert.assert_not_called()

    @patch.object(action, "showWarning")
    @patch.object(action, "_insert_phrase_description")
    def test_incomplete_card_does_not_apply_to_note(self, insert, warn):
        empty = CARD.model_copy(update={"ukrainian_translation": "", "usage_examples": []})
        callbacks, op = self.start_generation(empty.model_dump_json())
        with self.assertRaisesRegex(ValueError, "incomplete card") as error:
            callbacks["op"](None)
        op.failure.call_args.args[0](error.exception)
        self.assertEqual(self.editor.note.fields, ["original"])
        warn.assert_called_once()
        insert.assert_not_called()

    @patch.object(action, "showInfo")
    @patch.object(action, "_insert_phrase_description")
    def test_result_is_discarded_after_user_edits_note(self, insert, info):
        callbacks, _ = self.start_generation(CARD.model_dump_json())
        result = callbacks["op"](None)
        self.editor.note.fields[0] = "user edit"
        callbacks["success"](result)
        self.assertEqual(self.editor.note.fields, ["user edit"])
        info.assert_called_once()
        insert.assert_not_called()

    @patch.object(action, "_insert_phrase_description")
    def test_result_is_applied_to_unchanged_note(self, insert):
        callbacks, _ = self.start_generation(CARD.model_dump_json())
        callbacks["success"](callbacks["op"](None))
        insert.assert_called_once_with(self.editor, "Das kommt darauf an", CARD)
        self.assertEqual(
            [call.args[0] for call in self.status.setText.call_args_list],
            ["Generating explanation with AI…", "Inserting card details…"],
        )
        self.status.deleteLater.assert_called_once()

    def test_word_generation_reports_wiktionary_ai_and_audio(self):
        stages = []
        with (
            patch.object(action.wiktionary, "find_word_page", return_value=Mock(page_id=1)),
            patch.object(action.wiktionary, "get_page_wikitext", return_value="entry"),
            patch.object(action.wiktionary, "get_audio_file_name_from_wikitext", return_value=None),
        ):
            generate = Mock(
                side_effect=[
                    CARD.model_dump_json(exclude={"synonyms"}),
                    '{"synonyms":[],"base_noun":null,"memory_hint":""}',
                ]
            )
            action._prepare_word("Aufzug", None, generate, stages.append)
        self.assertEqual(
            stages,
            [
                "Looking up the word in Wiktionary…",
                "Generating explanation with AI…",
                "Loading pronunciation audio…",
            ],
        )
