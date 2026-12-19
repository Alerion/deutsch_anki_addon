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
- ``Alt+F1`` - insert audio for copied word.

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

The default `AI_PROVIDER` is `pi`. Install Pi and sign in to your ChatGPT account
with `pi auth login openai-codex` (or `/login openai-codex` inside Pi). Run
`pi --list-models openai-codex` to find available models. The default `PI_MODEL`
is `openai-codex/gpt-5.6-luna`. Requests use your plan's Codex allowance, not a
Google or OpenAI API key.

Leave `PI_COMMAND` as `[]` for automatic detection. If Anki can't start Pi, set
it to an argument array with absolute paths. For example, on Windows:

```json
"PI_COMMAND": [
    "C:/Program Files/nodejs/node.exe",
    "C:/Users/YOUR_USER/.pi/agent/bin/pi-launcher.js"
]
```

Copy a word or phrase and press `F1` (`F12` in Edit Card). Word cards use one
AI request for the card and a separate request for `Example` synonyms, including
all `Back` hints. Missing hint explanations are requested once more. Phrase
cards use one request. Pi runs with tools and session persistence disabled and
has a 60-second timeout per request. If generation fails, the add-on leaves
the card unchanged.

To use Google instead, set `AI_PROVIDER` to `gemini` and provide `GENAI_API_KEY`.
The add-on does not automatically fall back to Gemini.

When Anki loads the add-on from this Git checkout, Pi requests are logged locally
in the ignored `.pi-debug/` directory. Each UTC-dated JSON file contains the full
prompt and raw reply, plus the model, stderr, and failure details if applicable.
Sort by filename to find the latest request. These logs include the word or phrase
from the clipboard, are not rotated, and can be deleted at any time. Set
`PI_DEBUG_LOG` to `false` in the add-on config to stop recording new requests.

## Development

Install pre-commit hooks:

    uvx pre-commit install

Format and check code:

    just check-code
