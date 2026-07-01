import React, { useRef, useEffect, useCallback, useState } from 'react';

// MediaPipe hand skeleton connections
const CONNECTIONS: [number, number][] = [
  [0,1],[1,2],[2,3],[3,4],
  [0,5],[5,6],[6,7],[7,8],
  [0,9],[9,10],[10,11],[11,12],
  [0,13],[13,14],[14,15],[15,16],
  [0,17],[17,18],[18,19],[19,20],
  [5,9],[9,13],[13,17],
];

const FINGERTIPS = new Set([4,8,12,16,20]);
const WRIST = 0;

interface HandData {
  gesture: string;
  confidence: number;
  hand: string;
  landmarks: [number, number, number][];
}

interface AirMouseStateData {
  enabled: boolean;
  is_pinching: boolean;
  is_dragging: boolean;
  is_scrolling: boolean;
  click_progress: number;
  calibrating: boolean;
  calib_step: number;
  calib_corner: string;
  fingertip_x: number;
  fingertip_y: number;
  cursor_x: number;
  cursor_y: number;
  last_action: string;
  monitors?: { index: number; width: number; height: number; left: number; top: number; primary: boolean }[];
}

interface HandTrackingOverlayProps {
  enabled: boolean;
  debugMode?: boolean;
}

interface TrailPoint { x: number; y: number; ts: number; }

const TRAIL_MAX = 20;
const TRAIL_FADE_MS = 500;
const DRAG_COLOR  = 'rgba(255, 107, 0,';
const CLICK_COLOR = 'rgba(0, 255, 144,';
const BASE_COLOR  = 'rgba(255, 184, 0,';
const SCROLL_COLOR = 'rgba(180, 100, 255,';

export default function HandTrackingOverlay({
  enabled, debugMode = false,
}: HandTrackingOverlayProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef    = useRef<HTMLCanvasElement>(null);
  const animRef      = useRef<number>();
  const handsRef     = useRef<HandData[]>([]);
  const amRef        = useRef<AirMouseStateData | null>(null);
  const trailsRef    = useRef<Map<number, TrailPoint[]>>(new Map());
  const dragPathRef  = useRef<{ x: number; y: number }[]>([]);
  const [gestureFlash, setGestureFlash] = useState('');
  const flashTimerRef = useRef<ReturnType<typeof setTimeout>>();

  // Subscribe to WS events directly — eliminates prop-driven re-renders
  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail;
      if (msg.type === 'hand_landmarks') {
        const hands: HandData[] = msg.data.hands ?? [];
        handsRef.current = hands;
        if (hands.length) {
          const g = hands[0].gesture;
          // Only show flash for action gestures, not every intermediate state
          const ACTION_LABELS: Record<string, string> = {
            open_palm: 'WAKE', fist: 'SLEEP', thumbs_up: 'CONFIRM', pinch: 'CLICK',
          };
          if (g && ACTION_LABELS[g]) {
            const label = ACTION_LABELS[g];
            setGestureFlash(prev => {
              if (prev === label) return prev; // same gesture — don't retrigger
              clearTimeout(flashTimerRef.current);
              flashTimerRef.current = setTimeout(() => setGestureFlash(''), 2000);
              return label;
            });
          }
        }
      }
      if (msg.type === 'air_mouse_state') {
        const am: AirMouseStateData = msg.data;
        amRef.current = am;
        if (am?.is_dragging && canvasRef.current) {
          const c = canvasRef.current;
          dragPathRef.current.push({
            x: am.fingertip_x * c.width,
            y: am.fingertip_y * c.height,
          });
          if (dragPathRef.current.length > 60) dragPathRef.current.shift();
        } else {
          dragPathRef.current = [];
        }
      }
    };
    window.addEventListener('corvus_ws', handler);
    return () => window.removeEventListener('corvus_ws', handler);
  }, []);

  // Keep canvas sized to container
  useEffect(() => {
    const canvas = canvasRef.current;
    const container = containerRef.current;
    if (!canvas || !container) return;
    const ro = new ResizeObserver(() => {
      canvas.width = container.clientWidth;
      canvas.height = container.clientHeight;
    });
    ro.observe(container);
    canvas.width = container.clientWidth;
    canvas.height = container.clientHeight;
    return () => ro.disconnect();
  }, []);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) { animRef.current = requestAnimationFrame(draw); return; }
    const ctx = canvas.getContext('2d');
    if (!ctx) { animRef.current = requestAnimationFrame(draw); return; }

    const W = canvas.width;
    const H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const now = Date.now();
    const currentHands = handsRef.current;
    const am = amRef.current;

    const accentColor = am?.is_dragging ? DRAG_COLOR
      : am?.is_scrolling ? SCROLL_COLOR
      : am?.is_pinching ? CLICK_COLOR
      : BASE_COLOR;

    // ── Monitor outlines (when air mouse active) ──────────────────────────────
    if (am?.enabled && am.monitors && am.monitors.length > 1) {
      // Sketch secondary monitor boundaries relative to primary
      // (visual hint only — viewport-normalised)
      am.monitors.forEach((mon, i) => {
        if (!mon.primary) {
          ctx.strokeStyle = 'rgba(255,184,0,0.12)';
          ctx.lineWidth = 1;
          ctx.setLineDash([4, 6]);
          // Simplified boundary sketch in top-right corner
          const bx = W - 80; const by = 8; const bw = 70; const bh = 50;
          ctx.strokeRect(bx, by, bw, bh);
          ctx.setLineDash([]);
          ctx.fillStyle = 'rgba(255,184,0,0.35)';
          ctx.font = '7px Share Tech Mono';
          ctx.fillText(`MON ${mon.index}`, bx + 4, by + 12);
        }
      });
    }

    // ── Per-hand rendering ────────────────────────────────────────────────────
    currentHands.forEach((hand, handIdx) => {
      const lm = hand.landmarks;
      if (!lm || lm.length < 21) return;

      const px = (nx: number) => nx * W;
      const py = (ny: number) => ny * H;

      // Palm center (average of landmark 0,5,9,13,17)
      const palmIdxs = [0, 5, 9, 13, 17];
      const palmX = palmIdxs.reduce((s, i) => s + px(lm[i][0]), 0) / palmIdxs.length;
      const palmY = palmIdxs.reduce((s, i) => s + py(lm[i][1]), 0) / palmIdxs.length;

      // ── Skeleton connections — single pass, thumb accent ──────────────────
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      CONNECTIONS.forEach(([a, b]) => {
        if (a > 4 && b > 4) { ctx.moveTo(px(lm[a][0]), py(lm[a][1])); ctx.lineTo(px(lm[b][0]), py(lm[b][1])); }
      });
      ctx.strokeStyle = `${accentColor}0.7)`;
      ctx.stroke();
      ctx.beginPath();
      CONNECTIONS.forEach(([a, b]) => {
        if (a <= 4 || b <= 4) { ctx.moveTo(px(lm[a][0]), py(lm[a][1])); ctx.lineTo(px(lm[b][0]), py(lm[b][1])); }
      });
      ctx.strokeStyle = 'rgba(255,107,0,0.7)';
      ctx.stroke();

      // ── Joint dots ───────────────────────────────────────────────────────
      lm.forEach((point, i) => {
        const x = px(point[0]); const y = py(point[1]);
        const z = point[2];
        const da = Math.max(0.4, 1 - Math.abs(z) * 5);
        let r = 2.5;
        let col = accentColor;
        if (i === WRIST) { r = 5; col = 'rgba(255,240,200,'; }
        else if (FINGERTIPS.has(i)) { r = i === 8 ? 5.5 : 4; }

        // Glow — flat fill avoids per-landmark gradient allocation
        ctx.beginPath(); ctx.arc(x, y, r * 3.5, 0, Math.PI * 2);
        ctx.fillStyle = `${col}${(da * 0.15).toFixed(2)})`; ctx.fill();

        // Core
        ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = `${col}${da.toFixed(2)})`; ctx.fill();
      });

      // ── Palm center dot ───────────────────────────────────────────────────
      ctx.beginPath(); ctx.arc(palmX, palmY, 3, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(255,184,0,0.4)'; ctx.fill();
      // Palm ring
      ctx.beginPath(); ctx.arc(palmX, palmY, 12, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(255,184,0,0.12)'; ctx.lineWidth = 1; ctx.stroke();

      // ── Confidence ring around wrist ──────────────────────────────────────
      const wx = px(lm[0][0]); const wy = py(lm[0][1]);
      const ringR = 18;
      if (hand.gesture && hand.confidence > 0.5) {
        ctx.beginPath();
        ctx.arc(wx, wy, ringR, -Math.PI/2, -Math.PI/2 + Math.PI*2*hand.confidence);
        ctx.strokeStyle = `${accentColor}0.6)`; ctx.lineWidth = 2; ctx.stroke();
        ctx.beginPath();
        ctx.arc(wx, wy, ringR, -Math.PI/2 + Math.PI*2*hand.confidence, -Math.PI/2 + Math.PI*2);
        ctx.strokeStyle = `${accentColor}0.1)`; ctx.lineWidth = 2; ctx.stroke();
      }

      // ── Index fingertip highlight ─────────────────────────────────────────
      const tipX = px(lm[8][0]); const tipY = py(lm[8][1]);
      const tipR = 5;
      ctx.beginPath(); ctx.arc(tipX, tipY, tipR, 0, Math.PI * 2);
      ctx.fillStyle = `${accentColor}0.9)`; ctx.fill();

      // ── Air click ring (dwell fill) ───────────────────────────────────────
      if (am?.is_pinching && am.click_progress > 0) {
        const cp = am.click_progress;
        // Background ring
        ctx.beginPath();
        ctx.arc(tipX, tipY, tipR + 6, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(0,255,144,0.1)'; ctx.lineWidth = 3; ctx.stroke();
        // Fill arc
        ctx.beginPath();
        ctx.arc(tipX, tipY, tipR + 6, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * cp);
        ctx.strokeStyle = `rgba(0,255,144,${0.6 + cp * 0.4})`; ctx.lineWidth = 3; ctx.stroke();
      }

      // ── Pinch point indicator ─────────────────────────────────────────────
      if (am?.is_pinching || (hand.gesture === 'pinch')) {
        const tx = px(lm[4][0]); const ty = py(lm[4][1]);  // thumb tip
        const ix = px(lm[8][0]); const iy = py(lm[8][1]);  // index tip
        ctx.beginPath(); ctx.moveTo(tx, ty); ctx.lineTo(ix, iy);
        ctx.strokeStyle = 'rgba(0,255,144,0.5)'; ctx.lineWidth = 1.5;
        ctx.setLineDash([2, 2]); ctx.stroke(); ctx.setLineDash([]);
      }

      // ── Virtual pointing ray (point gesture) ─────────────────────────────
      if (hand.gesture === 'point') {
        const base = lm[5];
        const tip  = lm[8];
        const dx = tip[0] - base[0]; const dy = tip[1] - base[1];
        const len = Math.hypot(dx, dy);
        if (len > 0.01) {
          const nx = dx / len; const ny = dy / len;
          const extX = tipX + nx * 150; const extY = tipY + ny * 150;
          // Gradient ray
          const rayGrd = ctx.createLinearGradient(tipX, tipY, extX, extY);
          rayGrd.addColorStop(0, 'rgba(0,255,144,0.5)');
          rayGrd.addColorStop(1, 'rgba(0,255,144,0)');
          ctx.beginPath(); ctx.moveTo(tipX, tipY); ctx.lineTo(extX, extY);
          ctx.strokeStyle = rayGrd; ctx.lineWidth = 1.5;
          ctx.setLineDash([6, 4]); ctx.stroke(); ctx.setLineDash([]);
        }
      }

      // ── Scroll mode arc ───────────────────────────────────────────────────
      if (hand.gesture === 'peace' || am?.is_scrolling) {
        const midTip = { x: px(lm[12][0]), y: py(lm[12][1]) };
        ctx.beginPath(); ctx.arc(midTip.x, midTip.y, 10, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(180,100,255,0.6)'; ctx.lineWidth = 1.5; ctx.stroke();
        // Up/down arrows
        const arrowY = midTip.y;
        ctx.fillStyle = 'rgba(180,100,255,0.7)';
        ctx.font = '10px Share Tech Mono';
        ctx.fillText('↑↓', midTip.x + 14, arrowY + 4);
      }

      // ── Debug ─────────────────────────────────────────────────────────────
      if (debugMode) {
        ctx.fillStyle = 'rgba(255,255,100,0.6)';
        ctx.font = '8px Share Tech Mono';
        lm.forEach((p, i) => {
          ctx.fillText(String(i), px(p[0]) + 5, py(p[1]) - 3);
        });
        ctx.fillStyle = 'rgba(255,184,0,0.8)';
        ctx.font = 'bold 9px Share Tech Mono';
        ctx.fillText(
          `${hand.hand.toUpperCase()} · ${hand.gesture || 'none'} · ${(hand.confidence*100).toFixed(0)}%`,
          wx + 22, wy + 4,
        );
      }
    });

    // ── Drag path visualization ───────────────────────────────────────────────
    const dragPath = dragPathRef.current;
    if (dragPath.length > 1 && am?.is_dragging) {
      ctx.beginPath();
      ctx.moveTo(dragPath[0].x, dragPath[0].y);
      dragPath.forEach(p => ctx.lineTo(p.x, p.y));
      ctx.strokeStyle = 'rgba(255,107,0,0.35)';
      ctx.lineWidth = 2; ctx.setLineDash([3, 5]); ctx.stroke(); ctx.setLineDash([]);
      // Arrow at current end
      const last = dragPath[dragPath.length - 1];
      ctx.fillStyle = 'rgba(255,107,0,0.6)';
      ctx.beginPath(); ctx.arc(last.x, last.y, 4, 0, Math.PI * 2); ctx.fill();
    }

    // ── Calibration overlay ───────────────────────────────────────────────────
    if (am?.calibrating) {
      ctx.fillStyle = 'rgba(0,0,0,0.35)';
      ctx.fillRect(0, 0, W, H);

      const corner = am.calib_corner;
      const step   = am.calib_step;
      const cx: Record<string, [number, number]> = {
        'top-left':     [30, 30],
        'top-right':    [W - 30, 30],
        'bottom-right': [W - 30, H - 30],
        'bottom-left':  [30, H - 30],
      };
      const [bx, by] = cx[corner] ?? [W / 2, H / 2];

      // Blinking target
      const blink = Math.sin(now * 0.01) > 0;
      if (blink) {
        ctx.strokeStyle = 'rgba(0,255,144,0.9)'; ctx.lineWidth = 2;
        const cs2 = 16;
        ctx.strokeRect(bx - cs2 / 2, by - cs2 / 2, cs2, cs2);
        ctx.beginPath(); ctx.arc(bx, by, 4, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(0,255,144,0.9)'; ctx.fill();
      }

      ctx.fillStyle = 'rgba(255,184,0,0.9)';
      ctx.font = 'bold 12px Orbitron, monospace';
      ctx.textAlign = 'center';
      ctx.fillText(`CALIBRATION ${step + 1}/4`, W / 2, H / 2 - 12);
      ctx.font = '10px Share Tech Mono';
      ctx.fillText(`Point at ${corner.replace('-', ' ').toUpperCase()} and pinch`, W / 2, H / 2 + 8);
      ctx.textAlign = 'left';
    }

    // ── Air mouse HUD strip (bottom) ──────────────────────────────────────────
    if (am?.enabled && !am.calibrating) {
      const hudY = H - 14;
      ctx.fillStyle = 'rgba(0,0,0,0.5)';
      ctx.fillRect(0, hudY - 2, W, 16);

      const modeColor = am.is_dragging ? '#FF6B00'
        : am.is_scrolling ? '#B464FF'
        : am.is_pinching ? '#00FF90'
        : '#FFB800';

      ctx.fillStyle = modeColor;
      ctx.font = '7px Share Tech Mono';
      const modeLabel = am.is_dragging ? '⊕ DRAG'
        : am.is_scrolling ? '↕ SCROLL'
        : am.is_pinching ? '◉ CLICK'
        : '✦ CURSOR';
      ctx.fillText(`AIR MOUSE · ${modeLabel} · (${am.cursor_x},${am.cursor_y})`, 6, hudY + 9);

      // Confidence bar
      if (am.is_pinching) {
        const barW = Math.round(W * am.click_progress);
        ctx.fillStyle = 'rgba(0,255,144,0.25)';
        ctx.fillRect(0, hudY - 2, barW, 2);
      }
    }

    animRef.current = requestAnimationFrame(draw);
  }, [debugMode]);

  useEffect(() => {
    if (!enabled) {
      const c = canvasRef.current;
      c?.getContext('2d')?.clearRect(0, 0, c.width, c.height);
      if (animRef.current) cancelAnimationFrame(animRef.current);
      return;
    }
    animRef.current = requestAnimationFrame(draw);
    return () => { if (animRef.current) cancelAnimationFrame(animRef.current); };
  }, [enabled, draw]);

  return (
    <div ref={containerRef} style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
      <canvas
        ref={canvasRef}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}
      />

      {/* Gesture flash */}
      {enabled && gestureFlash && (
        <div style={{
          position: 'absolute', top: 6, left: '50%', transform: 'translateX(-50%)',
          background: 'rgba(10,8,0,0.8)', border: '1px solid rgba(255,184,0,0.4)',
          color: '#FFB800', fontFamily: 'Orbitron, monospace', fontSize: 10,
          letterSpacing: 3, padding: '3px 14px', pointerEvents: 'none', zIndex: 11,
        }}>
          {gestureFlash}
        </div>
      )}

      {/* Air mouse active badge */}
      {enabled && amRef.current?.enabled && (
        <div style={{
          position: 'absolute', top: 6, right: 6,
          background: 'rgba(0,12,20,0.75)', border: '1px solid rgba(255,107,0,0.4)',
          color: '#FF6B00', fontFamily: 'Share Tech Mono, monospace', fontSize: 8,
          letterSpacing: 2, padding: '2px 6px', pointerEvents: 'none',
        }}>
          ✦ AIR MOUSE
        </div>
      )}

      {/* Calibration prompt banner — reads from ref, no re-render needed */}
    </div>
  );
}
