"""
Semantic Memory Brain — REAL connections between memories via embeddings.

Imported ChatGPT/Claude conversations don't link to each other structurally
(no wikilinks, mega-tags). This module infers meaning: it embeds each memory's
text with a local embedding model (Ollama nomic-embed-text), then finds the
top-k most semantically similar memories with a confidence score and a plain
reason ("both about cold outreach / automation").

Design:
- Embeddings cached to disk by content hash → embed once, reuse forever.
- Pure numpy cosine similarity (no chromadb dependency).
- Incremental: embeds in batches in the background; serves whatever's ready.
- Graceful: if the embed model is unavailable, returns [] (callers fall back
  to structural connections) — never crashes the app.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Optional

import httpx

from .config import settings

EMBED_MODEL = "nomic-embed-text"
_STOP = set("the a an and or of to in on for with is are was were be been being this that these those "
            "i you he she it we they my your his her our their me him them so but if then than as at by "
            "from into out up down over under just like really also okay yeah can could would should will "
            "do does did have has had not no yes get got make made go going want need know think "
            # structural / source noise — never a meaningful 'reason' for a link
            "project memory note notes file files claude chatgpt nova corvus conversation chat user "
            "assistant said say says question answer help thing things stuff way ways one two also "
            "session today day time first last new old good bad work working "
            "real actual really kind sort bit lot stuff thing way ways just like "
            "want need use using used based given able sure better best".split())


def _content_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _keywords(text: str, n: int = 8) -> list[str]:
    words = re.findall(r"[a-z][a-z'-]{2,}", (text or "").lower())
    freq: dict[str, int] = {}
    for w in words:
        if w in _STOP or len(w) < 4:
            continue
        freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: kv[1], reverse=True)[:n]]


class SemanticMemory:
    def __init__(self):
        self._dir = settings.vault_dir / ".corvus"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._cache_path = self._dir / "embeddings.json"
        # id -> {"hash": str, "vec": list[float], "kw": list[str], "title": str}
        self._emb: dict[str, dict] = {}
        self._available = True
        self._building = False
        self._last_built = 0.0
        self._load()

    def _load(self):
        try:
            if self._cache_path.exists():
                self._emb = json.loads(self._cache_path.read_text("utf-8"))
        except Exception:
            self._emb = {}

    def _save(self):
        try:
            self._cache_path.write_text(json.dumps(self._emb), "utf-8")
        except Exception:
            pass

    async def _embed(self, text: str) -> Optional[list[float]]:
        text = (text or "").strip()
        if not text:
            return None
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                r = await client.post(
                    f"{settings.ollama_base_url}/api/embeddings",
                    json={"model": EMBED_MODEL, "prompt": text[:2000]},
                )
                if r.status_code != 200:
                    return None
                v = r.json().get("embedding")
                return v if isinstance(v, list) and v else None
        except Exception:
            return None

    async def ensure_built(self, nodes: list[dict], max_batch: int = 120):
        """Embed any memory nodes not yet cached. nodes: [{id,title,text}].
        Runs incrementally — embeds up to max_batch new items per call so it
        never blocks for long. Safe to call repeatedly."""
        if self._building:
            return
        self._building = True
        try:
            todo = []
            for n in nodes:
                nid = n.get("id")
                text = n.get("text") or n.get("title") or ""
                if not nid or not text.strip():
                    continue
                h = _content_hash(text)
                cur = self._emb.get(nid)
                if cur and cur.get("hash") == h:
                    continue
                todo.append((nid, n.get("title", ""), text, h))
            if not todo:
                return
            count = 0
            for nid, title, text, h in todo[:max_batch]:
                vec = await self._embed(text)
                if vec is None:
                    self._available = False
                    break
                self._available = True
                self._emb[nid] = {"hash": h, "vec": vec, "kw": _keywords(text), "title": title}
                count += 1
                if count % 25 == 0:
                    self._save()
            if count:
                self._save()
                self._last_built = time.time()
        finally:
            self._building = False

    def related(self, node_id: str, k: int = 6, min_score: float = 0.55) -> list[dict]:
        """Top-k semantically related memories with confidence + reason."""
        import numpy as np
        me = self._emb.get(node_id)
        if not me:
            return []
        v0 = np.asarray(me["vec"], dtype=np.float32)
        n0 = np.linalg.norm(v0) or 1.0
        _META = {"memory", "claude", "corvus-index", "corvus index", "index", "readme", "about me"}
        scored = []
        for nid, e in self._emb.items():
            if nid == node_id:
                continue
            if e.get("title", "").strip().lower() in _META:
                continue                       # skip meta/index hubs — not real memories
            v = np.asarray(e["vec"], dtype=np.float32)
            denom = (np.linalg.norm(v) or 1.0) * n0
            sim = float(np.dot(v0, v) / denom)
            if sim >= min_score:
                shared = [w for w in me.get("kw", []) if w in set(e.get("kw", []))][:3]
                if shared:
                    reason = "both about " + ", ".join(shared)
                elif sim >= 0.78:
                    reason = "very closely related"
                elif sim >= 0.68:
                    reason = "strongly related in meaning"
                else:
                    reason = "related theme"
                scored.append({
                    "id": nid, "title": e.get("title", ""),
                    "score": round(sim, 3), "reason": reason,
                })
        scored.sort(key=lambda s: s["score"], reverse=True)
        return scored[:k]

    def refresh_keywords(self, nodes: list[dict]) -> int:
        """Recompute the 'reason' keywords for already-embedded memories using
        the CURRENT stopword set — WITHOUT re-embedding (cheap). Fixes noisy
        reasons on memories embedded before stopword improvements."""
        by_id = {n.get("id"): (n.get("text") or n.get("title") or "") for n in nodes}
        changed = 0
        for nid, e in self._emb.items():
            txt = by_id.get(nid)
            if not txt:
                continue
            kw = _keywords(txt)
            if kw != e.get("kw"):
                e["kw"] = kw
                changed += 1
        if changed:
            self._save()
        return changed

    def graph_edges(self, k: int = 3, min_score: float = 0.60) -> list[dict]:
        """All-pairs top-k semantic edges over every embedded memory, for the
        brain visualization. Vectorized numpy (1k×768 ≈ instant) and cached to
        disk keyed by the embedding-set hash, so repeat calls are free."""
        import numpy as np
        ids = list(self._emb.keys())
        n = len(ids)
        if n < 2:
            return []
        set_hash = hashlib.md5(
            ("|".join(sorted(f"{i}:{self._emb[i]['hash']}" for i in ids)) + f"k{k}s{min_score}").encode()
        ).hexdigest()
        cache = self._dir / "graph_edges.json"
        try:
            if cache.exists():
                d = json.loads(cache.read_text("utf-8"))
                if d.get("hash") == set_hash:
                    return d.get("edges", [])
        except Exception:
            pass

        M = np.asarray([self._emb[i]["vec"] for i in ids], dtype=np.float32)
        norms = np.linalg.norm(M, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        M /= norms
        sim = M @ M.T
        np.fill_diagonal(sim, -1.0)
        edges: list[dict] = []
        seen: set[tuple[int, int]] = set()
        # top-k per row, deduped as undirected pairs
        top = np.argpartition(-sim, kth=min(k, n - 1), axis=1)[:, :k]
        for i in range(n):
            for j in top[i]:
                j = int(j)
                s = float(sim[i, j])
                if s < min_score:
                    continue
                key = (i, j) if i < j else (j, i)
                if key in seen:
                    continue
                seen.add(key)
                edges.append({"a": ids[i], "b": ids[j], "s": round(s, 3)})
        try:
            cache.write_text(json.dumps({"hash": set_hash, "edges": edges}), "utf-8")
        except Exception:
            pass
        return edges

    def stats(self) -> dict:
        return {"embedded": len(self._emb), "available": self._available, "building": self._building}


semantic_memory = SemanticMemory()
