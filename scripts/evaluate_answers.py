import json
from pathlib import Path
from time import perf_counter
from statistics import mean

from app.core.config import settings
from app.rag.graph import build_rag_graph


ROOT_DIR = Path(__file__).resolve().parents[1]
EVALUATION_DIR = ROOT_DIR / "evaluation"

DATASET_PATH = EVALUATION_DIR / "retrieval_questions.json"
RESULTS_PATH = EVALUATION_DIR / "answer_results.json"


def main():
    if settings.retrieval_mode != "hybrid":
        raise RuntimeError(
            "Set RETRIEVAL_MODE=hybrid before evaluation."
        )

    with DATASET_PATH.open(encoding="utf-8") as file:
        questions = json.load(file)

    graph = build_rag_graph()

    results = []
    errors = []

    print(f"Questions: {len(questions)}")
    print(f"Retrieval mode: {settings.retrieval_mode}")
    print(f"LLM: {settings.groq_model}")

    for index, question in enumerate(questions, start=1):

        print(
            f"\n[{index}/{len(questions)}] "
            f"{question['question']}"
        )

        try:
            start = perf_counter()

            result = graph.invoke({
                "question": question["question"],
                "role": question["role"],
                "documents": [],
                "answer": "",
            })

            latency_ms = (
                perf_counter() - start
            ) * 1000

            documents = result["documents"]

            retrieved_context = [
                {
                    "id": doc.id,
                    "source": doc.metadata.get("source"),
                    "role": doc.metadata.get("role"),
                    "content": doc.page_content,
                }
                for doc in documents
            ]

            results.append({
                "question_id": question["id"],
                "question": question["question"],
                "role": question["role"],
                "query_type": question["query_type"],
                "relevant_ids": question["relevant_ids"],
                "answer": result["answer"],
                "retrieved_context": retrieved_context,
                "latency_ms": latency_ms,
                "scores": {
                    "correctness": None,
                    "faithfulness": None,
                    "relevance": None,
                },
            })

            print(f"Answer: {result['answer']}")
            print(f"Latency: {latency_ms:.2f} ms")

        except Exception as exc:
            errors.append({
                "question_id": question["id"],
                "error_type": type(exc).__name__,
            })

            print(f"Failed: {type(exc).__name__}")

        finally:
            # Save progress after every question.
            output = {
                "configuration": {
                    "retrieval_mode": settings.retrieval_mode,
                    "candidate_k": settings.hybrid_candidate_k,
                    "rrf_k": settings.rrf_k,
                    "top_k": settings.top_k,
                    "llm_model": settings.groq_model,
                },
                "summary": {
                    "total_questions": len(questions),
                    "successful_executions": len(results),
                    "failed_executions": len(errors),
                    "mean_latency_ms": mean(
                        r["latency_ms"] for r in results
                    ) if results else None,
                },
                "results": results,
                "errors": errors,
            }

            RESULTS_PATH.write_text(
                json.dumps(output, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

    print("\n" + "=" * 60)
    print("ANSWER EVALUATION COMPLETED")
    print("=" * 60)

    print(f"Successful executions: {len(results)}")
    print(f"Failed executions: {len(errors)}")
    print(f"Results saved to: {RESULTS_PATH}")


if __name__ == "__main__":
    main()