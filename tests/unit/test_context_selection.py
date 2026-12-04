
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.retrieval.context_expansion import ExpandedContext
from app.retrieval.context_selection import select_expanded_contexts


def make_context(content: str) -> ExpandedContext:
    result = SimpleNamespace(
        chunk_id=uuid4(),
        document_id=uuid4(),
        chunk_index=0,
        content=content,
        filename="credit_policy.txt",
        rrf_score=0.01,
        section_title="Credit Policy",
    )

    return ExpandedContext(
        retrieval_result=result,
        content=content,
        chunk_ids=(result.chunk_id,),
        section_title=result.section_title,
    )


def test_selects_contexts_with_strongest_query_relevance():
    irrelevant = make_context(
        "Office opening hours and visitor registration procedures."
    )
    relevant = make_context(
        "Assess monthly disposable income after existing debt obligations."
    )
    partially_relevant = make_context(
        "Review borrower income and financial information."
    )

    selected = select_expanded_contexts(
        "How is monthly disposable income assessed after existing debt?",
        [irrelevant, partially_relevant, relevant],
        max_context_chars=len(relevant.content) + 2,
    )

    assert selected == (relevant,)


def test_preserves_original_order_after_relevance_ranking():
    first = make_context(
        "Review borrower identification and eligibility requirements."
    )
    second = make_context(
        "Assess repayment capacity and monthly disposable income."
    )

    selected = select_expanded_contexts(
        "How is borrower repayment capacity assessed?",
        [first, second],
    )

    assert selected == (first, second)


def test_uses_original_order_to_break_equal_score_ties():
    first = make_context("Borrower eligibility and repayment assessment.")
    second = make_context("Borrower eligibility and repayment assessment.")

    selected = select_expanded_contexts(
        "What are borrower eligibility and repayment requirements?",
        [first, second],
    )

    assert selected == (first, second)


def test_respects_character_budget():
    first = make_context(
        "The borrower must provide identification documents."
    )
    second = make_context(
        "The institution assesses monthly disposable income."
    )
    third = make_context(
        "Credit officers review unresolved defaults."
    )

    selected = select_expanded_contexts(
        "How does the institution assess borrower credit and income?",
        [first, second, third],
        max_context_chars=len(second.content) + 2,
    )

    assert second in selected
    assert len(selected) == 1


def test_retains_highest_relevance_context_when_over_budget():
    context = make_context(
        "Assess monthly disposable income after existing debt obligations."
    )

    selected = select_expanded_contexts(
        "How is monthly disposable income assessed?",
        [context],
        max_context_chars=5,
    )

    assert selected == (context,)


def test_retains_first_context_when_no_lexical_match_exists():
    first = make_context("Office visitor registration procedures.")
    second = make_context("Building maintenance requirements.")

    selected = select_expanded_contexts(
        "What is the repayment capacity assessment procedure?",
        [first, second],
    )

    assert selected == (first,)


def test_empty_contexts_return_empty_tuple():
    assert select_expanded_contexts(
        "What is the credit assessment procedure?",
        [],
    ) == ()


@pytest.mark.parametrize(
    ("query", "contexts", "budget", "message"),
    [
        ("", [], 100, "non-empty"),
        ("credit assessment", [], 0, "positive integer"),
        ("credit assessment", [], True, "positive integer"),
        ("credit assessment", "not a sequence", 100, "sequence"),
        (
            "credit assessment",
            [object()],
            100,
            "ExpandedContext",
        ),
    ],
)
def test_rejects_invalid_inputs(query, contexts, budget, message):
    with pytest.raises(ValueError, match=message):
        select_expanded_contexts(
            query,
            contexts,
            max_context_chars=budget,
        )


def test_preserves_expanded_context_chunk_provenance():
    context = make_context(
        "Review unresolved defaults and delinquent repayment accounts."
    )

    selected = select_expanded_contexts(
        "How are unresolved defaults and delinquent repayment accounts reviewed?",
        [context],
    )

    assert selected[0] is context
    assert selected[0].retrieval_result is context.retrieval_result
    assert selected[0].chunk_ids == context.chunk_ids
    assert selected[0].section_title == context.section_title
