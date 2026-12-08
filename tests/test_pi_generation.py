import subprocess
import unittest
from unittest.mock import Mock, patch

from addon.ai.explain_word import ExplainWordResponse, get_generator
from addon.ai.pi_backend import TIMEOUT_SECONDS
from addon.shortcut_actions import insert_word_description_action as action

CARD = ExplainWordResponse(
    ukrainian_translation="це залежить",
    additional_context="",
    usage_examples=["Das kommt darauf an."],
    synonyms=[],
    additional_info=[],
)


class PiGeneratorTests(unittest.TestCase):
    @patch("addon.ai.pi_backend.subprocess.run")
    def test_sends_prompt_on_stdin_without_tools_or_sessions(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, stdout=CARD.model_dump_json())
        generate = get_generator({"PI_COMMAND": ["node", "launcher.js"]})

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
        generate = get_generator({"PI_COMMAND": ["pi"]})
        with self.assertRaisesRegex(RuntimeError, "Pi did not finish"):
            generate("prompt")


class BackgroundGenerationTests(unittest.TestCase):
    def setUp(self):
        self.editor = Mock()
        self.editor.note.fields = ["original"]
        self.editor.mw.app.clipboard.return_value.text.return_value = "Das kommt darauf an"
        self.editor.call_after_note_saved.side_effect = lambda callback, **_: callback()
        self.addCleanup(action._generating.discard, self.editor)

    def start_generation(self, output):
        with (
            patch.object(action, "mw") as mw,
            patch.object(action, "get_generator", return_value=lambda _: output),
            patch.object(action, "QueryOp") as query_op,
            patch.object(action, "tooltip"),
        ):
            mw.addonManager.getConfig.return_value = {}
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
