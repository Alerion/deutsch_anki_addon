from enum import StrEnum


class SpeechPart(StrEnum):
    NOUN = "NOUN"
    VERB = "VERB"
    ADJECTIVE = "ADJECTIVE"
    ADVERB = "ADVERB"
    PRONOUN = "PRONOUN"
    NUMBER = "NUMBER"
    JUNKTION = "JUNKTION"
    PLURAL = "PLURAL"


class Gender(StrEnum):
    MALE = "MALE"
    FEMALE = "FEMALE"
    NEUTRAL = "NEUTRAL"
