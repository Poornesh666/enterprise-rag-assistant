
import json
from pathlib import Path
from collections import Counter

from app.rag.vectorstore import get_vectordb


def main():
    vectordb = get_vectordb()
    data = vectordb.get(
        include=["documents", "metadatas"]
    )

    corpus = []

    for doc_id, text, metadata in zip(
        data["ids"],
        data["documents"],
        data["metadatas"],
        strict=True,
    ):
        corpus.append({
            "id": doc_id,
            "content": text,
            "metadata": metadata or {},
        })

    corpus.sort(
        key=lambda doc: (
            doc["metadata"].get("role", ""),
            doc["metadata"].get("source", ""),
            doc["id"],
        )
    )

    output_dir = Path("evaluation")
    output_dir.mkdir(exist_ok=True)

    output_file = output_dir / "corpus.json"

    output_file.write_text(
        json.dumps(
            corpus,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    print(f"Total chunks: {len(corpus)}")

    roles = Counter(
        doc["metadata"].get("role", "unknown")
        for doc in corpus
    )

    print("\nChunks by role:")

    for role, count in sorted(roles.items()):
        print(f"{role}: {count}")

    print(f"\nCorpus exported to: {output_file}")


if __name__ == "__main__":
    main()
