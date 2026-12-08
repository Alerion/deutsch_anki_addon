from collections.abc import Callable, Mapping
from functools import cache, partial

from google import genai
from pydantic import BaseModel, Field, ValidationError

from ..enums import SpeechPart
from .pi_backend import get_pi_generator
from .prompt_utils import load_prompt_template_from_file, replace_promt_placeholder

GOOGLE_MODEL = "gemini-3-flash-preview"


class Synonym(BaseModel):
    word: str = Field(description="The synonym word.")
    difference: str = Field(
        description="A brief explanation of how this synonym differs from the original word."
    )


class ExplainWordResponse(BaseModel):
    ukrainian_translation: str = Field(description="The Ukrainian translation of the word.")
    additional_context: str = Field(description="Additional context or explanation about the word.")
    usage_examples: list[str] = Field(
        description="A list of example sentences demonstrating the usage of the word."
    )
    synonyms: list[Synonym] = Field(description="A list of synonyms for the word.")
    additional_info: list[str] = Field(
        description="Any additional relevant information about the word."
    )


def get_generator(config: Mapping[str, object]) -> Callable[[str], str]:
    provider = config.get("AI_PROVIDER", "pi")
    if provider == "pi":
        return get_pi_generator(config)
    if provider == "gemini":
        api_key = config.get("GENAI_API_KEY")
        if not isinstance(api_key, str) or not api_key:
            raise ValueError("GenAI API key is not set in the add-on config.")
        return partial(_generate_with_gemini, api_key)
    raise ValueError('AI_PROVIDER must be "pi" or "gemini".')


def explain_phrase_with_ai(phrase: str, generate: Callable[[str], str]) -> ExplainWordResponse:
    prompt = get_explain_phrase_prompt() % {"phrase": phrase}
    return _validate_response(generate(prompt))


def explain_word_with_ai(
    word: str, part_of_speech: SpeechPart | None, generate: Callable[[str], str]
) -> ExplainWordResponse:
    prompt = get_explain_word_prompt() % {
        "word": word,
        "part_of_speech": part_of_speech.value if part_of_speech else "undefined",
    }
    return _validate_response(generate(prompt))


def _validate_response(response: str) -> ExplainWordResponse:
    try:
        return ExplainWordResponse.model_validate_json(response)
    except ValidationError as exc:
        raise ValueError(
            "AI did not return valid card JSON. Try generating the card again."
        ) from exc


def _generate_with_gemini(api_key: str, prompt: str) -> str:
    response = _get_genai_client(api_key).models.generate_content(
        model=GOOGLE_MODEL,
        config=genai.types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=ExplainWordResponse.model_json_schema(),
            temperature=0.7,
        ),
        contents=prompt,
    )
    return response.text or ""


@cache
def get_explain_word_prompt() -> str:
    return replace_promt_placeholder(load_prompt_template_from_file("explain_word.txt"))


@cache
def get_explain_phrase_prompt() -> str:
    return replace_promt_placeholder(load_prompt_template_from_file("explain_phrase.txt"))


@cache
def _get_genai_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)
