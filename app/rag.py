import json
import logging
from typing import Any, Dict, List

from langchain_openai import OpenAIEmbeddings
from sqlalchemy.sql import text

from .config import settings
from .db import engine

logger = logging.getLogger(__name__)

EMBEDDING_DIM = 1536

SEED_DOCUMENTS = [
    {
        "title": "Login Security Policy",
        "source": "seed://security-policy",
        "text": (
            "If a user account shows repeated failed login attempts, require password reset and "
            "temporary 2FA challenge before allowing new sessions."
        ),
    },
    {
        "title": "Balance Inquiry Policy",
        "source": "seed://balance-policy",
        "text": (
            "Balance data is sensitive. Confirm user identity before sharing balances. For support "
            "channels, mask account identifiers and avoid exposing internal IDs."
        ),
    },
    {
        "title": "Error 503 Troubleshooting",
        "source": "seed://error-503",
        "text": (
            "Error 503 indicates service unavailability. Check API process health endpoint, verify "
            "database connectivity, and inspect rate limiting settings."
        ),
    },
]


def _to_vector_literal(values: List[float]) -> str:
    return "[" + ",".join(f"{value:.8f}" for value in values) + "]"


def _chunk_text(text_value: str, max_chars: int = 700) -> List[str]:
    chunks: List[str] = []
    buffer = []
    current = 0
    for sentence in text_value.split(". "):
        sentence = sentence.strip()
        if not sentence:
            continue
        candidate_len = current + len(sentence) + 2
        if buffer and candidate_len > max_chars:
            chunks.append(". ".join(buffer).strip())
            buffer = [sentence]
            current = len(sentence)
        else:
            buffer.append(sentence)
            current = candidate_len
    if buffer:
        chunks.append(". ".join(buffer).strip())
    return chunks


def _embedding_client() -> OpenAIEmbeddings:
    return OpenAIEmbeddings(model=settings.openai_embedding_model, api_key=settings.openai_api_key)


async def init_rag(seed: bool = True) -> None:
    statements = [
        "CREATE EXTENSION IF NOT EXISTS vector;",
        f"""
        CREATE TABLE IF NOT EXISTS kb_chunks (
            id BIGSERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            chunk_text TEXT NOT NULL,
            metadata JSONB NOT NULL DEFAULT '{{}}',
            embedding VECTOR({EMBEDDING_DIM}) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_kb_chunks_source ON kb_chunks (source);
        """,
        """
        CREATE INDEX IF NOT EXISTS idx_kb_chunks_embedding
        ON kb_chunks USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
        """,
    ]

    async with engine.begin() as conn:
        for sql in statements:
            await conn.execute(text(sql))

    if seed and settings.rag_seed_on_startup:
        await seed_rag_documents()


async def seed_rag_documents(force: bool = False) -> int:
    async with engine.begin() as conn:
        existing_count = (
            await conn.execute(text("SELECT COUNT(*) FROM kb_chunks WHERE source LIKE 'seed://%';"))
        ).scalar_one()
        if existing_count and not force:
            return 0
        if force:
            await conn.execute(text("DELETE FROM kb_chunks WHERE source LIKE 'seed://%';"))

    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY is not set. Skipping RAG seed ingestion.")
        return 0

    embedder = _embedding_client()
    rows: List[Dict[str, Any]] = []
    for doc in SEED_DOCUMENTS:
        for idx, chunk in enumerate(_chunk_text(doc["text"])):
            rows.append(
                {
                    "title": doc["title"],
                    "source": doc["source"],
                    "chunk_text": chunk,
                    "metadata": {"seed": True, "chunk_index": idx},
                }
            )

    vectors = await embedder.aembed_documents([row["chunk_text"] for row in rows])

    insert_sql = text(
        """
        INSERT INTO kb_chunks (title, source, chunk_text, metadata, embedding)
        VALUES (:title, :source, :chunk_text, CAST(:metadata AS JSONB), CAST(:embedding AS vector))
        """
    )
    async with engine.begin() as conn:
        for row, vector in zip(rows, vectors):
            await conn.execute(
                insert_sql,
                {
                    "title": row["title"],
                    "source": row["source"],
                    "chunk_text": row["chunk_text"],
                    "metadata": json.dumps(row["metadata"]),
                    "embedding": _to_vector_literal(vector),
                },
            )

    return len(rows)


async def rag_search(query: str, limit: int | None = None) -> List[Dict[str, Any]]:
    top_k = limit or settings.rag_top_k
    if top_k < 1:
        top_k = settings.rag_top_k

    if settings.openai_api_key:
        embedder = _embedding_client()
        query_vector = await embedder.aembed_query(query)
        search_sql = text(
            """
            SELECT
                title,
                source,
                chunk_text,
                metadata,
                (embedding <=> CAST(:embedding AS vector)) AS distance
            FROM kb_chunks
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :limit
            """
        )
        async with engine.begin() as conn:
            result = await conn.execute(
                search_sql,
                {"embedding": _to_vector_literal(query_vector), "limit": top_k},
            )
            rows = result.fetchall()
        return [
            {
                "title": row[0],
                "source": row[1],
                "content": row[2],
                "metadata": row[3],
                "distance": float(row[4]),
            }
            for row in rows
        ]

    fallback_sql = text(
        """
        SELECT title, source, chunk_text, metadata
        FROM kb_chunks
        WHERE chunk_text ILIKE :query
        ORDER BY id DESC
        LIMIT :limit
        """
    )
    async with engine.begin() as conn:
        result = await conn.execute(fallback_sql, {"query": f"%{query}%", "limit": top_k})
        rows = result.fetchall()
    return [
        {
            "title": row[0],
            "source": row[1],
            "content": row[2],
            "metadata": row[3],
            "distance": None,
        }
        for row in rows
    ]
