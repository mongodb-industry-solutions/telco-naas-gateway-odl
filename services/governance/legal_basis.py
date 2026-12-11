"""The legal-basis step's mark on a receipt.

A receipt that reached the legal-basis step names the entry it relied on: its basis, how it stands (granted, withdrawn,
expired) and its version, so the trace says what a refusal meant, not only that it happened. No entry for the
product's purpose: `legal_basis_status: "absent"` and nothing else (no nulls). The refusal's reason stays LEGAL_BASIS.
"""

from __future__ import annotations


def receipt_fields(entry: dict | None) -> dict:
    """The receipt fields for one subscriber record's legal-basis entry (None: the record holds none for the purpose)."""
    if entry is None:
        return {"legal_basis_status": "absent"}
    fields = {"legal_basis": entry.get("basis"), "legal_basis_status": entry.get("status"), "legal_basis_version": entry.get("version")}
    return {k: v for k, v in fields.items() if v is not None}
