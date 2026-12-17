import json
import math
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.rag.retriever import retrieve_documents
from app.rag.bm25_retriever import retrieve_bm25_documents
from app.rag.fusion import reciprocal_rank_fusion
from app.core.config import settings


TOP_K = 5
CANDIDATE_K = settings.hybrid_candidate_k
RRF_K = settings.rrf_k

ROOT_DIR = Path(__file__).resolve().parents[1]
EVALUATION_DIR = ROOT_DIR / "evaluation"
DATASET_PATH = EVALUATION_DIR / "retrieval_questions.json"
RESULTS_PATH = EVALUATION_DIR / "retrieval_results.json"


def vector_search(query, role):
    return retrieve_documents(
        query=query,
        role=role,
        mode="vector",
        top_k=TOP_K,
    )


def bm25_search(query, role):
    return retrieve_documents(
        query=query,
        role=role,
        mode="bm25",
        top_k=TOP_K,
    )


def hybrid_search(query, role):
    return retrieve_documents(
        query=query,
        role=role,
        mode="hybrid",
        top_k=TOP_K,
    )

RETRIEVERS = {
    "vector": vector_search,
    "bm25": bm25_search,
    "hybrid": hybrid_search,
}


def calculate_metrics(retrieved_ids, relevant_ids):
    retrieved_ids = retrieved_ids[:TOP_K]
    relevant_ids = set(relevant_ids)

    if not relevant_ids:
        raise ValueError("Ground truth cannot be empty.")

    relevant_retrieved = (
        set(retrieved_ids) & relevant_ids
    )

    precision = len(relevant_retrieved) / TOP_K
    recall = len(relevant_retrieved) / len(relevant_ids)

    reciprocal_rank = 0.0

    for rank, doc_id in enumerate(
        retrieved_ids, start=1
    ):
        if doc_id in relevant_ids:
            reciprocal_rank = 1.0 / rank
            break

    return {
        "precision": precision,
        "recall": recall,
        "reciprocal_rank": reciprocal_rank,
        "hit": int(bool(relevant_retrieved)),
    }


def is_authorized(document, role):
    metadata = document.metadata
    role = role.strip().lower()

    if role == "c-levelexecutives":
        return True

    if role == "employee":
        return metadata.get("category") == "general"

    return metadata.get("role") == role


def evaluate_question(question, method, retriever):
    query = question["question"]
    role = question["role"]

    start = perf_counter()
    documents = retriever(query, role)
    latency_ms = (perf_counter() - start) * 1000

    retrieved_ids = [doc.id for doc in documents]

    if any(not doc_id for doc_id in retrieved_ids):
        raise ValueError(
            f"Missing document ID: {question['id']}"
        )

    if len(set(retrieved_ids)) != len(retrieved_ids):
        raise ValueError(
            f"Duplicate document IDs: {question['id']}"
        )

    metrics = calculate_metrics(
        retrieved_ids,
        question["relevant_ids"],
    )

    violations = sum(
        not is_authorized(doc, role)
        for doc in documents
    )

    return {
        "question_id": question["id"],
        "query_type": question["query_type"],
        "role": role,
        "method": method,
        "retrieved_ids": retrieved_ids,
        "relevant_ids": question["relevant_ids"],
        **metrics,
        "latency_ms": latency_ms,
        "access_violations": violations,
    }


def percentile(values, p):
    ordered = sorted(values)
    index = math.ceil(len(ordered) * p / 100) - 1
    return ordered[max(0, index)]


def summarize(results):
    latencies = [
        result["latency_ms"]
        for result in results
    ]

    return {
        "questions": len(results),
        "precision_at_5": mean(
            r["precision"] for r in results
        ),
        "recall_at_5": mean(
            r["recall"] for r in results
        ),
        "mrr_at_5": mean(
            r["reciprocal_rank"] for r in results
        ),
        "hit_rate_at_5": mean(
            r["hit"] for r in results
        ),
        "mean_latency_ms": mean(latencies),
        "p95_latency_ms": percentile(latencies, 95),
        "access_violations": sum(
            r["access_violations"] for r in results
        ),
    }


def main():
    with DATASET_PATH.open(encoding="utf-8") as file:
        questions = json.load(file)

    if not questions:
        raise ValueError("Evaluation dataset is empty.")

    print(f"Loaded {len(questions)} questions.")
    print(f"Top K: {TOP_K}")
    print(f"Hybrid candidate K: {CANDIDATE_K}")

    # Warm up each retriever before measuring latency.
    print("\nWarming up retrievers...")

    for retriever in RETRIEVERS.values():
        retriever(
            "company policies",
            "employee",
        )

    results = {
        method: []
        for method in RETRIEVERS
    }

    # Rotate execution order to reduce order-related bias.
    methods = list(RETRIEVERS.items())

    for index, question in enumerate(questions):
        offset = index % len(methods)
        ordered_methods = (
            methods[offset:] + methods[:offset]
        )

        print(
            f"\n[{index + 1}/{len(questions)}] "
            f"{question['question']}"
        )

        for method, retriever in ordered_methods:
            result = evaluate_question(
                question, method, retriever
            )

            results[method].append(result)

            print(
                f"  {method:<8} "
                f"Hit: {result['hit']} | "
                f"RR: {result['reciprocal_rank']:.3f} | "
                f"Latency: {result['latency_ms']:.2f} ms"
            )

    summary = {
        method: summarize(method_results)
        for method, method_results in results.items()
    }

    by_query_type = {}

    for method, method_results in results.items():
        by_query_type[method] = {}

        for query_type in ["keyword", "semantic", "mixed"]:
            subset = [
                r for r in method_results
                if r["query_type"] == query_type
            ]

            if subset:
                by_query_type[method][query_type] = (
                    summarize(subset)
                )

    output = {
        "configuration": {
            "top_k": TOP_K,
            "candidate_k": CANDIDATE_K,
            "rrf_k": RRF_K,
            "total_questions": len(questions),
        },
        "summary": summary,
        "by_query_type": by_query_type,
        "detailed_results": results,
    }

    with RESULTS_PATH.open(
        "w", encoding="utf-8"
    ) as file:
        json.dump(output, file, indent=2)

    print("\n" + "=" * 60)
    print("RETRIEVAL BENCHMARK RESULTS")
    print("=" * 60)

    for method, metrics in summary.items():
        print(f"\n{method.upper()}")

        for metric, value in metrics.items():
            if isinstance(value, float):
                print(f"  {metric}: {value:.4f}")
            else:
                print(f"  {metric}: {value}")

    print(f"\nResults saved to: {RESULTS_PATH}")


if __name__ == "__main__":
    main()