"""Intent routing. The model does not choose which rules apply."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.rules.catalog import rule_ids
from app.rules.security import suspicious_text

_RECORD_RE = re.compile(r"\brecord\s*#?\s*(\d+)\b", re.IGNORECASE)
_BARE_ID_RE = re.compile(r"\b(\d{3})\b")
_INVOICE_RE = re.compile(r"\binv-\d+\b", re.IGNORECASE)
_RULE_RE = re.compile(r"\bR(\d{1,2})\b", re.IGNORECASE)
_PRONOUN_RE = re.compile(
    r"\b(that record|this record|the record|selected record|those records|selected rows|both records?|these records?|the both)\b",
    re.IGNORECASE,
)
_COMPARE_RE = re.compile(r"\b(compare|comparison|both|differ\w*|diffr\w*|diff)\b", re.IGNORECASE)


@dataclass
class Route:
    agent: str
    tasks: list[str]
    record_ids: list[str] = field(default_factory=list)
    invoice_ids: list[str] = field(default_factory=list)
    uids: list[int] = field(default_factory=list)
    filters: dict = field(default_factory=dict)
    focus_rules: list[str] = field(default_factory=list)
    injection: bool = False


def classify(
    message: str,
    selected_uids: list[int] | None = None,
    last_uids: list[int] | None = None,
    last_record_ids: list[str] | None = None,
    last_proposal_status: str | None = None,
) -> Route:
    text = message.strip()
    lower = text.lower()
    tasks: list[str] = []

    if re.search(r"\bapply\b", lower):
        tasks.append("apply")
    if re.search(r"\b(suggest|propose|fix|correct|correction|solve|repair)\b", lower):
        tasks.append("propose")
    catalog = _asks_for_rule_catalog(lower)
    if catalog:
        tasks.append("catalog")
    elif any(phrase in lower for phrase in ("breakdown", "errors by rule", "error category", "which rules")):
        tasks.append("breakdown")
    if (
        lower.startswith("why")
        or "why did" in lower
        or "show the rule" in lower
        or "why is" in lower
        or (
            re.search(r"\bexplain\b", lower)
            and not catalog
            and not re.search(r"\b(dataset|invoices|working set|overview)\b", lower)
        )
        or (_COMPARE_RE.search(lower) and not catalog and not re.search(r"\b(dataset|overview)\b", lower))
        or ("fail" in lower and (_RECORD_RE.search(text) or _PRONOUN_RE.search(text) or bool(selected_uids)))
    ):
        tasks.append("explain")
    if any(word in lower for word in ("invalid", "violate", "violation")):
        tasks.append("invalid")
    if not catalog and any(word in lower for word in ("summar", "overview", "how many", "dataset", "working set")):
        tasks.append("summarize")
    if any(word in lower for word in ("revalidate", "validate again", "check again", "validate the")):
        tasks.append("explain")
    if _looks_like_filter(lower):
        tasks.append("filter")

    record_ids = _unique(_RECORD_RE.findall(text) + _BARE_ID_RE.findall(text))
    invoice_ids = [match.group(0).upper() for match in _INVOICE_RE.finditer(text)]
    filters = _filters(text, lower)
    focus_rules = _focus_rules(text, lower)
    injection = suspicious_text(text)
    if focus_rules and "breakdown" not in tasks and "invalid" not in tasks and "filter" not in tasks:
        if "catalog" not in tasks:
            tasks.append("catalog")

    if not tasks and selected_uids and not focus_rules and not injection:
        if re.search(r"\b(info|about|detail|details|this|it)\b", lower) and not re.search(
            r"\b(dataset|overview|how many|all invoices|working set)\b", lower
        ):
            tasks.append("explain")

    if not tasks:
        tasks = _in_domain(lower, bool(selected_uids))

    if not tasks:
        if record_ids or invoice_ids:
            tasks = ["explain"]
        elif injection:
            tasks = ["refuse"]
        else:
            tasks = ["help"]

    if "apply" in tasks and last_proposal_status == "approved" and "explain" in tasks:
        tasks = [task for task in tasks if task != "apply"]

    needs_record = any(task in tasks for task in ("explain", "propose", "apply"))
    uids: list[int] = []
    if needs_record and not record_ids and not invoice_ids:
        if _PRONOUN_RE.search(text) or "apply" in tasks or selected_uids:
            uids = list(selected_uids or [])
            if not uids:
                uids = list(last_uids or [])
                record_ids = list(last_record_ids or [])

    if injection and tasks == ["summarize"] and not any(
        word in lower for word in ("summar", "overview", "invalid", "dataset")
    ):
        tasks = ["refuse"]

    agent = "correction" if any(task in tasks for task in ("propose", "apply")) else "analyst"
    return Route(
        agent=agent,
        tasks=_unique(tasks),
        record_ids=record_ids,
        invoice_ids=invoice_ids,
        uids=uids,
        filters=filters,
        focus_rules=focus_rules,
        injection=injection,
    )


_KNOWN_TASKS = {"catalog", "summarize", "invalid", "breakdown", "explain", "propose", "apply", "filter", "help"}


def reinterpret(
    route: Route,
    tasks: list[str],
    use_selection: bool,
    selected_uids: list[int] | None = None,
    last_uids: list[int] | None = None,
    last_record_ids: list[str] | None = None,
) -> Route:
    """Apply a model intent. The model names a task. It does not supply facts or write."""
    clean: list[str] = []
    for task in tasks:
        if task in _KNOWN_TASKS and task not in clean:
            clean.append(task)
    if "catalog" in clean:
        clean = [task for task in clean if task != "summarize"]
    if not clean or clean == ["help"]:
        return route
    record_ids = list(route.record_ids)
    invoice_ids = list(route.invoice_ids)
    uids: list[int] = []
    needs_record = any(task in clean for task in ("explain", "propose", "apply"))
    if needs_record and not record_ids and not invoice_ids and (use_selection or selected_uids):
        uids = list(selected_uids or [])
        if not uids:
            uids = list(last_uids or [])
            record_ids = list(last_record_ids or [])
    agent = "correction" if any(task in clean for task in ("propose", "apply")) else "analyst"
    return Route(
        agent=agent,
        tasks=clean,
        record_ids=record_ids,
        invoice_ids=invoice_ids,
        uids=uids,
        filters=dict(route.filters),
        injection=route.injection,
    )


def _in_domain(lower: str, selected: bool) -> list[str]:
    """Paraphrases of invoice questions. Unrelated questions stay empty."""
    tasks: list[str] = []
    if re.search(r"\b(data quality|quality score|how healthy|health of)\b", lower) or (
        re.search(r"\b(quality|health|healthy)\b", lower) and re.search(r"\b(data|invoice|file|records|dataset)\b", lower)
    ):
        tasks.append("summarize")
    if re.search(r"\b(bad|broken|problem|problems|issue|issues|wrong|exception|exceptions)\b", lower) and re.search(
        r"\b(invoices?|records?|rows?|data|files?)\b", lower
    ):
        tasks.append("invalid")
    if re.search(r"\b(most|common|frequent|top)\b", lower) and re.search(r"\b(fail\w*|error\w*|rule|check)\b", lower):
        tasks.append("breakdown")
    if re.search(r"\b(checks|validations)\b", lower) and re.search(r"\b(what|which|list|how many|configured|run|have)\b", lower):
        tasks.append("catalog")
    if selected and re.search(r"\b(these|those|them|selected|picked)\b", lower) and re.search(
        r"\b(wrong|issue|problem|explain|why|about|check)\b", lower
    ):
        tasks.append("explain")
    return tasks


def _asks_for_rule_catalog(lower: str) -> bool:
    if not re.search(r"\brules?\b", lower):
        return False
    if re.search(r"\b(fail\w*|invalid|violate|violation|error\w*|breakdown)\b", lower):
        return False
    return bool(
        re.search(r"\b(how many|what|which|list|name|show|total|number|count|catalog|explain)\b", lower)
        or "do you have" in lower
    )


def _looks_like_filter(lower: str) -> bool:
    if any(phrase in lower for phrase in ("filter", "show only", "only show", "just show")):
        return True
    if re.search(r"\b(inr|usd|eur)\b", lower) and re.search(r"\b(show|list|invoices|currency)\b", lower):
        if "invalid" in lower or lower.startswith("why"):
            return False
        return True
    return False


def _filters(text: str, lower: str) -> dict:
    filters: dict = {}
    for code in ("INR", "USD", "EUR"):
        if re.search(rf"\b{code.lower()}\b", lower):
            filters["currency"] = code
            break
    if "invalid" in lower and _looks_like_filter(lower):
        filters["status"] = "invalid"
    elif re.search(r"\bvalid\b", lower) and "invalid" not in lower and _looks_like_filter(lower):
        filters["status"] = "valid"
    rule = _RULE_RE.search(text)
    if rule:
        rule_id = f"R{int(rule.group(1)):02d}"
        if rule_id in set(rule_ids()):
            filters["rule"] = rule_id
    return filters


_RULE_ALIASES = (
    ("total amount", "R08"),
    ("grand total", "R08"),
    ("total rule", "R08"),
    ("tax amount", "R07"),
    ("tax rate", "R05"),
    ("unit price", "R04"),
    ("payment status", "R09"),
    ("subtotal", "R06"),
    ("sub total", "R06"),
    ("quantity", "R04"),
    ("currency", "R03"),
    ("due date", "R02"),
    ("invoice date", "R02"),
    ("customer id", "R01"),
    ("invoice id", "R01"),
    ("identifier", "R01"),
    ("untrusted note", "R10"),
    ("notes", "R10"),
)


def _focus_rules(text: str, lower: str) -> list[str]:
    """A question about what one configured rule checks. Failure lists stay on the dataset."""
    if re.search(r"\b(fail\w*|invalid|violate|violation|error\w*|breakdown)\b", lower):
        return []
    if not re.search(r"\b(purpose|mean\w*|check\w*|explain|describe|does|tell|what)\b", lower):
        return []
    known = set(rule_ids())
    found = [
        f"R{int(number):02d}"
        for number in _RULE_RE.findall(text)
        if f"R{int(number):02d}" in known
    ]
    if not found:
        found = [rule_id for phrase, rule_id in _RULE_ALIASES if phrase in lower and rule_id in known]
    return _unique(found)


def _unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered = []
    for value in values:
        if value not in seen:
            seen.add(value)
            ordered.append(value)
    return ordered
