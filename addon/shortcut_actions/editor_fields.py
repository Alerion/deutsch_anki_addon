from anki.notes import Note
from aqt.editor import Editor
from aqt.operations.note import update_note


def apply_field_changes(editor: Editor, note: Note) -> None:
    # Reloading the editor alone does not save changes to an existing note.
    if not editor.addMode:
        update_note(parent=editor.widget, note=note).run_in_background(initiator=editor)
    editor.loadNoteKeepingFocus()
