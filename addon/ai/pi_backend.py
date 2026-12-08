import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

DEFAULT_MODEL = "openai-codex/gpt-5.6-luna"
TIMEOUT_SECONDS = 60


def get_pi_generator(config: Mapping[str, object]) -> Callable[[str], str]:
    command = config.get("PI_COMMAND", [])
    if not isinstance(command, list) or not all(isinstance(arg, str) and arg for arg in command):
        raise ValueError("PI_COMMAND must be a JSON array of non-empty strings.")

    model = config.get("PI_MODEL", DEFAULT_MODEL)
    if not isinstance(model, str) or not model.startswith("openai-codex/"):
        raise ValueError("PI_MODEL must be an openai-codex/<model> ID.")

    return partial(_generate, command or _default_command(), model)


def _default_command() -> list[str]:
    if os.name == "nt":
        # Invoke the native launcher directly. Anki may not inherit a shell's PATH.
        launcher = Path.home() / ".pi" / "agent" / "bin" / "pi-launcher.js"
        if launcher.is_file():
            node = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "nodejs" / "node.exe"
            return [shutil.which("node.exe") or str(node), str(launcher)]
        return ["pi.exe"]
    return ["pi"]


def _generate(command: list[str], model: str, prompt: str) -> str:
    args = [
        *command,
        "--print",
        "--model",
        model,
        "--thinking",
        "low",
        "--no-session",
        "--no-tools",
        "--no-extensions",
        "--no-mcp",
        "--no-context-files",
        "--no-skills",
        "--no-prompt-templates",
        "--no-approve",
        "--system-prompt",
        "Generate German vocabulary flashcards. Return only raw JSON.",
    ]
    try:
        with TemporaryDirectory(prefix="anki-pi-") as cwd:
            # Keep clipboard-derived prompts on stdin, not in command-line arguments.
            result = subprocess.run(
                args,
                input=prompt,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=TIMEOUT_SECONDS,
                cwd=cwd,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Pi did not finish within {TIMEOUT_SECONDS} seconds.") from exc
    except OSError as exc:
        raise RuntimeError(
            f"Could not start Pi. Check PI_COMMAND in the add-on config: {exc}"
        ) from exc

    if result.returncode:
        detail = result.stderr.strip()[-1000:]
        raise RuntimeError(f"Pi exited with code {result.returncode}. {detail}".rstrip())
    return result.stdout
