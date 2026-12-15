from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal

class Settings(BaseSettings):
    groq_api_key: str
    groq_model: str
    
    ollama_model: str | None = None
    ollama_url: str | None = None
    embedding_model: str
    chroma_db_path: str
    collection_name: str
    top_k: int
    
    secret_key: str
    access_token_expire_minutes: int
    algorithm: str
    
    huggingfacehub_api_token: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # Retrieval configuration
    retrieval_mode: Literal["vector", "bm25", "hybrid"] = "vector"
    hybrid_candidate_k: int = 20
    rrf_k: int = 60


settings = Settings()