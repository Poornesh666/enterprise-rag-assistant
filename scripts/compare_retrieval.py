
from time import perf_counter

from app.rag.retriever import retrieve_documents


def main():
    query = "What is our ArgoCD deployment strategy?"
    role = "engineering"

    print(f"Query: {query}")
    print(f"Role: {role}")

    for mode in ["vector", "bm25", "hybrid"]:

        start = perf_counter()

        docs = retrieve_documents(
            query=query,
            role=role,
            mode=mode,
            top_k=5,
        )

        elapsed = (perf_counter() - start) * 1000

        print("\n" + "=" * 60)
        print(f"MODE: {mode.upper()}")
        print(f"Retrieved: {len(docs)}")
        print(f"Latency: {elapsed:.2f} ms")
        print("=" * 60)

        for rank, doc in enumerate(docs, start=1):

            print(f"\nRank: {rank}")
            print(f"ID: {doc.id}")
            print(f"Source: {doc.metadata.get('source')}")
            print(f"Role: {doc.metadata.get('role')}")
            print(f"Content: {doc.page_content[:300]}")

            assert doc.id
            assert doc.metadata.get("role") == role

        assert len(docs) <= 5
        assert len({doc.id for doc in docs}) == len(docs)


if __name__ == "__main__":
    main()
