from collections.abc import Callable

from app.domain.models import Check, InvoiceStatus, Issue, NormalisedInvoice, ValidationOutcome
from app.validation.rules import RuleResult, invoice_date_valid, required_fields, totals_match
from app.validation.warnings import line_arithmetic, tax_missing

Rule = Callable[[NormalisedInvoice], RuleResult]
WarningRule = Callable[[NormalisedInvoice], list[Issue]]

RULES: tuple[Rule, ...] = (required_fields, invoice_date_valid, totals_match)
WARNING_RULES: tuple[WarningRule, ...] = (line_arithmetic, tax_missing)
RULE_LABELS: dict[str, str] = {
    "required_fields": "Required fields present",
    "invoice_date_valid": "Invoice date is a valid date",
    "totals_match": "Line items plus tax equal the total",
}
RULE_OF_REASON: dict[str, str] = {
    "missing_field": "required_fields",
    "invoice_date_invalid": "invoice_date_valid",
    "totals_mismatch": "totals_match",
}
"""Which rule produced a rejection reason code, for the checklist in the UI."""


def validate(invoice: NormalisedInvoice, normalise_warnings: list[Issue]) -> ValidationOutcome:
    """Run every rule and every warning rule; acceptance is decided here, in code only."""
    checks: list[Check] = []
    rejection_reasons: list[Issue] = []
    for rule in RULES:
        check, issues = rule(invoice)
        checks.append(check)
        rejection_reasons += issues

    warnings = [issue for warning_rule in WARNING_RULES for issue in warning_rule(invoice)]
    warnings += normalise_warnings

    rejected = any(check.passed is False for check in checks)
    return ValidationOutcome(
        status=InvoiceStatus.REJECTED if rejected else InvoiceStatus.ACCEPTED,
        rejection_reasons=rejection_reasons,
        warnings=warnings,
        checks=checks,
    )
