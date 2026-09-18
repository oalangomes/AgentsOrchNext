"""Typed SAP Commerce Java role evidence.

The v1 surface intentionally models only SAP-specific Java role specialization.
Generic architectural roles and HTTP routes remain authoritative in the existing
repository contracts.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


SAP_COMMERCE_OCC_CONTROLLER_ROLE = "occ-controller"
SAP_COMMERCE_JAVA_ROLE_SIGNALS = (
    "api-version",
    "request-mapping-override",
    "site-channel-restriction",
)


@dataclass(frozen=True)
class SapCommerceJavaRoleEvidence:
    """One SAP-specific Java role specialization proven from canonical evidence."""

    symbol: str
    role: str
    signals: tuple[str, ...]
    api_version: str | None = None

    def to_mapping(self) -> dict[str, object]:
        """Serialize one SAP Commerce Java role observation."""

        return {
            "symbol": self.symbol,
            "role": self.role,
            "signals": list(self.signals),
            "api_version": self.api_version,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, object]) -> SapCommerceJavaRoleEvidence:
        """Hydrate one SAP Commerce Java role observation."""

        raw_signals = value.get("signals")
        signals = (
            tuple(item for item in raw_signals if isinstance(item, str))
            if isinstance(raw_signals, (list, tuple))
            else ()
        )
        raw_version = value.get("api_version")
        api_version = raw_version if isinstance(raw_version, str) else None
        return cls(
            symbol=str(value.get("symbol", "")),
            role=str(value.get("role", "")),
            signals=signals,
            api_version=api_version,
        )


@dataclass(frozen=True)
class SapCommerceJavaRoleUnit:
    """One SAP Java role observation with exact declaration-line provenance."""

    evidence: SapCommerceJavaRoleEvidence
    line_start: int
    line_end: int
