import json
import logging
import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

DEFAULT_MODEL = "openai-codex/gpt-5.6-luna"
TIMEOUT_SECONDS = 60
SYSTEM_PROMPT = "Generate German vocabulary flashcards. Return only raw JSON."
logger = logging.getLogger(__name__)


def get_pi_generator(config: Mapping[str, object]) -> Callable[[str], str]:
    command = config.get("PI_COMMAND", [])
    if not isinstance(command, list) or not all(isinstance(arg, str) and arg for arg in command):
        raise ValueError("PI_COMMAND must be a JSON array of non-empty strings.")

    model = config.get("PI_MODEL", DEFAULT_MODEL)
    if not isinstance(model, str) or not model.startswith("openai-codex/"):
        raise ValueError("PI_MODEL must be an openai-codex/<model> ID.")

    debug_log = config.get("PI_DEBUG_LOG", True)
    if not isinstance(debug_log, bool):
        raise ValueError("PI_DEBUG_LOG must be true or false.")

    return partial(
        _generate, command or _default_command(), model, _get_log_dir() if debug_log else None
    )


def _get_log_dir() -> Path | None:
    # Resolve Anki's add-on symlink/junction to the actual checkout.
    repo = Path(__file__).resolve().parents[2]
    return repo / ".pi-debug" if (repo / ".git").exists() else None


def _default_command() -> list[str]:
    if os.name == "nt":
        # Invoke the native launcher directly. Anki may not inherit a shell's PATH.
        launcher = Path.home() / ".pi" / "agent" / "bin" / "pi-launcher.js"
        if launcher.is_file():
            node = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "nodejs" / "node.exe"
            return [shutil.which("node.exe") or str(node), str(launcher)]
        return ["pi.exe"]
    return ["pi"]


def _generate(command: list[str], model: str, log_dir: Path | None, prompt: str) -> str:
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
        SYSTEM_PROMPT,
    ]
    started_at = datetime.now(UTC)
    stdout, stderr = "", ""
    returncode = None
    error = None
    try:
        with TemporaryDirectory(prefix="anki-pi-") as cwd:
            # Keep clipboard-derived prompts on stdin, not in command-line arguments.
            result = subprocess.run(
                args,
                input=prompt,
                capture_output=True,
                check=False,
                encoding="utf-8",
                errors="replace",
                timeout=TIMEOUT_SECONDS,
                cwd=cwd,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        stdout, stderr = result.stdout, result.stderr
        returncode = result.returncode
        if returncode:
            detail = stderr.strip()[-1000:]
            error = f"Pi exited with code {returncode}. {detail}".rstrip()
            raise RuntimeError(error)
        return stdout
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = _decode_output(exc.stdout), _decode_output(exc.stderr)
        error = f"Pi did not finish within {TIMEOUT_SECONDS} seconds."
        raise RuntimeError(error) from exc
    except OSError as exc:
        error = f"Could not start Pi. Check PI_COMMAND in the add-on config: {exc}"
        raise RuntimeError(error) from exc
    finally:
        if log_dir is not None:
            _write_log(
                log_dir,
                started_at,
                {
                    "started_at": started_at.isoformat(),
                    "model": model,
                    "system_prompt": SYSTEM_PROMPT,
                    "prompt": prompt,
                    "response": stdout,
                    "stderr": stderr,
                    "exit_code": returncode,
                    "error": error,
                },
            )


def _decode_output(output: str | bytes | None) -> str:
    return output.decode("utf-8", errors="replace") if isinstance(output, bytes) else output or ""


def _write_log(directory: Path, started_at: datetime, entry: dict[str, object]) -> None:
    stamp = started_at.strftime("%Y-%m-%dT%H-%M-%S.%fZ")
    path = directory / f"{stamp}-{uuid4().hex[:8]}.json"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as file:
            json.dump(entry, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except OSError:
        logger.warning("Could not write Pi debug log: %s", path, exc_info=True)
