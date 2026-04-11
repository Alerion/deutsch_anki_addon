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

## Development

Install pre-commit hooks:

    uvx pre-commit install

Format and check code:

    just check-code
