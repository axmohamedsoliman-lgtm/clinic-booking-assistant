import json
import re

from app.ai import cosine_similarity, embed_texts
from app.db import read_connection

TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)


def search_documents(query: str, limit: int = 5) -> list[dict]:
    terms = list(dict.fromkeys(TOKEN_RE.findall(query.lower())))[:24]
    if not terms:
        return []
    match_query = " OR ".join(f'"{term}"' for term in terms)
    with read_connection() as connection:
        lexical = connection.execute(
            """
            SELECT c.id, c.document_id, d.filename, c.page_number, c.content,
                   bm25(chunks_fts) AS rank
            FROM chunks_fts
            JOIN chunks c ON c.id = CAST(chunks_fts.chunk_id AS INTEGER)
            JOIN documents d ON d.id = c.document_id
            WHERE chunks_fts MATCH ?
            ORDER BY rank
            LIMIT 30
            """,
            (match_query,),
        ).fetchall()
        vectors = connection.execute(
            """
            SELECT c.id, c.document_id, d.filename, c.page_number, c.content, c.embedding
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE c.embedding IS NOT NULL
            """
        ).fetchall()
    ranked: dict[int, tuple[dict, float]] = {}
    for position, row in enumerate(lexical, start=1):
        ranked[row["id"]] = (dict(row), 1 / (60 + position))
    query_vectors = embed_texts([query]) if vectors else None
    if query_vectors:
        similarities = []
        query_vector = query_vectors[0]
        for row in vectors:
            try:
                similarity = cosine_similarity(query_vector, json.loads(row["embedding"]))
            except (TypeError, ValueError):
                continue
            similarities.append((row, similarity))
        similarities.sort(key=lambda item: item[1], reverse=True)
        for position, (row, similarity) in enumerate(similarities[:30], start=1):
            item = dict(row)
            item.pop("embedding", None)
            previous = ranked.get(row["id"])
            ranked[row["id"]] = (item, (previous[1] if previous else 0) + 1 / (60 + position))
    results = []
    for row, score in sorted(ranked.values(), key=lambda item: item[1], reverse=True)[:limit]:
        results.append(
            {
                "id": row["id"],
                "filename": row["filename"],
                "page_number": row["page_number"],
                "content": row["content"],
                "score": score,
            }
        )
    return results
