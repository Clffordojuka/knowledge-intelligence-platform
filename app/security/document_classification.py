"""Canonical document labels; not an authorization or transfer decision."""

from enum import StrEnum


class DocumentClassification(StrEnum):
    """Persisted confidentiality labels.

    UNCLASSIFIED means no classification decision has been made. It does
    not mean public, safe for external transfer, or accessible to everyone.
    No label by itself grants document access or provider transfer.
    """

    UNCLASSIFIED = "unclassified"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"
