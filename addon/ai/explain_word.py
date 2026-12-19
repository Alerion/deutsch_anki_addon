import json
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

type Generate = Callable[[str, type[BaseModel]], str]


class Synonym(BaseModel):
    word: str = Field(description="The synonym word.")
    difference: str = Field(
        description="Contrast with the target term, or say when they are interchangeable."
    )


class CardContent(BaseModel):
    ukrainian_translation: str = Field(description="The Ukrainian translation of the word.")
    additional_context: str = Field(description="A usage note, not a definition or paraphrase.")
    usage_examples: list[str] = Field(
        description="A list of example sentences demonstrating the usage of the word."
    )
    additional_info: list[str] = Field(
        description="Any additional relevant information about the word."
    )


class SynonymResponse(BaseModel):
    synonyms: list[Synonym] = Field(description="A list of synonyms for the target term.")


class ExplainResponse(CardContent, SynonymResponse):
    pass


class BaseNoun(BaseModel):
    article: Literal["der", "die", "das"]
    noun: str
    ukrainian_translation: str


class MemoryAids(BaseModel):
    memory_hint: str = Field(description="One useful Ukrainian mnemonic, or an empty string.")
    base_noun: BaseNoun | None = Field(description="A noun the target verb derives from, or null.")


class WordStudyResponse(SynonymResponse, MemoryAids):
    pass


class RelatedWord(BaseModel):
    word: str = Field(description="A useful German antonym or a nearby term, not a synonym.")
    relation: Literal["antonym", "comparison"]
    explanation: str = Field(description="Ukrainian translation and, if needed, a short contrast.")


class WordContent(CardContent):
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


class ExplainWordResponse(WordContent, ExplainResponse, MemoryAids):
    pass


def get_generator(config: Mapping[str, object]) -> Generate:
    provider = config.get("AI_PROVIDER", "pi")
    if provider == "pi":
        generate = get_pi_generator(config)
        return lambda prompt, _: generate(prompt)
    if provider == "gemini":
        api_key = config.get("GENAI_API_KEY")
        if not isinstance(api_key, str) or not api_key:
            raise ValueError("GenAI API key is not set in the add-on config.")
        return partial(_generate_with_gemini, api_key)
    raise ValueError('AI_PROVIDER must be "pi" or "gemini".')


def explain_phrase_with_ai(phrase: str, generate: Generate) -> ExplainResponse:
    prompt = get_explain_phrase_prompt() % {"phrase": phrase}
    return _generate_response(generate, prompt, ExplainResponse)


def explain_word_with_ai(
    word: str, part_of_speech: SpeechPart | None, generate: Generate
) -> ExplainWordResponse:
    word_input = {
        "word": word,
        "part_of_speech": part_of_speech.value if part_of_speech else "undefined",
    }
    response = _generate_response(generate, get_explain_word_prompt() % word_input, WordContent)
    contrasts: dict[str, str] = {}
    for raw in response.back_contrasts:
        if (contrast := raw.strip()) and not _reveals_spelling(word, contrast):
            contrasts.setdefault(contrast.lower(), contrast)
    response.back_contrasts = list(contrasts.values())
    study = _generate_word_study(generate, word_input, response)
    return ExplainWordResponse(**response.model_dump(), **study.model_dump())


def _generate_word_study(
    generate: Generate, word_input: Mapping[str, str], content: WordContent
) -> WordStudyResponse:
    required = {word.lower(): word for word in content.back_contrasts}
    related = [item.word for item in content.related_words]
    excluded = {word.strip().lower() for word in [word_input["word"], *related]}
    max_optional = 4

    def make_prompt(missing: list[str], *, retry: bool = False) -> str:
        memory_instructions = (
            "Gib nur das Feld `synonyms` aus." if retry else get_word_memory_prompt()
        )
        return get_word_synonyms_prompt() % {
            **word_input,
            "ukrainian_translation": content.ukrainian_translation,
            "usage_examples": json.dumps(content.usage_examples, ensure_ascii=False),
            "related_words": json.dumps(related, ensure_ascii=False),
            "required_synonyms": json.dumps(missing, ensure_ascii=False),
            "optional_count": 0 if retry else max_optional,
            "memory_instructions": memory_instructions,
        }

    study = _generate_response(generate, make_prompt(list(required.values())), WordStudyResponse)
    found: dict[str, Synonym] = {}

    def collect(synonyms: list[Synonym], *, retry: bool = False) -> list[str]:
        for synonym in synonyms:
            word, difference = synonym.word.strip(), synonym.difference.strip()
            key = word.lower()
            if word and difference and (key in required or (not retry and key not in excluded)):
                found.setdefault(key, Synonym(word=required.get(key, word), difference=difference))
        return [word for key, word in required.items() if key not in found]

    missing = collect(study.synonyms)
    if missing:
        retry = _generate_response(generate, make_prompt(missing, retry=True), SynonymResponse)
        missing = collect(retry.synonyms, retry=True)
    if missing:
        raise ValueError(
            f"AI did not explain these Back synonyms: {', '.join(missing)}. "
            "Try generating the card again."
        )
    optional = [item for key, item in found.items() if key not in required]
    study.synonyms = [*(found[key] for key in required), *optional[:max_optional]]
    return study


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


def _generate_response[T: BaseModel](generate: Generate, prompt: str, response_type: type[T]) -> T:
    response = generate(prompt, response_type)
    try:
        return response_type.model_validate_json(response)
    except ValidationError as exc:
        raise ValueError(
            "AI did not return valid card JSON. Try generating the card again."
        ) from exc


def _generate_with_gemini(api_key: str, prompt: str, response_type: type[BaseModel]) -> str:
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
def get_word_synonyms_prompt() -> str:
    return replace_promt_placeholder(load_prompt_template_from_file("word_synonyms.txt"))


@cache
def get_word_memory_prompt() -> str:
    return load_prompt_template_from_file("word_memory.txt")


@cache
def get_explain_phrase_prompt() -> str:
    return replace_promt_placeholder(load_prompt_template_from_file("explain_phrase.txt"))


@cache
def _get_genai_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)
