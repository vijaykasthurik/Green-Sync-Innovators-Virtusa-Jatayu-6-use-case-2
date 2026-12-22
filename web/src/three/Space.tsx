// The one persistent 3D canvas behind every scene (lazy-loaded chunk).
// Ambient lattice that flows faster while a run is active; the camera dollies with scene depth;
// in New Analysis / Live Pipeline it shows the real PDF pages (pdf.js-rendered textures).
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { useEffect, useMemo, useRef, useState } from 'react';
import * as THREE from 'three';
import { PALETTE } from '@/theme/palette';

export interface SpaceProps {
  depth: number; // scene depth: 0 command center, 1 run/new/live, 2 inspector
  energy: number; // 0 idle … 1 active run
  pages?: HTMLCanvasElement[]; // rendered page thumbnails
  mode?: 'none' | 'stack' | 'carousel';
  lit?: Record<number, 'native' | 'ocr' | 'reading'>; // page index (0-based) -> state
  pulse?: number; // increments on completion
}

const HUES = PALETTE.scene3d.lattice.map((c) => new THREE.Color(c));

function Lattice({ energy }: { energy: number }) {
  const ref = useRef<THREE.Points>(null);
  const { positions, colors } = useMemo(() => {
    const n = 1400;
    const positions = new Float32Array(n * 3);
    const colors = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const x = (Math.random() - 0.5) * 34;
      const y = (Math.random() - 0.5) * 20;
      const z = -Math.random() * 26 - 2;
      positions.set([x, y, z], i * 3);
      const t = (x / 34 + 0.5) * (HUES.length - 1);
      const a = HUES[Math.floor(t)] as THREE.Color;
      const b = HUES[Math.min(HUES.length - 1, Math.floor(t) + 1)] as THREE.Color;
      const c = a.clone().lerp(b, t % 1);
      colors.set([c.r, c.g, c.b], i * 3);
    }
    return { positions, colors };
  }, []);
  const speed = useRef(0.02);
  useFrame((state, dt) => {
    const target = 0.02 + energy * 0.16;
    speed.current += (target - speed.current) * Math.min(1, dt * 2);
    if (ref.current) {
      ref.current.rotation.y += speed.current * dt * 0.25;
      ref.current.position.y = Math.sin(state.clock.elapsedTime * 0.1) * 0.3;
      const m = ref.current.material as THREE.PointsMaterial;
      m.opacity = 0.32 + energy * 0.28;
    }
  });
  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        <bufferAttribute attach="attributes-color" args={[colors, 3]} />
      </bufferGeometry>
      <pointsMaterial size={0.06} vertexColors transparent opacity={0.32} sizeAttenuation depthWrite={false} />
    </points>
  );
}

function Pages({ pages, mode, lit }: { pages: HTMLCanvasElement[]; mode: 'stack' | 'carousel'; lit: Record<number, string> }) {
  const group = useRef<THREE.Group>(null);
  const textures = useMemo(
    () =>
      pages.map((c) => {
        const t = new THREE.CanvasTexture(c);
        t.colorSpace = THREE.SRGBColorSpace;
        t.anisotropy = 4;
        return t;
      }),
    [pages],
  );
  useEffect(() => () => textures.forEach((t) => t.dispose()), [textures]);
  const shown = textures.slice(0, 64);
  const n = shown.length;
  const pointer = useThree((s) => s.pointer);
  useFrame((_, dt) => {
    const g = group.current;
    if (!g) return;
    g.rotation.y += ((mode === 'stack' ? pointer.x * 0.25 : 0) - g.rotation.y) * Math.min(1, dt * 3);
    g.rotation.x += ((mode === 'stack' ? -pointer.y * 0.12 : 0) - g.rotation.x) * Math.min(1, dt * 3);
    g.children.forEach((child, i) => {
      const target = new THREE.Vector3();
      const rot = new THREE.Euler();
      if (mode === 'stack') {
        target.set(i * 0.06, -i * 0.05, -i * 0.12);
        rot.set(0, -0.35, 0.04);
      } else {
        const span = Math.min(Math.PI * 1.25, 0.32 * n);
        const a = n > 1 ? -span / 2 + (span * i) / (n - 1) : 0;
        target.set(Math.sin(a) * 7.5, -0.4, -Math.cos(a) * 7.5 + 2.5);
        rot.set(0, -a, 0);
      }
      child.position.lerp(target, Math.min(1, dt * 2.4));
      child.rotation.x += (rot.x - child.rotation.x) * Math.min(1, dt * 2.4);
      child.rotation.y += (rot.y - child.rotation.y) * Math.min(1, dt * 2.4);
      child.rotation.z += (rot.z - child.rotation.z) * Math.min(1, dt * 2.4);
    });
  });
  return (
    <group ref={group} position={[mode === 'stack' ? -3.9 : 0, mode === 'stack' ? 0.2 : 0, 0]} scale={mode === 'stack' ? 0.85 : 1}>
      {shown.map((t, i) => {
        const img = t.image as HTMLCanvasElement;
        const h = 2.6;
        const w = (h * img.width) / Math.max(1, img.height);
        const state = lit[i];
        return (
          <group key={i}>
            <mesh>
              <planeGeometry args={[w, h]} />
              <meshBasicMaterial map={t} transparent opacity={mode === 'carousel' && !state ? 0.55 : 1} toneMapped={false} />
            </mesh>
            {state && (
              <lineSegments position={[0, 0, 0.002]}>
                <edgesGeometry args={[new THREE.PlaneGeometry(w + 0.06, h + 0.06)]} />
                <lineBasicMaterial color={state === 'ocr' ? PALETTE.scene3d.ocr : state === 'native' ? PALETTE.scene3d.native : PALETTE.scene3d.reading} />
              </lineSegments>
            )}
          </group>
        );
      })}
    </group>
  );
}

function Rig({ depth, pulse }: { depth: number; pulse: number }) {
  const { camera, invalidate } = useThree();
  const p = useRef(pulse);
  const flash = useRef(0);
  useEffect(() => {
    if (pulse !== p.current) {
      p.current = pulse;
      flash.current = 1;
    }
    invalidate();
  }, [pulse, depth, invalidate]);
  useFrame((_, dt) => {
    const z = 10 - depth * 2.2;
    camera.position.z += (z - camera.position.z) * Math.min(1, dt * 2.5);
    flash.current = Math.max(0, flash.current - dt * 0.8);
    if (Math.abs(camera.position.z - z) > 0.01 || flash.current > 0) invalidate();
  });
  return null;
}

export default function Space({ depth, energy, pages = [], mode = 'none', lit = {}, pulse = 0 }: SpaceProps) {
  // Render continuously only while a run is active, while the stack follows the mouse, or for a
  // moment after the stack/carousel/lit pages change; otherwise render on demand (idle = no frames).
  const litKey = Object.entries(lit).map(([k, v]) => `${k}${v}`).join(',');
  const [hot, setHot] = useState(true);
  useEffect(() => {
    setHot(true);
    const t = window.setTimeout(() => setHot(false), 2500);
    return () => window.clearTimeout(t);
  }, [mode, pages.length, litKey, depth, pulse]);
  const active = energy >= 0.5 || mode === 'stack' || hot;
  return (
    <div className="pointer-events-none fixed inset-0 z-0" aria-hidden>
      <Canvas
        dpr={[1, 1.5]}
        frameloop={active ? 'always' : 'demand'}
        camera={{ position: [0, 0, 10], fov: 45 }}
        gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}
        style={{ pointerEvents: mode === 'stack' ? 'auto' : 'none' }}
      >
        <fog attach="fog" args={[PALETTE.scene3d.fog, 18, 38]} />
        <ambientLight color={PALETTE.scene3d.keyLight} intensity={0.9} />
        <directionalLight color={PALETTE.scene3d.fillLight} position={[-6, 4, 8]} intensity={0.6} />
        <Rig depth={depth} pulse={pulse} />
        <Lattice energy={energy} />
        {mode !== 'none' && pages.length > 0 && <Pages pages={pages} mode={mode} lit={lit} />}
      </Canvas>
    </div>
  );
}
