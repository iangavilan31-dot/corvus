import React, { useRef, useEffect, useCallback } from 'react';

interface Props {
  airMouseState?: Record<string, unknown> | null;
}

interface PulseRing {
  radius: number;
  alpha: number;
  active: boolean;
}

const TRAIL_MAX = 12;
const CYAN = '#00D4FF';
const ORANGE = '#FF6B00';

export default function AirMouseVisual(_props: Props) {
  const canvasRef      = useRef<HTMLCanvasElement>(null);
  const animRef        = useRef<number>();
  const stateRef       = useRef<Record<string, unknown> | null>(null);
  const trailRef       = useRef<{ x: number; y: number }[]>([]);
  const pulseRef       = useRef<PulseRing>({ radius: 0, alpha: 0, active: false });
  const prevClickRef   = useRef<boolean>(false);
  const rotationRef    = useRef<number>(0);
  const lastTimeRef    = useRef<number>(0);

  // Subscribe to WS events directly — no prop-driven re-renders
  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail;
      if (msg.type !== 'air_mouse_state') return;
      stateRef.current = msg.data;
      const wasClicking = prevClickRef.current;
      const nowClicking = !!msg.data?.clicking;
      if (!wasClicking && nowClicking) {
        pulseRef.current = { radius: 0, alpha: 0.9, active: true };
      }
      prevClickRef.current = nowClicking;
    };
    window.addEventListener('corvus_ws', handler);
    return () => window.removeEventListener('corvus_ws', handler);
  }, []);

  const draw = useCallback((timestamp: number) => {
    const canvas = canvasRef.current;
    if (!canvas) { animRef.current = requestAnimationFrame(draw); return; }
    const ctx = canvas.getContext('2d');
    if (!ctx) { animRef.current = requestAnimationFrame(draw); return; }

    const dt = lastTimeRef.current ? timestamp - lastTimeRef.current : 16;
    lastTimeRef.current = timestamp;

    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const am = stateRef.current;
    if (!am || !am.enabled) {
      animRef.current = requestAnimationFrame(draw);
      return;
    }

    const cx = ((am.cursor_x as number) ?? 0.5) * W;
    const cy = ((am.cursor_y as number) ?? 0.5) * H;
    const dwell   = (am.dwell_progress as number) ?? 0;
    const gesture = (am.gesture as string) ?? '';
    const monitor = am.monitor as { w?: number; h?: number } | undefined;

    // ── Trail update ────────────────────────────────────────────────────────────
    const trail = trailRef.current;
    // Only push if moved meaningfully
    const last = trail[trail.length - 1];
    if (!last || Math.hypot(cx - last.x, cy - last.y) > 1.5) {
      trail.push({ x: cx, y: cy });
      if (trail.length > TRAIL_MAX) trail.shift();
    }

    // ── Monitor boundary ────────────────────────────────────────────────────────
    if (monitor && monitor.w && monitor.h) {
      const scaleX = W / monitor.w;
      const scaleY = H / monitor.h;
      const mW = monitor.w * scaleX;
      const mH = monitor.h * scaleY;
      const mX = 0;
      const mY = 0;

      ctx.save();
      ctx.strokeStyle = 'rgba(0, 212, 255, 0.1)';
      ctx.lineWidth = 1;
      ctx.setLineDash([6, 8]);
      ctx.strokeRect(mX, mY, mW, mH);
      ctx.setLineDash([]);

      // Corner brackets
      const bL = 14;
      const corners: [number, number, number, number][] = [
        [mX, mY, 1, 1],
        [mX + mW, mY, -1, 1],
        [mX + mW, mY + mH, -1, -1],
        [mX, mY + mH, 1, -1],
      ];
      ctx.strokeStyle = 'rgba(0, 212, 255, 0.3)';
      ctx.lineWidth = 1.5;
      corners.forEach(([bx, by, sx, sy]) => {
        ctx.beginPath();
        ctx.moveTo(bx + sx * bL, by);
        ctx.lineTo(bx, by);
        ctx.lineTo(bx, by + sy * bL);
        ctx.stroke();
      });
      ctx.restore();
    }

    // ── Trail dots ──────────────────────────────────────────────────────────────
    if (trail.length > 1) {
      for (let i = 0; i < trail.length - 1; i++) {
        const t = trail[i];
        const a = (i / trail.length) * 0.45;
        ctx.beginPath();
        ctx.arc(t.x, t.y, 1.5, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(0, 212, 255, ${a})`;
        ctx.fill();
      }
    }

    // ── Dwell progress ring ─────────────────────────────────────────────────────
    if (dwell > 0) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, 16, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * dwell);
      ctx.strokeStyle = ORANGE;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.restore();
    }

    // ── Target lock diamond (dwell > 0.3) ──────────────────────────────────────
    if (dwell > 0.3) {
      rotationRef.current += dt * 0.002; // ~slow rotation
      const diamondSize = 8 + (dwell - 0.3) / 0.7 * 8; // 8→16px
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(rotationRef.current);
      ctx.strokeStyle = ORANGE;
      ctx.lineWidth = 1.5;
      ctx.globalAlpha = 0.7 + dwell * 0.3;
      ctx.beginPath();
      ctx.moveTo(0, -diamondSize);
      ctx.lineTo(diamondSize, 0);
      ctx.lineTo(0, diamondSize);
      ctx.lineTo(-diamondSize, 0);
      ctx.closePath();
      ctx.stroke();
      ctx.restore();
    }

    // ── Click pulse ring ────────────────────────────────────────────────────────
    const pulse = pulseRef.current;
    if (pulse.active) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, pulse.radius, 0, Math.PI * 2);
      ctx.strokeStyle = `rgba(0, 212, 255, ${pulse.alpha})`;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();

      pulse.radius += dt * 0.8; // expand
      pulse.alpha  -= dt * 0.025;
      if (pulse.alpha <= 0 || pulse.radius >= 40) {
        pulse.active = false;
        pulse.radius = 0;
        pulse.alpha  = 0;
      }
    }

    // ── Outer ring ──────────────────────────────────────────────────────────────
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, 20, 0, Math.PI * 2);
    ctx.strokeStyle = `rgba(0, 212, 255, 0.6)`;
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.restore();

    // ── Cross hairs ─────────────────────────────────────────────────────────────
    const crossOffsets: [number, number][] = [[0, -1], [0, 1], [-1, 0], [1, 0]];
    ctx.save();
    ctx.strokeStyle = `rgba(0, 212, 255, 0.75)`;
    ctx.lineWidth = 1;
    crossOffsets.forEach(([dx, dy]) => {
      // Start 4px out from center, extend 8px
      ctx.beginPath();
      ctx.moveTo(cx + dx * 4, cy + dy * 4);
      ctx.lineTo(cx + dx * (4 + 8), cy + dy * (4 + 8));
      ctx.stroke();
    });
    ctx.restore();

    // ── Inner dot ───────────────────────────────────────────────────────────────
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, 3, 0, Math.PI * 2);
    ctx.fillStyle = CYAN;
    ctx.fill();
    ctx.restore();

    // ── Gesture label ───────────────────────────────────────────────────────────
    if (gesture) {
      ctx.save();
      ctx.font = '10px "Share Tech Mono", monospace';
      ctx.fillStyle = CYAN;
      ctx.shadowColor = CYAN;
      ctx.shadowBlur = 6;
      ctx.textAlign = 'center';
      ctx.fillText(gesture.toUpperCase(), cx, cy + 36);
      ctx.restore();
    }

    animRef.current = requestAnimationFrame(draw);
  }, []);

  // Resize canvas to viewport
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const resize = () => {
      canvas.width  = window.innerWidth;
      canvas.height = window.innerHeight;
    };
    resize();
    window.addEventListener('resize', resize);
    return () => window.removeEventListener('resize', resize);
  }, []);

  // Start / stop rAF loop
  useEffect(() => {
    animRef.current = requestAnimationFrame(draw);
    return () => {
      if (animRef.current) cancelAnimationFrame(animRef.current);
    };
  }, [draw]);

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'absolute',
        inset: 0,
        pointerEvents: 'none',
        zIndex: 25,
      }}
    />
  );
}
