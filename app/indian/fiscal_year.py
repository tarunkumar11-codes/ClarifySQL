"""Indian Fiscal Year (April–March) ambiguity detection as a first-class type."""

from __future__ import annotations

import re
from datetime import date

from pydantic import BaseModel, Field

_EXPLICIT_FY_SPAN_RE = re.compile(
    r"\b(?:fy\s*20\d{2}\s*[-/]\s*(?:20)?\d{2}|calendar\s+year|apr(?:il)?\b.*\bmar(?:ch)?)\b",
    re.IGNORECASE,
)
_FY_SHORT_RE = re.compile(r"\bfy\s*['-]?(20\d{2}|\d{2})\b", re.IGNORECASE)
_YEAR_RE = re.compile(r"\b(202[0-9])\b")
_QUARTER_RE = re.compile(r"\bq([1-4])(?:\s*(202[0-9]))?\b", re.IGNORECASE)
_RELATIVE_YEAR_RE = re.compile(
    r"\b(last\s+year|previous\s+year|this\s+year|current\s+year|annual|yearly)\b",
    re.IGNORECASE,
)


class FYInterpretation(BaseModel):
    """One candidate date-window interpretation for a fiscal/calendar ambiguity."""

    label: str
    start_date: str
    end_date: str
    description: str


class FiscalYearAmbiguity(BaseModel):
    """Detected Indian Fiscal Year vs. Calendar Year ambiguity."""

    trigger: str
    clarifying_question: str
    interpretations: list[FYInterpretation] = Field(default_factory=list)

    def to_prompt_hint(self) -> str:
        """Render candidate date windows concisely for candidate SQL generation."""
        lines = [
            "Indian Fiscal Year (April 1 to March 31) ambiguity detected "
            f"(trigger='{self.trigger}'):",
        ]
        for idx, item in enumerate(self.interpretations, start=1):
            lines.append(
                f"  {idx}. {item.label}: {item.start_date} to {item.end_date} "
                f"({item.description})"
            )
        return "\n".join(lines)


def indian_fy_range(fy_end_year: int) -> tuple[str, str]:
    """Return ``(start_date, end_date)`` ISO strings for an Indian FY.

    Example:
        ``indian_fy_range(2025)`` -> ``("2024-04-01", "2025-03-31")`` (FY 2024-25).
    """
    return f"{fy_end_year - 1}-04-01", f"{fy_end_year}-03-31"


def calendar_year_range(year: int) -> tuple[str, str]:
    """Return ``(start_date, end_date)`` ISO strings for a calendar year."""
    return f"{year}-01-01", f"{year}-12-31"


def current_indian_fy(today: date | None = None) -> int:
    """Return the ending calendar year of the current Indian Fiscal Year."""
    ref = today or date.today()
    return ref.year + 1 if ref.month >= 4 else ref.year


def _quarter_ranges(q_num: int, year: int) -> list[FYInterpretation]:
    fy_months = {1: (4, 6), 2: (7, 9), 3: (10, 12), 4: (1, 3)}
    cal_months = {1: (1, 3), 2: (4, 6), 3: (7, 9), 4: (10, 12)}
    fy_s_m, fy_e_m = fy_months[q_num]
    cal_s_m, cal_e_m = cal_months[q_num]

    fy_start = date(year if fy_s_m >= 4 else year + 1, fy_s_m, 1)
    fy_end_day = 30 if fy_e_m in (4, 6, 9, 11) else (31 if fy_e_m != 2 else 28)
    fy_end = date(fy_start.year, fy_e_m, fy_end_day)

    cal_end_day = 30 if cal_e_m in (4, 6, 9, 11) else (31 if cal_e_m != 2 else 28)
    cal_start = date(year, cal_s_m, 1)
    cal_end = date(year, cal_e_m, cal_end_day)

    return [
        FYInterpretation(
            label=f"Indian FY Q{q_num} ({fy_start.strftime('%b')}–{fy_end.strftime('%b')} {fy_start.year})",
            start_date=fy_start.isoformat(),
            end_date=fy_end.isoformat(),
            description="Indian Fiscal Year quarter (Apr–Mar cycle)",
        ),
        FYInterpretation(
            label=f"Calendar Q{q_num} ({cal_start.strftime('%b')}–{cal_end.strftime('%b')} {year})",
            start_date=cal_start.isoformat(),
            end_date=cal_end.isoformat(),
            description="Calendar Year quarter (Jan–Dec cycle)",
        ),
    ]


def detect_fiscal_year_ambiguity(
    question: str,
    *,
    today: date | None = None,
) -> FiscalYearAmbiguity | None:
    """Detect whether ``question`` has an underspecified FY vs. Calendar year window."""
    if _EXPLICIT_FY_SPAN_RE.search(question):
        return None

    fy_match = _FY_SHORT_RE.search(question)
    if fy_match:
        raw_yr = fy_match.group(1)
        yr = int(raw_yr) if len(raw_yr) == 4 else 2000 + int(raw_yr)
        s1, e1 = indian_fy_range(yr)
        s2, e2 = indian_fy_range(yr + 1)
        return FiscalYearAmbiguity(
            trigger=fy_match.group(0),
            clarifying_question=f"Which date range did you mean by '{fy_match.group(0)}'?",
            interpretations=[
                FYInterpretation(
                    label=f"FY {yr - 1}-{str(yr)[-2:]} (Apr {yr - 1} – Mar {yr})",
                    start_date=s1,
                    end_date=e1,
                    description="Indian convention where FY25 ends in March 2025",
                ),
                FYInterpretation(
                    label=f"FY {yr}-{str(yr + 1)[-2:]} (Apr {yr} – Mar {yr + 1})",
                    start_date=s2,
                    end_date=e2,
                    description="Starting-year convention starting April of that year",
                ),
            ],
        )

    q_match = _QUARTER_RE.search(question)
    if q_match:
        q_num = int(q_match.group(1))
        yr = int(q_match.group(2)) if q_match.group(2) else (today or date.today()).year
        return FiscalYearAmbiguity(
            trigger=q_match.group(0),
            clarifying_question=f"Did '{q_match.group(0)}' mean Indian Fiscal Quarter or Calendar Quarter?",
            interpretations=_quarter_ranges(q_num, yr),
        )

    rel_match = _RELATIVE_YEAR_RE.search(question)
    if rel_match:
        phrase = rel_match.group(1).lower()
        ref = today or date.today()
        cur_fy = current_indian_fy(ref)
        if "last" in phrase or "previous" in phrase:
            fy_s, fy_e = indian_fy_range(cur_fy - 1)
            cal_s, cal_e = calendar_year_range(ref.year - 1)
            fy_label = f"Last Indian FY {cur_fy - 2}-{str(cur_fy - 1)[-2:]}"
            cal_label = f"Last Calendar Year {ref.year - 1}"
        else:
            fy_s, fy_e = indian_fy_range(cur_fy)
            cal_s, cal_e = calendar_year_range(ref.year)
            fy_label = f"Current Indian FY {cur_fy - 1}-{str(cur_fy)[-2:]}"
            cal_label = f"Current Calendar Year {ref.year}"
        return FiscalYearAmbiguity(
            trigger=rel_match.group(0),
            clarifying_question="Did you mean the Indian Fiscal Year (Apr–Mar) or Calendar Year (Jan–Dec)?",
            interpretations=[
                FYInterpretation(
                    label=f"{fy_label} ({fy_s} to {fy_e})",
                    start_date=fy_s,
                    end_date=fy_e,
                    description="Indian Fiscal Year (April–March)",
                ),
                FYInterpretation(
                    label=f"{cal_label} ({cal_s} to {cal_e})",
                    start_date=cal_s,
                    end_date=cal_e,
                    description="Calendar Year (January–December)",
                ),
            ],
        )

    yr_match = _YEAR_RE.search(question)
    if yr_match:
        yr = int(yr_match.group(1))
        fy_end_s, fy_end_e = indian_fy_range(yr)
        cal_s, cal_e = calendar_year_range(yr)
        fy_start_s, fy_start_e = indian_fy_range(yr + 1)
        return FiscalYearAmbiguity(
            trigger=str(yr),
            clarifying_question=f"For '{yr}', did you mean Calendar Year {yr} or Indian Fiscal Year?",
            interpretations=[
                FYInterpretation(
                    label=f"Indian FY {yr - 1}-{str(yr)[-2:]} (Apr {yr - 1} – Mar {yr})",
                    start_date=fy_end_s,
                    end_date=fy_end_e,
                    description="Fiscal year ending March",
                ),
                FYInterpretation(
                    label=f"Calendar Year {yr} (Jan {yr} – Dec {yr})",
                    start_date=cal_s,
                    end_date=cal_e,
                    description="Calendar year Jan–Dec",
                ),
                FYInterpretation(
                    label=f"Indian FY {yr}-{str(yr + 1)[-2:]} (Apr {yr} – Mar {yr + 1})",
                    start_date=fy_start_s,
                    end_date=fy_start_e,
                    description="Fiscal year starting April",
                ),
            ],
        )

    return None
