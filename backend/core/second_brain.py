"""
CORVUS Second Brain — unified search across all knowledge sources.

Searches simultaneously across:
  1. ChromaDB vector memory (conversations, analyses, observations)
  2. Obsidian vault (notes, meetings, study sessions, video notes)
  3. Workspace code files (symbols, comments, file names)
  4. Terminal history (commands, outputs)
  5. Design memory (past design decisions)
  6. Temporal memory (what you were doing at a specific time)

Returns ranked, deduplicated results with source attribution.
Voice: "CORVUS, find where I was working on the auth bug"
      "CORVUS, search for chord progressions"
      "CORVUS, what do I know about machine learning?"
"""

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Callable


@dataclass
class SearchResult:
    source: str             # 'memory', 'obsidian', 'code', 'terminal', 'design', 'temporal'
    content: str
    title: str
    score: float            # 0.0 - 1.0 relevance
    timestamp: str = ''
    path: str = ''
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            'source': self.source,
            'content': self.content[:300],
            'title': self.title,
            'score': round(self.score, 3),
            'timestamp': self.timestamp,
            'path': self.path,
        }


class SecondBrain:
    MAX_RESULTS_PER_SOURCE = 5
    MAX_TOTAL_RESULTS = 15

    def __init__(self):
        self._memory = None     # set via set_memory()
        self._vault_dir: Optional[Path] = None
        self._workspace_dir: Optional[Path] = None
        self._llm_fn: Optional[Callable] = None
        self._terminal_history: list[dict] = []

    def set_memory(self, memory):
        self._memory = memory

    def set_vault(self, vault: Path):
        self._vault_dir = vault

    def set_workspace(self, path: str):
        if path:
            self._workspace_dir = Path(path)

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def feed_terminal(self, command: str, output: str = ''):
        self._terminal_history.append({
            'command': command,
            'output': output[:200],
            'timestamp': datetime.now().isoformat(),
        })
        self._terminal_history = self._terminal_history[-200:]

    async def search(self, query: str, sources: list[str] = None) -> list[dict]:
        """
        Unified search. Returns ranked results across all sources.
        sources: subset of ['memory', 'obsidian', 'code', 'terminal', 'design', 'temporal']
        """
        active_sources = sources or ['memory', 'obsidian', 'code', 'terminal']
        tasks = []

        if 'memory' in active_sources:
            tasks.append(self._search_memory(query))
        if 'obsidian' in active_sources:
            tasks.append(self._search_obsidian(query))
        if 'code' in active_sources:
            tasks.append(self._search_code(query))
        if 'terminal' in active_sources:
            tasks.append(self._search_terminal(query))
        if 'design' in active_sources:
            tasks.append(self._search_design(query))

        all_results: list[SearchResult] = []
        gathered = await asyncio.gather(*tasks, return_exceptions=True)
        for result in gathered:
            if isinstance(result, list):
                all_results.extend(result)

        # Sort by score, deduplicate similar content
        all_results.sort(key=lambda r: r.score, reverse=True)
        deduped = self._deduplicate(all_results)

        return [r.to_dict() for r in deduped[:self.MAX_TOTAL_RESULTS]]

    async def search_with_synthesis(self, query: str) -> dict:
        """Search + synthesize into a natural language answer."""
        results = await self.search(query)

        if not results or not self._llm_fn:
            return {'results': results, 'synthesis': ''}

        context = '\n\n'.join(
            f"[{r['source'].upper()}] {r['title']}: {r['content']}"
            for r in results[:6]
        )
        prompt = (
            f"Answer this question using only the provided context:\n"
            f"Question: {query}\n\n"
            f"Context from CORVUS memory:\n{context}\n\n"
            "Answer directly and specifically. If the context doesn't answer the question, say so. "
            "Max 3 sentences."
        )
        try:
            synthesis = await self._llm_fn(prompt)
            return {'results': results, 'synthesis': synthesis.strip()}
        except Exception:
            return {'results': results, 'synthesis': ''}

    # ── Source searchers ──────────────────────────────────────────────────────

    async def _search_memory(self, query: str) -> list[SearchResult]:
        if not self._memory:
            return []
        try:
            raw = await self._memory.search(query, n=self.MAX_RESULTS_PER_SOURCE)
            results = []
            for i, r in enumerate(raw):
                content = r.get('content', '') if isinstance(r, dict) else str(r)
                score = max(0.0, 1.0 - (i * 0.15))
                results.append(SearchResult(
                    source='memory',
                    content=content,
                    title=content[:60],
                    score=score,
                    timestamp=r.get('metadata', {}).get('date', '') if isinstance(r, dict) else '',
                ))
            return results
        except Exception:
            return []

    async def _search_obsidian(self, query: str) -> list[SearchResult]:
        if not self._vault_dir or not self._vault_dir.exists():
            return []
        results = []
        query_lower = query.lower()
        keywords = query_lower.split()

        try:
            for md_file in self._vault_dir.rglob('*.md'):
                try:
                    text = md_file.read_text(encoding='utf-8', errors='ignore')
                    text_lower = text.lower()
                    # Score by keyword hits
                    hits = sum(1 for kw in keywords if kw in text_lower)
                    if hits == 0:
                        continue
                    score = min(1.0, hits / len(keywords)) * 0.85
                    # Title match bonus
                    if any(kw in md_file.stem.lower() for kw in keywords):
                        score = min(1.0, score + 0.2)
                    # Find the most relevant excerpt
                    excerpt = self._find_excerpt(text, keywords)
                    results.append(SearchResult(
                        source='obsidian',
                        content=excerpt,
                        title=md_file.stem,
                        score=score,
                        path=str(md_file),
                        timestamp=datetime.fromtimestamp(md_file.stat().st_mtime).isoformat(),
                    ))
                except Exception:
                    continue

            results.sort(key=lambda r: r.score, reverse=True)
            return results[:self.MAX_RESULTS_PER_SOURCE]
        except Exception:
            return []

    async def _search_code(self, query: str) -> list[SearchResult]:
        if not self._workspace_dir or not self._workspace_dir.exists():
            return []
        results = []
        query_lower = query.lower()
        keywords = query_lower.split()

        try:
            code_extensions = {'.py', '.ts', '.tsx', '.js', '.jsx', '.css', '.html', '.json', '.md'}
            for file in self._workspace_dir.rglob('*'):
                if file.suffix not in code_extensions:
                    continue
                if any(skip in str(file) for skip in ['node_modules', '.git', '__pycache__', 'dist', 'build']):
                    continue
                try:
                    text = file.read_text(encoding='utf-8', errors='ignore')
                    text_lower = text.lower()
                    hits = sum(1 for kw in keywords if kw in text_lower)
                    if hits == 0:
                        continue
                    score = min(0.9, hits / len(keywords) * 0.8)
                    if any(kw in file.name.lower() for kw in keywords):
                        score = min(0.95, score + 0.15)
                    excerpt = self._find_excerpt(text, keywords, window=100)
                    rel_path = str(file.relative_to(self._workspace_dir))
                    results.append(SearchResult(
                        source='code',
                        content=excerpt,
                        title=rel_path,
                        score=score,
                        path=str(file),
                    ))
                except Exception:
                    continue

            results.sort(key=lambda r: r.score, reverse=True)
            return results[:self.MAX_RESULTS_PER_SOURCE]
        except Exception:
            return []

    async def _search_terminal(self, query: str) -> list[SearchResult]:
        query_lower = query.lower()
        results = []
        for entry in reversed(self._terminal_history):
            cmd = entry.get('command', '').lower()
            if any(kw in cmd for kw in query_lower.split()):
                score = 0.7 if query_lower in cmd else 0.5
                results.append(SearchResult(
                    source='terminal',
                    content=entry.get('command', ''),
                    title=entry.get('command', '')[:60],
                    score=score,
                    timestamp=entry.get('timestamp', ''),
                ))
            if len(results) >= self.MAX_RESULTS_PER_SOURCE:
                break
        return results

    async def _search_design(self, query: str) -> list[SearchResult]:
        dm_path = Path.home() / '.claude' / 'design-memory.md'
        if not dm_path.exists():
            return []
        try:
            text = dm_path.read_text(encoding='utf-8')
            text_lower = text.lower()
            keywords = query.lower().split()
            hits = sum(1 for kw in keywords if kw in text_lower)
            if hits == 0:
                return []
            excerpt = self._find_excerpt(text, keywords)
            return [SearchResult(
                source='design',
                content=excerpt,
                title='Design Intelligence Memory',
                score=min(0.75, hits / len(keywords) * 0.75),
                path=str(dm_path),
            )]
        except Exception:
            return []

    # ── Utilities ─────────────────────────────────────────────────────────────

    def _find_excerpt(self, text: str, keywords: list[str], window: int = 150) -> str:
        text_lower = text.lower()
        best_pos = -1
        best_hits = 0
        for i in range(0, len(text) - window, 20):
            chunk = text_lower[i:i+window]
            hits = sum(1 for kw in keywords if kw in chunk)
            if hits > best_hits:
                best_hits = hits
                best_pos = i
        if best_pos >= 0:
            return text[best_pos:best_pos+window].strip()
        return text[:window].strip()

    def _deduplicate(self, results: list[SearchResult]) -> list[SearchResult]:
        seen_content = set()
        deduped = []
        for r in results:
            key = r.content[:50].strip()
            if key not in seen_content:
                seen_content.add(key)
                deduped.append(r)
        return deduped

    def get_status(self) -> dict:
        return {
            'vault_connected': self._vault_dir is not None and self._vault_dir.exists(),
            'workspace_connected': self._workspace_dir is not None and self._workspace_dir.exists(),
            'memory_connected': self._memory is not None,
            'terminal_entries': len(self._terminal_history),
        }


second_brain = SecondBrain()
