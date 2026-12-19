set dotenv-load

check-code:
    uv run --locked ruff check
    uv run --locked ruff format --check
    uv run --locked ty check

fix-code:
    uv run --locked ruff check --fix
    uv run --locked ruff format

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

[windows]
create-addon-symlink-windows:
    @echo "Run this in Windows Terminal in administrator mode:"
    @python -c 'import os; addons = os.environ.get("ANKI_ADDONS_FOLDER") or os.path.join(os.environ["APPDATA"], "Anki2"); link = os.path.join(addons, "addons21", "deutsch_anki_addon"); target = os.path.join(os.getcwd(), "addon"); q = chr(34); print("mkdir " + q + os.path.dirname(link) + q + " 2>nul"); print("rmdir " + q + link + q + " 2>nul"); print("mklink /D " + q + link + q + " " + q + target + q)'

install-dependencies-for-anki:
    uv pip install --exact --group addon --target ./addon/dependencies
