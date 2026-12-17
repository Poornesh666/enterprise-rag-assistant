from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal

class Settings(BaseSettings):
    groq_api_key: str
    groq_model: str
    
    ollama_model: str | None = None
    ollama_url: str | None = None
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    chroma_db_path: str
    collection_name: str
    top_k: int
    
    secret_key: str
    access_token_expire_minutes: int
    algorithm: str
    
    huggingfacehub_api_token: str | None = None

    # Database & CORS
    database_url: str = "sqlite:///./enterprise_rag.db"
    cors_allowed_origins: list[str] = []

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )
    
    # Retrieval & ONNX inference configuration
    retrieval_mode: Literal["vector", "bm25", "hybrid"] = "vector"
    hybrid_candidate_k: int = 20
    rrf_k: int = 60
    onnx_intra_op_threads: int = 1
    onnx_inter_op_threads: int = 1

    # Concurrency & rate limiting
    max_concurrent_rag_requests: int = 2
    rag_concurrency_timeout_seconds: float = 5.0
    rate_limit_enabled: bool = True
    rate_limit_login_max: int = 10
    rate_limit_login_window_seconds: int = 60
    rate_limit_register_max: int = 5
    rate_limit_register_window_seconds: int = 60
    rate_limit_chat_max: int = 20
    rate_limit_chat_window_seconds: int = 60

    # Web frontend & cookie security
    environment: str = "development"
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_cookie_name: str = "access_token"
    csrf_cookie_name: str = "csrf_token"

    @property
    def use_secure_cookies(self) -> bool:
        """Enable Secure cookies explicitly or in production environments."""
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.environment.strip().lower() == "production"


settings = Settings()