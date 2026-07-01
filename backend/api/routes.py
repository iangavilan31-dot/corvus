import asyncio
import json
import re

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from datetime import datetime

from core.brain import brain
from core.vision import vision
from core.screen import screen
from core.memory import memory
from core.alerts import alerts
from core.config import settings
from core.router import router as ai, _get_client

router = APIRouter(prefix="/api")


# ── Spatial intent: real reasoning over the live screen state ───────────────
# The frontend sends what the user SAID plus what is actually on screen.
# The local LLM decides what to DO — it is not keyword matching.

class IntentReq(BaseModel):
    transcript: str
    panels: list = []          # [{id,type,query,url}]
    lockedId: int | None = None
    focusedId: int | None = None
    lastClosed: dict | None = None

_INTENT_SYS = """You are CORVUS, a spatial computer the user controls by voice while their hands move panels in mid-air. Decide what the user wants and reply with ONE compact JSON object, nothing else.

Action schema (pick exactly one "kind"):
- {"kind":"open","url":"<full url>"}    # quick look in the user's normal browser, THEY handle it
- {"kind":"browse","url":"<full url or empty>","instruction":"<what to do on the page or empty>","summarize":<bool>}    # the VISIBLE browser CORVUS itself operates — use this when the user wants CORVUS to DO something on a site (homework on Google Classroom https://classroom.google.com, fill a form, click into an assignment, navigate within Gmail https://mail.google.com, etc.). url to go there; instruction to act ("open the assignment about photosynthesis", "click submit", "type the answer"); summarize=true for "read me the assignment / what do I have to do".
- {"kind":"agent","goal":"<full task in one sentence>"}    # AUTONOMOUS multi-step task: CORVUS plans + acts in the browser repeatedly until done. Use for anything needing several steps ("log into X and do Y", "find the cheapest flight to Z and pull it up", "go to my classroom and open my next assignment and read it to me", "research A and summarise"). Prefer this over "browse" whenever the request implies more than one action.
- {"kind":"spawn3d","type":"brain|globe|cube|sphere|torus"}    # summon a HOLOGRAPHIC 3D OBJECT floating in front of the user — they manipulate it with their hands. "summon/spawn/show/give me a brain/globe/earth/world/cube/sphere/donut/torus". Default to "brain" if they say "summon something" without naming a shape. NEVER use create/web for these — these are physical 3D holograms in the room, not panels.
- {"kind":"unsummon","target":"brain|globe|cube|sphere|torus|all"}    # CLOSE / DISMISS / HIDE / GET RID OF a holographic 3D object in the room. "close the brain", "dismiss the globe", "get rid of the cube", "put away the sphere", "clear the room"→target="all". Use this whenever the user wants a hologram gone. Do NOT use dismiss for this — dismiss is for inline panels only.
- {"kind":"mode","action":"stretch|rotate|pluck|free"}    # enter a hand-interaction MODE on the focused hologram. "stretch" / "stretch it" / "make it bigger with my hands" → stretch (move hands apart = scale). "rotate" / "spin it" → rotate (twist hand vector). "pluck" / "pluck a memory" / "pull one out" → next pinch grabs the nearest brain particle as a floating memory. "release" / "stop" / "free" / "let go" → exit mode.
- {"kind":"homework"}    # do all homework, complete all assignments ("do my homework", "finish my homework", "complete my assignments", "do homework")
- {"kind":"system","action":"screenshot"}    # take a screenshot of the screen ("take a screenshot", "capture my screen", "screenshot this")
- {"kind":"create","type":"youtube|web|notes|memory|code","query":"<search terms or empty>","url":"<optional explicit url>"}    # an INLINE panel. Use type web ONLY for a quick Google search to glance at — NOT for apps that need login (those use "open").
- {"kind":"refine","type":"youtube|web","query":"<new search>"}        # change the FOCUSED panel in place (re-search / switch site). Use when the user references "this/that/it/the tab/the video".
- {"kind":"resize","scaleMul":<0.3-3.0>}                                 # 0.5≈"way smaller", 0.75≈"smaller", 1.3≈"bigger", 1.9≈"way bigger"
- {"kind":"move"}                                                       # move focused panel to the hand
- {"kind":"lock"}     # FREEZE / pin the focused panel so hands can't move or resize it ("lock", "freeze", "pin", "hold it still")
- {"kind":"unlock"}   # un-freeze it so it can be moved again ("unlock", "unfreeze", "release", "unpin")
- {"kind":"control","action":"pause|play|mute|unmute|restart","seek":<optional +/- seconds>}  # operate the FOCUSED video panel ("pause it","play","mute","skip 30 seconds","go back 10")
- {"kind":"summarize"}                                                   # "take notes on this", "what's this video about", "summarize this" — transcribe + summarise the focused video/page
- {"kind":"read"}                                                       # read the focused tab aloud
- {"kind":"reopen"}                                                     # bring back the panel the user just closed
- {"kind":"dismiss","all":<true|false>}
- {"kind":"none"}                                                       # the user was NOT giving CORVUS a command — do nothing

Rules:
- COMMON SENSE: speech-to-text is messy and the user rarely uses exact wording. INFER intent from sloppy/partial phrasings. "lemme see my brain", "pull the brain up", "brain" → spawn3d brain. "make that thing way bigger" → resize. "get rid of this" → dismiss/unsummon. "spin it around" → mode rotate. "blow it up bigger" → resize up. Map natural language to the closest action; do not require keywords.
- ONE command per utterance: if the user rambles ("open youtube and search lofi okay i just woke up and..."), extract ONLY the real command and the CORE query ("lofi"); ignore the rambling tail.
- Reason about CONTEXT. Pronouns ("it","this","that") = the focused/locked panel. "don't close it, reopen it" => kind "reopen". "lock it" => "lock" (never dismiss).
- If the user is clearly just talking / thinking out loud / misheard noise, return {"kind":"none"}. Be conservative — doing nothing is better than a wrong action.
- "open youtube and search lofi" => create youtube query "lofi". A bare domain like "youtube.com" => create that surface.
- "pull up my homework on google classroom" => {"kind":"browse","url":"https://classroom.google.com"} (CORVUS will operate it). "complete the assignment about X" => {"kind":"browse","instruction":"open the assignment about X"}. "what do I have to do / read me the assignment" => {"kind":"browse","summarize":true}. "just open gmail so I can look" => {"kind":"open","url":"https://mail.google.com"}. "take a screenshot" => system screenshot.
- Use "open" for real apps the user wants to actually use; use "create"/"web" only for a throwaway Google glance.
- Never invent a query from filler like "in a tab" or "right here".
- "query" must be ONLY the core search terms. Drop filler words: "play some lofi"→"lofi", "look up a good pasta recipe"→"good pasta recipe", "search for like the weather"→"weather".
Return ONLY the JSON."""

def _clean_q(q):
    if not isinstance(q, str):
        return q
    q = re.sub(r"^(?:some|a|an|the|me|some\s+kind\s+of|some\s+sort\s+of|kinda|like|just|play|put\s+on|find|search\s+for|look\s+up)\s+",
               "", q.strip(), flags=re.I)
    return re.sub(r"\s+", " ", q).strip()


class SystemReq(BaseModel):
    action: str
    url: str | None = None


@router.post("/system")
async def system_action(req: SystemReq):
    """Real machine access the user explicitly asked CORVUS for:
    open a real site/app in their browser, or take a screenshot."""
    import os
    import webbrowser
    from datetime import datetime as _dt

    if req.action == "open_url" and req.url:
        url = req.url if req.url.startswith("http") else "https://" + req.url
        try:
            webbrowser.open(url, new=2)
            return JSONResponse({"ok": True, "opened": url})
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)})

    if req.action == "screenshot":
        try:
            import mss
            import mss.tools
            outdir = os.path.join(os.path.expanduser("~"), "Pictures", "CORVUS")
            os.makedirs(outdir, exist_ok=True)
            path = os.path.join(outdir, f"CORVUS_{_dt.now():%Y%m%d_%H%M%S}.png")
            with mss.mss() as sct:
                grab = sct.grab(sct.monitors[0])      # all monitors
                mss.tools.to_png(grab.rgb, grab.size, output=path)
            return JSONResponse({"ok": True, "saved": path})
        except Exception as e:
            return JSONResponse({"ok": False, "error": str(e)})

    return JSONResponse({"ok": False, "error": f"unknown action {req.action}"})


@router.get("/observer/status")
async def observer_status():
    from core.ambient_observer import observer
    return JSONResponse(observer.status())


@router.post("/observer/pause")
async def observer_pause():
    from core.ambient_observer import observer
    observer.pause()
    return JSONResponse({"ok": True, "paused": True})


@router.post("/observer/resume")
async def observer_resume():
    from core.ambient_observer import observer
    observer.resume()
    return JSONResponse({"ok": True, "paused": False})


@router.get("/timeline")
async def timeline(day: str = "today"):
    """Return today's (or a given date's) timeline entries as parsed objects
    and the raw markdown. Read straight from the Obsidian session file."""
    import os
    from pathlib import Path
    if day == "today":
        date_str = datetime.now().strftime("%Y-%m-%d")
    else:
        date_str = day
    vault_dir = Path(settings.vault_path).expanduser().resolve()
    p = vault_dir / "Sessions" / f"{date_str}.md"
    if not p.exists():
        return JSONResponse({"date": date_str, "exists": False,
                             "entries": [], "markdown": ""})
    try:
        raw = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return JSONResponse({"date": date_str, "error": str(e),
                             "exists": True, "entries": [], "markdown": ""})
    # Parse `- \`HH:MM:SS\` **[CATEGORY]** content` lines.
    entries = []
    for line in raw.splitlines():
        m = re.match(r"^- `([\d:]+)`\s+\*\*\[([^\]]+)\]\*\*\s+(.+)$", line)
        if m:
            entries.append({"time": m.group(1),
                            "category": m.group(2).lower(),
                            "text": m.group(3).strip()})
    return JSONResponse({"date": date_str, "exists": True,
                         "entries": entries, "markdown": raw[-12000:]})


@router.get("/memories")
async def memories(limit: int = 400):
    """The user's REAL Obsidian vault, served as a flat list of memory nodes.
    Each one becomes a glowing particle in the brain hologram — pluck it and
    you've got the actual note in your hands."""
    try:
        from core.obsidian_brain import obsidian_brain
        g = obsidian_brain.serve_graph(view='global', max_nodes=limit)
        nodes = g.get('nodes', [])
        return JSONResponse({"count": len(nodes), "memories": [
            {
                "id": n.get('id'), "label": n.get('label') or n.get('id'),
                "type": n.get('type', 'note'),
                "weight": float(n.get('weight', 0.5)),
                "tags": n.get('tags', []),
                "color": n.get('color', '#7fcdff'),
            } for n in nodes if n.get('id')
        ]})
    except Exception as e:
        return JSONResponse({"count": 0, "memories": [], "error": str(e)})


@router.get("/brain/graph")
async def brain_graph(limit: int = 4000, k: int = 3):
    """Nodes + SEMANTIC edges for the spatial brain — every vault note as a
    colored particle, connected to its nearest neighbors in meaning-space.
    Edges come from the embeddings cache (instant once built)."""
    try:
        from core.obsidian_brain import obsidian_brain
        from core.semantic_memory import semantic_memory
        g = obsidian_brain.serve_graph(view='global', max_nodes=limit)
        nodes = [
            {
                "id": n.get('id'), "label": n.get('label') or n.get('id'),
                "type": n.get('type', 'note'),
                "weight": float(n.get('weight', 0.5)),
                "tags": n.get('tags', []),
            } for n in g.get('nodes', []) if n.get('id')
        ]
        edges = await asyncio.to_thread(semantic_memory.graph_edges, k)
        # Only edges whose both ends are served nodes
        ids = {n["id"] for n in nodes}
        edges = [e for e in edges if e["a"] in ids and e["b"] in ids]
        return JSONResponse({
            "count": len(nodes), "nodes": nodes,
            "edge_count": len(edges), "edges": edges,
            "semantic": semantic_memory.stats(),
        })
    except Exception as e:
        return JSONResponse({"count": 0, "nodes": [], "edges": [], "error": str(e)})


@router.get("/projects/pulse")
async def projects_pulse():
    """What CORVUS knows about project activity — current project + today's
    per-project change counts across the entire workspace."""
    try:
        from core.project_pulse import project_pulse
        return JSONResponse({"ok": True, **project_pulse.status()})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)})


@router.get("/memory")
async def memory_content(id: str):
    """The REAL content behind a brain particle — title, body, the day it's
    from, plus SEMANTIC related memories (real meaning-based connections)."""
    try:
        from core.obsidian_brain import obsidian_brain
        d = obsidian_brain.get_content(id)
        if not d:
            return JSONResponse({"ok": False, "error": "not found"})
        # Prefer semantic connections (embedding similarity). Fall back to the
        # structural ones (wikilinks/tags) if embeddings aren't ready yet.
        try:
            from core.semantic_memory import semantic_memory
            sem = semantic_memory.related(id, k=6)
            if sem:
                d["connections"] = sem
                d["connection_count"] = len(sem)
                d["semantic"] = True
            # Lazy auto-build: if the graph isn't built yet, start it now in the
            # background so connections appear over the next minute. Zero setup.
            st = semantic_memory.stats()
            if st["embedded"] == 0 and not st["building"]:
                from core.obsidian_brain import obsidian_brain
                async def _kick():
                    nodes = await asyncio.to_thread(obsidian_brain.all_for_embedding)
                    for _ in range(40):
                        b = semantic_memory.stats()["embedded"]
                        await semantic_memory.ensure_built(nodes)
                        if semantic_memory.stats()["embedded"] == b:
                            break
                asyncio.create_task(_kick())
        except Exception:
            pass
        return JSONResponse({"ok": True, **d})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)})


@router.post("/memory/build")
async def memory_build():
    """Build/refresh the semantic memory graph (embeds new memories). Runs in
    the background, incrementally — safe to call anytime."""
    async def _bg():
        try:
            from core.obsidian_brain import obsidian_brain
            from core.semantic_memory import semantic_memory
            nodes = await asyncio.to_thread(obsidian_brain.all_for_embedding)
            # Loop until everything is embedded (batched inside ensure_built).
            for _ in range(40):
                before = semantic_memory.stats()["embedded"]
                await semantic_memory.ensure_built(nodes)
                after = semantic_memory.stats()["embedded"]
                if after == before:
                    break
        except Exception as e:
            print(f"[CORVUS Semantic] build error: {e}")
    asyncio.create_task(_bg())
    from core.semantic_memory import semantic_memory
    return JSONResponse({"ok": True, "stats": semantic_memory.stats()})


@router.get("/memory/build/status")
async def memory_build_status():
    from core.semantic_memory import semantic_memory
    return JSONResponse(semantic_memory.stats())


@router.get("/briefing")
async def briefing():
    """Daily Command Center — a calm, alive summary when NOVA opens: what you
    did recently, fresh memories, and projects that have gone quiet."""
    import time as _t
    from datetime import datetime as _dt
    out = {"greeting": "", "today": [], "recent": [], "stalled": [], "stats": {}}
    try:
        from core.obsidian_brain import obsidian_brain
        nodes = list(obsidian_brain._nodes.values())
        now = _t.time()
        # time-of-day greeting
        hr = _dt.now().hour
        part = "Morning" if hr < 12 else "Afternoon" if hr < 18 else "Evening"
        out["greeting"] = f"Good {part.lower()}, {settings.user_name}."
        # most recently touched memories (real, non-meta)
        meta = {"memory", "claude", "corvus-index", "about me", "readme"}
        real = [n for n in nodes if n.label.strip().lower() not in meta]
        recent = sorted(real, key=lambda n: n.modified_ts, reverse=True)[:5]
        def _clean(lbl):
            import re as _re
            lbl = _re.sub(r'^(?:ChatGPT|Claude)__', '', lbl)
            lbl = _re.sub(r'__[0-9a-f]{6,}$', '', lbl)
            return lbl.replace('_', ' ').strip()
        out["recent"] = [{"title": _clean(n.label),
                          "day": _dt.fromtimestamp(n.modified_ts).strftime('%b %d')} for n in recent]
        # stalled projects: project-type notes untouched > 7 days
        proj = [n for n in real if n.cluster.lower() in ('projects', 'project') or 'project' in n.label.lower()]
        stalled = [n for n in proj if now - n.modified_ts > 7 * 86400]
        stalled.sort(key=lambda n: n.modified_ts)
        out["stalled"] = [{"title": _clean(n.label),
                           "days": int((now - n.modified_ts) / 86400)} for n in stalled[:4]]
        out["stats"] = {"memories": len(nodes)}
    except Exception as e:
        out["error"] = str(e)
    # today's observer timeline
    try:
        from core.obsidian import vault
        logs = await vault.get_recent_logs(limit=6)
        out["today"] = [{"text": (l.get('content') or '')[:120]} for l in (logs or [])][:5]
    except Exception:
        pass
    # saved workflows count
    try:
        from core.workflow_learner import workflow_learner
        out["stats"]["workflows"] = len(workflow_learner.list())
    except Exception:
        pass
    return JSONResponse(out)


@router.get("/yt")
async def yt_resolve(q: str):
    """Resolve a YouTube search query → first video id, SERVER-SIDE.
    No CORS, fast, reliable — unlike browser scraping through proxies."""
    import urllib.parse
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
    try:
        client = await _get_client()
        r = await client.get(url, timeout=12.0, headers={
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/124.0 Safari/537.36"),
            "Accept-Language": "en-US,en;q=0.9",
        })
        m = re.search(r'"videoId":"([\w-]{11})"', r.text)
        if m:
            return JSONResponse({"videoId": m.group(1)})
    except Exception as e:
        return JSONResponse({"videoId": None, "error": str(e)})
    return JSONResponse({"videoId": None})


class BrowseReq(BaseModel):
    instruction: str | None = None
    url: str | None = None
    summarize: bool = False
    confirm: bool = False

# Irreversible / account-affecting steps: CORVUS still does them, but it
# pauses for an explicit "yes" first so the watching user can stop a mistake.
_IRREVERSIBLE = re.compile(
    r"\b(submit|turn ?in|hand ?in|pay|buy|purchase|checkout|delete|remove|"
    r"send|post|publish|place order|confirm order)\b", re.I)


@router.post("/browse")
async def browse(req: BrowseReq):
    """Drive the VISIBLE browser CORVUS controls — the user watches it act."""
    from core.browser_pilot import browser_pilot
    if not browser_pilot.available:
        return JSONResponse({"ok": False, "error": "Playwright unavailable. Run: playwright install chromium"})
    instr = (req.instruction or "").strip()
    if instr and _IRREVERSIBLE.search(instr) and not req.confirm:
        return JSONResponse({"ok": False, "needsConfirm": True,
                             "summary": f"About to: “{instr}”. Say “yes do it” to confirm."})
    try:
        if not browser_pilot.is_open:
            await browser_pilot.start()
        did = ""
        if req.url:
            r = await browser_pilot.execute(f"go to {req.url}")
            did = r.action_taken
        if instr:
            r = await browser_pilot.execute(instr)
            did = r.action_taken
        page = getattr(browser_pilot, "_page", None)
        text, url = "", ""
        if page is not None:
            url = page.url
            try:
                text = (await page.inner_text("body"))[:7000]
            except Exception:
                text = ""
        out = {"ok": True, "url": url, "did": did}
        if req.summarize and text:
            s = await ai.chat(
                [{"role": "system", "content": "Summarise this page for the user. If it's an assignment, state exactly what they must do, due date if present, then key points. Tight, plain text."},
                 {"role": "user", "content": text}],
                max_tokens=320, temperature=0.3)
            out["summary"] = (s or "").strip()
        return JSONResponse(out)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)})


class AgentReq(BaseModel):
    goal: str
    auto: bool = True          # autonomous: no per-step confirmation
    max_steps: int = 8
    confirm: bool = False      # user said "yes do it" to a gated step


@router.post("/agent")
async def agent(req: AgentReq):
    """Autonomous loop: the LLM plans one browser action at a time, watches
    the result, repeats until the goal is done. The user can run this
    unsupervised (auto=True). Visible browser — they can watch if they want."""
    from core.browser_pilot import browser_pilot
    if not browser_pilot.available:
        return JSONResponse({"ok": False, "error": "Playwright unavailable."})
    if not browser_pilot.is_open:
        await browser_pilot.start()

    log: list[str] = []
    sys = (
        "You drive a real web browser to accomplish the user's GOAL. Each turn "
        "you get the current URL and visible page text. Reply with ONE JSON "
        'object: {"instruction":"<ONE concrete action>","done":false,'
        '"say":"<≤8-word status>"}. The instruction MUST be one of exactly '
        "these forms: 'go to <url>' | 'click <visible text or element>' | "
        "'type <text> into <field>' | 'press Enter' | 'scroll down'. "
        "NEVER say vague things like 'open web browser'. If the visible page "
        "already satisfies the GOAL, set done=true. One step. Be decisive."
    )
    page = getattr(browser_pilot, "_page", None)

    # Seed navigation deterministically: if the goal names a URL or a known
    # site, go there first so the loop starts ON the right page (the local
    # planner is unreliable at the initial "navigate" step).
    KNOWN = {
        "classroom": "https://classroom.google.com", "gmail": "https://mail.google.com",
        "email": "https://mail.google.com", "drive": "https://drive.google.com",
        "docs": "https://docs.google.com", "calendar": "https://calendar.google.com",
        "youtube": "https://www.youtube.com", "github": "https://github.com",
        "wikipedia": "https://en.wikipedia.org", "google": "https://www.google.com",
        "amazon": "https://www.amazon.com", "reddit": "https://www.reddit.com",
    }
    gl = req.goal.lower()
    seed = None
    um = re.search(r"https?://[^\s'\"]+|\b[a-z0-9-]+\.(?:com|org|net|io|edu|gov)\b\S*", gl)
    if um:
        seed = um.group(0) if um.group(0).startswith("http") else "https://" + um.group(0)
    else:
        for k, v in KNOWN.items():
            if k in gl:
                seed = v
                break
    if seed:
        r = await browser_pilot.execute(f"go to {seed}")
        log.append(f"open {seed} — {'ok' if r.success else r.error}")

    for _ in range(max(1, min(req.max_steps, 12))):
        ctx_url = page.url if page is not None else ""
        try:
            ctx_txt = (await page.inner_text("body"))[:3500] if page is not None else ""
        except Exception:
            ctx_txt = ""
        try:
            raw = await ai.chat(
                [{"role": "system", "content": sys},
                 {"role": "user", "content": f"GOAL: {req.goal}\nURL: {ctx_url}\nPAGE:\n{ctx_txt}\n\nNext action JSON:"}],
                max_tokens=160, temperature=0.1, model=settings.agent_model)
            mj = re.search(r"\{[\s\S]*\}", raw or "")
            step = json.loads(mj.group(0)) if mj else {"done": True}
        except Exception:
            step = {"done": True, "say": "stopped"}
        if step.get("done"):
            log.append(step.get("say", "done"))
            break
        instr = (step.get("instruction") or "").strip()
        if not instr:
            break
        if (not req.auto) and _IRREVERSIBLE.search(instr) and not req.confirm:
            return JSONResponse({"ok": False, "needsConfirm": True,
                                 "summary": f"About to: “{instr}”. Say “yes do it”.",
                                 "log": log})
        r = await browser_pilot.execute(instr)
        log.append(f"{step.get('say', instr)} — {'ok' if r.success else r.error}")
        if not r.success:
            break
    final_url = page.url if page is not None else ""
    return JSONResponse({"ok": True, "log": log, "url": final_url})


@router.get("/yt_notes")
async def yt_notes(vid: str):
    """Fetch a video's captions server-side and summarise with the local
    LLM — 'take notes on this / what's this about'."""
    import html as _html
    import urllib.parse
    ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
    try:
        client = await _get_client()
        page = await client.get(
            f"https://www.youtube.com/watch?v={vid}",
            headers={"User-Agent": ua, "Accept-Language": "en-US,en;q=0.9"},
            timeout=15.0,
        )
        h = page.text
        tm = re.search(r'<title>(.*?)</title>', h)
        title = _html.unescape(tm.group(1)).replace(" - YouTube", "") if tm else "this video"
        cap = re.search(r'"baseUrl":"(https://www\.youtube\.com/api/timedtext[^"]+)"', h)
        transcript = ""
        if cap:
            cap_url = cap.group(1).encode().decode("unicode_escape")
            tr = await client.get(cap_url, headers={"User-Agent": ua}, timeout=15.0)
            parts = re.findall(r"<text[^>]*>(.*?)</text>", tr.text, re.S)
            transcript = " ".join(
                _html.unescape(re.sub(r"<[^>]+>", "", p)).strip() for p in parts
            )[:8000]
        if not transcript:
            dm = re.search(r'"shortDescription":"(.*?)","', h)
            transcript = (dm.group(1).encode().decode("unicode_escape")[:3000]
                          if dm else "")
        if not transcript:
            return JSONResponse({"title": title,
                                 "summary": "No captions or description available for this video."})
        prompt = (
            f'Video title: "{title}"\n\nContent:\n{transcript}\n\n'
            "Give concise study notes: 1 sentence on what it is about, then "
            "4-6 bullet key points. Plain text, no preamble."
        )
        summary = await ai.chat(
            [{"role": "system", "content": "You summarise videos into tight, useful notes."},
             {"role": "user", "content": prompt}],
            max_tokens=320, temperature=0.3,
        )
        return JSONResponse({"title": title, "summary": (summary or "").strip()})
    except Exception as e:
        return JSONResponse({"title": "video", "summary": f"Could not read this video ({e})."})


@router.post("/intent")
async def parse_intent(req: IntentReq):
    user = (
        f'User said: "{req.transcript}"\n'
        f'Panels on screen: {json.dumps(req.panels)[:1200]}\n'
        f'Focused panel id: {req.focusedId}\n'
        f'Locked panel id: {req.lockedId}\n'
        f'Last closed panel: {json.dumps(req.lastClosed)}\n'
        f'Respond with ONE JSON action.'
    )
    # Call Ollama with ENFORCED JSON mode so the model can't emit malformed
    # output. Fall back to the generic router + tolerant parse if needed.
    raw = ""
    try:
        client = await _get_client()
        r = await client.post(
            f"{settings.ollama_base_url}/api/chat",
            json={
                "model": settings.intent_model,
                "messages": [
                    {"role": "system", "content": _INTENT_SYS},
                    {"role": "user", "content": user},
                ],
                "stream": False,
                "format": "json",
                "keep_alive": -1,
                "options": {"temperature": 0.1, "num_predict": 200, "num_gpu": 999},
            },
            timeout=30.0,
        )
        raw = (r.json().get("message") or {}).get("content", "") if r.status_code == 200 else ""
    except Exception:
        raw = ""

    if not raw:
        try:
            raw = await ai.chat(
                [{"role": "system", "content": _INTENT_SYS},
                 {"role": "user", "content": user}],
                max_tokens=200, temperature=0.1, model=settings.intent_model,
            )
        except Exception as e:
            return JSONResponse({"kind": "none", "error": str(e)})

    data = {"kind": "none"}
    try:
        data = json.loads(raw)
    except Exception:
        m = re.search(r"\{[\s\S]*\}", raw or "")
        if m:
            frag = m.group(0)
            # repair the most common local-model slip: a key missing its
            # opening quote, e.g.  ,query":  ->  ,"query":
            frag = re.sub(r'([,{]\s*)([A-Za-z_]\w*)(\s*":)', r'\1"\2\3', frag)
            try:
                data = json.loads(frag)
            except Exception:
                data = {"kind": "none"}
    if not isinstance(data, dict) or "kind" not in data:
        data = {"kind": "none"}
    if data.get("kind") in ("create", "refine") and data.get("query"):
        data["query"] = _clean_q(data["query"])
    return JSONResponse(data)


@router.get("/status")
async def status():
    return JSONResponse({
        "status": "online",
        "version": "2.0.0",
        "user": settings.user_name,
        "uptime_start": brain.session_start.isoformat(),
        "session_minutes": round(alerts.session_minutes, 1),
        "neural_nodes": len(brain.neural_nodes),
        "memory_entries": memory.count,
        "camera": vision._camera_available,
        "screen_available": screen.available,
        "monitors": screen.monitor_count,
        "cloud_mode": settings.can_use_cloud,
        "timestamp": datetime.now().isoformat(),
    })


@router.get("/analyze")
async def trigger_analysis():
    result = await vision.analyze_now()
    return JSONResponse(result or {"error": "No frame available"})


@router.get("/screen/{monitor}")
async def read_screen(monitor: int = 0):
    ctx = await screen.analyze(monitor)
    return JSONResponse(ctx or {"error": "Screen capture unavailable"})


@router.get("/memory/search")
async def search_memory(q: str, n: int = 5, type: str = None):
    results = await memory.search(q, n=n, filter_type=type or None)
    return JSONResponse({"query": q, "results": results})


@router.get("/neural")
async def get_neural():
    return JSONResponse({"nodes": brain.neural_nodes})


# ── Workflow Learning ───────────────────────────────────────────────────────
# CORVUS watches your action stream; when an identical sequence repeats enough
# to be sure, it offers to save it. Replay by voice ("run morning setup").

class WFLogReq(BaseModel):
    key: str                        # normalized action id, e.g. "open:notes"
    label: str = ""                 # human label, e.g. "NOTES"
    payload: dict | None = None     # enough to replay the step


class WFSaveReq(BaseModel):
    name: str
    steps: list | None = None       # if omitted, saves the last detected sequence


@router.post("/workflow/log")
async def workflow_log(req: WFLogReq):
    from core.workflow_learner import workflow_learner
    suggestion = workflow_learner.record(req.key, req.label, req.payload)
    return JSONResponse({"ok": True, "suggestion": suggestion})


@router.get("/workflow/list")
async def workflow_list():
    from core.workflow_learner import workflow_learner
    return JSONResponse({"workflows": workflow_learner.list()})


@router.post("/workflow/save")
async def workflow_save(req: WFSaveReq):
    from core.workflow_learner import workflow_learner
    if req.steps:
        wf = workflow_learner.save(req.name, req.steps)
    else:
        wf = workflow_learner.save_last_suggested(req.name)
    if not wf:
        return JSONResponse({"ok": False, "error": "no recent repeated sequence to save"})
    return JSONResponse({"ok": True, "workflow": {"name": wf["name"], "steps": wf["steps"]}})


@router.get("/workflow/run/{name}")
async def workflow_run(name: str):
    from core.workflow_learner import workflow_learner
    wf = workflow_learner.get(name)
    if not wf:
        return JSONResponse({"ok": False, "error": f"no workflow named '{name}'"})
    return JSONResponse({"ok": True, "name": wf["name"], "steps": wf["steps"]})


@router.delete("/workflow/{name}")
async def workflow_delete(name: str):
    from core.workflow_learner import workflow_learner
    return JSONResponse({"ok": workflow_learner.delete(name)})


# ── Explain Reality ─────────────────────────────────────────────────────────
# Point the webcam at anything (homework, whiteboard, book, math, a diagram)
# and CORVUS observes → understands → explains/summarizes/turns into notes.

class ExplainReq(BaseModel):
    frame: str                      # base64 JPEG (no data: prefix)
    mode: str = "explain"           # explain | notes | read | summarize | math | organize
    question: str | None = None     # optional spoken question for context


_EXPLAIN_PROMPTS = {
    "explain":  "Look at what the user is showing the camera. Explain clearly and concisely what it is and what's going on. If it's a concept, build intuition. Be useful, not verbose.",
    "notes":    "Turn what's shown into clean, well-structured study notes (markdown headings + bullet points). Capture the key facts only.",
    "read":     "Read and transcribe ALL the visible text exactly as written. Preserve structure (lists, headings). Output only the text.",
    "summarize":"Summarize what's shown in 3-5 tight bullet points. Capture the essence, skip filler.",
    "math":     "There is a math problem or equation shown. Identify it, then explain the concept and walk through the solution step by step so the user actually understands it.",
    "organize": "The user is showing notes/info that's messy. Reorganize it into a clean, logical structure with headings and bullets.",
}


@router.post("/explain")
async def explain_reality(req: ExplainReq):
    base = _EXPLAIN_PROMPTS.get((req.mode or "explain").lower(), _EXPLAIN_PROMPTS["explain"])
    prompt = base
    if req.question:
        prompt += f"\n\nThe user specifically asked: \"{req.question}\""
    try:
        result = await ai.vision(req.frame, prompt)
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)})
    text = (result or "").strip()
    # Best-effort title from the first meaningful line.
    title = "What CORVUS sees"
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if len(s) > 3:
            title = s[:60]
            break
    return JSONResponse({"ok": True, "mode": req.mode, "title": title, "text": text})


# ── Memory ingestion ──────────────────────────────────────────────────────────
# Fills the brain with passive sources of meaning. Each call is idempotent;
# the ObsidianBrain indexer picks new files up on its next pass so the
# spatial brain particles update without a restart.

class IngestReq(BaseModel):
    source: str                       # "claude" | "chatgpt" | "screenshots"
    path: str | None = None           # JSON file (chats) or folder (screenshots)
    limit: int = 50                   # screenshots only
    recurse: bool = False             # screenshots only


@router.post("/ingest")
async def ingest(req: IngestReq):
    from core.ingestor import ingest_chat_export, ingest_screenshots
    src = (req.source or '').lower().strip()
    try:
        if src in ('claude', 'chatgpt'):
            if not req.path:
                return JSONResponse({'ok': False, 'error': 'path is required'})
            result = await ingest_chat_export(req.path, src)
        elif src == 'screenshots':
            if not req.path:
                return JSONResponse({'ok': False, 'error': 'path is required'})
            result = await ingest_screenshots(req.path, limit=req.limit, recurse=req.recurse)
        else:
            return JSONResponse({'ok': False, 'error': f'unknown source: {src}'})
    except Exception as e:
        return JSONResponse({'ok': False, 'error': str(e)})

    # Kick the brain indexer so new memories appear immediately.
    try:
        from core.obsidian_brain import obsidian_brain
        await asyncio.to_thread(obsidian_brain._full_index)
    except Exception:
        pass
    return JSONResponse(result)


# ── Homework Agent ─────────────────────────────────────────────────────────────

@router.post("/homework/run")
async def homework_run():
    """Start the homework agent. Non-blocking — agent runs in background."""
    from core.homework_agent import homework_agent
    if homework_agent.is_running:
        return JSONResponse({"ok": False, "error": "Homework agent is already running."})
    # Fire and forget — progress is logged; poll /homework/status to watch
    asyncio.create_task(_run_homework_bg())
    return JSONResponse({"ok": True, "message": "Homework agent started."})


async def _run_homework_bg():
    from core.homework_agent import homework_agent
    await homework_agent.run()


@router.get("/homework/status")
async def homework_status():
    from core.homework_agent import homework_agent
    report = homework_agent.last_report
    if homework_agent.is_running:
        log = report.log if report else []
        return JSONResponse({"running": True, "log": log[-20:]})
    if not report:
        return JSONResponse({"running": False, "message": "No homework run yet."})
    return JSONResponse({
        "running": False,
        "completed": len(report.completed),
        "failed": len(report.failed),
        "skipped": len(report.skipped),
        "log": report.log[-20:],
    })


@router.get("/homework/report")
async def homework_report():
    from core.homework_agent import homework_agent
    report = homework_agent.last_report
    if not report:
        return JSONResponse({"error": "No homework run yet."})
    return JSONResponse(report.to_dict())
