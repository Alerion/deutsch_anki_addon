from collections.abc import Callable, Mapping
from difflib import SequenceMatcher
from functools import cache, partial
from typing import Literal

from google import genai
from pydantic import BaseModel, Field, ValidationError

from ..enums import SpeechPart
from .pi_backend import get_pi_generator
from .prompt_utils import load_prompt_template_from_file, replace_promt_placeholder

GOOGLE_MODEL = "gemini-3-flash-preview"


class Synonym(BaseModel):
    word: str = Field(description="The synonym word.")
    difference: str = Field(
        description="Contrast with the target term, or say when they are interchangeable."
    )


class ExplainResponse(BaseModel):
    ukrainian_translation: str = Field(description="The Ukrainian translation of the word.")
    additional_context: str = Field(description="A usage note, not a definition or paraphrase.")
    usage_examples: list[str] = Field(
        description="A list of example sentences demonstrating the usage of the word."
    )
    synonyms: list[Synonym] = Field(description="A list of synonyms for the word.")
    additional_info: list[str] = Field(
        description="Any additional relevant information about the word."
    )


class BaseNoun(BaseModel):
    article: Literal["der", "die", "das"]
    noun: str
    ukrainian_translation: str


class RelatedWord(BaseModel):
    word: str = Field(description="A useful German antonym or a nearby term, not a synonym.")
    relation: Literal["antonym", "comparison"]
    explanation: str = Field(description="Ukrainian translation and, if needed, a short contrast.")


class ExplainWordResponse(ExplainResponse):
    related_words: list[RelatedWord] = Field(
        default_factory=list,
        max_length=2,
        description="Vocabulary to learn alongside the target word after answering.",
    )
    back_contrasts: list[str] = Field(
        default_factory=list,
        max_length=3,
        description="Plausible German answers to rule out, not a synonym list for study.",
    )
    memory_hint: str = Field(default="", description="One useful mnemonic, if any.")
    base_noun: BaseNoun | None = Field(default=None, description="A noun underlying the verb.")


def get_generator(
    config: Mapping[str, object], *, for_phrase: bool = False
) -> Callable[[str], str]:
    provider = config.get("AI_PROVIDER", "pi")
    if provider == "pi":
        return get_pi_generator(config)
    if provider == "gemini":
        api_key = config.get("GENAI_API_KEY")
        if not isinstance(api_key, str) or not api_key:
            raise ValueError("GenAI API key is not set in the add-on config.")
        response_type = ExplainResponse if for_phrase else ExplainWordResponse
        return partial(_generate_with_gemini, api_key, response_type)
    raise ValueError('AI_PROVIDER must be "pi" or "gemini".')


def explain_phrase_with_ai(phrase: str, generate: Callable[[str], str]) -> ExplainResponse:
    prompt = get_explain_phrase_prompt() % {"phrase": phrase}
    return _validate_response(generate(prompt), ExplainResponse)


def explain_word_with_ai(
    word: str, part_of_speech: SpeechPart | None, generate: Callable[[str], str]
) -> ExplainWordResponse:
    prompt = get_explain_word_prompt() % {
        "word": word,
        "part_of_speech": part_of_speech.value if part_of_speech else "undefined",
    }
    response = _validate_response(generate(prompt), ExplainWordResponse)
    response.back_contrasts = list(
        dict.fromkeys(
            contrast
            for raw in response.back_contrasts
            if (contrast := raw.strip()) and not _reveals_spelling(word, contrast)
        )
    )
    return response


def _reveals_spelling(word: str, contrast: str) -> bool:
    target, candidate = word.strip().casefold(), contrast.casefold()
    if target == candidate:
        return True
    if min(len(target), len(candidate)) < 5:
        return False
    similarity = SequenceMatcher(None, target, candidate)
    shared = similarity.find_longest_match().size
    # Catch obvious near-copies (e.g. aufschieben/verschieben), not semantic similarity.
    return similarity.ratio() >= 0.85 or shared * 3 >= 2 * max(len(target), len(candidate))


def _validate_response[T: ExplainResponse](response: str, response_type: type[T]) -> T:
    try:
        return response_type.model_validate_json(response)
    except ValidationError as exc:
        raise ValueError(
            "AI did not return valid card JSON. Try generating the card again."
        ) from exc


def _generate_with_gemini(api_key: str, response_type: type[ExplainResponse], prompt: str) -> str:
    response = _get_genai_client(api_key).models.generate_content(
        model=GOOGLE_MODEL,
        config=genai.types.GenerateContentConfig(
            response_mime_type="application/json",
            response_json_schema=response_type.model_json_schema(),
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
