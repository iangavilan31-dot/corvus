"""
CORVUS Vector Memory — ChromaDB-backed semantic search over all past observations.
Lets CORVUS answer: "What was I working on Tuesday?" from stored embeddings.

Uses Ollama embeddings locally (nomic-embed-text).
Falls back to ChromaDB's default sentence-transformer if Ollama unavailable.
"""
import asyncio
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import settings


class VectorMemory:
    def __init__(self):
        self._client = None
        self._collection = None
        self._ready = False
        self._search_cache: dict[str, tuple[str, float]] = {}  # query -> (result, ts)
        self._CACHE_TTL = 30.0  # seconds

    def _init(self):
        if self._ready:
            return
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            db_path = str(Path(settings.chroma_path).expanduser().resolve())
            Path(db_path).mkdir(parents=True, exist_ok=True)

            self._client = chromadb.PersistentClient(
                path=db_path,
                settings=ChromaSettings(anonymized_telemetry=False),
            )

            embedding_fn = self._get_embedding_fn()
            self._collection = self._client.get_or_create_collection(
                name="corvus_memory",
                embedding_function=embedding_fn,
                metadata={"hnsw:space": "cosine"},
            )
            self._ready = True
            print(f"[CORVUS Memory] ChromaDB online — {self._collection.count()} entries")
        except ImportError:
            print("[CORVUS Memory] chromadb not installed — vector memory disabled")
            print("                Install: pip install chromadb")
        except Exception as e:
            print(f"[CORVUS Memory] Init error: {e}")

    def _get_embedding_fn(self):
        """Try Ollama embeddings first, fall back to default sentence-transformer."""
        try:
            import httpx
            r = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=2.0)
            if r.status_code == 200:
                from chromadb.utils import embedding_functions
                fn = embedding_functions.OllamaEmbeddingFunction(
                    url=f"{settings.ollama_base_url}/api/embeddings",
                    model_name="nomic-embed-text",
                )
                print("[CORVUS Memory] Using Ollama embeddings (nomic-embed-text)")
                return fn
        except Exception:
            pass

        from chromadb.utils import embedding_functions
        print("[CORVUS Memory] Using local sentence-transformer embeddings")
        return embedding_functions.DefaultEmbeddingFunction()

    def _make_id(self, content: str, timestamp: str) -> str:
        h = hashlib.md5(f"{timestamp}{content}".encode()).hexdigest()
        return h[:16]

    async def store(
        self,
        content: str,
        entry_type: str,
        metadata: Optional[dict] = None,
    ):
        """Store a memory entry with metadata for later retrieval."""
        if not self._ready:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._init)
        if not self._ready:
            return

        ts = datetime.now().isoformat()
        doc_id = self._make_id(content, ts)
        meta = {
            "type": entry_type,
            "timestamp": ts,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "day": datetime.now().strftime("%A"),
            **(metadata or {}),
        }
        # ChromaDB metadata values must be str/int/float/bool
        meta = {k: str(v) if not isinstance(v, (str, int, float, bool)) else v for k, v in meta.items()}

        try:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, lambda: self._collection.add(
                ids=[doc_id],
                documents=[content],
                metadatas=[meta],
            ))
        except Exception as e:
            if "already exists" not in str(e).lower():
                print(f"[CORVUS Memory] Store error: {e}")

    async def search(self, query: str, n: int = 5, filter_type: Optional[str] = None) -> list[dict]:
        """Semantic search over all stored memories."""
        if not self._ready:
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._init)
        if not self._ready:
            return []

        where = {"type": filter_type} if filter_type else None
        try:
            loop = asyncio.get_event_loop()
            results = await loop.run_in_executor(None, lambda: self._collection.query(
                query_texts=[query],
                n_results=min(n, max(1, self._collection.count())),
                where=where,
            ))
            entries = []
            for i, doc in enumerate(results["documents"][0]):
                entries.append({
                    "content": doc,
                    "metadata": results["metadatas"][0][i],
                    "distance": results["distances"][0][i],
                })
            return entries
        except Exception as e:
            print(f"[CORVUS Memory] Search error: {e}")
            return []

    async def store_observation(self, text: str):
        await self.store(text, "observation")

    async def store_conversation(self, user: str, corvus: str):
        content = f"{settings.user_name}: {user}\nCORVUS: {corvus}"
        await self.store(content, "conversation")

    async def store_analysis(self, analysis: dict):
        summary = (
            f"Activity: {analysis.get('user_activity', '')}. "
            f"Objects: {', '.join(o['name'] for o in analysis.get('objects', []))}. "
            f"Context: {analysis.get('context', '')}."
        )
        await self.store(summary, "analysis", {"mood": analysis.get("mood", "")})

    async def build_memory_context(self, query: str) -> str:
        """Return a formatted string of relevant memories — cached for 30s per query."""
        import time
        import hashlib as _hashlib
        cache_key = _hashlib.md5(query.encode()).hexdigest()[:12]
        cached = self._search_cache.get(cache_key)
        if cached and (time.time() - cached[1]) < self._CACHE_TTL:
            return cached[0]

        results = await self.search(query, n=5)
        if not results:
            result_str = ""
        else:
            lines = ["[Relevant memories from past sessions:]"]
            for r in results:
                meta = r["metadata"]
                day = meta.get("day", "")
                date = meta.get("date", "")
                lines.append(f"  [{day} {date}] {r['content'][:200]}")
            result_str = "\n".join(lines)

        self._search_cache[cache_key] = (result_str, time.time())
        # Evict old cache entries (keep max 20)
        if len(self._search_cache) > 20:
            oldest = min(self._search_cache, key=lambda k: self._search_cache[k][1])
            del self._search_cache[oldest]
        return result_str

    @property
    def count(self) -> int:
        if self._ready and self._collection:
            try:
                return self._collection.count()
            except Exception:
                pass
        return 0


memory = VectorMemory()
