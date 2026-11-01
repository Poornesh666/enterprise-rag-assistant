from typing import TypedDict
from langchain_core.documents import Document
    
from langgraph.graph import StateGraph, START, END
    
from app.rag.retriever import retrieve_documents
from app.rag.pipeline import build_prompt
from app.rag.llm import generate_response

class RAGState(TypedDict):
    question: str
    role: str
    documents: list[Document]
    answer: str

def retrieve_node(state: RAGState) -> dict:
    """
    Retrieve documents based on the user's question and role.
    """

    documents = retrieve_documents(
        query=state["question"],
        role=state["role"],
    )

    return {
        "documents": documents
    }
    
    
def generate_node(state: RAGState) -> dict:
    """
    Generate an answer using the retrieved documents.
    """

    context = "\n\n".join(
        doc.page_content for doc in state["documents"]
    )

    prompt = build_prompt(
        context=context,
        role=state["role"],
        question=state["question"],
    )

    answer = generate_response(prompt)

    return {
        "answer": answer
    }
    

def route_after_retrieval(state: RAGState) -> str:
    """
    Decide whether to generate an answer or stop.
    """

    if state["documents"]:
        return "generate"

    return "no_documents"


def no_documents_node(state: RAGState) -> dict:
    """
    Handle queries for which no documents were retrieved.
    """

    return {
        "answer": ""
    }
    

def build_rag_graph():
    """
    Build and compile the Enterprise RAG workflow.
    """

    workflow = StateGraph(RAGState)

    # Nodes
    workflow.add_node("retrieve", retrieve_node)
    workflow.add_node("generate", generate_node)
    workflow.add_node("no_documents", no_documents_node)

    # Entry point
    workflow.add_edge(START, "retrieve")

    # Conditional routing after retrieval
    workflow.add_conditional_edges(
        "retrieve",
        route_after_retrieval,
        {
            "generate": "generate",
            "no_documents": "no_documents",
        },
    )

    # Connect both branches to END
    workflow.add_edge("generate", END)
    workflow.add_edge("no_documents", END)

    return workflow.compile()

