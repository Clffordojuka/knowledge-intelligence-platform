# Evaluation and benchmarks

Preserved datasets, methodology, experiment metadata and observed results. These are historical local experiments, not production guarantees. Read the configuration caveats and denominators together with the results.

[Platform guide](../README.md) · [Architecture and operations](architecture-and-operations.md) · [Engineering history](engineering-history.md)

## Evaluation framework

Evaluation was introduced before live generation to distinguish retrieval quality from answer quality. The repository keeps separate datasets and reports rather than overwriting earlier experiments.

### Retrieval evaluation

The initial synthetic benchmark uses five documents:

- `credit_policy.txt`
- `loan_operations_sop.txt`
- `risk_management_policy.txt`
- `compliance_policy.txt`
- `general_office_procedures.txt` (distractor)

Ten initial queries (`q001`–`q010`) cover verification, repayment capacity, credit history, approval escalation, auditability, missing documents, suspicious activity, disbursement, cross-document controls and a meeting-room question.

Comparisons include semantic search, BM25, hybrid search, query instruction prefixes and optional cross-encoder reranking. Metrics include precision@k, recall@k, reciprocal rank, nDCG@k, evidence recall/MRR/hit rate and context coverage under character budgets. Repeated latency trials and warm-ups are evaluated separately.

Chunking-invariant evaluation maps evidence phrases to source spans rather than relying solely on chunk identifiers. This allows comparisons across different chunking strategies. Context expansion and context assembly are assessed independently, including the effect of overlap removal and truncation on actual evidence included.

### Deterministic answer-quality evaluation

[Dataset v1.0](../data/evaluation/answer_quality_dataset_v1.json) contains 30 cases over five synthetic documents:

| Category | Cases | Expected behavior |
|---|---:|---|
| Direct factual | 8 | Answer |
| Multi-part | 6 | Answer |
| Cross-document | 5 | Answer |
| Unanswerable | 6 | Insufficient evidence |
| Ambiguous | 5 | Clarification required |
| **Total** | **30** | **19 answerable, 6 unanswerable, 5 ambiguous** |

The evaluator validates IDs, expected facts, corpus references and evidence phrases. It can run selected cases, record deterministic metrics, preserve diagnostics and refuse to overwrite existing report paths. Experimental filename aliases are mapped to logical benchmark filenames for scoring only; actual API citation filenames remain unchanged.

| Metric | Interpretation |
|---|---|
| Behavior accuracy | Fraction of assessable cases matching expected answer-versus-abstention behavior |
| Lexical fact coverage | Fraction of required facts whose normalized wording occurs as a contiguous phrase in the answer |
| Expected-source precision | Fraction of unique cited logical filenames belonging to the expected-source set |
| Expected-source recall | Fraction of expected logical filenames present among cited sources |
| Evidence coverage | Fraction of expected evidence phrases found in citations from the corresponding logical file |

The legacy `required_fact_coverage` field is an alias for lexical fact coverage. These are structural and lexical proxies, not semantic correctness, factual faithfulness or claim-level citation-relevance scores. Additional cited sources are not automatically irrelevant.

The current public API supports only `answered` and `insufficient_evidence`. The five clarification-required cases are therefore excluded from deterministic behavior accuracy rather than counted as either correct or incorrect.

### Opt-in semantic evaluation

Milestone 3.19 added a provider-independent semantic judging contract, OpenAI judge adapter, structured assessment schemas and separate semantic-report orchestration.

Semantic judging assesses required facts, generated claims, evidence support, citation relationships, document scope and abstention/clarification behavior. It validates returned fact/claim indices and citation references against the assessment input. Provider failures, refusals and incomplete output have explicit error handling.

The judge is **not** part of ordinary question-answering requests. It is enabled explicitly for evaluation, requires live mode, and writes a distinct report from deterministic evaluation. Model-assisted judgments are not equivalent to independent human adjudication.

### Running evaluation

The CLI defaults to a safe dry run. Inspect its available options from the repository root:

```powershell
python -m scripts.evaluate_answer_quality --help
python -m scripts.evaluate_answer_quality --chunking-strategy section_aware
```

For a small live run, prepare the expected indexed benchmark corpus, configure an appropriate provider and use a new output path:

```powershell
python -m scripts.evaluate_answer_quality --run-live --chunking-strategy section_aware --limit 3 --output data/evaluation/answer_quality_live_trial.json
```

For optional semantic assessment, supply a separate new report path:

```powershell
python -m scripts.evaluate_answer_quality --run-live --chunking-strategy section_aware --limit 3 --run-semantic-eval --output data/evaluation/answer_quality_live_semantic_trial.json --semantic-output data/evaluation/answer_quality_semantic_trial.json
```

Run evaluation only with synthetic or public data. Live generation and semantic assessment send requests to the configured provider and can incur charges. Existing report paths must not be reused.

The CLI also supports `--case-ids`, `--retrieval-limit`, `--semantic-weight` and `--bm25-weight`. Verify server-side settings and the selected corpus before interpreting configuration comparisons. Recording CLI weights alone does not establish that the public API used those settings.

Additional retrieval and context evaluation entry points are in [scripts/](../scripts/), including `evaluate_retrieval.py`, `evaluate_context_expansion.py`, `evaluate_context_assembly.py`, `evaluate_answer_quality_retrieval_depth.py` and diagnostic scripts for `aq016` and `aq017`.

## Benchmark results

### Historical retrieval findings

On the original five-document, ten-query synthetic benchmark:

- Hybrid retrieval improved aggregate MRR from 0.90 (semantic only) to 0.95 and nDCG@5 from approximately 0.9101 to 0.9551.
- Query instruction prefixes did not improve measured results and remained disabled.
- Optional cross-encoder reranking provided a small nDCG improvement in one experiment, with added latency.
- Character-based chunking was more consistent on first-stage ranking in initial comparisons; section-aware chunking sometimes improved evidence coverage under tighter context budgets.
- Context expansion helped some evidence-ranking measures but could reduce evidence coverage under a strict 1,000-character budget.
- Deduplicated assembly reduced repeated overlap and enforced the context budget.

These are historical observations from a small synthetic benchmark. They are not guarantees for arbitrary corpora or a justification for treating every historical experiment as a current default.

### Preserved full answer-quality baseline — December 18, 2026

Report: [answer_quality_results_section_aware_full30_baseline_v1.json](../data/evaluation/answer_quality_results_section_aware_full30_baseline_v1.json), committed in `4cbfd64`.

The report records 30 live API requests over the five-document section-aware corpus, dataset v1.0. Its experiment metadata records retrieval limit 10, candidate limit 20, semantic/BM25 weights 2.0/0.5, no reranking, adjacent-chunk expansion enabled, context selection disabled and a 12,000-character final context budget.

**Configuration caveat:** those recorded fusion weights differ from the 1.0/1.0 defaults declared by the current retrieval pipeline. The audit verified report metadata and code defaults but did not independently establish how the experimental weights were applied to every live API request. These results are a preserved benchmark, not a claim of exact reproducibility or proof that weighted fusion caused the measured outcomes.

| Metric | Result | Denominator |
|---|---:|---|
| Behavior accuracy | 100% | 25 assessable cases |
| Lexical fact coverage | 25.79% | 19 answerable cases |
| Expected-source precision | 92.98% | 19 answerable cases |
| Expected-source recall | 97.37% | 19 answerable cases |
| Evidence coverage | 94.74% | 19 answerable cases |

#### Category-level results

| Category | Cases | Behavior accuracy | Lexical fact coverage | Source precision | Source recall | Evidence coverage |
|---|---:|---:|---:|---:|---:|---:|
| Direct factual | 8 | 100% | 40.63% | 93.75% | 100% | 100% |
| Multi-part | 6 | 100% | 13.89% | 100% | 100% | 100% |
| Cross-document | 5 | 100% | 16.33% | 83.33% | 90% | 80% |
| Unanswerable | 6 | 100% | — | — | — | — |
| Ambiguous | 5 | N/A | — | — | — | — |
| **Overall** | **30** | **100%** | **25.79%** | **92.98%** | **97.37%** | **94.74%** |

Overall quality metrics are means across the 19 answerable cases. Dashes identify metrics not assessed for that category.

#### End-to-end latency

| Measurement | Result |
|---|---:|
| Requests | 30 |
| Minimum | 2,331.427 ms |
| Median | 3,223.531 ms |
| Mean | 3,691.503 ms |
| Maximum | 13,895.699 ms |

Latency is client-side wall-clock time for `POST /questions/ask`, not retrieval latency alone. Token usage and API cost are null in this report because they are not exposed by the public response schema.

#### Interpretation and remaining quality gaps

- Perfect behavior accuracy refers to 25/25 assessable answer-versus-abstention cases. It does not establish 100% answer correctness.
- Low lexical fact coverage reflects exact normalized phrase matching, which can miss valid paraphrases. It is still reported rather than discarded.
- Cross-document evidence coverage (80%) and source recall (90%) identify a useful target for future retrieval improvements.
- Ambiguous questions expose the absence of a public clarification response status.
- This deterministic report does not independently measure semantic fact coverage, faithfulness or citation relevance. The optional semantic-judge subsystem is implemented separately.
- Results are specific to the synthetic corpus, configured environment and observed provider responses; no statistical generalization or production service-level guarantee is implied.

### Evaluation artifacts

Key reports are preserved in [data/evaluation/](../data/evaluation/):

| Artifact | Purpose |
|---|---|
| `retrieval_dataset.json`, `retrieval_dataset_v2.json` | Retrieval questions and evidence targets |
| `retrieval_results.json`, `retrieval_results_v2.json` | Retrieval strategy results |
| `retrieval_results_reliability_experiment.json` | Repeated retrieval latency and reliability experiment |
| `retrieval_results_section_aware.json` | Section-aware chunking experiment |
| `retrieval_results_chunking_invariant.json` | Source-span-based comparison |
| `retrieval_results_context_expansion.json` | Expansion effects |
| `retrieval_results_context_assembly.json` | Assembly and context-budget effects |
| `answer_quality_dataset_v1.json` | 30-case answer-quality dataset |
| `answer_quality_results_section_aware_full30_baseline_v1.json` | Preserved full deterministic live baseline |
| `answer_quality_results_section_aware_post_cleanup_v1.json` | Earlier post-cleanup evaluation |
| `answer_quality_*aq016_aq017*.json` | Targeted retrieval, prompting and context-selection diagnostic experiments |

Do not overwrite baseline reports when running new experiments. Document the corpus, configuration, model, evaluation method and execution context for new results.

### Read-only evaluation report access

Milestone 3.21.5 introduced a registered-report API ([app/analytics/](../app/analytics/)) that loads, validates and normalizes selected historical evaluation artifacts into public response contracts.

| Metric family | Registered reports |
|---|---:|
| Deterministic answer quality | 5 |
| Chunk ranking | 3 |
| Evidence retrieval | 1 |

The catalog identifies dataset versions, source artifacts, sample counts, coverage and default report selection. Full-dataset and focused-subset reports are labeled separately. The dashboard does not rerun evaluations, expose arbitrary file paths or return raw generated answers and citations from answer-quality artifacts. Missing historical measurements are not represented as zero.
