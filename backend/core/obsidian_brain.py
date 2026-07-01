"""
CORVUS Obsidian Brain — knowledge graph indexer and query engine.

Parses the Obsidian vault asynchronously in the background.
Builds a graph of notes (nodes) and relationships (edges) from:
  - [[wikilinks]] and backlinks
  - #tags (shared tag = edge)
  - frontmatter metadata
  - folder hierarchy
  - temporal proximity (sessions)
  - repeated concept co-occurrence via neural cortex

The graph is persisted in SQLite for instant startup.
Serves graph data to the Three.js brain renderer on demand.
"""

import asyncio
import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Callable

from .config import settings

_DB_PATH = Path.home() / "Documents" / "CORVUS" / "brain_graph.db"
_DB_PATH.parent.mkdir(parents=True, exist_ok=True)

_WIKILINK_RE = re.compile(r'\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]')
_TAG_RE      = re.compile(r'(?:^|\s)#([a-zA-Z][a-zA-Z0-9_/-]+)', re.MULTILINE)
_FRONTMATTER = re.compile(r'^---\s*\n(.*?)\n---', re.DOTALL)

_NODE_TYPES = {
    'Sessions':     'session',
    'Conversations':'conversation',
    'Observations': 'observation',
    'Objects':      'object',
    'Neural':       'neural',
    'QuickCapture': 'capture',
}


@dataclass
class BrainNode:
    id: str
    label: str
    path: str
    node_type: str           # session | note | concept | tag | folder
    tags: list[str]          = field(default_factory=list)
    word_count: int          = 0
    modified_ts: float       = 0.0
    backlink_count: int      = 0
    weight: float            = 0.5  # visual size / importance
    cluster: str             = ''   # cluster label
    color: str               = '#00D4FF'
    x: float                 = 0.0
    y: float                 = 0.0
    z: float                 = 0.0


@dataclass
class BrainEdge:
    source: str
    target: str
    edge_type: str           # link | tag | temporal | semantic
    weight: float            = 0.5


_CLUSTER_COLORS = {
    'session':      '#00D4FF',
    'conversation': '#FF6B00',
    'observation':  '#00FF88',
    'object':       '#4488FF',
    'neural':       '#B464FF',
    'capture':      '#FFD700',
    'note':         '#00D4FF',
    'tag':          '#FF3355',
    'folder':       '#888888',
}


class ObsidianBrain:
    """
    Background knowledge graph built from the Obsidian vault.
    Call start() to begin indexing; serve_graph() to get render data.
    """

    def __init__(self):
        self._db: Optional[sqlite3.Connection] = None
        self._nodes: dict[str, BrainNode] = {}
        self._edges: list[BrainEdge] = []
        self._running = False
        self._indexed = False
        self._index_task: Optional[asyncio.Task] = None
        self._on_broadcast: Optional[Callable] = None
        self._last_index_ts: float = 0.0
        self._init_db()

    def set_broadcast(self, fn: Callable):
        self._on_broadcast = fn

    # ── DB ─────────────────────────────────────────────────────────────────────

    def _init_db(self):
        try:
            self._db = sqlite3.connect(str(_DB_PATH), check_same_thread=False)
            self._db.execute("PRAGMA journal_mode=WAL")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    label TEXT, path TEXT, node_type TEXT,
                    tags TEXT, word_count INTEGER, modified_ts REAL,
                    backlink_count INTEGER, weight REAL, cluster TEXT,
                    color TEXT, x REAL, y REAL, z REAL
                )""")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS edges (
                    source TEXT, target TEXT, edge_type TEXT, weight REAL,
                    PRIMARY KEY (source, target, edge_type)
                )""")
            self._db.commit()
            self._load_from_db()
        except Exception as e:
            print(f"[ObsidianBrain] DB init error: {e}")

    def _load_from_db(self):
        if not self._db:
            return
        try:
            rows = self._db.execute("SELECT * FROM nodes").fetchall()
            cols = ['id','label','path','node_type','tags','word_count',
                    'modified_ts','backlink_count','weight','cluster','color','x','y','z']
            for row in rows:
                d = dict(zip(cols, row))
                d['tags'] = json.loads(d['tags'] or '[]')
                self._nodes[d['id']] = BrainNode(**d)

            edge_rows = self._db.execute("SELECT * FROM edges").fetchall()
            for src, tgt, etype, wt in edge_rows:
                self._edges.append(BrainEdge(src, tgt, etype, wt))

            if self._nodes:
                self._indexed = True
                print(f"[ObsidianBrain] Loaded {len(self._nodes)} nodes, "
                      f"{len(self._edges)} edges from cache")
        except Exception as e:
            print(f"[ObsidianBrain] DB load error: {e}")

    def _persist(self):
        if not self._db:
            return
        try:
            self._db.execute("DELETE FROM nodes")
            self._db.execute("DELETE FROM edges")
            for n in self._nodes.values():
                self._db.execute(
                    "INSERT OR REPLACE INTO nodes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (n.id, n.label, n.path, n.node_type,
                     json.dumps(n.tags), n.word_count, n.modified_ts,
                     n.backlink_count, n.weight, n.cluster, n.color,
                     n.x, n.y, n.z),
                )
            for e in self._edges:
                self._db.execute(
                    "INSERT OR REPLACE INTO edges VALUES (?,?,?,?)",
                    (e.source, e.target, e.edge_type, e.weight),
                )
            self._db.commit()
        except Exception as e:
            print(f"[ObsidianBrain] Persist error: {e}")

    # ── Indexing ───────────────────────────────────────────────────────────────

    async def start(self):
        self._running = True
        self._index_task = asyncio.create_task(self._index_loop())
        print("[ObsidianBrain] Indexer started")

    def stop(self):
        self._running = False
        if self._index_task:
            self._index_task.cancel()

    async def _index_loop(self):
        while self._running:
            try:
                if not settings.vault_dir or not settings.vault_dir.exists():
                    await asyncio.sleep(120)
                    continue
                # Full index every 10 minutes, partial every 2 minutes
                now = time.time()
                if now - self._last_index_ts > 600 or not self._indexed:
                    await asyncio.to_thread(self._full_index)
                    self._last_index_ts = now
                    await self._broadcast_status()
                else:
                    # Light pass — only re-index recently-modified files
                    await asyncio.to_thread(self._incremental_index)
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[ObsidianBrain] Index error: {e}")
            await asyncio.sleep(120)

    def _full_index(self):
        vault = settings.vault_dir
        if not vault or not vault.exists():
            return

        new_nodes: dict[str, BrainNode] = {}
        note_by_name: dict[str, str] = {}   # lowercase title → node id
        edges: list[BrainEdge] = []
        backlink_counts: dict[str, int] = {}

        # Pass 1: discover all .md files → create nodes
        for md_file in vault.rglob("*.md"):
            try:
                rel = md_file.relative_to(vault)
                parts = rel.parts
                node_type = _NODE_TYPES.get(parts[0], 'note') if len(parts) > 1 else 'note'
                label = md_file.stem
                nid   = hashlib.md5(str(rel).encode()).hexdigest()[:12]
                stat  = md_file.stat()
                text  = md_file.read_text(encoding='utf-8', errors='replace')

                # Tags
                fm_match = _FRONTMATTER.match(text)
                fm_tags: list[str] = []
                if fm_match:
                    fm = fm_match.group(1)
                    m = re.search(r'tags?:\s*\[([^\]]+)\]', fm, re.I)
                    if m:
                        fm_tags = [t.strip().strip('"\'') for t in m.group(1).split(',')]
                inline_tags = _TAG_RE.findall(text)
                all_tags = list(set(fm_tags + inline_tags))

                node = BrainNode(
                    id=nid, label=label, path=str(rel),
                    node_type=node_type, tags=all_tags,
                    word_count=len(text.split()),
                    modified_ts=stat.st_mtime,
                    color=_CLUSTER_COLORS.get(node_type, '#00D4FF'),
                    cluster=parts[0] if len(parts) > 1 else 'root',
                )
                new_nodes[nid] = node
                note_by_name[label.lower()] = nid
            except Exception:
                continue

        # Pass 2: extract wikilinks → edges
        for md_file in vault.rglob("*.md"):
            try:
                rel = md_file.relative_to(vault)
                src_id = hashlib.md5(str(rel).encode()).hexdigest()[:12]
                if src_id not in new_nodes:
                    continue
                text = md_file.read_text(encoding='utf-8', errors='replace')
                for m in _WIKILINK_RE.finditer(text):
                    target_name = m.group(1).strip().lower()
                    tgt_id = note_by_name.get(target_name)
                    if tgt_id and tgt_id != src_id:
                        edges.append(BrainEdge(src_id, tgt_id, 'link', 0.8))
                        backlink_counts[tgt_id] = backlink_counts.get(tgt_id, 0) + 1
            except Exception:
                continue

        # Pass 3: shared tags → edges (weight by tag rarity)
        tag_to_nodes: dict[str, list[str]] = {}
        for nid, node in new_nodes.items():
            for tag in node.tags:
                tag_to_nodes.setdefault(tag, []).append(nid)
        for tag, nids in tag_to_nodes.items():
            if len(nids) < 2 or len(nids) > 50:  # skip mega-tags
                continue
            weight = max(0.2, 1.0 - len(nids) / 50)
            for i, a in enumerate(nids):
                for b in nids[i+1:]:
                    edges.append(BrainEdge(a, b, 'tag', weight * 0.5))

        # Pass 4: temporal proximity (same-day sessions)
        session_nodes = [(n.modified_ts, nid) for nid, n in new_nodes.items()
                         if n.node_type == 'session']
        session_nodes.sort()
        for i in range(len(session_nodes) - 1):
            ts_a, nid_a = session_nodes[i]
            ts_b, nid_b = session_nodes[i+1]
            if abs(ts_b - ts_a) < 86400:  # within 24h
                edges.append(BrainEdge(nid_a, nid_b, 'temporal', 0.3))

        # Apply backlink counts → weight
        for nid, count in backlink_counts.items():
            if nid in new_nodes:
                new_nodes[nid].backlink_count = count
                new_nodes[nid].weight = min(1.0, 0.3 + count * 0.07)

        # Deduplicate edges
        seen = set()
        unique_edges = []
        for e in edges:
            key = (min(e.source, e.target), max(e.source, e.target), e.edge_type)
            if key not in seen:
                seen.add(key)
                unique_edges.append(e)

        self._nodes = new_nodes
        self._edges = unique_edges
        self._indexed = True
        self._compute_layout()
        self._persist()
        print(f"[ObsidianBrain] Full index: {len(self._nodes)} nodes, "
              f"{len(self._edges)} edges")

    def _compute_layout(self):
        """
        Fast 3D layout: cluster groups on Fibonacci sphere, nodes scattered within.
        Runs in O(n) — no force simulation needed.
        """
        import math
        if not self._nodes:
            return

        # Group by cluster
        clusters: dict[str, list[BrainNode]] = {}
        for n in self._nodes.values():
            clusters.setdefault(n.cluster, []).append(n)

        num_clusters = len(clusters)
        if num_clusters == 0:
            return

        # Place cluster centres on a Fibonacci sphere of radius 30
        cluster_centres: dict[str, tuple[float, float, float]] = {}
        phi_golden = math.pi * (3.0 - math.sqrt(5.0))  # golden angle
        for i, cluster_name in enumerate(clusters):
            y   = 1.0 - (i / max(num_clusters - 1, 1)) * 2.0   # -1 → 1
            r   = math.sqrt(max(0.0, 1.0 - y * y))
            ang = phi_golden * i
            cluster_centres[cluster_name] = (30.0 * r * math.cos(ang),
                                             30.0 * y,
                                             30.0 * r * math.sin(ang))

        # Scatter nodes within their cluster using a smaller Fibonacci sphere
        for cluster_name, nodes in clusters.items():
            cx, cy, cz = cluster_centres[cluster_name]
            spread = 5.0 + len(nodes) * 0.15   # bigger clusters spread wider
            for j, node in enumerate(nodes):
                if num_clusters > 1 or len(nodes) > 1:
                    y2   = 1.0 - (j / max(len(nodes) - 1, 1)) * 2.0
                    r2   = math.sqrt(max(0.0, 1.0 - y2 * y2))
                    ang2 = phi_golden * j
                    node.x = cx + spread * r2 * math.cos(ang2)
                    node.y = cy + spread * y2
                    node.z = cz + spread * r2 * math.sin(ang2)
                else:
                    node.x, node.y, node.z = cx, cy, cz

    def _incremental_index(self):
        vault = settings.vault_dir
        if not vault or not vault.exists():
            return
        cutoff = time.time() - 130  # files modified in last ~2 min
        changed = 0
        for md_file in vault.rglob("*.md"):
            try:
                if md_file.stat().st_mtime < cutoff:
                    continue
                rel = md_file.relative_to(vault)
                parts = rel.parts
                node_type = _NODE_TYPES.get(parts[0], 'note') if len(parts) > 1 else 'note'
                label = md_file.stem
                nid   = hashlib.md5(str(rel).encode()).hexdigest()[:12]
                stat  = md_file.stat()
                text  = md_file.read_text(encoding='utf-8', errors='replace')
                fm_match = _FRONTMATTER.match(text)
                fm_tags: list[str] = []
                if fm_match:
                    m = re.search(r'tags?:\s*\[([^\]]+)\]', fm_match.group(1), re.I)
                    if m:
                        fm_tags = [t.strip().strip('"\'') for t in m.group(1).split(',')]
                all_tags = list(set(fm_tags + _TAG_RE.findall(text)))

                if nid in self._nodes:
                    self._nodes[nid].tags = all_tags
                    self._nodes[nid].word_count = len(text.split())
                    self._nodes[nid].modified_ts = stat.st_mtime
                else:
                    self._nodes[nid] = BrainNode(
                        id=nid, label=label, path=str(rel),
                        node_type=node_type, tags=all_tags,
                        word_count=len(text.split()), modified_ts=stat.st_mtime,
                        color=_CLUSTER_COLORS.get(node_type, '#00D4FF'),
                        cluster=parts[0] if len(parts) > 1 else 'root',
                    )
                changed += 1
            except Exception:
                continue
        if changed:
            self._persist()

    # ── Graph serving ──────────────────────────────────────────────────────────

    def serve_graph(
        self,
        view: str = 'global',
        filter_cluster: str = '',
        filter_type: str = '',
        max_nodes: int = 500,
        recent_hours: float = 0,
    ) -> dict:
        """
        Return a JSON-ready graph dict for the Three.js renderer.
        Applies LOD — caps at max_nodes by merging weak clusters.
        """
        nodes = list(self._nodes.values())

        # Filters
        if filter_cluster:
            nodes = [n for n in nodes if n.cluster.lower() == filter_cluster.lower()]
        if filter_type:
            nodes = [n for n in nodes if n.node_type == filter_type]
        if recent_hours > 0:
            cutoff = time.time() - recent_hours * 3600
            nodes = [n for n in nodes if n.modified_ts >= cutoff]

        # Sort by importance (backlinks + word count)
        nodes.sort(key=lambda n: n.backlink_count * 2 + n.word_count * 0.001, reverse=True)

        # LOD cap
        if len(nodes) > max_nodes:
            nodes = nodes[:max_nodes]

        node_ids = {n.id for n in nodes}

        # Filter edges to only included nodes
        edges = [
            e for e in self._edges
            if e.source in node_ids and e.target in node_ids
        ]

        # Cap edges for performance
        if len(edges) > max_nodes * 4:
            edges.sort(key=lambda e: e.weight, reverse=True)
            edges = edges[:max_nodes * 4]

        cluster_data = _count_clusters(self._nodes.values())
        return {
            'nodes': [_node_to_dict(n) for n in nodes],
            'edges': [{'source': e.source, 'target': e.target,
                       'type': e.edge_type, 'weight': e.weight}
                      for e in edges],
            'clusters': cluster_data,
            'stats': {
                'total_nodes': len(self._nodes),
                'total_edges': len(self._edges),
                'shown_nodes': len(nodes),
                'shown_edges': len(edges),
                'indexed': self._indexed,
            },
        }

    def get_node_detail(self, node_id: str) -> Optional[dict]:
        """Return a single node with its full connection list."""
        n = self._nodes.get(node_id)
        if not n:
            return None
        connected_ids = {
            e.target if e.source == node_id else e.source
            for e in self._edges
            if e.source == node_id or e.target == node_id
        }
        connected = [_node_to_dict(self._nodes[cid])
                     for cid in connected_ids if cid in self._nodes]
        d = _node_to_dict(n)
        d['connections'] = connected
        d['connection_count'] = len(connected)
        return d

    def get_clusters(self) -> list[dict]:
        return _count_clusters(self._nodes.values())

    def all_for_embedding(self, max_nodes: int = 2000) -> list[dict]:
        """Lightweight list of every memory's id/title/text for the semantic
        embedder. Reads file bodies (truncated) — used to build the real graph."""
        out = []
        for n in list(self._nodes.values())[:max_nodes]:
            try:
                raw = (settings.vault_dir / n.path).read_text(encoding='utf-8', errors='replace')
            except Exception:
                raw = ''
            fm = _FRONTMATTER.match(raw)
            body = raw[fm.end():] if fm else raw
            title = re.sub(r'^(?:ChatGPT|Claude)__', '', n.label)
            title = re.sub(r'__[0-9a-f]{6,}$', '', title).replace('_', ' ').strip()
            out.append({'id': n.id, 'title': title, 'text': (title + '\n' + body.strip())[:2000]})
        return out

    def get_content(self, node_id: str) -> Optional[dict]:
        """Read the ACTUAL note behind a memory particle — title, the real
        body text, the day it's from. This is what makes a plucked memory have
        substance instead of being just a label."""
        n = self._nodes.get(node_id)
        if not n:
            return None
        try:
            path = settings.vault_dir / n.path
            raw = path.read_text(encoding='utf-8', errors='replace')
        except Exception:
            raw = ''
        # Strip YAML frontmatter for display
        body = raw
        fm = _FRONTMATTER.match(raw)
        if fm:
            body = raw[fm.end():]
        body = body.strip()
        from datetime import datetime as _dt
        day = _dt.fromtimestamp(n.modified_ts).strftime('%A, %b %d %Y') if n.modified_ts else ''
        # Clean the display title: strip ingest prefixes + hash suffixes
        title = n.label
        title = re.sub(r'^(?:ChatGPT|Claude)__', '', title)   # source prefix
        title = re.sub(r'__[0-9a-f]{6,}$', '', title)          # dedup hash suffix
        title = title.replace('_', ' ').strip() or n.label
        # REAL connections — other memories this one links to / shares tags with.
        # This is the "what I learned connects to…" substance.
        conn_ids = {
            (e.target if e.source == node_id else e.source)
            for e in self._edges
            if e.source == node_id or e.target == node_id
        }
        def _clean(lbl: str) -> str:
            lbl = re.sub(r'^(?:ChatGPT|Claude)__', '', lbl)
            lbl = re.sub(r'__[0-9a-f]{6,}$', '', lbl)
            return lbl.replace('_', ' ').strip()
        connections = []
        for cid in conn_ids:
            cn = self._nodes.get(cid)
            if cn:
                connections.append({'id': cn.id, 'title': _clean(cn.label), 'cluster': cn.cluster})
        connections.sort(key=lambda c: c['title'])
        return {
            'id': n.id,
            'title': title,
            'type': n.node_type,
            'cluster': n.cluster,
            'day': day,
            'tags': n.tags,
            'text': body[:4000],
            'word_count': n.word_count,
            'connections': connections[:8],
            'connection_count': len(conn_ids),
        }

    async def _broadcast_status(self):
        if not self._on_broadcast:
            return
        try:
            await self._on_broadcast({
                'type': 'brain_indexed',
                'data': {
                    'nodes': len(self._nodes),
                    'edges': len(self._edges),
                    'clusters': _count_clusters(self._nodes.values()),
                    'indexed': self._indexed,
                },
            })
        except Exception:
            pass

    def force_reindex(self):
        self._last_index_ts = 0


def _node_to_dict(n: BrainNode) -> dict:
    return {
        'id': n.id, 'label': n.label, 'path': n.path,
        'type': n.node_type, 'tags': n.tags,
        'word_count': n.word_count, 'modified_ts': n.modified_ts,
        'backlinks': n.backlink_count, 'weight': round(n.weight, 3),
        'cluster': n.cluster, 'color': n.color,
        'x': round(n.x, 2), 'y': round(n.y, 2), 'z': round(n.z, 2),
    }


def _count_clusters(nodes) -> list[dict]:
    counts: dict[str, int] = {}
    for n in nodes:
        counts[n.cluster] = counts.get(n.cluster, 0) + 1
    return [{'name': k, 'count': v, 'color': _CLUSTER_COLORS.get(k, '#00D4FF')}
            for k, v in sorted(counts.items(), key=lambda x: -x[1])]


obsidian_brain = ObsidianBrain()
