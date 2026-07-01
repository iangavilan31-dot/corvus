"""
Obsidian vault integration — CORVUS writes everything it sees and hears
into a structured second brain that grows over time.
"""
import asyncio
from datetime import datetime
from pathlib import Path
import aiofiles
import json

from .config import settings


class ObsidianVault:
    def __init__(self):
        self.vault = settings.vault_dir
        self._ensure_structure()

    def _ensure_structure(self):
        dirs = ["Sessions", "Objects", "Observations", "Conversations", "Neural", ".obsidian"]
        for d in dirs:
            (self.vault / d).mkdir(parents=True, exist_ok=True)
        self._write_obsidian_config()
        self._ensure_index()

    def _write_obsidian_config(self):
        config = {
            "accentColor": "#00D4FF",
            "theme": "obsidian",
            "cssTheme": ""
        }
        cfg_path = self.vault / ".obsidian" / "app.json"
        if not cfg_path.exists():
            cfg_path.write_text(json.dumps(config, indent=2))

    def _ensure_index(self):
        index = self.vault / "CORVUS-INDEX.md"
        if not index.exists():
            index.write_text(f"""# CORVUS Neural Index

> *Cognitive Operations & Reasoning Virtual Unified System*
> Initialized: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---

## Active Sessions
*Auto-populated by CORVUS*

## Object Library
*Objects CORVUS has identified and catalogued*

## Neural Map
- [[Neural/connections]] — concept relationship graph

---
*This vault is autonomously maintained by CORVUS.*
""")

    @property
    def _today_session_path(self) -> Path:
        date_str = datetime.now().strftime("%Y-%m-%d")
        return self.vault / "Sessions" / f"{date_str}.md"

    async def _ensure_session_file(self) -> Path:
        path = self._today_session_path
        if not path.exists():
            now = datetime.now()
            content = f"""# CORVUS Session — {now.strftime('%Y-%m-%d')}

**Started:** {now.strftime('%H:%M:%S')}
**User:** {settings.user_name}

---

## Timeline

## Objects Encountered

## Conversations

## CORVUS Observations

---
*Auto-logged by CORVUS*
"""
            async with aiofiles.open(path, 'w') as f:
                await f.write(content)
        return path

    async def log_observation(self, content: str, category: str = "observation"):
        """Append a timestamped entry to the current session — pure append, no rewrite."""
        path = await self._ensure_session_file()
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"- `{ts}` **[{category.upper()}]** {content}\n"
        async with aiofiles.open(path, 'a', encoding='utf-8') as f:
            await f.write(entry)

    async def log_conversation(self, user_msg: str, corvus_reply: str):
        """Append a conversation exchange — pure append, no rewrite."""
        path = await self._ensure_session_file()
        ts = datetime.now().strftime("%H:%M:%S")
        entry = f"\n### {ts}\n**{settings.user_name}:** {user_msg}\n**CORVUS:** {corvus_reply}\n"
        async with aiofiles.open(path, 'a', encoding='utf-8') as f:
            await f.write(entry)

    async def log_vision_analysis(self, analysis: dict):
        """Append a structured vision analysis block — pure append, no rewrite."""
        path = await self._ensure_session_file()
        ts = datetime.now().strftime("%H:%M:%S")
        objects = ", ".join(o["name"] for o in analysis.get("objects", []))
        activity = analysis.get("user_activity", "unknown")
        context = analysis.get("context", "")

        block = (
            f"\n#### Vision Analysis — `{ts}`\n"
            f"- **Activity:** {activity}\n"
            f"- **Objects:** {objects or 'none detected'}\n"
            f"- **Context:** {context}\n"
        )
        if objects:
            block += f"- **Objects seen:** {objects}\n"

        async with aiofiles.open(path, 'a', encoding='utf-8') as f:
            await f.write(block)

        for obj in analysis.get("objects", []):
            await self._upsert_object_page(obj)

    async def _upsert_object_page(self, obj: dict):
        """Create or update a page for a catalogued object."""
        name = obj.get("name", "unknown").lower().replace(" ", "-")
        path = self.vault / "Objects" / f"{name}.md"
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not path.exists():
            content = f"""# {obj.get('name', 'Unknown Object')}

**First seen:** {ts}
**Type:** Physical Object

## Description
{obj.get('description', 'No description available.')}

## Sightings
"""
            async with aiofiles.open(path, 'w', encoding='utf-8') as f:
                await f.write(content)

        # Always append sighting — never rewrite
        async with aiofiles.open(path, 'a', encoding='utf-8') as f:
            await f.write(f"- {ts}\n")

    async def log_system_event(self, event: str):
        await self.log_observation(event, category="system")

    async def get_recent_logs(self, limit: int = 10) -> list[dict]:
        """
        Return the most recent session log entries as a list of dicts.
        Each dict has keys: date, content (raw text of Timeline section).
        Reads today's file first, then prior days in descending order.
        """
        sessions_dir = self.vault / "Sessions"
        if not sessions_dir.exists():
            return []

        md_files = sorted(sessions_dir.glob("*.md"), reverse=True)
        results = []
        for path in md_files[:max(1, limit // 2)]:
            try:
                async with aiofiles.open(path, 'r', encoding='utf-8') as f:
                    text = await f.read()
                # Extract Timeline section
                timeline = ""
                if "## Timeline\n" in text:
                    start = text.index("## Timeline\n") + len("## Timeline\n")
                    end = text.find("\n## ", start)
                    timeline = text[start:end].strip() if end != -1 else text[start:].strip()
                if timeline:
                    results.append({
                        "date": path.stem,
                        "content": timeline[:2000],
                    })
            except Exception:
                continue
            if len(results) >= limit:
                break
        return results


vault = ObsidianVault()
