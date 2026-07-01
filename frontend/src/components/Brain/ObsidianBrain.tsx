import { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { OrbitControls, Billboard, Text, Html } from '@react-three/drei';
import * as THREE from 'three';

// ── Types ──────────────────────────────────────────────────────────────────────

interface BrainNode {
  id: string;
  label: string;
  type: string;
  tags: string[];
  weight: number;
  color: string;
  x: number;
  y: number;
  z: number;
  cluster?: string;
}

interface BrainEdge {
  source: string;
  target: string;
  type: string;
  weight: number;
}

interface BrainGraph {
  nodes: BrainNode[];
  edges: BrainEdge[];
  clusters: { id: string; label: string; count: number; color: string }[];
}

// ── Brain region definitions ───────────────────────────────────────────────────
// Maps to anatomical labels visible in the J.A.R.V.I.S. visualization

const BRAIN_REGIONS = [
  { id: 'prefrontal',  label: 'PREFRONTAL',    sub: '',       angleDeg: 80,  r: 26, color: '#FF5533', types: ['conversation', 'session'] },
  { id: 'motor',       label: 'MOTOR CORTEX',  sub: '',       angleDeg: 35,  r: 26, color: '#FF8844', types: ['activity'] },
  { id: 'sensory',     label: 'SENSORY CORTEX',sub: '',       angleDeg: 0,   r: 22, color: '#33CCFF', types: ['object', 'observation'] },
  { id: 'association', label: 'ASSOCIATION',   sub: '',       angleDeg: 110, r: 14, color: '#33CCFF', types: ['neural'] },
  { id: 'concept',     label: 'CONCEPT LAYER', sub: '',       angleDeg: 155, r: 26, color: '#FFCC44', types: ['capture'] },
  { id: 'language',    label: 'LANGUAGE',      sub: '',       angleDeg: 330, r: 24, color: '#33FF99', types: ['memory', 'note'] },
  { id: 'feature',     label: 'FEATURE LAYER', sub: '',       angleDeg: 290, r: 22, color: '#FFAA22', types: [] },
  { id: 'predictive',  label: 'PREDICTIVE',    sub: '',       angleDeg: 200, r: 26, color: '#FF44AA', types: [] },
  { id: 'hippocampus', label: 'HIPPOCAMPUS',   sub: '',       angleDeg: 240, r: 24, color: '#9966FF', types: [] },
] as const;

type RegionId = typeof BRAIN_REGIONS[number]['id'];

function getRegionForType(type: string): typeof BRAIN_REGIONS[number] {
  for (const region of BRAIN_REGIONS) {
    if ((region.types as readonly string[]).includes(type)) return region;
  }
  return BRAIN_REGIONS[0];
}

function regionCenter(region: typeof BRAIN_REGIONS[number]): THREE.Vector3 {
  const rad = (region.angleDeg * Math.PI) / 180;
  return new THREE.Vector3(
    Math.cos(rad) * region.r,
    Math.sin(rad) * region.r * 0.55,
    Math.sin(rad * 0.7) * region.r * 0.3,
  );
}

// ── Position nodes radially by brain region ────────────────────────────────────

function positionNodesInRegions(nodes: BrainNode[]): BrainNode[] {
  const regionCounts: Record<string, number> = {};
  return nodes.map((node, globalIdx) => {
    const region = getRegionForType(node.type);
    const idx = regionCounts[region.id] ?? 0;
    regionCounts[region.id] = idx + 1;

    const rad = (region.angleDeg * Math.PI) / 180;
    // Spread nodes within their region sector
    const spread = 4 + Math.min(idx * 1.8, 12);
    const angle  = rad + (idx % 5 - 2) * 0.18;
    const dist   = region.r + spread;
    const jitterY = ((idx % 3) - 1) * 3;
    const jitterZ = Math.sin(globalIdx * 1.3) * 4;

    return {
      ...node,
      x: Math.cos(angle) * dist,
      y: Math.sin(angle) * dist * 0.55 + jitterY,
      z: jitterZ,
    };
  });
}

// ── Central brain nucleus ──────────────────────────────────────────────────────

function BrainNucleus() {
  const crystal1 = useRef<THREE.Mesh>(null);
  const crystal2 = useRef<THREE.Mesh>(null);
  const wire1    = useRef<THREE.LineSegments>(null);
  const wire2    = useRef<THREE.LineSegments>(null);
  const glowRef  = useRef<THREE.Mesh>(null);

  const ico1Geom = useMemo(() => new THREE.IcosahedronGeometry(4.5, 1), []);
  const ico2Geom = useMemo(() => new THREE.IcosahedronGeometry(3.6, 2), []);
  const wire1Geom = useMemo(() => new THREE.WireframeGeometry(ico1Geom), [ico1Geom]);
  const wire2Geom = useMemo(() => new THREE.WireframeGeometry(ico2Geom), [ico2Geom]);

  useFrame(({ clock }) => {
    const t = clock.elapsedTime;
    if (crystal1.current) {
      crystal1.current.rotation.y = t * 0.08;
      crystal1.current.rotation.x = Math.sin(t * 0.05) * 0.2;
      crystal1.current.scale.setScalar(1 + Math.sin(t * 0.9) * 0.04);
    }
    if (crystal2.current) {
      crystal2.current.rotation.y = -t * 0.12;
      crystal2.current.rotation.z = t * 0.05;
    }
    if (wire1.current) {
      wire1.current.rotation.y = t * 0.08;
      wire1.current.rotation.x = Math.sin(t * 0.05) * 0.2;
    }
    if (wire2.current) {
      wire2.current.rotation.y = -t * 0.12;
      wire2.current.rotation.z = t * 0.05;
    }
    if (glowRef.current) {
      (glowRef.current.material as THREE.MeshBasicMaterial).opacity = 0.18 + Math.sin(t * 1.3) * 0.05;
    }
  });

  return (
    <group position={[0, 0, 0]}>
      {/* Outer soft glow halo */}
      <mesh ref={glowRef}>
        <sphereGeometry args={[7, 32, 32]} />
        <meshBasicMaterial color="#2266BB" transparent opacity={0.18} depthWrite={false} side={THREE.BackSide} />
      </mesh>

      {/* Crystalline outer shell — translucent faceted ice */}
      <mesh ref={crystal1} geometry={ico1Geom}>
        <meshBasicMaterial
          color="#3366CC"
          transparent
          opacity={0.22}
          side={THREE.DoubleSide}
          depthWrite={false}
        />
      </mesh>

      {/* Outer wireframe — bright cyan edges */}
      <lineSegments ref={wire1} geometry={wire1Geom}>
        <lineBasicMaterial color="#66BBFF" transparent opacity={0.95} />
      </lineSegments>

      {/* Inner crystalline core */}
      <mesh ref={crystal2} geometry={ico2Geom}>
        <meshBasicMaterial
          color="#4488DD"
          transparent
          opacity={0.4}
          side={THREE.DoubleSide}
          depthWrite={false}
        />
      </mesh>

      {/* Inner wireframe */}
      <lineSegments ref={wire2} geometry={wire2Geom}>
        <lineBasicMaterial color="#AADDFF" transparent opacity={0.85} />
      </lineSegments>

      {/* Bright hot center */}
      <mesh>
        <sphereGeometry args={[0.9, 24, 24]} />
        <meshBasicMaterial color="#FFFFFF" transparent opacity={0.95} />
      </mesh>
    </group>
  );
}

// ── Region label (floating in 3D space) ───────────────────────────────────────

function RegionLabel({ region, neurons, firing }: { region: typeof BRAIN_REGIONS[number]; neurons: number; firing: number }) {
  const center = useMemo(() => regionCenter(region), [region]);

  return (
    <Html
      position={[center.x, center.y, center.z]}
      center
      distanceFactor={32}
      zIndexRange={[100, 0]}
      style={{ pointerEvents: 'none' }}
    >
      <div style={{
        fontFamily: 'Share Tech Mono, monospace',
        padding: '4px 10px',
        background: 'rgba(0,0,0,0.65)',
        border: `1px solid ${region.color}`,
        boxShadow: `0 0 8px ${region.color}66, inset 0 0 4px ${region.color}33`,
        color: region.color,
        whiteSpace: 'nowrap',
        textAlign: 'center',
        lineHeight: 1.25,
      }}>
        <div style={{ fontSize: 12, fontWeight: 700, letterSpacing: 2 }}>
          {region.label}
        </div>
        <div style={{ fontSize: 9, color: 'rgba(255,255,255,0.55)', letterSpacing: 1, marginTop: 1 }}>
          {neurons} neurons · firing {firing.toFixed(2)}
        </div>
      </div>
    </Html>
  );
}

// ── Region axon (center → region) ────────────────────────────────────────────

function RegionAxon({ region }: { region: typeof BRAIN_REGIONS[number] }) {
  const center = useMemo(() => regionCenter(region), [region]);
  const positions = useMemo(() => {
    // Main trunk from nucleus surface to region center
    const trunkStart = new THREE.Vector3(0, 0, 0).addScaledVector(center.clone().normalize(), 5);
    return new Float32Array([trunkStart.x, trunkStart.y, trunkStart.z, center.x, center.y, center.z]);
  }, [center]);

  return (
    <line>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color={region.color} transparent opacity={0.55} />
    </line>
  );
}

// ── Fractal constellation network for each region ─────────────────────────────

interface FractalPoint { pos: THREE.Vector3; depth: number; }
interface FractalSegment { a: THREE.Vector3; b: THREE.Vector3; }

function buildFractal(
  start: THREE.Vector3,
  direction: THREE.Vector3,
  length: number,
  depth: number,
  spread: number,
  seed: number,
  points: FractalPoint[],
  segments: FractalSegment[],
) {
  if (depth <= 0) return;
  const rand = (s: number) => {
    const x = Math.sin(s * 9301.7 + seed * 4937.3) * 43758.5453;
    return x - Math.floor(x);
  };
  const branchCount = 3 + Math.floor(rand(depth * 3.1) * 3.5);
  for (let i = 0; i < branchCount; i++) {
    const r1 = rand(depth * 13 + i * 7 + 1);
    const r2 = rand(depth * 17 + i * 11 + 2);
    const r3 = rand(depth * 19 + i * 13 + 3);
    const tilt = new THREE.Vector3(
      (r1 - 0.5) * spread,
      (r2 - 0.5) * spread,
      (r3 - 0.5) * spread,
    );
    const newDir = direction.clone().add(tilt).normalize();
    const segLen = length * (0.55 + rand(depth * 23 + i) * 0.45);
    const end = start.clone().addScaledVector(newDir, segLen);
    segments.push({ a: start, b: end });
    points.push({ pos: end, depth });
    if (depth > 1) {
      buildFractal(end, newDir, segLen, depth - 1, spread * 1.15, seed + i * 31, points, segments);
    }
  }
}

function RegionConstellation({ region, realNodes }: {
  region: typeof BRAIN_REGIONS[number];
  realNodes: BrainNode[];
}) {
  const data = useMemo(() => {
    const center = regionCenter(region);
    const direction = center.clone().normalize();
    const points: FractalPoint[] = [];
    const segments: FractalSegment[] = [];

    // Build a tight fractal skeleton (~hundreds of dots) close to the region center
    buildFractal(center, direction, 4.5, 4, 0.85, region.angleDeg, points, segments);

    // Snap a portion of the fractal terminals to REAL Obsidian notes if any
    // exist for this region — the dot positions become anchored to memory.
    const realPositions: THREE.Vector3[] = realNodes.map(n =>
      new THREE.Vector3(n.x, n.y, n.z));

    // For each real note, drop a small dense cluster around it (its associated
    // sub-concepts) so the visual stays thick but every cluster is a memory.
    const seed = region.angleDeg * 17;
    const rand = (s: number) => {
      const x = Math.sin(s * 91.7 + seed * 13.7) * 43758.5453;
      return x - Math.floor(x);
    };

    const memoryDots: number[] = [];
    realPositions.forEach((p, i) => {
      // Each real note projects ~30 dots in a tight 1.2-unit ball around it
      const k = 30;
      for (let j = 0; j < k; j++) {
        const t  = rand(i * 173 + j * 7 + 1);
        const phi = rand(i * 173 + j * 7 + 2) * Math.PI * 2;
        const cth = rand(i * 173 + j * 7 + 3) * 2 - 1;
        const sth = Math.sqrt(1 - cth * cth);
        const r = 0.2 + Math.pow(t, 0.7) * 1.6;
        memoryDots.push(
          p.x + r * sth * Math.cos(phi),
          p.y + r * sth * Math.sin(phi),
          p.z + r * cth,
        );
      }
    });

    // Background haze — denser, tighter spread so the cluster reads as a brain region
    // rather than a wide nebula. radius shrunk: was 4..22, now 2..10.
    const hazeCount = 900;
    const hazePos = new Float32Array(hazeCount * 3);
    for (let i = 0; i < hazeCount; i++) {
      const t = rand(i * 3 + 11);
      const phi = rand(i * 3 + 12) * Math.PI * 2;
      const cth = rand(i * 3 + 13) * 2 - 1;
      const sth = Math.sqrt(1 - cth * cth);
      const radius = 2 + Math.pow(t, 0.75) * 8;
      hazePos[i*3  ] = center.x + radius * sth * Math.cos(phi);
      hazePos[i*3+1] = center.y + radius * sth * Math.sin(phi);
      hazePos[i*3+2] = center.z + radius * cth;
    }

    // Fractal lines
    const linePos = new Float32Array(segments.length * 2 * 3);
    segments.forEach((s, i) => {
      linePos[i*6  ] = s.a.x; linePos[i*6+1] = s.a.y; linePos[i*6+2] = s.a.z;
      linePos[i*6+3] = s.b.x; linePos[i*6+4] = s.b.y; linePos[i*6+5] = s.b.z;
    });

    // Bright fractal terminal dots
    const dotPos = new Float32Array(points.length * 3);
    points.forEach((p, i) => {
      dotPos[i*3  ] = p.pos.x;
      dotPos[i*3+1] = p.pos.y;
      dotPos[i*3+2] = p.pos.z;
    });

    // Real-memory anchor dots (one per note, slightly larger)
    const memoryAnchorPos = new Float32Array(realPositions.length * 3);
    realPositions.forEach((p, i) => {
      memoryAnchorPos[i*3  ] = p.x;
      memoryAnchorPos[i*3+1] = p.y;
      memoryAnchorPos[i*3+2] = p.z;
    });

    return {
      linePos,
      dotPos,
      hazePos,
      memoryClusterPos: new Float32Array(memoryDots),
      memoryAnchorPos,
    };
  }, [region, realNodes]);

  return (
    <group>
      <lineSegments>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[data.linePos, 3]} />
        </bufferGeometry>
        <lineBasicMaterial color={region.color} transparent opacity={0.55} />
      </lineSegments>
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[data.dotPos, 3]} />
        </bufferGeometry>
        <pointsMaterial color={region.color} size={0.35} sizeAttenuation transparent opacity={0.95} />
      </points>
      <points>
        <bufferGeometry>
          <bufferAttribute attach="attributes-position" args={[data.hazePos, 3]} />
        </bufferGeometry>
        <pointsMaterial color={region.color} size={0.1} sizeAttenuation transparent opacity={0.4} />
      </points>
      {data.memoryClusterPos.length > 0 && (
        <points>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[data.memoryClusterPos, 3]} />
          </bufferGeometry>
          <pointsMaterial color={region.color} size={0.14} sizeAttenuation transparent opacity={0.7} />
        </points>
      )}
      {data.memoryAnchorPos.length > 0 && (
        <points>
          <bufferGeometry>
            <bufferAttribute attach="attributes-position" args={[data.memoryAnchorPos, 3]} />
          </bufferGeometry>
          <pointsMaterial color="#FFFFFF" size={0.32} sizeAttenuation transparent opacity={0.95} />
        </points>
      )}
    </group>
  );
}

// ── Thinking pulse — hundreds of dots flowing in/out of the nucleus ─────────
//
// Activated when `brain_thinking` fires on the corvus_ws event bus. Each dot
// travels from a region's real-memory anchor into the nucleus and back out
// while CORVUS is processing — making the "thinking" visible.

function ThinkingPulse({
  realNodes,
  active,
}: { realNodes: BrainNode[]; active: boolean }) {
  const count = 300;
  const pointsRef = useRef<THREE.Points>(null);

  // Per-particle state stored in plain arrays for fast useFrame updates
  const state = useMemo(() => {
    const phase = new Float32Array(count);
    const speed = new Float32Array(count);
    const origin = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);
    const positions = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const node = realNodes.length > 0
        ? realNodes[Math.floor(Math.random() * realNodes.length)]
        : null;
      const region = node
        ? getRegionForType(node.type)
        : BRAIN_REGIONS[Math.floor(Math.random() * BRAIN_REGIONS.length)];
      const center = node
        ? new THREE.Vector3(node.x, node.y, node.z)
        : regionCenter(region);
      origin[i*3  ] = center.x + (Math.random() - 0.5) * 2;
      origin[i*3+1] = center.y + (Math.random() - 0.5) * 2;
      origin[i*3+2] = center.z + (Math.random() - 0.5) * 2;
      phase[i] = Math.random();
      speed[i] = 0.25 + Math.random() * 0.35;
      const c = new THREE.Color(region.color);
      colors[i*3  ] = c.r; colors[i*3+1] = c.g; colors[i*3+2] = c.b;
      positions[i*3  ] = origin[i*3];
      positions[i*3+1] = origin[i*3+1];
      positions[i*3+2] = origin[i*3+2];
    }
    return { phase, speed, origin, colors, positions };
  }, [realNodes]);

  useFrame((_, delta) => {
    if (!active || !pointsRef.current) return;
    const posAttr = pointsRef.current.geometry.attributes.position as THREE.BufferAttribute;
    for (let i = 0; i < count; i++) {
      state.phase[i] = (state.phase[i] + delta * state.speed[i]) % 1;
      // Triangle wave: 0 → 1 → 0 over one phase cycle
      const t = state.phase[i] < 0.5
        ? state.phase[i] * 2          // 0 → 1 (out → in)
        : (1 - state.phase[i]) * 2;   // 1 → 0 (in → out)
      const ox = state.origin[i*3];
      const oy = state.origin[i*3+1];
      const oz = state.origin[i*3+2];
      state.positions[i*3  ] = ox * (1 - t);
      state.positions[i*3+1] = oy * (1 - t);
      state.positions[i*3+2] = oz * (1 - t);
    }
    posAttr.array = state.positions;
    posAttr.needsUpdate = true;
    // Fade material in/out smoothly via opacity
    const mat = pointsRef.current.material as THREE.PointsMaterial;
    mat.opacity = Math.min(1, (mat.opacity ?? 0) + delta * 2);
  });

  useFrame(() => {
    if (active || !pointsRef.current) return;
    const mat = pointsRef.current.material as THREE.PointsMaterial;
    mat.opacity = Math.max(0, (mat.opacity ?? 0) - 0.02);
  });

  return (
    <points ref={pointsRef}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[state.positions, 3]} />
        <bufferAttribute attach="attributes-color" args={[state.colors, 3]} />
      </bufferGeometry>
      <pointsMaterial size={0.22} vertexColors transparent opacity={0} sizeAttenuation />
    </points>
  );
}

// ── Neural axon pulse along a region axon ────────────────────────────────────

function AxonPulse({ region }: { region: typeof BRAIN_REGIONS[number] }) {
  const ref  = useRef<THREE.Mesh>(null);
  const tRef = useRef(Math.random());
  const end  = useMemo(() => regionCenter(region), [region]);

  useFrame((_, delta) => {
    tRef.current = (tRef.current + delta * 0.3) % 1;
    if (ref.current) {
      ref.current.position.lerpVectors(new THREE.Vector3(0, 0, 0), end, tRef.current);
      (ref.current.material as THREE.MeshBasicMaterial).opacity =
        Math.sin(tRef.current * Math.PI) * 0.85;
    }
  });

  return (
    <mesh ref={ref}>
      <sphereGeometry args={[0.18, 6, 6]} />
      <meshBasicMaterial color={region.color} transparent opacity={0.8} />
    </mesh>
  );
}

// ── Edge lines between nodes ──────────────────────────────────────────────────

function EdgeLine({ start, end, weight, color }: {
  start: THREE.Vector3; end: THREE.Vector3; weight: number; color: string;
}) {
  const positions = useMemo(() =>
    new Float32Array([start.x, start.y, start.z, end.x, end.y, end.z]),
  [start, end]);
  const alpha = Math.min(0.04 + weight * 0.1, 0.22);

  return (
    <line>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color={color} transparent opacity={alpha} />
    </line>
  );
}

// ── Node sphere ───────────────────────────────────────────────────────────────

function NodeSphere({ node, selected, onClick }: {
  node: BrainNode; selected: boolean; onClick: (id: string) => void;
}) {
  const meshRef = useRef<THREE.Mesh>(null);
  const region  = useMemo(() => getRegionForType(node.type), [node.type]);
  const color   = region.color;
  const radius  = selected ? 0.45 : 0.22 + node.weight * 0.15;
  const col3    = useMemo(() => new THREE.Color(color), [color]);
  const phase   = useRef(Math.random() * Math.PI * 2);

  useFrame(({ clock }) => {
    if (meshRef.current && selected) {
      meshRef.current.scale.setScalar(1 + Math.sin(clock.elapsedTime * 2 + phase.current) * 0.15);
    }
  });

  return (
    <group position={[node.x, node.y, node.z]} onClick={() => onClick(node.id)}>
      <mesh ref={meshRef}>
        <sphereGeometry args={[radius, 8, 8]} />
        <meshBasicMaterial color={col3} transparent opacity={selected ? 1 : 0.85} />
      </mesh>
      {selected && (
        <Billboard follow>
          <Text
            position={[0, radius + 0.5, 0]}
            fontSize={0.55}
            color="#FFFFFF"
            anchorX="center"
            anchorY="bottom"
            outlineWidth={0.04}
            outlineColor="#000508"
            maxWidth={12}
          >
            {node.label.length > 28 ? node.label.slice(0, 26) + '…' : node.label}
          </Text>
        </Billboard>
      )}
    </group>
  );
}

// ── Neural dust particles ─────────────────────────────────────────────────────

function NeuralDust() {
  const mesh  = useRef<THREE.Points>(null);
  const count = 1200;

  const positions = useMemo(() => {
    const pos = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      const r   = 20 + Math.random() * 90;
      const phi = Math.random() * Math.PI * 2;
      const th  = Math.acos(2 * Math.random() - 1);
      pos[i*3]   = r * Math.sin(th) * Math.cos(phi);
      pos[i*3+1] = r * Math.cos(th);
      pos[i*3+2] = r * Math.sin(th) * Math.sin(phi);
    }
    return pos;
  }, []);

  useFrame(({ clock }) => {
    if (mesh.current) {
      mesh.current.rotation.y = clock.elapsedTime * 0.004;
    }
  });

  return (
    <points ref={mesh}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <pointsMaterial color="#FFFFFF" size={0.18} transparent opacity={0.45} sizeAttenuation />
    </points>
  );
}

// ── Full scene ────────────────────────────────────────────────────────────────

interface SceneProps {
  graph: BrainGraph;
  selectedId: string | null;
  onSelect: (id: string) => void;
  thinking: boolean;
}

function JarvisScene({ graph, selectedId, onSelect, thinking }: SceneProps) {
  const { camera } = useThree();

  useEffect(() => { camera.position.set(0, 4, 70); }, [camera]);

  // Group real Obsidian nodes by brain region
  const positioned = useMemo(() => positionNodesInRegions(graph.nodes), [graph.nodes]);
  const nodesByRegion = useMemo(() => {
    const m: Record<string, BrainNode[]> = {};
    BRAIN_REGIONS.forEach(r => { m[r.id] = []; });
    positioned.forEach(n => {
      const r = getRegionForType(n.type);
      m[r.id].push(n);
    });
    return m;
  }, [positioned]);

  // Per-region neuron/firing stats — driven by real note counts when available
  const regionStats = useMemo(() => {
    const stats: Record<string, { neurons: number; firing: number }> = {};
    BRAIN_REGIONS.forEach((r, i) => {
      const realCount = nodesByRegion[r.id]?.length ?? 0;
      const seed = (r.angleDeg * 7 + i * 13) % 100 / 100;
      stats[r.id] = {
        neurons: realCount > 0 ? realCount * 8 + 40 : 80 + Math.floor(seed * 220),
        firing: 0.4 + seed * 0.55,
      };
    });
    return stats;
  }, [nodesByRegion]);

  const nodeMap = useMemo(() => {
    const m = new Map<string, BrainNode>();
    positioned.forEach(n => m.set(n.id, n));
    return m;
  }, [positioned]);

  const visibleEdges = useMemo(() =>
    graph.edges
      .filter(e => nodeMap.has(e.source) && nodeMap.has(e.target))
      .sort((a, b) => b.weight - a.weight)
      .slice(0, 400)
      .map(e => {
        const s = nodeMap.get(e.source)!;
        const t = nodeMap.get(e.target)!;
        const region = getRegionForType(s.type);
        return {
          ...e,
          sv: new THREE.Vector3(s.x, s.y, s.z),
          ev: new THREE.Vector3(t.x, t.y, t.z),
          color: region.color,
        };
      }),
  [graph.edges, nodeMap]);

  return (
    <>
      <ambientLight intensity={0.08} />
      <pointLight position={[0, 0, 0]} intensity={4} color="#0066CC" distance={40} />
      <pointLight position={[0, 30, 0]} intensity={0.6} color="#00D4FF" />
      <pointLight position={[-20, -20, 20]} intensity={0.4} color="#4488FF" />
      <pointLight position={[20, -15, -20]} intensity={0.3} color="#B464FF" />

      <NeuralDust />

      {/* Central brain nucleus */}
      <BrainNucleus />

      {/* Region trunk axons from nucleus */}
      {BRAIN_REGIONS.map(r => (
        <RegionAxon key={'ax-' + r.id} region={r} />
      ))}

      {/* Fractal constellation networks — anchored to real Obsidian notes */}
      {BRAIN_REGIONS.map(r => (
        <RegionConstellation
          key={'con-' + r.id}
          region={r}
          realNodes={nodesByRegion[r.id] ?? []}
        />
      ))}

      {/* Thinking pulse — hundreds of memory dots flowing into / out of nucleus */}
      <ThinkingPulse realNodes={positioned} active={thinking} />

      {/* Axon signal pulses */}
      {BRAIN_REGIONS.map(r => (
        <AxonPulse key={'pul-' + r.id} region={r} />
      ))}

      {/* Region labels (HTML overlay) */}
      {BRAIN_REGIONS.map(r => (
        <RegionLabel
          key={'lbl-' + r.id}
          region={r}
          neurons={regionStats[r.id].neurons}
          firing={regionStats[r.id].firing}
        />
      ))}

      {/* Edges between nodes */}
      {visibleEdges.map((e, i) => (
        <EdgeLine key={i} start={e.sv} end={e.ev} weight={e.weight} color={e.color} />
      ))}

      {/* Nodes */}
      {positioned.map(node => (
        <NodeSphere
          key={node.id}
          node={node}
          selected={node.id === selectedId}
          onClick={onSelect}
        />
      ))}

      <OrbitControls
        enablePan enableZoom enableRotate
        autoRotate autoRotateSpeed={0.25}
        minDistance={8} maxDistance={180}
        makeDefault
      />
    </>
  );
}

// ── Left sidebar panel ────────────────────────────────────────────────────────

interface LeftPanelProps {
  graph: BrainGraph;
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}

function LeftPanel({ graph, selectedId, onSelect }: LeftPanelProps) {
  const selected = useMemo(
    () => graph.nodes.find(n => n.id === selectedId) ?? null,
    [graph.nodes, selectedId],
  );

  const regionCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    graph.nodes.forEach(n => {
      const r = getRegionForType(n.type);
      counts[r.id] = (counts[r.id] ?? 0) + 1;
    });
    return counts;
  }, [graph.nodes]);

  return (
    <div style={{
      width: 280,
      height: '100%',
      background: 'rgba(0,3,8,0.96)',
      borderRight: '1px solid rgba(0,212,255,0.12)',
      display: 'flex',
      flexDirection: 'column',
      fontFamily: 'Share Tech Mono, monospace',
      overflow: 'hidden',
      flexShrink: 0,
    }}>
      {/* J.A.R.V.I.S. header */}
      <div style={{ padding: '20px 18px 14px', borderBottom: '1px solid rgba(0,212,255,0.1)' }}>
        <div style={{
          fontFamily: 'Orbitron, sans-serif',
          fontSize: 20,
          fontWeight: 900,
          color: '#00D4FF',
          letterSpacing: 6,
          textShadow: '0 0 20px rgba(0,212,255,0.8)',
          marginBottom: 4,
        }}>
          C.O.R.V.U.S.
        </div>
        <div style={{
          fontSize: 8,
          color: 'rgba(0,212,255,0.45)',
          letterSpacing: 2,
          lineHeight: 1.4,
          textTransform: 'uppercase',
        }}>
          COGNITIVE OPERATIONS &amp;<br />
          REASONING VIRTUAL UNIFIED SYSTEM
        </div>
        <div style={{
          marginTop: 10,
          display: 'flex',
          alignItems: 'center',
          gap: 6,
        }}>
          <div style={{
            width: 6, height: 6, borderRadius: '50%',
            background: '#00FF88',
            boxShadow: '0 0 8px #00FF88',
          }} />
          <span style={{ fontSize: 9, color: '#00FF88', letterSpacing: 2 }}>NEURAL BRAIN ACTIVE</span>
        </div>
      </div>

      {/* Brain region stats */}
      <div style={{ padding: '12px 18px', borderBottom: '1px solid rgba(0,212,255,0.08)' }}>
        <div style={{ fontSize: 9, color: 'rgba(0,212,255,0.4)', letterSpacing: 2, marginBottom: 8 }}>
          CORTEX MAP
        </div>
        {BRAIN_REGIONS.map(r => (
          <div key={r.id} style={{
            display: 'flex', alignItems: 'center', gap: 8,
            marginBottom: 5,
          }}>
            <div style={{
              width: 4, height: 4, borderRadius: '50%',
              background: r.color,
              boxShadow: `0 0 6px ${r.color}`,
              flexShrink: 0,
            }} />
            <div style={{ fontSize: 9, color: r.color, letterSpacing: 1, flex: 1 }}>
              {r.label}{r.sub ? ' ' + r.sub : ''}
            </div>
            <div style={{ fontSize: 9, color: 'rgba(255,255,255,0.35)' }}>
              {regionCounts[r.id] ?? 0}
            </div>
          </div>
        ))}
      </div>

      {/* Graph stats */}
      <div style={{
        padding: '10px 18px',
        borderBottom: '1px solid rgba(0,212,255,0.08)',
        display: 'flex',
        gap: 20,
      }}>
        <div>
          <div style={{ fontSize: 18, color: '#00D4FF', fontWeight: 700 }}>{graph.nodes.length}</div>
          <div style={{ fontSize: 8, color: 'rgba(0,212,255,0.45)', letterSpacing: 1 }}>NODES</div>
        </div>
        <div>
          <div style={{ fontSize: 18, color: '#4488FF', fontWeight: 700 }}>{graph.edges.length}</div>
          <div style={{ fontSize: 8, color: 'rgba(0,212,255,0.45)', letterSpacing: 1 }}>SYNAPSES</div>
        </div>
        <div>
          <div style={{ fontSize: 18, color: '#B464FF', fontWeight: 700 }}>{BRAIN_REGIONS.length}</div>
          <div style={{ fontSize: 8, color: 'rgba(0,212,255,0.45)', letterSpacing: 1 }}>REGIONS</div>
        </div>
      </div>

      {/* Selected node detail OR recent nodes */}
      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column' }}>
        {selected ? (
          <div style={{ padding: '14px 18px', overflow: 'auto', flex: 1 }}>
            <div style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start',
              marginBottom: 12,
            }}>
              <div>
                <div style={{
                  fontSize: 12, color: '#FFFFFF',
                  fontFamily: 'Orbitron, sans-serif',
                  fontWeight: 700, marginBottom: 4,
                  lineHeight: 1.3,
                }}>
                  {selected.label}
                </div>
                <div style={{ fontSize: 9, color: getRegionForType(selected.type).color, letterSpacing: 1 }}>
                  {getRegionForType(selected.type).label} {getRegionForType(selected.type).sub}
                </div>
              </div>
              <button onClick={() => onSelect(null)} style={{
                background: 'none', border: 'none',
                color: 'rgba(255,107,0,0.7)', cursor: 'pointer', fontSize: 14, padding: 0,
              }}>✕</button>
            </div>

            <div style={{
              padding: '8px 10px',
              background: 'rgba(0,212,255,0.04)',
              border: '1px solid rgba(0,212,255,0.1)',
              marginBottom: 10,
            }}>
              <div style={{ fontSize: 8, color: 'rgba(0,212,255,0.4)', letterSpacing: 1, marginBottom: 6 }}>
                NODE PROPERTIES
              </div>
              {[
                ['TYPE', selected.type.toUpperCase()],
                ['WEIGHT', selected.weight.toFixed(2)],
                ['REGION', `${getRegionForType(selected.type).label} ${getRegionForType(selected.type).sub}`],
              ].map(([k, v]) => (
                <div key={k} style={{
                  display: 'flex', justifyContent: 'space-between',
                  fontSize: 9, marginBottom: 4,
                }}>
                  <span style={{ color: 'rgba(0,212,255,0.5)' }}>{k}</span>
                  <span style={{ color: '#FFFFFF' }}>{v}</span>
                </div>
              ))}
            </div>

            {Array.isArray(selected.tags) && selected.tags.length > 0 && (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 8, color: 'rgba(0,212,255,0.4)', letterSpacing: 1, marginBottom: 6 }}>TAGS</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                  {selected.tags.slice(0, 10).map(t => (
                    <span key={t} style={{
                      padding: '2px 6px',
                      border: '1px solid rgba(0,255,136,0.25)',
                      color: '#00FF88', fontSize: 9,
                    }}>#{t}</span>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div style={{ padding: '14px 18px', overflow: 'auto', flex: 1 }}>
            <div style={{ fontSize: 9, color: 'rgba(0,212,255,0.4)', letterSpacing: 2, marginBottom: 10 }}>
              RECENT NODES
            </div>
            {graph.nodes.slice(0, 18).map(node => {
              const region = getRegionForType(node.type);
              return (
                <div
                  key={node.id}
                  onClick={() => onSelect(node.id)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    padding: '5px 8px', cursor: 'pointer',
                    borderLeft: `2px solid ${region.color}`,
                    marginBottom: 4,
                    background: 'rgba(0,212,255,0.02)',
                    transition: 'background 0.15s',
                  }}
                  onMouseEnter={e => (e.currentTarget.style.background = 'rgba(0,212,255,0.07)')}
                  onMouseLeave={e => (e.currentTarget.style.background = 'rgba(0,212,255,0.02)')}
                >
                  <div style={{
                    width: 5, height: 5, borderRadius: '50%',
                    background: region.color, flexShrink: 0,
                    boxShadow: `0 0 4px ${region.color}`,
                  }} />
                  <div style={{
                    fontSize: 10, color: 'rgba(255,255,255,0.7)',
                    overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                    flex: 1,
                  }}>
                    {node.label}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Bottom status */}
      <div style={{
        padding: '10px 18px',
        borderTop: '1px solid rgba(0,212,255,0.08)',
        fontSize: 8,
        color: 'rgba(0,212,255,0.35)',
        letterSpacing: 1.5,
        display: 'flex',
        justifyContent: 'space-between',
      }}>
        <span>KNOWLEDGE BRAIN</span>
        <span style={{ color: '#00FF88' }}>● LIVE</span>
      </div>
    </div>
  );
}

// ── Top HUD bar ───────────────────────────────────────────────────────────────

const VIEWS = ['global', 'subject', 'assignment', 'timeline', 'active'] as const;
type ViewType = typeof VIEWS[number];

function TopBar({ view, onView, onClose, loading }: {
  view: ViewType; onView: (v: ViewType) => void;
  onClose: () => void; loading: boolean;
}) {
  return (
    <div style={{
      position: 'absolute', top: 0, left: 0, right: 0, zIndex: 20,
      display: 'flex', alignItems: 'center', gap: 12,
      padding: '8px 16px',
      background: 'linear-gradient(180deg, rgba(0,3,8,0.9) 0%, transparent 100%)',
      fontFamily: 'Share Tech Mono, monospace',
      borderBottom: '1px solid rgba(0,212,255,0.06)',
    }}>
      <div style={{ display: 'flex', gap: 3 }}>
        {VIEWS.map(v => (
          <button key={v} onClick={() => onView(v)} style={{
            background: v === view ? 'rgba(0,212,255,0.12)' : 'none',
            border: `1px solid ${v === view ? 'rgba(0,212,255,0.4)' : 'rgba(0,212,255,0.1)'}`,
            color: v === view ? '#00D4FF' : 'rgba(0,212,255,0.35)',
            padding: '3px 10px', fontSize: 8, letterSpacing: 1.5,
            cursor: 'pointer', textTransform: 'uppercase',
          }}>{v}</button>
        ))}
      </div>

      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 16 }}>
        {loading && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <div style={{
              width: 5, height: 5, borderRadius: '50%',
              background: '#FF6B00', boxShadow: '0 0 6px #FF6B00',
              animation: 'blink 0.8s ease-in-out infinite',
            }} />
            <span style={{ fontSize: 8, color: '#FF6B00', letterSpacing: 2 }}>INDEXING</span>
          </div>
        )}
        <button onClick={() => window.open('/brain', '_blank', 'noopener,noreferrer')} style={{
          background: 'none',
          border: '1px solid rgba(0,212,255,0.35)',
          color: 'rgba(0,212,255,0.85)', padding: '3px 12px',
          cursor: 'pointer', fontSize: 8, letterSpacing: 2,
          fontFamily: 'Orbitron, sans-serif',
        }}>OPEN IN NEW TAB ↗</button>
        <button onClick={onClose} style={{
          background: 'none',
          border: '1px solid rgba(255,107,0,0.35)',
          color: 'rgba(255,107,0,0.7)', padding: '3px 12px',
          cursor: 'pointer', fontSize: 8, letterSpacing: 2,
          fontFamily: 'Orbitron, sans-serif',
        }}>CLOSE</button>
      </div>
    </div>
  );
}

// ── Main component ─────────────────────────────────────────────────────────────

interface Props {
  onClose: () => void;
}

export default function ObsidianBrain({ onClose }: Props) {
  const [graph, setGraph]         = useState<BrainGraph>({ nodes: [], edges: [], clusters: [] });
  const [loading, setLoading]     = useState(true);
  const [view, setView]           = useState<ViewType>('global');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [thinking, setThinking]   = useState(false);
  const requestedRef              = useRef(false);
  const thinkingTimer             = useRef<number | null>(null);

  const requestGraph = useCallback((v: ViewType) => {
    setLoading(true);
    window.dispatchEvent(new CustomEvent('corvus_send', {
      detail: { type: 'brain_graph_request', data: { view: v, max_nodes: 600 } },
    }));
  }, []);

  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail;
      if (msg.type === 'brain_graph') {
        setGraph(msg.data as BrainGraph);
        setLoading(false);
      }
      if (msg.type === 'brain_open') requestGraph(view);
      if (msg.type === 'brain_thinking') {
        const active = msg.data?.active !== false;
        setThinking(active);
        if (active) {
          // Auto-stop after 12s if no explicit "stop" arrives
          if (thinkingTimer.current) window.clearTimeout(thinkingTimer.current);
          thinkingTimer.current = window.setTimeout(() => setThinking(false), 12000);
        } else if (thinkingTimer.current) {
          window.clearTimeout(thinkingTimer.current);
          thinkingTimer.current = null;
        }
      }
    };
    window.addEventListener('corvus_ws', handler);
    return () => window.removeEventListener('corvus_ws', handler);
  }, [view, requestGraph]);

  useEffect(() => {
    if (!requestedRef.current) {
      requestedRef.current = true;
      requestGraph('global');
    }
  }, [requestGraph]);

  const handleView = useCallback((v: ViewType) => {
    setView(v);
    setSelectedId(null);
    requestGraph(v);
  }, [requestGraph]);

  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 50,
      background: '#000508',
      display: 'flex',
      fontFamily: 'Share Tech Mono, monospace',
    }}>
      {/* Left sidebar */}
      <LeftPanel
        graph={graph}
        selectedId={selectedId}
        onSelect={id => setSelectedId(prev => prev === id ? null : id)}
      />

      {/* 3D canvas area */}
      <div style={{ flex: 1, position: 'relative' }}>
        <TopBar view={view} onView={handleView} onClose={onClose} loading={loading} />

        <Canvas
          gl={{ antialias: true, alpha: false }}
          camera={{ fov: 55, near: 0.1, far: 1000, position: [0, 8, 55] }}
          style={{
            width: '100%', height: '100%',
            background: 'radial-gradient(ellipse at 50% 50%, #000d1f 0%, #000508 70%)',
          }}
        >
          {graph.nodes.length > 0 && (
            <JarvisScene
              graph={graph}
              selectedId={selectedId}
              onSelect={id => setSelectedId(prev => prev === id ? null : id)}
              thinking={thinking}
            />
          )}

          {graph.nodes.length === 0 && !loading && (
            <>
              <BrainNucleus />
              <NeuralDust />
              {BRAIN_REGIONS.map(r => <RegionAxon key={r.id} region={r} />)}
              {BRAIN_REGIONS.map(r => <RegionLabel key={r.id} region={r} neurons={0} firing={0} />)}
              <OrbitControls autoRotate autoRotateSpeed={0.3} makeDefault />
              <ambientLight intensity={0.08} />
              <pointLight position={[0, 0, 0]} intensity={4} color="#0066CC" distance={40} />
            </>
          )}
        </Canvas>

        {/* Loading overlay */}
        {loading && (
          <div style={{
            position: 'absolute', inset: 0,
            display: 'flex', flexDirection: 'column',
            alignItems: 'center', justifyContent: 'center',
            pointerEvents: 'none', zIndex: 5,
          }}>
            <div style={{
              width: 56, height: 56, borderRadius: '50%',
              border: '1px solid rgba(0,212,255,0.15)',
              borderTop: '1px solid #00D4FF',
              animation: 'spin 1.2s linear infinite',
            }} />
            <div style={{
              marginTop: 14, color: 'rgba(0,212,255,0.5)',
              fontSize: 9, letterSpacing: 3,
              fontFamily: 'Orbitron, sans-serif',
            }}>
              MAPPING NEURAL PATHWAYS
            </div>
          </div>
        )}
      </div>

      <style>{`
        @keyframes spin  { to { transform: rotate(360deg); } }
        @keyframes blink { 0%,100% { opacity:1; } 50% { opacity:0.2; } }
      `}</style>
    </div>
  );
}
