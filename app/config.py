from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration pulled from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Database
    postgres_user: str = "postgres"
    postgres_password: str = "postgres"
    postgres_db: str = "mcp_demo"
    postgres_host: str = "db"
    postgres_port: int = 5432

    # MCP
    mcp_host: str = "0.0.0.0"
    mcp_port: int = 9000
    mcp_transport: str = "sse"

    # OpenAI (or compatible) LLM
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"

    # RAG
    rag_top_k: int = 4
    rag_seed_on_startup: bool = True

    # FastAPI
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_debug: bool = True

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
