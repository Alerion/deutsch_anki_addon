# Mark Deutch with colors

## Hotkeys

- ``F1`` - generate Anki card for copied word. Use ``F12`` in Edit card window.
- ``F2`` - insert "der".
- ``F3`` - insert "die".
- ``F4`` - insert "das".
- ``F5`` - color text red and make it bold.
- ``F6`` - insert "NOUN".
- ``F7`` - insert "VERB".
- ``F8`` - insert "ADJECTIVE".
- ``F9`` - insert "ADVERB".
- ``F10`` - insert "PRONOUN".
- ``Alt+F1`` - append pronunciation audio for the copied word to the end of `Front`.

## Install

Install dependencies:

    uv sync
    . .venv/bin/activate

Copy and edit .env file:

    cp .env.template .env

Create symlink to addons folder following instruction from:

    just create-addon-symlink

Install dependencies into addon folder

    just install-dependencies-for-anki

Run anki in console:

    just start-anki

Verify setup:

    just doctor

On Linux, `.env` typically looks like:

    ANKI_FOLDER=/path/to/bin
    ANKI_ADDONS_FOLDER=/home/user/.local/share/Anki2

Edit addon config in Anki UI: Tools -> Add-ons -> deutsch_anki_addon -> Config

### Card generation with Pi

Install Pi and sign in to your ChatGPT account
with `pi auth login openai-codex` (or `/login openai-codex` inside Pi). Run
`pi --list-models openai-codex` to find available models. The default `PI_MODEL`
is `openai-codex/gpt-5.6-luna`. Requests use your plan's Codex allowance, not an
OpenAI API key.

Leave `PI_COMMAND` as `[]` for automatic detection. If Anki can't start Pi, set
it to an argument array with absolute paths. For example, on Windows:

```json
"PI_COMMAND": [
    "C:/Program Files/nodejs/node.exe",
    "C:/Users/YOUR_USER/.pi/agent/bin/pi-launcher.js"
]
```

Copy a word or phrase and press `F1` (`F12` in Edit Card). Word cards use one
AI request for the card and a second one for `Example` synonyms and memory aids.
Phrase cards normally use one request. If the translation or examples are missing,
the add-on retries the main request once. Missing explanations for `Back` hints
are requested once more. Pi runs with tools and session persistence disabled and
has a 60-second timeout per request. If generation fails, the add-on leaves
the card unchanged.

When Anki loads the add-on from this Git checkout, Pi requests are logged locally
in the ignored `.pi-debug/` directory. Each UTC-dated JSON file contains the full
prompt and raw reply, plus the model, stderr, and failure details if applicable.
Sort by filename to find the latest request. These logs include the word or phrase
from the clipboard, are not rotated, and can be deleted at any time. Set
`PI_DEBUG_LOG` to `false` in the add-on config to stop recording new requests.

## Development

Install pre-commit hooks:

    uv run --locked python -m pre_commit install

Apply safe lint fixes and format, then verify without changing files:

    uv run --locked just fix-code
    uv run --locked just check-code

The hooks and recipes use the same Ruff version from the lockfile. Ruff uses a
100-character line limit for Python code; it skips scratch notebooks and bundled
add-on dependencies.
