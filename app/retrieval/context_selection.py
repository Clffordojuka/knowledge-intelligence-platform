
import re
import unicodedata
from collections.abc import Sequence

from app.retrieval.context_expansion import ExpandedContext

_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "before",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "into",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "these",
        "this",
        "to",
        "under",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
    }
)


class ContextSelectionError(Exception):
    """Raised when expanded contexts cannot be selected safely."""


def _tokenize(text: str) -> list[str]:
    """Normalize text and extract word tokens."""

    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"\b\w+\b", normalized)


def _meaningful_tokens(text: str) -> list[str]:
    """Remove stop words and very short tokens."""

    return [
        token
        for token in _tokenize(text)
        if len(token) > 2 and token not in _STOP_WORDS
    ]


def _query_features(query: str) -> tuple[set[str], set[tuple[str, str]]]:
    """Extract unique query terms and adjacent meaningful-term phrases."""

    raw_tokens = _tokenize(query)

    terms = {
        token
        for token in raw_tokens
        if len(token) > 2 and token not in _STOP_WORDS
    }

    phrases = set()

    for first, second in zip(raw_tokens, raw_tokens[1:]):
        if (
            len(first) > 2
            and len(second) > 2
            and first not in _STOP_WORDS
            and second not in _STOP_WORDS
        ):
            phrases.add((first, second))

    return terms, phrases


def _score_context(
    context: ExpandedContext,
    query_terms: set[str],
    query_phrases: set[tuple[str, str]],
) -> float:
    """Calculate deterministic lexical relevance for one expanded context."""

    if not query_terms:
        return 0.0

    content_tokens = _meaningful_tokens(context.content)
    content_terms = set(content_tokens)

    term_coverage = len(query_terms & content_terms) / len(query_terms)

    if not query_phrases:
        return term_coverage

    content_phrases = set(zip(content_tokens, content_tokens[1:]))

    phrase_coverage = (
        len(query_phrases & content_phrases) / len(query_phrases)
    )

    return (0.65 * term_coverage) + (0.35 * phrase_coverage)


def select_expanded_contexts(
    query: str,
    expanded_contexts: Sequence[ExpandedContext],
    *,
    max_context_chars: int = 8000,
) -> tuple[ExpandedContext, ...]:
    """Select relevant expanded contexts within a character budget.

    Selection is based on lexical query coverage and adjacent-term phrase
    coverage. Original retrieval order breaks ties.

    Selected contexts are returned in their original retrieval order so
    downstream assembly retains predictable provenance and ordering.

    The highest-scoring context is always retained, even if it exceeds
    the configured character budget.
    """

    if not isinstance(query, str) or not query.strip():
        raise ValueError("Query must be a non-empty string.")

    if (
        isinstance(max_context_chars, bool)
        or not isinstance(max_context_chars, int)
        or max_context_chars <= 0
    ):
        raise ValueError("Maximum context characters must be a positive integer.")

    if (
        not isinstance(expanded_contexts, Sequence)
        or isinstance(expanded_contexts, (str, bytes))
    ):
        raise ValueError("Expanded contexts must be a sequence.")

    if any(
        not isinstance(context, ExpandedContext)
        for context in expanded_contexts
    ):
        raise ValueError("Every item must be an ExpandedContext.")

    if not expanded_contexts:
        return ()

    query_terms, query_phrases = _query_features(query)

    scored_contexts = [
        (
            index,
            _score_context(context, query_terms, query_phrases),
            context,
        )
        for index, context in enumerate(expanded_contexts)
    ]

    ranked_contexts = sorted(
        scored_contexts,
        key=lambda item: (-item[1], item[0]),
    )

    selected_indexes = set()
    remaining_chars = max_context_chars

    for index, score, context in ranked_contexts:
        # If every candidate has zero lexical relevance, retain the
        # original top-ranked result rather than returning no evidence.
        if score <= 0 and not selected_indexes:
            selected_indexes.add(index)
            break

        if score <= 0:
            continue

        estimated_cost = len(context.content) + 2

        if not selected_indexes:
            selected_indexes.add(index)
            remaining_chars -= estimated_cost
            continue

        if estimated_cost <= remaining_chars:
            selected_indexes.add(index)
            remaining_chars -= estimated_cost

    return tuple(
        context
        for index, context in enumerate(expanded_contexts)
        if index in selected_indexes
    )