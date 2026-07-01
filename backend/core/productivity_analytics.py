"""
CORVUS Productivity Analytics — tracks time, focus, and cognitive patterns.

Records:
  - Cognitive state durations (focused, debugging, fatigued, etc.)
  - Study session lengths and subjects
  - Terminal activity (commands per hour)
  - Posture quality over time
  - Design/coding actions

Generates weekly Obsidian reports:
  - Focus score (0-100)
  - Productive vs distracted time breakdown
  - Peak performance windows
  - Recommendations

Auto-generates every Sunday + on demand.
"""

import asyncio
import json
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Callable
from collections import defaultdict

ANALYTICS_PATH = Path.home() / 'Documents' / 'CORVUS' / 'productivity_analytics.json'

FOCUS_STATES = {'focused', 'debugging', 'researching'}
DISTRACTED_STATES = {'switching', 'idle'}
NEUTRAL_STATES = {'meeting', 'fatigued'}


@dataclass
class TimeBlock:
    start: float
    end: float
    state: str
    context: str = ''

    @property
    def duration_minutes(self) -> float:
        return (self.end - self.start) / 60


@dataclass
class DayRecord:
    date: str           # YYYY-MM-DD
    time_blocks: list[TimeBlock] = field(default_factory=list)
    study_sessions: list[dict] = field(default_factory=list)
    commands_run: int = 0
    posture_scores: list[float] = field(default_factory=list)
    design_actions: int = 0
    commits_made: int = 0
    focus_score: float = 0.0


class ProductivityAnalytics:
    def __init__(self):
        self._llm_fn: Optional[Callable] = None
        self._vault_dir: Optional[Path] = None
        self._records: dict[str, DayRecord] = {}
        self._current_state: str = 'idle'
        self._state_start: float = time.time()
        self._load()

    def set_llm(self, fn: Callable):
        self._llm_fn = fn

    def set_vault(self, vault: Path):
        self._vault_dir = vault

    # ── Event recording ────────────────────────────────────────────────────────

    def record_state_change(self, new_state: str, context: str = ''):
        now = time.time()
        if new_state == self._current_state:
            return
        # Close current block
        today = self._today()
        if self._current_state != 'offline':
            block = TimeBlock(start=self._state_start, end=now, state=self._current_state, context=context)
            self._get_day(today).time_blocks.append(block)
        self._current_state = new_state
        self._state_start = now

    def record_study_session(self, subject: str, duration_minutes: float, packet_name: str = ''):
        today = self._today()
        self._get_day(today).study_sessions.append({
            'subject': subject,
            'duration_minutes': duration_minutes,
            'packet': packet_name,
            'time': datetime.now().isoformat(),
        })
        self._save()

    def record_command(self):
        self._get_day(self._today()).commands_run += 1

    def record_posture(self, score: float):
        day = self._get_day(self._today())
        day.posture_scores.append(score)
        if len(day.posture_scores) > 1000:
            day.posture_scores = day.posture_scores[-1000:]

    def record_design_action(self):
        self._get_day(self._today()).design_actions += 1

    def record_commit(self):
        self._get_day(self._today()).commits_made += 1

    # ── Analytics ──────────────────────────────────────────────────────────────

    def get_today_summary(self) -> dict:
        day = self._get_day(self._today())
        return self._compute_summary(day)

    def get_week_summary(self) -> dict:
        today = datetime.now()
        days = []
        for i in range(7):
            d = (today - timedelta(days=i)).strftime('%Y-%m-%d')
            if d in self._records:
                days.append(self._compute_summary(self._records[d]))
        if not days:
            return {'error': 'No data yet'}

        total_focus = sum(d.get('focus_minutes', 0) for d in days)
        total_distracted = sum(d.get('distracted_minutes', 0) for d in days)
        avg_focus_score = sum(d.get('focus_score', 0) for d in days) / len(days)
        avg_posture = sum(d.get('avg_posture', 0) for d in days) / len(days)
        total_commits = sum(d.get('commits', 0) for d in days)
        total_commands = sum(d.get('commands', 0) for d in days)

        return {
            'days_tracked': len(days),
            'total_focus_hours': round(total_focus / 60, 1),
            'total_distracted_hours': round(total_distracted / 60, 1),
            'avg_daily_focus_score': round(avg_focus_score, 1),
            'avg_posture': round(avg_posture, 1),
            'total_commits': total_commits,
            'total_commands': total_commands,
            'daily_breakdown': days,
        }

    def _compute_summary(self, day: DayRecord) -> dict:
        focus_min = sum(b.duration_minutes for b in day.time_blocks if b.state in FOCUS_STATES)
        distracted_min = sum(b.duration_minutes for b in day.time_blocks if b.state in DISTRACTED_STATES)
        total_min = focus_min + distracted_min + sum(b.duration_minutes for b in day.time_blocks if b.state in NEUTRAL_STATES)
        focus_pct = (focus_min / total_min * 100) if total_min > 0 else 0

        avg_posture = sum(day.posture_scores) / len(day.posture_scores) if day.posture_scores else 0
        study_min = sum(s['duration_minutes'] for s in day.study_sessions)

        # Focus score: weighted combination
        focus_score = (
            focus_pct * 0.5 +
            min(avg_posture * 100, 100) * 0.2 +
            min(study_min / 60, 3) / 3 * 30
        )

        # Peak hour detection
        hour_focus: dict[int, float] = defaultdict(float)
        for b in day.time_blocks:
            if b.state in FOCUS_STATES:
                hour = datetime.fromtimestamp(b.start).hour
                hour_focus[hour] += b.duration_minutes

        peak_hour = max(hour_focus, key=hour_focus.get) if hour_focus else None

        return {
            'date': day.date,
            'focus_minutes': round(focus_min),
            'distracted_minutes': round(distracted_min),
            'focus_pct': round(focus_pct),
            'focus_score': round(focus_score),
            'avg_posture': round(avg_posture * 100),
            'study_minutes': round(study_min),
            'commits': day.commits_made,
            'commands': day.commands_run,
            'design_actions': day.design_actions,
            'peak_hour': peak_hour,
            'study_subjects': list({s['subject'] for s in day.study_sessions}),
        }

    # ── Obsidian report generation ─────────────────────────────────────────────

    async def generate_weekly_report(self) -> str:
        week = self.get_week_summary()
        if 'error' in week:
            return 'Not enough data for a weekly report yet.'

        report_md = await self._build_report_markdown(week)
        if self._vault_dir:
            await self._save_report(report_md)
        return report_md[:500]

    async def _build_report_markdown(self, week: dict) -> str:
        date_range = datetime.now().strftime('%Y-W%W')
        lines = [
            f"# CORVUS Productivity Report — {date_range}",
            f"*Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}*",
            "",
            "## Weekly Overview",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Days tracked | {week['days_tracked']} |",
            f"| Total focus time | {week['total_focus_hours']}h |",
            f"| Total distracted | {week['total_distracted_hours']}h |",
            f"| Avg focus score | {week['avg_daily_focus_score']}/100 |",
            f"| Avg posture | {week['avg_posture']}/100 |",
            f"| Commits | {week['total_commits']} |",
            f"| Terminal commands | {week['total_commands']} |",
            "",
            "## Daily Breakdown",
            "",
        ]

        for day in week.get('daily_breakdown', []):
            score = day.get('focus_score', 0)
            bar = '█' * (score // 10) + '░' * (10 - score // 10)
            lines.append(f"**{day['date']}** [{bar}] {score}/100")
            lines.append(f"  Focus: {day['focus_minutes']}m · Study: {day['study_minutes']}m · Commits: {day['commits']}")
            if day.get('peak_hour') is not None:
                lines.append(f"  Peak hour: {day['peak_hour']}:00")
            lines.append("")

        if self._llm_fn:
            recs = await self._generate_recommendations(week)
            lines += ["## CORVUS Recommendations", "", recs, ""]

        lines.append(f"#productivity #weekly")
        return '\n'.join(lines)

    async def _generate_recommendations(self, week: dict) -> str:
        if not self._llm_fn:
            return ''
        prompt = (
            f"Based on these productivity stats, give 3 specific, actionable recommendations:\n"
            f"{json.dumps(week, indent=2)}\n\n"
            "Be direct, specific, personal. No fluff. Each rec starts with a verb."
        )
        try:
            return await self._llm_fn(prompt)
        except Exception:
            return ''

    async def _save_report(self, content: str):
        if not self._vault_dir:
            return
        reports_dir = self._vault_dir / 'ProductivityReports'
        week_str = datetime.now().strftime('%Y-W%W')
        filepath = reports_dir / f"Productivity {week_str}.md"
        def _write():
            reports_dir.mkdir(parents=True, exist_ok=True)
            filepath.write_text(content, encoding='utf-8')
        await asyncio.to_thread(_write)
        print(f"[Productivity] Report saved: {filepath}")

    # ── Persistence ────────────────────────────────────────────────────────────

    def _get_day(self, date_str: str) -> DayRecord:
        if date_str not in self._records:
            self._records[date_str] = DayRecord(date=date_str)
        return self._records[date_str]

    def _today(self) -> str:
        return datetime.now().strftime('%Y-%m-%d')

    def _save(self):
        ANALYTICS_PATH.parent.mkdir(parents=True, exist_ok=True)
        # Keep only last 90 days
        cutoff = (datetime.now() - timedelta(days=90)).strftime('%Y-%m-%d')
        trimmed = {k: v for k, v in self._records.items() if k >= cutoff}
        data = {}
        for date, day in trimmed.items():
            data[date] = {
                'date': day.date,
                'time_blocks': [{'start': b.start, 'end': b.end, 'state': b.state} for b in day.time_blocks[-200:]],
                'study_sessions': day.study_sessions[-50:],
                'commands_run': day.commands_run,
                'posture_scores': day.posture_scores[-200:],
                'design_actions': day.design_actions,
                'commits_made': day.commits_made,
            }
        try:
            ANALYTICS_PATH.write_text(json.dumps(data, indent=2), encoding='utf-8')
        except Exception as e:
            print(f"[Productivity] Save error: {e}")

    def _load(self):
        if not ANALYTICS_PATH.exists():
            return
        try:
            data = json.loads(ANALYTICS_PATH.read_text(encoding='utf-8'))
            for date_str, d in data.items():
                day = DayRecord(
                    date=d['date'],
                    commands_run=d.get('commands_run', 0),
                    posture_scores=d.get('posture_scores', []),
                    design_actions=d.get('design_actions', 0),
                    commits_made=d.get('commits_made', 0),
                    study_sessions=d.get('study_sessions', []),
                    time_blocks=[
                        TimeBlock(start=b['start'], end=b['end'], state=b['state'])
                        for b in d.get('time_blocks', [])
                    ],
                )
                self._records[date_str] = day
            print(f"[Productivity] Loaded {len(self._records)} days of data")
        except Exception as e:
            print(f"[Productivity] Load error: {e}")


productivity = ProductivityAnalytics()
