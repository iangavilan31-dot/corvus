"""
Memory ingestion — pulls passive sources of meaning into the Obsidian vault
so the brain hologram actually has something to glow with. Idempotent: each
ingestor skips items it has already written.

Sources (Phase 1):
- Claude conversation exports          (claude.ai → Settings → Data Export → conversations.json)
- ChatGPT conversation exports         (chat.openai.com → Settings → Data Export → conversations.json)
- Screenshots folder                   (auto-captioned with local vision LLM)

Each ingested item becomes ONE .md file in vault/<category>/. The existing
ObsidianBrain indexer picks them up on its next pass and they show up in the
spatial brain as glowing particles you can pluck.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .config import settings
from .router import router as ai


# ── Helpers ──────────────────────────────────────────────────────────────────

_INVALID_FS = re.compile(r'[\\/:*?"<>|]+')


def _safe_filename(s: str, max_len: int = 80) -> str:
    s = _INVALID_FS.sub('-', s).strip().strip('.')
    s = re.sub(r'\s+', ' ', s)
    return (s[:max_len] or 'untitled').rstrip()


def _frontmatter(title: str, source: str, when: float | None, tags: list[str]) -> str:
    when_iso = datetime.fromtimestamp(when).isoformat() if when else ''
    tags_yaml = '[' + ', '.join(f'"{t}"' for t in tags) + ']'
    return (
        '---\n'
        f'title: "{title.replace(chr(34), chr(39))}"\n'
        f'source: {source}\n'
        f'when: {when_iso}\n'
        f'tags: {tags_yaml}\n'
        '---\n\n'
    )


def _hash_id(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()[:10]


async def _write_if_new(path: Path, body: str) -> bool:
    """Write body to path only if it doesn't already exist. Returns True if written."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(path.write_text, body, 'utf-8')
    return True


# ── Claude export ────────────────────────────────────────────────────────────

def _claude_iter(data) -> Iterable[dict]:
    """Claude export is a list of conversations. Yield {title, when, body}."""
    if not isinstance(data, list):
        return
    for c in data:
        if not isinstance(c, dict):
            continue
        title = (c.get('name') or c.get('title') or 'Untitled conversation').strip()
        msgs = c.get('chat_messages') or c.get('messages') or []
        # Best-effort timestamp from updated_at / created_at / first message
        when = None
        for k in ('updated_at', 'created_at'):
            v = c.get(k)
            if isinstance(v, str):
                try:
                    when = datetime.fromisoformat(v.replace('Z', '+00:00')).timestamp()
                    break
                except Exception:
                    pass
        chunks: list[str] = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            sender = (m.get('sender') or m.get('role') or '').strip().lower()
            # Newer exports nest text in content[].text
            text = m.get('text') or ''
            if not text and isinstance(m.get('content'), list):
                parts = []
                for p in m['content']:
                    if isinstance(p, dict) and isinstance(p.get('text'), str):
                        parts.append(p['text'])
                text = '\n'.join(parts)
            if not text:
                continue
            tag = '**You:**' if sender in ('human', 'user') else '**Claude:**'
            chunks.append(f"{tag}\n\n{text.strip()}\n")
        if not chunks:
            continue
        yield {
            'title': title,
            'when': when,
            'body': '\n\n'.join(chunks),
        }


def _chatgpt_iter(data) -> Iterable[dict]:
    """ChatGPT export is a list of conversations with mapping graph. Yield {title, when, body}."""
    if not isinstance(data, list):
        return
    for c in data:
        if not isinstance(c, dict):
            continue
        title = (c.get('title') or 'Untitled conversation').strip()
        when = c.get('create_time') or c.get('update_time')
        mapping = c.get('mapping') or {}
        # Walk the linked-list of message nodes in order
        nodes = list(mapping.values())
        # Sort by message.create_time for stable order
        def _ct(n):
            try:
                return float(((n or {}).get('message') or {}).get('create_time') or 0)
            except Exception:
                return 0
        nodes.sort(key=_ct)
        chunks: list[str] = []
        for n in nodes:
            msg = (n or {}).get('message') or {}
            author = ((msg.get('author') or {}).get('role') or '').lower()
            content = msg.get('content') or {}
            text = ''
            if isinstance(content.get('parts'), list):
                parts = [p for p in content['parts'] if isinstance(p, str) and p.strip()]
                text = '\n'.join(parts)
            if not text or author == 'system':
                continue
            tag = '**You:**' if author == 'user' else '**ChatGPT:**'
            chunks.append(f"{tag}\n\n{text.strip()}\n")
        if not chunks:
            continue
        yield {
            'title': title,
            'when': float(when) if isinstance(when, (int, float)) else None,
            'body': '\n\n'.join(chunks),
        }


async def ingest_chat_export(json_path: str | Path, source: str) -> dict:
    """source must be 'claude' or 'chatgpt'."""
    p = Path(json_path).expanduser()
    if not p.exists():
        return {'ok': False, 'error': f'not found: {p}'}
    try:
        data = json.loads(await asyncio.to_thread(p.read_text, 'utf-8'))
    except Exception as e:
        return {'ok': False, 'error': f'json parse: {e}'}

    out_dir = settings.vault_dir / 'Conversations'
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = 'Claude' if source == 'claude' else 'ChatGPT'
    iterator = _claude_iter if source == 'claude' else _chatgpt_iter

    written, skipped = 0, 0
    for conv in iterator(data):
        slug = _safe_filename(conv['title'])
        hid = _hash_id(prefix + conv['title'] + (conv['body'][:200] or ''))
        path = out_dir / f"{prefix}__{slug}__{hid}.md"
        body = (
            _frontmatter(conv['title'], source, conv['when'], [source, 'chat'])
            + f"# {conv['title']}\n\n"
            + conv['body']
        )
        if await _write_if_new(path, body):
            written += 1
        else:
            skipped += 1
    return {'ok': True, 'source': source, 'written': written, 'skipped': skipped}


# ── Screenshots ──────────────────────────────────────────────────────────────

IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}


def _load_and_shrink(img_path: Path) -> str:
    """Return base64 JPEG of the image, downscaled for the vision LLM."""
    from PIL import Image
    with Image.open(img_path) as im:
        im = im.convert('RGB')
        im.thumbnail((1024, 1024), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format='JPEG', quality=72)
        return base64.b64encode(buf.getvalue()).decode('ascii')


async def _caption_screenshot(img_path: Path) -> dict:
    """Vision LLM call → caption + tags + worth-keeping flag."""
    b64 = await asyncio.to_thread(_load_and_shrink, img_path)
    prompt = (
        "This is a screenshot from the user's computer. Reply ONLY as compact JSON: "
        '{"title":"<5-9 word headline>","summary":"<one sentence what is being shown>",'
        '"tags":["<topic>","<topic>"],"worth":true|false}. '
        "Set worth=false only if it's a blank desktop, lock screen, or pure noise."
    )
    raw = await ai.vision(b64, prompt)
    m = re.search(r'\{[\s\S]*\}', raw or '')
    if not m:
        return {'title': img_path.stem, 'summary': '', 'tags': [], 'worth': True}
    try:
        d = json.loads(m.group(0))
        if not isinstance(d, dict):
            raise ValueError
        d.setdefault('title', img_path.stem)
        d.setdefault('summary', '')
        d.setdefault('tags', [])
        d.setdefault('worth', True)
        return d
    except Exception:
        return {'title': img_path.stem, 'summary': '', 'tags': [], 'worth': True}


async def ingest_screenshots(
    folder: str | Path, limit: int = 50, recurse: bool = False
) -> dict:
    """Walk a folder of screenshots, caption each one, drop into vault as memories."""
    root = Path(folder).expanduser()
    if not root.exists():
        return {'ok': False, 'error': f'not found: {root}'}
    out_dir = settings.vault_dir / 'Observations' / 'screenshots'
    out_dir.mkdir(parents=True, exist_ok=True)

    walker = root.rglob('*') if recurse else root.glob('*')
    images = sorted(
        (p for p in walker if p.is_file() and p.suffix.lower() in IMAGE_EXTS),
        key=lambda p: p.stat().st_mtime, reverse=True,
    )

    written, skipped, failed = 0, 0, 0
    processed = 0
    for img in images:
        if processed >= limit:
            break
        hid = _hash_id(str(img.resolve()))
        # Skip already-ingested files (same source path)
        existing = list(out_dir.glob(f'*__{hid}.md'))
        if existing:
            skipped += 1
            continue
        try:
            cap = await _caption_screenshot(img)
            if not cap.get('worth'):
                # write a tiny stub so we don't re-process noise
                stub = out_dir / f"_skipped__{hid}.md"
                await _write_if_new(stub, f"skipped: low-value screenshot\nsource: {img}\n")
                skipped += 1
                processed += 1
                continue
            title = cap.get('title') or img.stem
            slug = _safe_filename(title)
            when = img.stat().st_mtime
            tags = ['screenshot'] + [t for t in (cap.get('tags') or []) if isinstance(t, str)]
            body = (
                _frontmatter(title, 'screenshot', when, tags)
                + f"# {title}\n\n"
                + f"{cap.get('summary', '').strip()}\n\n"
                + f"![[{img.name}]]\n\n"
                + f"*Source:* `{img}`\n"
            )
            path = out_dir / f"{slug}__{hid}.md"
            if await _write_if_new(path, body):
                written += 1
            else:
                skipped += 1
            processed += 1
        except Exception as e:
            failed += 1
            processed += 1
            print(f"[ingestor] screenshot fail {img.name}: {e}")
    return {
        'ok': True,
        'folder': str(root),
        'total_images': len(images),
        'processed': processed,
        'written': written,
        'skipped': skipped,
        'failed': failed,
    }
