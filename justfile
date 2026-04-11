set dotenv-load

check-code:
    uv run ruff format
    uv run ruff check --fix
    mypy

doctor:
    @echo "Checking ANKI_FOLDER..."
    @if [ -x "$ANKI_FOLDER/anki-console.exe" ]; then \
        echo "  OK: found $ANKI_FOLDER/anki-console.exe"; \
    elif [ -x "$ANKI_FOLDER/anki" ]; then \
        echo "  OK: found $ANKI_FOLDER/anki"; \
    else \
        echo "  ERROR: could not find Anki executable in ANKI_FOLDER=$ANKI_FOLDER"; \
        exit 1; \
    fi
    @echo "Checking ANKI_ADDONS_FOLDER..."
    @if [ -d "$ANKI_ADDONS_FOLDER" ]; then \
        echo "  OK: found $ANKI_ADDONS_FOLDER"; \
    else \
        echo "  ERROR: directory does not exist: $ANKI_ADDONS_FOLDER"; \
        exit 1; \
    fi
    @echo "Checking addon symlink..."
    @if [ -L "$ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon" ]; then \
        echo "  OK: symlink exists -> $(readlink "$ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon")"; \
    elif [ -e "$ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon" ]; then \
        echo "  ERROR: path exists but is not a symlink: $ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon"; \
        exit 1; \
    else \
        echo "  ERROR: symlink missing: $ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon"; \
        exit 1; \
    fi
    @echo "All checks passed."

start-anki:
    @if [ -x "$ANKI_FOLDER/anki-console.exe" ]; then \
        "$ANKI_FOLDER/anki-console.exe"; \
    elif [ -x "$ANKI_FOLDER/anki" ]; then \
        "$ANKI_FOLDER/anki"; \
    else \
        echo "Could not find Anki executable in ANKI_FOLDER=$ANKI_FOLDER"; \
        exit 1; \
    fi

create-addon-symlink:
    mkdir -p "$ANKI_ADDONS_FOLDER/addons21"
    ln -sfn "$(pwd)/addon" "$ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon"
    @echo "Created symlink: $ANKI_ADDONS_FOLDER/addons21/deutsch_anki_addon -> $(pwd)/addon"

install-dependencies-for-anki:
    uv pip install --group addon --target ./addon/dependencies
