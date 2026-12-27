import json
import math
import sqlite3
from pathlib import Path

from pydantic import BaseModel

from src.contracts.clause import Clause, ClauseRegistry
from src.contracts.enums import DocType
from src.knowledge.embed import CloudEmbedderChain, Embedder


class SearchHit(BaseModel):
    clause_id: str
    document_id: str
    doc_type: DocType
    text: str
    score: float
    cosine_score: float | None = None
    embedding_backend: str = ""
    clause: Clause


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


class HybridIndex:
    """Single SQLite store combining FTS5 keyword search and vector similarity via RRF."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        embedder: Embedder | None = None,
        *,
        rebuild: bool = False,
    ) -> None:
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._embedder = embedder or CloudEmbedderChain()
        self.embedding_backend = self._embedder.backend_id
        self._use_pgvector = False
        self.last_search_backend = "sqlite"
        self._query_vec_cache: dict[str, list[float]] = {}
        self._init_schema(rebuild=rebuild)

    def _init_schema(self, *, rebuild: bool = False) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS kb_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS kb_clauses (
                clause_id TEXT PRIMARY KEY,
                document_id TEXT NOT NULL,
                doc_type TEXT NOT NULL,
                text TEXT NOT NULL,
                clause_json TEXT NOT NULL,
                embedding_json TEXT NOT NULL
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(
                clause_id UNINDEXED,
                doc_type UNINDEXED,
                text
            );
            """
        )
        row = cur.execute("SELECT value FROM kb_meta WHERE key = 'embedding_backend'").fetchone()
        if row is not None and row[0] != self.embedding_backend:
            if not rebuild:
                raise ValueError(
                    f"Embedding backend mismatch: index stores '{row[0]}', "
                    f"but current embedder is '{self.embedding_backend}'. "
                    "Pass rebuild=True or use a fresh index to avoid mixing vectors."
                )
            cur.execute("DELETE FROM kb_clauses")
            cur.execute("DELETE FROM kb_fts")
        cur.execute(
            "INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('embedding_backend', ?)",
            (self.embedding_backend,),
        )
        self._conn.commit()

    def add(self, registry: ClauseRegistry, kind: DocType) -> None:
        if not registry.clauses:
            return
        texts = [c.text for c in registry.clauses]
        embeddings = self._embedder.encode(texts)
        # Always record the ACTUAL backend/alias used after encode() (in case of fallback).
        self.embedding_backend = self._embedder.backend_id
        cur = self._conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('embedding_backend', ?)",
            (self.embedding_backend,),
        )
        for clause, vec in zip(registry.clauses, embeddings, strict=True):
            cur.execute(
                """
                INSERT OR REPLACE INTO kb_clauses
                (clause_id, document_id, doc_type, text, clause_json, embedding_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    clause.clause_id,
                    clause.document_id,
                    kind.value,
                    clause.text,
                    clause.model_dump_json(),
                    json.dumps(vec),
                ),
            )
            cur.execute("DELETE FROM kb_fts WHERE clause_id = ?", (clause.clause_id,))
            cur.execute(
                "INSERT INTO kb_fts (clause_id, doc_type, text) VALUES (?, ?, ?)",
                (clause.clause_id, kind.value, clause.text),
            )
        self._conn.commit()
        # Write-through to Postgres pgvector when DATABASE_URL is Postgres (Phase 6g).
        try:
            import hashlib

            from src.db.stores.factory import get_stores

            stores = get_stores()
            if stores.backend == "postgres":
                alias = (
                    self.embedding_backend.split(":")[1]
                    if ":" in self.embedding_backend
                    else self.embedding_backend
                )
                for clause, vec in zip(registry.clauses, embeddings, strict=True):
                    th = hashlib.sha256(clause.text.encode("utf-8")).hexdigest()
                    stores.embeddings.upsert(kind.value, clause.clause_id, th, vec, alias)
        except Exception:
            pass

    def hydrate_from_registry(
        self,
        registry: ClauseRegistry,
        kind: DocType,
        *,
        embedding_backend: str,
    ) -> None:
        """Load clause metadata + FTS in memory; serve vectors from pgvector."""
        self.embedding_backend = embedding_backend
        self._use_pgvector = True
        cur = self._conn.cursor()
        cur.execute("DELETE FROM kb_clauses")
        cur.execute("DELETE FROM kb_fts")
        cur.execute(
            "INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('embedding_backend', ?)",
            (self.embedding_backend,),
        )
        for clause in registry.clauses:
            cur.execute(
                """
                INSERT OR REPLACE INTO kb_clauses
                (clause_id, document_id, doc_type, text, clause_json, embedding_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    clause.clause_id,
                    clause.document_id,
                    kind.value,
                    clause.text,
                    clause.model_dump_json(),
                    "[]",
                ),
            )
            cur.execute(
                "INSERT INTO kb_fts (clause_id, doc_type, text) VALUES (?, ?, ?)",
                (clause.clause_id, kind.value, clause.text),
            )
        self._conn.commit()

    def prefetch_queries(self, queries: list[str]) -> None:
        """Batch-encode queries once and cache vectors in memory for subsequent search() calls."""
        missing = list(dict.fromkeys(q for q in queries if q and q not in self._query_vec_cache))
        if not missing:
            return
        vecs = self._embedder.encode(missing)
        for q, vec in zip(missing, vecs, strict=True):
            self._query_vec_cache[q] = vec

    def search(
        self,
        query: str,
        k: int = 10,
        kind: DocType | None = None,
    ) -> list[SearchHit]:
        cur = self._conn.cursor()
        # 1. Keyword (FTS5 BM25) ranking — quote tokens so words like AND/OR/NOT/NEAR
        # never trigger FTS5 syntax errors.
        tokens = [
            t
            for t in query.replace('"', " ").split()
            if t.isalnum() and t.upper() not in ("AND", "OR", "NOT", "NEAR")
        ]
        fts_ranks: dict[str, int] = {}
        if tokens:
            fts_q = " OR ".join(f'"{t}"' for t in tokens)
            if kind is not None:
                rows = cur.execute(
                    "SELECT clause_id FROM kb_fts WHERE kb_fts MATCH ? AND doc_type = ? "
                    "ORDER BY bm25(kb_fts) LIMIT ?",
                    (fts_q, kind.value, k * 3),
                ).fetchall()
            else:
                rows = cur.execute(
                    "SELECT clause_id FROM kb_fts WHERE kb_fts MATCH ? "
                    "ORDER BY bm25(kb_fts) LIMIT ?",
                    (fts_q, k * 3),
                ).fetchall()
            for rank, (cid,) in enumerate(rows, start=1):
                fts_ranks[cid] = rank

        # 2. Vector similarity ranking (pgvector HNSW when hydrated on Postgres, else SQLite)
        q_vec = self._query_vec_cache.get(query)
        if q_vec is None:
            q_vec = self._embedder.encode([query])[0]
            self._query_vec_cache[query] = q_vec
        if kind is not None:
            all_rows = cur.execute(
                "SELECT clause_id, document_id, doc_type, text, clause_json, embedding_json "
                "FROM kb_clauses WHERE doc_type = ?",
                (kind.value,),
            ).fetchall()
        else:
            all_rows = cur.execute(
                "SELECT clause_id, document_id, doc_type, text, clause_json, embedding_json "
                "FROM kb_clauses"
            ).fetchall()

        vec_scored: list[tuple[str, float]] = []
        vec_sim_map: dict[str, float] = {}
        row_map: dict[str, tuple[str, str, str, str, str]] = {}
        for cid, doc_id, dt, text, c_json, e_json in all_rows:
            row_map[cid] = (doc_id, dt, text, c_json, e_json)

        used_pgvector = False
        if self._use_pgvector:
            from src.db.stores.factory import get_stores

            stores = get_stores()
            if stores.backend == "postgres":
                alias = (
                    self.embedding_backend.split(":")[1]
                    if ":" in self.embedding_backend
                    else self.embedding_backend
                )
                pg_hits = stores.embeddings.search_cosine(
                    q_vec,
                    model_alias=alias,
                    source_type=kind.value if kind is not None else None,
                    top_k=max(len(row_map), k * 3),
                )
                for h in pg_hits:
                    cid = h["source_id"]
                    if cid in row_map:
                        sim = float(h["score"])
                        vec_scored.append((cid, sim))
                        vec_sim_map[cid] = round(sim, 6)
                used_pgvector = True
                self.last_search_backend = "pgvector"

        if not used_pgvector:
            self.last_search_backend = "sqlite"
            for cid, (_doc_id, _dt, _text, _c_json, e_json) in row_map.items():
                vec = json.loads(e_json)
                if not vec:
                    continue
                sim = _cosine(q_vec, vec)
                vec_scored.append((cid, sim))
                vec_sim_map[cid] = round(float(sim), 6)

        vec_scored.sort(key=lambda x: x[1], reverse=True)
        vec_ranks = {cid: rank for rank, (cid, _) in enumerate(vec_scored, start=1)}

        # 3. Reciprocal Rank Fusion (RRF)
        rrf_k = 60.0
        fused: list[tuple[str, float]] = []
        for cid in row_map:
            score = 0.0
            if cid in fts_ranks:
                score += 1.0 / (rrf_k + fts_ranks[cid])
            if cid in vec_ranks:
                score += 1.0 / (rrf_k + vec_ranks[cid])
            fused.append((cid, score))
        fused.sort(key=lambda x: x[1], reverse=True)

        hits: list[SearchHit] = []
        for cid, score in fused[:k]:
            doc_id, dt, text, c_json, _ = row_map[cid]
            hits.append(
                SearchHit(
                    clause_id=cid,
                    document_id=doc_id,
                    doc_type=DocType(dt),
                    text=text,
                    score=round(score, 6),
                    cosine_score=vec_sim_map.get(cid),
                    embedding_backend=self.embedding_backend,
                    clause=Clause.model_validate_json(c_json),
                )
            )
        return hits

    def ensure_vector_space(
        self,
        *,
        probe_cosine_min: float = 0.99,
        rebuild: bool = False,
    ) -> float:
        """Verify stored vectors match the live embedder's vector space via self-cosine.

        Re-encodes all rows if mismatch is detected and ``rebuild=True``; otherwise raises
        ``ValueError`` so mismatched vectors are never silently queried.
        """
        cur = self._conn.cursor()
        sample = cur.execute(
            "SELECT clause_id, text, embedding_json FROM kb_clauses ORDER BY length(text) DESC LIMIT 1"
        ).fetchone()
        if sample is None:
            return 1.0
        _cid, text, e_json = sample
        stored = json.loads(e_json)
        fresh = self._embedder.encode([text])[0]
        sim = _cosine(stored, fresh)
        if sim >= probe_cosine_min and self.embedding_backend == self._embedder.backend_id:
            return float(sim)
        if not rebuild:
            raise ValueError(
                f"Embedding vector-space mismatch: self-cosine={sim:.4f} "
                f"< {probe_cosine_min:.2f} "
                f"(stored={self.embedding_backend}, live={self._embedder.backend_id}). "
                "Rebuild the index before querying."
            )
        rows = cur.execute("SELECT clause_id, text FROM kb_clauses").fetchall()
        new_vecs = self._embedder.encode([r[1] for r in rows])
        self.embedding_backend = self._embedder.backend_id
        for (cid, _txt), vec in zip(rows, new_vecs, strict=True):
            cur.execute(
                "UPDATE kb_clauses SET embedding_json = ? WHERE clause_id = ?",
                (json.dumps(vec), cid),
            )
        cur.execute(
            "INSERT OR REPLACE INTO kb_meta (key, value) VALUES ('embedding_backend', ?)",
            (self.embedding_backend,),
        )
        self._conn.commit()
        return 1.0

    def close(self) -> None:
        self._conn.close()
