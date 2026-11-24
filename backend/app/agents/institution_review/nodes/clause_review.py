"""单组知识库/标准审核与完整性聚合；任务调度归 LangGraph 子图。"""

import asyncio
import json
from collections import Counter
from collections.abc import Awaitable, Callable

from langchain_core.language_models.chat_models import BaseChatModel

from app.agents.institution_review.graph.state import (
    ChunkReviewOutput,
    ChunkReviewState,
    ChunkWorkerState,
)
from app.agents.institution_review.nodes._llm import invoke_structured
from app.agents.institution_review.prompts import (
    REFERENCE_INPUT_FORMAT,
    REVIEW_INPUT_FORMATS,
    REVIEW_PROMPTS,
)
from app.agents.institution_review.schemas import (
    ChunkReviewResult,
    Clause,
    ClauseReview,
    ClauseReviewFinding,
    ClauseReviewOutput,
    ReviewChunk,
    StandardReviewOutput,
)
from app.core.errors import AppError
from app.core.observability import NullObserver, Observation, Observer
from app.infrastructure.ragflow.client import RagFlowClient
from app.schemas.review import ReviewReference


def create_knowledge_chunk_worker(
    model: BaseChatModel,
    rag_client: RagFlowClient | None,
    *,
    semaphore: asyncio.Semaphore,
    observer: Observer | None = None,
) -> Callable[[ChunkWorkerState], Awaitable[dict[str, list[ChunkReviewResult]]]]:
    """审核一个知识库执行组，额度在图实例的所有调用间共享。"""
    observer = observer or NullObserver()

    async def review_knowledge_chunk(state: ChunkWorkerState) -> dict[str, list[ChunkReviewResult]]:
        chunk = state["chunk"]
        with observer.scope(
            "review.chunk",
            attributes={"sequence": [c.sequence for c in chunk.clauses]},
        ) as observation:
            discarded: Counter[str] = Counter()
            async with semaphore:
                reviews = [
                    await _review_knowledge_clause(model, rag_client, clause, state, discarded)
                    for clause in chunk.clauses
                ]
            _record_findings(observation, reviews, discarded)
        return {
            "chunk_results": [ChunkReviewResult(chunk_sequence=chunk.sequence, reviews=reviews)]
        }

    return review_knowledge_chunk


def create_standard_chunk_worker(
    model: BaseChatModel,
    *,
    semaphore: asyncio.Semaphore,
    observer: Observer | None = None,
) -> Callable[[ChunkWorkerState], Awaitable[dict[str, list[ChunkReviewResult]]]]:
    """审核一个标准对比执行组，不访问知识库。"""
    observer = observer or NullObserver()

    async def review_standard_chunk(state: ChunkWorkerState) -> dict[str, list[ChunkReviewResult]]:
        chunk = state["chunk"]
        with observer.scope(
            "review.chunk",
            attributes={"sequence": [c.sequence for c in chunk.clauses]},
        ) as observation:
            discarded: Counter[str] = Counter()
            async with semaphore:
                reviews = await _review_standard_chunk(model, chunk, state, discarded)
            _record_findings(observation, reviews, discarded)
        return {
            "chunk_results": [ChunkReviewResult(chunk_sequence=chunk.sequence, reviews=reviews)]
        }

    return review_standard_chunk


def _record_findings(
    observation: Observation, reviews: list[ClauseReview], discarded: Counter[str],
) -> None:
    retained = sum(len(review.findings) for review in reviews)
    dropped = discarded.total()
    observation.update(attributes={
        "findings_received": retained + dropped,
        "findings_retained": retained,
        "findings_discarded": dropped,
        **{f"findings_discarded_{reason}": count for reason, count in discarded.items()},
    })


def chunks_match_clauses(clauses: list[Clause], chunks: list[ReviewChunk]) -> bool:
    """校验执行组完整覆盖原条款且保持唯一定位和原始顺序。"""
    return (
        bool(clauses)
        and bool(chunks)
        and len({c.sequence for c in clauses}) == len(clauses)
        and len({c.sequence for c in chunks}) == len(chunks)
        and [c for chunk in sorted(chunks, key=lambda c: c.sequence) for c in chunk.clauses]
        == clauses
    )


def collect_chunk_reviews(state: ChunkReviewState) -> ChunkReviewOutput:
    """校验每组每条恰好一次，独立于并行完成顺序汇总。"""
    error = AppError("AGENT_OUTPUT_INVALID", "条款审核结果不完整", 502)
    clauses = state.get("clauses", [])
    chunks = state.get("chunks", [])
    results = state.get("chunk_results", [])
    if not chunks_match_clauses(clauses, chunks):
        raise error
    expected = {chunk.sequence: chunk for chunk in chunks}
    if len(results) != len(expected) or {result.chunk_sequence for result in results} != set(
        expected
    ):
        raise error
    reviews: list[ClauseReview] = []
    for result in sorted(results, key=lambda r: r.chunk_sequence):
        group = sorted(result.reviews, key=lambda r: r.clause.sequence)
        if [review.clause for review in group] != expected[result.chunk_sequence].clauses:
            raise error
        reviews.extend(group)
    if [review.clause for review in reviews] != clauses:
        raise error
    return {
        "clause_reviews": reviews,
        "references": [reference for review in reviews for reference in review.references],
    }


async def _review_knowledge_clause(
    model: BaseChatModel,
    rag_client: RagFlowClient | None,
    clause: Clause,
    state: ChunkWorkerState,
    discarded: Counter[str],
) -> ClauseReview:
    if rag_client is None:
        raise AppError("RAGFLOW_NOT_CONFIGURED", "RAGFlow 配置不完整", 503)
    query = f"{state['title']}\n{clause.content}"
    chunks = await rag_client.retrieve(query, top_k=8)
    references = [
        ReviewReference(
            content=chunk.content[:3000],
            document_name=chunk.document_name,
            document_id=chunk.document_id,
            chunk_id=chunk.chunk_id,
            url=chunk.url,
            similarity=chunk.similarity,
        )
        for chunk in chunks
    ]

    if not references:
        return ClauseReview(clause=clause, references=[])

    reference_text = "\n\n".join(
        REFERENCE_INPUT_FORMAT.format(
            index=index,
            document_name=reference.document_name or "未命名文档",
            content=reference.content,
        )
        for index, reference in enumerate(references, start=1)
    )
    output = await invoke_structured(
        model,
        ClauseReviewOutput,
        REVIEW_PROMPTS["knowledge-base-clause"],
        REVIEW_INPUT_FORMATS["knowledge-base-clause"].format(
            title=state["title"], clause_content=clause.content, references=reference_text,
        ),
    )

    valid_findings = []
    for finding in output.findings:
        if not finding.description.strip():
            discarded["empty_description"] += 1
        elif not finding.reference_indexes:
            discarded["missing_reference"] += 1
        elif any(index < 1 or index > len(references) for index in finding.reference_indexes):
            discarded["reference_out_of_range"] += 1
        else:
            valid_findings.append(finding)
    return ClauseReview(
        clause=clause,
        findings=valid_findings,
        references=references,
    )


async def _review_standard_chunk(
    model: BaseChatModel,
    chunk: ReviewChunk,
    state: ChunkWorkerState,
    discarded: Counter[str],
) -> list[ClauseReview]:
    standard = state.get("standard_content") or ""
    if not standard.strip() or not (state.get("standard_name") or "").strip():
        raise AppError("INVALID_AGENT_INPUT", "标准文档模式缺少标准名称或正文", 422)
    output = await invoke_structured(
        model,
        StandardReviewOutput,
        REVIEW_PROMPTS["standard-clause"],
        REVIEW_INPUT_FORMATS["standard-clause"].format(
            title=state["title"],
            standard_name=state["standard_name"],
            standard_content=standard,
            clauses=json.dumps(
                [clause.model_dump() for clause in chunk.clauses], ensure_ascii=False,
            ),
        ),
    )
    reviews = {c.sequence: ClauseReview(clause=c) for c in chunk.clauses}
    normalized_standard = " ".join(standard.split())
    for finding in output.findings:
        review = reviews.get(finding.clause_sequence)
        excerpt = " ".join(finding.standard_excerpt.split())
        if review is None:
            discarded["unknown_clause"] += 1
            continue
        if not finding.description.strip():
            discarded["empty_description"] += 1
            continue
        if not excerpt:
            discarded["empty_excerpt"] += 1
            continue
        if excerpt not in normalized_standard:
            discarded["excerpt_not_in_standard"] += 1
            continue
        review.references.append(
            ReviewReference(
                content=finding.standard_excerpt.strip(),
                document_name=state["standard_name"],
            )
        )
        review.findings.append(
            ClauseReviewFinding(
                category=finding.category,
                severity=finding.severity,
                description=finding.description.strip(),
                reference_indexes=[len(review.references)],
            )
        )
    return list(reviews.values())
