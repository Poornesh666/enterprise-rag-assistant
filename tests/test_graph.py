import app.rag.graph as graph_module
from langchain_core.documents import Document


def create_initial_state():
    return {
        "question": "What is the engineering policy?",
        "role": "engineering",
        "documents": [],
        "answer": "",
    }


def test_graph_generates_answer_when_documents_are_found(monkeypatch):

    fake_documents = [
        Document(
            page_content="Engineering employees must follow security policies."
        )
    ]

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: fake_documents,
    )

    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: "Follow the engineering security policies.",
    )

    graph = graph_module.build_rag_graph()

    result = graph.invoke(create_initial_state())

    assert len(result["documents"]) == 1
    assert result["answer"] == "Follow the engineering security policies."


def test_graph_skips_llm_when_no_documents_are_found(monkeypatch):

    llm_calls = []

    monkeypatch.setattr(
        graph_module,
        "retrieve_documents",
        lambda query, role: [],
    )

    monkeypatch.setattr(
        graph_module,
        "generate_response",
        lambda prompt: llm_calls.append(prompt),
    )

    graph = graph_module.build_rag_graph()

    result = graph.invoke(create_initial_state())

    assert result["documents"] == []
    assert result["answer"] == ""
    assert len(llm_calls) == 0