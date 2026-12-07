"""The Interview Room's rules (ADR-102). **No I/O**: everything here is a function of its inputs.

The repo's rule is "a model proposes, deterministic code verifies, a person approves". This module
is the *verifies* half for interview practice:

- a pack line with no source is dropped (`verify_pack`),
- a score is accepted only with quotes that really occur in the transcript (`verify_quote`),
- a suggested rewrite may lean only on confirmed facts (`check_rewrite`),
- delivery numbers (pace, fillers, pauses) are computed, never judged (`delivery_metrics`),
- a follow-up probe is chosen by rules the app owns, so the model never decides when to move on
  (`pick_probe`), and
- nothing about a named third party's protected attributes is ever kept (`sensitive_hit`).

Role playbooks live here, in code and versioned, so every score can be traced to the rubric that
produced it.
"""

# ruff: noqa: E501 -- user-facing sentences and seed questions are kept whole, unbroken.

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from itertools import pairwise
from typing import Any

PLAYBOOK_VERSION = "2026-11-29.1"


class InterviewStatus(StrEnum):
    PROPOSED = "proposed"
    PREPARING = "preparing"
    READY = "ready"
    DONE = "done"
    CANCELLED = "cancelled"


_ALLOWED: dict[InterviewStatus, frozenset[InterviewStatus]] = {
    InterviewStatus.PROPOSED: frozenset({InterviewStatus.PREPARING, InterviewStatus.CANCELLED}),
    InterviewStatus.PREPARING: frozenset({InterviewStatus.READY, InterviewStatus.CANCELLED}),
    # READY -> PREPARING is a re-run of the pack after the user adds an interviewer or text.
    InterviewStatus.READY: frozenset(
        {InterviewStatus.PREPARING, InterviewStatus.DONE, InterviewStatus.CANCELLED}
    ),
    InterviewStatus.DONE: frozenset(),
    InterviewStatus.CANCELLED: frozenset(),
}


class IllegalInterviewTransition(ValueError):
    pass


def assert_allowed(frm: InterviewStatus, to: InterviewStatus) -> None:
    if to not in _ALLOWED[frm]:
        raise IllegalInterviewTransition(f"an interview cannot go from {frm.value} to {to.value}")


class RoundType(StrEnum):
    RECRUITER = "recruiter_screen"
    HIRING_MANAGER = "hiring_manager"
    PROJECT = "project_deep_dive"
    TECHNICAL = "technical_fundamentals"
    SYSTEM_DESIGN = "system_design"
    BEHAVIOURAL = "behavioural"


ROUND_TYPES: tuple[str, ...] = tuple(r.value for r in RoundType)
ROLE_FAMILIES: tuple[str, ...] = (
    "ml_engineer",
    "genai_engineer",
    "backend_engineer",
    "data_scientist",
)


# --------------------------------------------------------------------------- playbooks


@dataclass(frozen=True)
class Competency:
    id: str
    name: str
    #: Written anchors for 1, 3 and 5. The scorer is shown these verbatim and the report names
    #: the playbook version, so "why a 3?" has an answer a person can read.
    anchors: dict[int, str]


@dataclass(frozen=True)
class SeedQuestion:
    competency: str
    prompt: str
    #: What a weak answer to this question typically lacks; shown to the scorer, not the user.
    weak_signs: str = ""


def _c(cid: str, name: str, low: str, mid: str, high: str) -> Competency:
    return Competency(cid, name, {1: low, 3: mid, 5: high})


_COMMON = (
    _c(
        "ownership",
        "Ownership and impact",
        "Says 'we' throughout; cannot say what they personally decided or built.",
        "Names their own part, with an outcome that is described but not measured.",
        "Clear personal scope, a measured outcome, and what they would change.",
    ),
    _c(
        "communication",
        "Structure and clarity",
        "Rambles or jumps around; the listener cannot restate the answer.",
        "Mostly ordered; context and result both present but uneven.",
        "Answer first, then reasoning; concise and easy to follow.",
    ),
    _c(
        "tradeoffs",
        "Trade-offs and judgement",
        "Presents one option as obviously right; no costs named.",
        "Names an alternative and a cost, without a reason for the choice.",
        "Weighs options against constraints and says why this one, and when it would flip.",
    ),
)

_ROLE_COMPETENCIES: dict[str, tuple[Competency, ...]] = {
    "ml_engineer": (
        _c(
            "ml_fundamentals",
            "ML fundamentals",
            "Terms used loosely; cannot explain bias/variance, leakage or a metric choice.",
            "Correct on basics, shaky when pushed on failure modes.",
            "Explains why a metric or model fits the problem and how it would fail.",
        ),
        _c(
            "eval_rigor",
            "Evaluation and experiment rigour",
            "Reports one number on one split; no baseline.",
            "Has a baseline and a held-out set; little on variance or drift.",
            "Baselines, ablations, error analysis and a monitoring plan.",
        ),
    ),
    "genai_engineer": (
        _c(
            "rag_agents",
            "RAG and agent design",
            "Describes calling an API; cannot explain retrieval, chunking or failure handling.",
            "Built a working pipeline; limited on why the design choices were made.",
            "Justifies retrieval, chunking and tool design from measured failures.",
        ),
        _c(
            "llm_eval",
            "LLM evaluation and safety",
            "Judges quality by eyeballing; no test set.",
            "Has a test set or rubric; weak on regressions and injection.",
            "Automated evals, regression tracking, prompt-injection and cost controls.",
        ),
    ),
    "backend_engineer": (
        _c(
            "systems",
            "Systems and data design",
            "Names components without how they interact or fail.",
            "Sound shape; limited on consistency, scaling limits or failure.",
            "Reasons from load, consistency and failure to a design, with numbers.",
        ),
        _c(
            "code_quality",
            "Engineering practice",
            "No testing or review story; debugging by trial.",
            "Tests and reviews, applied unevenly.",
            "Tests that catch real bugs, observability, safe rollouts.",
        ),
    ),
    "data_scientist": (
        _c(
            "stats",
            "Statistics and analysis",
            "Confuses correlation with cause; no uncertainty.",
            "Sound on tests and intervals; limited on design or confounding.",
            "Designs the analysis, states assumptions and uncertainty, ties to a decision.",
        ),
        _c(
            "business_sense",
            "Framing and business sense",
            "Technique without a decision it supports.",
            "Links analysis to a goal; no cost of being wrong.",
            "Frames the question, picks the metric, states the decision and its cost.",
        ),
    ),
}

_ROUND_FOCUS: dict[str, tuple[str, ...]] = {
    RoundType.RECRUITER: ("communication", "ownership"),
    RoundType.HIRING_MANAGER: ("ownership", "tradeoffs", "communication"),
    RoundType.PROJECT: ("ownership", "tradeoffs"),
    RoundType.TECHNICAL: (),  # filled from the role family below
    RoundType.SYSTEM_DESIGN: ("tradeoffs",),
    RoundType.BEHAVIOURAL: ("ownership", "communication"),
}

_SEEDS: dict[str, tuple[SeedQuestion, ...]] = {
    "common": (
        SeedQuestion(
            "communication",
            "Walk me through your background in two minutes.",
            "no through-line; lists jobs",
        ),
        SeedQuestion(
            "ownership",
            "Tell me about the project you are proudest of. What did you personally do?",
            "'we' only; no outcome",
        ),
        SeedQuestion(
            "tradeoffs",
            "Tell me about a technical decision you made where you had to pick between options.",
            "no alternative named",
        ),
        SeedQuestion(
            "ownership",
            "Tell me about something that went wrong in a project. What did you do?",
            "blames others; no lesson",
        ),
    ),
    "ml_engineer": (
        SeedQuestion(
            "ml_fundamentals",
            "How did you choose the evaluation metric for your last model, and what would make it mislead you?",
        ),
        SeedQuestion(
            "eval_rigor",
            "Your offline metric improved but the online result did not. What do you check first?",
        ),
        SeedQuestion(
            "ml_fundamentals",
            "How would you detect and prevent data leakage in a pipeline you inherited?",
        ),
    ),
    "genai_engineer": (
        SeedQuestion(
            "rag_agents",
            "Your RAG answers are fluent but wrong for about one in ten questions. How do you find out why?",
        ),
        SeedQuestion(
            "llm_eval",
            "How do you know a prompt change made your system better and not just different?",
        ),
        SeedQuestion(
            "llm_eval",
            "A retrieved document contains instructions aimed at the model. What happens in your system?",
        ),
    ),
    "backend_engineer": (
        SeedQuestion(
            "systems",
            "Design a service that sends a notification at most once per event. What breaks first at ten times the load?",
        ),
        SeedQuestion(
            "code_quality",
            "Tell me about the last production bug you debugged. How did you find it and how did you stop it recurring?",
        ),
        SeedQuestion(
            "systems", "When would you pick a queue over a direct call, and what do you give up?"
        ),
    ),
    "data_scientist": (
        SeedQuestion(
            "stats",
            "An A/B test shows a 3% lift with a wide interval. What do you tell the product manager?",
        ),
        SeedQuestion(
            "business_sense",
            "Pick an analysis you ran. What decision did it change, and what would have happened if you were wrong?",
        ),
        SeedQuestion(
            "stats",
            "How would you tell whether a metric moved because of your change or because of seasonality?",
        ),
    ),
}


@dataclass(frozen=True)
class Playbook:
    role_family: str
    version: str
    competencies: tuple[Competency, ...]
    seeds: tuple[SeedQuestion, ...]

    def competency(self, cid: str) -> Competency | None:
        return next((c for c in self.competencies if c.id == cid), None)

    def name_of(self, cid: str) -> str:
        c = self.competency(cid)
        return c.name if c else cid

    def ids(self) -> tuple[str, ...]:
        return tuple(c.id for c in self.competencies)


def playbook_for(role_family: str) -> Playbook:
    """A playbook for a role family. An unknown family falls back to backend rather than failing:
    a practice session with generic competencies is better than none, and the report names
    the family it used."""
    family = role_family if role_family in _ROLE_COMPETENCIES else "backend_engineer"
    return Playbook(
        role_family=family,
        version=PLAYBOOK_VERSION,
        competencies=_COMMON + _ROLE_COMPETENCIES[family],
        seeds=_SEEDS["common"] + _SEEDS[family],
    )


def round_competencies(pb: Playbook, round_type: str) -> tuple[str, ...]:
    focus = _ROUND_FOCUS.get(
        RoundType(round_type) if round_type in ROUND_TYPES else RoundType.HIRING_MANAGER, ()
    )
    role_specific = tuple(c.id for c in pb.competencies if c.id not in {x.id for x in _COMMON})
    ids = tuple(dict.fromkeys(focus + role_specific))
    return tuple(i for i in ids if pb.competency(i)) or pb.ids()


def infer_role_family(title: str) -> str:
    """A role family from a job title, defaulting to backend. The user can always override it."""
    t = (title or "").lower()
    if re.search(r"\b(llm|genai|gen ai|generative|rag|prompt|agent)\b", t):
        return "genai_engineer"
    if re.search(r"\b(data scien|analytics|statistic|decision scien)", t):
        return "data_scientist"
    if re.search(r"\b(machine learning|ml|ai|deep learning|computer vision|nlp)\b", t):
        return "ml_engineer"
    return "backend_engineer"


# --------------------------------------------------------------------------- the pack


@dataclass(frozen=True)
class PackLine:
    text: str
    #: A URL, `fact:<fact_id>`, `resume:<version id>`, `job_post:<id>` or `playbook:<version>`.
    source: str
    section: str = ""
    inferred: bool = False


_SOURCE_OK = re.compile(r"^(https?://\S+|fact:\S+|resume:\S+|job_post:\S+|playbook:\S+|user:\S+)$")


def verify_pack(lines: list[PackLine]) -> tuple[list[PackLine], list[str]]:
    """Keep only lines that cite something. Returns (kept, gaps).

    A line with no resolvable source is dropped and named as a gap, so the user sees "we hold
    this but cannot cite it" instead of a confident sentence nobody can trace
    (the same device `brief/build.py` uses).
    """
    kept: list[PackLine] = []
    gaps: list[str] = []
    for line in lines:
        if line.text.strip() and _SOURCE_OK.match(line.source or ""):
            kept.append(line)
        else:
            gaps.append(f"Dropped a {line.section or 'pack'} line with no usable source.")
    return kept, gaps


_SENSITIVE = re.compile(
    r"\b(health|illness|disease|cancer|pregnan\w*|disabilit\w*|religio\w*|church|mosque|temple|"
    r"caste|politic\w*|party member|vote[sd]?|ethnic\w*|race|racial|sexual orientation|gay|"
    r"lesbian|transgender|age of \d+|years old|married|divorce\w*|children|kids|immigration|"
    r"visa status|citizenship)\b",
    re.IGNORECASE,
)


def sensitive_hit(text: str) -> bool:
    """True when text about a third party touches a protected or private attribute.

    Deliberately blunt: a false positive drops a harmless line, a false negative stores a
    stranger's private information. Professional footprint only.
    """
    return bool(_SENSITIVE.search(text or ""))


# --------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class PlanItem:
    key: str
    objective: str
    minutes: int
    competency: str = ""
    seed: str = ""
    max_probes: int = 3


def build_plan(
    *,
    pb: Playbook,
    round_type: str,
    minutes: int,
    claims: list[str],
    gaps: list[str],
    avoid: set[str] | None = None,
    pressure: str = "neutral",
    reported: list[SeedQuestion] | None = None,
    focus: tuple[str, ...] = (),
) -> list[PlanItem]:
    """An ordered, timed plan from the pack. Deterministic: the same inputs give the same plan.

    `claims` are confirmed facts the interviewer may probe; `gaps` are requirements the job
    states that no confirmed fact covers. `avoid` holds seed prompts used in recent sessions, so
    repeating a session does not repeat its questions.
    """
    minutes = max(10, min(int(minutes), 45))
    avoid = avoid or set()
    comps = round_competencies(pb, round_type)
    seeds = [s for s in pb.seeds if s.competency in comps and s.prompt not in avoid] or list(
        pb.seeds
    )

    opener = max(2, round(minutes * 0.1))
    closer = max(2, round(minutes * 0.1))
    body = minutes - opener - closer
    items: list[PlanItem] = [
        PlanItem(
            "opener",
            "Welcome, set the format, and ask for a two-minute background.",
            opener,
            competency="communication",
            seed="Walk me through your background in two minutes.",
        )
    ]
    deep = round(body * 0.45)
    if claims:
        items.append(
            PlanItem(
                "deep_dive",
                f"Probe this confirmed claim for personal ownership, numbers and trade-offs: {claims[0]}",
                deep,
                competency="ownership",
                seed=f"Tell me more about: {claims[0]}",
            )
        )
    remaining = body - (deep if claims else 0)
    if gaps:
        gap_min = max(3, round(remaining * 0.35))
        items.append(
            PlanItem(
                "gap_probe",
                f"The job asks for '{gaps[0]}' and nothing confirmed covers it. Ask how they would handle it, honestly.",
                gap_min,
                competency="tradeoffs",
                seed=f"This role asks for {gaps[0]}. How close are you to it?",
            )
        )
        remaining -= gap_min
    picked = [s for s in seeds if s.prompt != "Walk me through your background in two minutes."]
    # What this company's stored material stresses is asked about first (stable otherwise).
    picked = sorted(picked, key=lambda q: 0 if q.competency in focus else 1)
    # Questions candidates reported for this company or role come first (ADR-105), never repeated.
    asked = {p.prompt for p in picked}
    front = [
        q
        for q in (reported or [])
        if q.prompt not in avoid and q.prompt not in asked and q.competency in comps
    ][:2]
    picked = front + picked
    # Scenario questions get the time that is left, split evenly, at least 4 minutes each.
    n = max(1, min(len(picked), max(1, remaining // 4)))
    each = max(3, remaining // n)
    for i, seed in enumerate(picked[:n]):
        items.append(
            PlanItem(
                f"q{i + 1}",
                f"Ask and follow up: {seed.prompt}",
                each,
                competency=seed.competency,
                seed=seed.prompt,
            )
        )
    items.append(
        PlanItem(
            "closer",
            "Invite the candidate's questions, then close warmly.",
            closer,
            competency="communication",
            seed="What questions do you have for me?",
            max_probes=1,
        )
    )
    if pressure == "high":
        items = [
            PlanItem(
                i.key,
                i.objective,
                i.minutes,
                i.competency,
                i.seed,
                max_probes=min(4, i.max_probes + 1),
            )
            for i in items
        ]
    return items


# --------------------------------------------------------------------------- probes


class Probe(StrEnum):
    CLARIFY = "clarify"
    QUANTIFY = "quantify"
    OWNERSHIP = "ownership"
    TRADEOFF = "trade_off"
    ALTERNATIVE = "alternative"
    FAILURE = "failure_case"
    CONTRADICTION = "contradiction"
    CUT_IN = "cut_in"
    MOVE_ON = "move_on"


PROBE_TEXT: dict[Probe, str] = {
    Probe.CLARIFY: "Can you be more specific about what that looked like in practice?",
    Probe.QUANTIFY: "By how much, and how did you measure it?",
    Probe.OWNERSHIP: "What did you personally do, as opposed to the team?",
    Probe.TRADEOFF: "What did that choice cost you?",
    Probe.ALTERNATIVE: "What else did you consider, and why not that?",
    Probe.FAILURE: "How would that fail, and what would you see when it did?",
    Probe.CONTRADICTION: "Earlier I understood something different. Can you reconcile that?",
    Probe.CUT_IN: "Let me jump in there. Give me the short version.",
    Probe.MOVE_ON: "Okay, let's move on.",
}

_VAGUE = re.compile(
    r"\b(improved|increased|reduced|optimi[sz]ed|boosted|enhanced|scaled|significantly|"
    r"a lot|better|faster|streamlined)\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"\d")
_WE = re.compile(r"\b(we|our team|the team)\b", re.IGNORECASE)
_I = re.compile(r"\b(i|i've|i'd|my)\b", re.IGNORECASE)
_BUZZ = re.compile(
    r"\b(microservices|machine learning|ai|llm|rag|agents?|kubernetes|scalable|robust|"
    r"transformers?|deep learning|cloud[- ]native|event[- ]driven)\b",
    re.IGNORECASE,
)


def pick_probe(
    answer: str,
    *,
    probes_used: list[Probe],
    max_probes: int = 3,
    seconds_spoken: float | None = None,
    contradicts: bool = False,
) -> Probe:
    """Choose the next follow-up for one answer. The app owns this, not the model.

    Order of triggers follows the plan: a contradiction is quoted back first; a ramble is cut in
    on; vague claims get a number; 'we' gets ownership; a buzzword is drilled one level deeper;
    after `max_probes` on one point the interviewer moves on. A probe is never repeated.
    """
    if len(probes_used) >= max_probes:
        return Probe.MOVE_ON
    text = answer or ""
    words = len(text.split())
    candidates: list[Probe] = []
    if contradicts:
        candidates.append(Probe.CONTRADICTION)
    if (seconds_spoken is not None and seconds_spoken > 120) or words > 350:
        candidates.append(Probe.CUT_IN)
    if words < 12:
        candidates.append(Probe.CLARIFY)
    if _VAGUE.search(text) and not _NUMBER.search(text):
        candidates.append(Probe.QUANTIFY)
    if _WE.search(text) and len(_I.findall(text)) < 2:
        candidates.append(Probe.OWNERSHIP)
    if _BUZZ.search(text):
        candidates.append(Probe.ALTERNATIVE)
    candidates += [Probe.TRADEOFF, Probe.FAILURE, Probe.CLARIFY]
    for c in candidates:
        if c not in probes_used:
            return c
    return Probe.MOVE_ON


# --------------------------------------------------------------------------- the transcript


@dataclass(frozen=True)
class Turn:
    idx: int
    speaker: str  # "interviewer" | "candidate"
    text: str
    start_ms: int | None = None
    end_ms: int | None = None
    plan_item: str = ""


_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s%$.+#/-]")


def _norm(text: str) -> str:
    return _WS.sub(" ", _PUNCT.sub(" ", (text or "").lower())).strip()


def verify_quote(quote: str, turns: list[Turn], *, turn_idx: int | None = None) -> bool:
    """True only if `quote` is words the **candidate** said, at that turn when one is given.

    Normalised for case, punctuation and spacing so a model that tidies a comma still passes,
    but not for words: a fabricated or paraphrased quote fails. An interviewer's words never
    count as evidence about the candidate.
    """
    q = _norm(quote)
    if len(q) < 8:
        return False
    pool = [
        t for t in turns if t.speaker == "candidate" and (turn_idx is None or t.idx == turn_idx)
    ]
    return any(q in _norm(t.text) for t in pool)


_FILLERS = (
    "um",
    "uh",
    "erm",
    "like",
    "you know",
    "basically",
    "actually",
    "sort of",
    "kind of",
    "i mean",
)


def delivery_metrics(turns: list[Turn]) -> dict[str, Any]:
    """Pace, fillers, pauses and talk ratio, from timings and text. No model involved."""
    cand = [t for t in turns if t.speaker == "candidate"]
    words = sum(len(t.text.split()) for t in cand)
    timed = [
        t for t in cand if t.start_ms is not None and t.end_ms is not None and t.end_ms > t.start_ms
    ]
    spoken_ms = sum((t.end_ms or 0) - (t.start_ms or 0) for t in timed)
    wpm = (
        round(sum(len(t.text.split()) for t in timed) / (spoken_ms / 60000), 1)
        if spoken_ms
        else None
    )

    joined = " " + _norm(" ".join(t.text for t in cand)) + " "
    fillers = {f: joined.count(f" {f} ") for f in _FILLERS}
    fillers = {k: v for k, v in fillers.items() if v}

    # Pause = gap between an interviewer turn ending and the next candidate turn starting.
    pauses: list[int] = []
    for prev, nxt in pairwise(turns):
        if (
            prev.speaker == "interviewer"
            and nxt.speaker == "candidate"
            and prev.end_ms is not None
            and nxt.start_ms is not None
        ):
            pauses.append(max(0, nxt.start_ms - prev.end_ms))
    interviewer_ms = sum(
        (t.end_ms or 0) - (t.start_ms or 0)
        for t in turns
        if t.speaker == "interviewer" and t.start_ms is not None and t.end_ms is not None
    )
    total = spoken_ms + interviewer_ms
    return {
        "answers": len(cand),
        "words": words,
        "words_per_minute": wpm,
        "filler_counts": fillers,
        "filler_total": sum(fillers.values()),
        "longest_pause_ms": max(pauses) if pauses else None,
        "avg_time_to_start_ms": round(sum(pauses) / len(pauses)) if pauses else None,
        "avg_answer_words": round(words / len(cand), 1) if cand else 0,
        "talk_ratio": round(spoken_ms / total, 2) if total else None,
    }


# --------------------------------------------------------------------------- the rewrite


_NUM = re.compile(r"\d[\d,.]*%?")


def check_rewrite(
    rewrite: str, *, used_fact_ids: list[str], confirmed: dict[str, str], transcript_text: str = ""
) -> str | None:
    """None if a suggested better answer stays inside what is true; otherwise the reason.

    Two checks: every fact it says it leans on must be a **confirmed** fact, and every number it
    states must appear in a confirmed fact or in what the candidate said. A rewrite that
    invents a metric coaches lying (hard rule 6), so it is rejected rather than shown.
    """
    unknown = [f for f in used_fact_ids if f not in confirmed]
    if unknown:
        return f"uses facts that are not confirmed: {', '.join(unknown)}"
    ground = _norm(" ".join(confirmed[f] for f in used_fact_ids) + " " + transcript_text)
    for number in _NUM.findall(rewrite):
        if _norm(number) and _norm(number) not in ground:
            return f"states the number {number}, which no confirmed fact or answer contains"
    return None


@dataclass
class Score:
    competency: str
    score: int
    confidence: str
    quotes: list[dict[str, Any]] = field(default_factory=list)


def confidence_for(n_quotes: int, n_candidate_turns: int) -> str:
    if n_quotes >= 3 and n_candidate_turns >= 4:
        return "high"
    if n_quotes >= 2:
        return "medium"
    return "low"


# --------------------------------------------------------------------------- evaluator lenses


@dataclass(frozen=True)
class Lens:
    id: str
    name: str
    #: What this evaluator listens for, in a sentence a person can check.
    looks_for: str
    weights: dict[str, float]
    #: Competencies that must reach the given score or the verdict cannot be a yes.
    must: dict[str, int]
    strong: float
    lean_yes: float
    lean_no: float


LENSES: tuple[Lens, ...] = (
    Lens(
        "hiring_manager",
        "Hiring manager",
        "Whether you can own the work: personal scope, measured outcomes, and sound trade-offs.",
        {"ownership": 2.0, "tradeoffs": 1.5},
        {"ownership": 3},
        4.0,
        3.3,
        2.5,
    ),
    Lens(
        "bar_raiser",
        "Bar-raiser",
        "Whether you raise the team's level: depth in trade-offs, clear thinking and honest limits.",
        {"tradeoffs": 2.0, "communication": 1.5, "ownership": 1.5},
        {"tradeoffs": 3},
        4.3,
        3.7,
        2.8,
    ),
    Lens(
        "recruiter",
        "Recruiter screen",
        "Whether you are clear, concise and easy to put in front of the team.",
        {"communication": 2.0},
        {"communication": 3},
        3.8,
        3.2,
        2.4,
    ),
)

_MIN_COVERAGE = 0.5


def lens_views(scorecard: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same verified scores, read the way three different evaluators would weigh them.

    Pure arithmetic over the scorecard; no model is asked again, so the three views cannot
    disagree about the evidence, only about what matters. A lens needs at least half of its
    weight backed by quoted scores, otherwise it says there is not enough evidence. This is a
    practice estimate under written weights; it never predicts an offer.
    """
    scored = {r["competency"]: r["score"] for r in scorecard if r.get("score") is not None}
    names = {r["competency"]: r.get("name", r["competency"]) for r in scorecard}
    out: list[dict[str, Any]] = []
    for lens in LENSES:
        weight_of = {c: lens.weights.get(c, 1.0) for c in names}
        total = sum(weight_of.values()) or 1.0
        have = sum(w for c, w in weight_of.items() if c in scored)
        view: dict[str, Any] = {
            "lens": lens.id,
            "name": lens.name,
            "looks_for": lens.looks_for,
            "coverage": round(have / total, 2),
        }
        if have / total < _MIN_COVERAGE:
            out.append({**view, "verdict": "not_enough_evidence", "score": None, "blockers": []})
            continue
        mean = sum(scored[c] * weight_of[c] for c in scored) / have
        blockers = [
            names.get(c, c) for c, floor in lens.must.items() if c in scored and scored[c] < floor
        ]
        if blockers or mean < lens.lean_no:
            verdict = "no" if mean < lens.lean_no else "lean_no"
        elif mean >= lens.strong:
            verdict = "strong_yes"
        elif mean >= lens.lean_yes:
            verdict = "lean_yes"
        else:
            verdict = "lean_no"
        out.append({**view, "verdict": verdict, "score": round(mean, 2), "blockers": blockers})
    return out


# --------------------------------------------------------------------------- capture checklist


def capture_checklist(
    *,
    company: str,
    domain: str | None,
    role_title: str,
    interviewers: list[str],
    held: dict[str, int],
) -> list[dict[str, str]]:
    """Which pages to read for this interview, given what the knowledge base already holds.

    The owner's own Claude in Chrome follows this list one page at a time, in the owner's own
    browser, on their instruction (ADR-105/106). Nothing here fetches anything.
    """
    q = company.replace(" ", "%20")
    r = role_title.replace(" ", "%20")
    items: list[dict[str, str]] = []
    if not held.get("process"):
        items.append(
            {
                "kind": "process",
                "why": "How this company's interview loop runs.",
                "open": f"https://www.glassdoor.com/Search/results.htm?keyword={q}%20interview",
            }
        )
    if not held.get("question"):
        items.append(
            {
                "kind": "question",
                "why": f"Questions reported for {role_title}.",
                "open": f"https://www.google.com/search?q={q}+{r}+interview+questions",
            }
        )
    if not held.get("company_insight"):
        for why, url in (
            ("What the company does and its stack.", f"https://{domain}" if domain else ""),
            ("Engineering blog or product news.", f"https://{domain}/blog" if domain else ""),
            ("The company's own page.", f"https://www.linkedin.com/company/{q}"),
        ):
            if url:
                items.append({"kind": "company_insight", "why": why, "open": url})
    for name in interviewers[:3]:
        items.append(
            {
                "kind": "company_insight",
                "why": f"What {name} writes or talks about (public pages only).",
                "open": f"https://www.google.com/search?q={name.replace(' ', '+')}+{q}",
            }
        )
    return items


# --------------------------------------------------------------------------- interviewer persona


def focus_from(tags: list[str | None], comps: tuple[str, ...], *, top: int = 2) -> tuple[str, ...]:
    """The competencies this company's stored passages stress most, among this round's own."""
    counts: dict[str, int] = {}
    for t in tags:
        if t in comps:
            counts[t] = counts.get(t, 0) + 1
    ranked = sorted(counts, key=lambda c: (-counts[c], c))
    return tuple(ranked[:top])


def persona_brief(
    *,
    company: str | None,
    process: str | None,
    focus_names: list[str],
    interviewer: str | None,
    interviewer_lines: list[str],
) -> str:
    """A short, plain description of who is interviewing, from stored and cited material only.

    It is background for the phrasing model, shown fenced and labelled as data. It can change
    tone and emphasis; the plan, the probes and the scoring are app code and never read it.
    Empty when nothing is known, so a generic interviewer stays generic instead of invented.
    """
    parts: list[str] = []
    if company and process:
        parts.append(f"At {company} the loop reportedly runs like this: {process[:240]}")
    if focus_names:
        parts.append(f"Material about this company stresses: {', '.join(focus_names)}.")
    if interviewer and interviewer_lines:
        topics = "; ".join(x[:120] for x in interviewer_lines[:2])
        parts.append(f"{interviewer} is known for: {topics}")
    return " ".join(parts)[:700]
