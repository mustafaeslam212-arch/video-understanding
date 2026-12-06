"""Data contracts for what Claude writes in analysis/. Validated with Pydantic.

Provenance is mandatory on every knowledge item so the four categories are never mixed:
  source      = written in the original slides/documents (deck text, PDF text layer)
  instructor  = said by the instructor (transcript)
  ai          = Claude's own explanation/inference (clearly labelled in outputs)
  external    = external research (only when the user asked; must carry a citation)
Refs point to real IDs: segments S0001, slides D3 (deck slide n=3), visuals V004, chunks C02.
"""
from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

Provenance = Literal["source", "instructor", "ai", "external"]
Confidence = Literal["high", "medium", "low"]


# Compact string refs: 'S0012', 'S0012-S0015', 'D4', 'V007', 'C02', or 'ext:<n>'.
RefList = list[str]


class Item(BaseModel):
    text: str
    kind: str = "fact"   # definition|mechanism|principle|process|classification|example|procedure|
                         # application|limitation|exception|fact|clinical|code|equation|warning|tip
    provenance: Provenance
    refs: RefList = Field(default_factory=list)
    confidence: Confidence = "high"
    citation: Optional[str] = None

    @model_validator(mode="after")
    def _check(self):
        if self.provenance in ("source", "instructor") and not self.refs:
            raise ValueError(f"'{self.text[:50]}…' claims provenance={self.provenance} but has no refs")
        if self.provenance == "external" and not self.citation:
            raise ValueError(f"external item '{self.text[:50]}…' needs a citation")
        return self


class Term(BaseModel):
    term: str
    definition: str
    arabic: Optional[str] = None
    provenance: Provenance
    refs: RefList = Field(default_factory=list)


class Unclear(BaseModel):
    text: str
    issue: str            # e.g. "possible transcription error: 'apparent' likely 'aberrant'"
    refs: RefList = Field(default_factory=list)


class ChunkTopic(BaseModel):
    title: str
    items: list[Item]


class ChunkAnalysis(BaseModel):
    """analysis/chunks/C01.json - one per transcript chunk (written batch by batch)."""
    chunk_id: str
    summary: str                    # 2-5 sentences, carried as context to the next chunk
    topics: list[ChunkTopic]
    terms: list[Term] = Field(default_factory=list)
    unclear: list[Unclear] = Field(default_factory=list)
    visuals_discussed: list[str] = Field(default_factory=list)   # V/D ids


class VisualNote(BaseModel):
    """analysis/visuals.json entries - only for images Claude actually looked at."""
    id: str                          # V003 or D5
    inspected: Literal["image", "contact_sheet", "ocr_only"]   # honesty about what was seen
    kind: str                        # slide|diagram|chart|table|code|demo|camera|title|other
    title: Optional[str] = None
    description: str
    relationships: list[str] = Field(default_factory=list)  # arrows/flows "A -> B: inhibits"
    text_read: Optional[str] = None
    unclear: Optional[str] = None
    important: bool = True


class Explanation(BaseModel):
    concept: str
    explanation: str                 # always provenance 'ai' unless restating the lecture
    steps: list[str] = Field(default_factory=list)
    example: Optional[str] = None
    implications: Optional[str] = None
    misconceptions: list[str] = Field(default_factory=list)
    based_on: RefList = Field(default_factory=list)   # lecture refs the explanation builds on
    provenance: Provenance = "ai"


class Section(BaseModel):
    id: str                          # "1", "2.1"
    title: str
    title_alt: Optional[str] = None  # e.g. Arabic subtitle
    summary: str
    items: list[Item]
    explanations: list[Explanation] = Field(default_factory=list)
    visuals: list[str] = Field(default_factory=list)  # V/D ids to show in this section
    refs: RefList = Field(default_factory=list)


class Comparison(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[str]]
    provenance: Provenance
    refs: RefList = Field(default_factory=list)

    @field_validator("rows")
    @classmethod
    def _width(cls, rows, info):
        cols = info.data.get("columns") or []
        for r in rows:
            if len(r) != len(cols):
                raise ValueError(f"row {r[:2]} has {len(r)} cells, expected {len(cols)}")
        return rows


class Relation(BaseModel):
    source: str
    relation: str                    # causes|part_of|type_of|precedes|contrasts|requires|treats|...
    target: str
    provenance: Provenance
    refs: RefList = Field(default_factory=list)


class Lecture(BaseModel):
    """analysis/lecture.json - the merged, structured lesson."""
    title: str
    subtitle: Optional[str] = None
    instructor: Optional[str] = None
    domain: str
    language: str = "en"
    objectives: list[str]
    prerequisites: list[str] = Field(default_factory=list)
    sections: list[Section]
    glossary: list[Term] = Field(default_factory=list)
    comparisons: list[Comparison] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)
    revision_summary: list[str]
    external_sources: list[str] = Field(default_factory=list)   # 'ext:1' -> index+1


class Question(BaseModel):
    id: str
    type: Literal["mcq", "tf", "short", "case", "scenario", "application", "critical"]
    difficulty: Literal["easy", "medium", "hard"]
    stem: str
    options: list[str] = Field(default_factory=list)
    answer: str                      # MCQ: letter "B"; TF: "True"/"False"; else model answer
    explanation: str
    distractors: dict[str, str] = Field(default_factory=dict)   # "A": why wrong
    section: Optional[str] = None
    refs: RefList

    @model_validator(mode="after")
    def _check(self):
        if self.type == "mcq":
            if len(self.options) < 3:
                raise ValueError(f"{self.id}: MCQ needs >=3 options")
            letters = "ABCDEFG"[: len(self.options)]
            if self.answer not in letters:
                raise ValueError(f"{self.id}: answer '{self.answer}' not in {letters}")
        if self.type == "tf" and self.answer not in ("True", "False"):
            raise ValueError(f"{self.id}: T/F answer must be True or False")
        if not self.refs:
            raise ValueError(f"{self.id}: question must reference the material it tests")
        return self


class QuestionBank(BaseModel):
    questions: list[Question]


class Flashcard(BaseModel):
    front: str
    back: str
    tag: str = "concept"
    refs: RefList = Field(default_factory=list)


class Flashcards(BaseModel):
    cards: list[Flashcard]


class QualityFinding(BaseModel):
    category: Literal["ambiguous", "transcription_error", "contradiction", "possible_factual_error",
                      "missing_explanation", "outdated", "needs_verification", "source_conflict",
                      "missing_section", "unclear_visual", "other"]
    detail: str
    severity: Literal["info", "warning", "error"] = "warning"
    refs: RefList = Field(default_factory=list)
    suggestion: Optional[str] = None


class Quality(BaseModel):
    findings: list[QualityFinding]
    coverage_note: Optional[str] = None


FILES = {
    "lecture.json": Lecture,
    "questions.json": QuestionBank,
    "flashcards.json": Flashcards,
    "quality.json": Quality,
}
