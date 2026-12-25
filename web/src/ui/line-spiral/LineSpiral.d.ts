import type { HTMLAttributes, JSX } from 'react';

export interface LineSpiralProps extends HTMLAttributes<HTMLDivElement> {
  colors?: string[];
  colorSpread?: number;
  colorSpeed?: number;
  lines?: number;
  layers?: number;
  twist?: number;
  direction?: 'clockwise' | 'counterclockwise';
  speed?: number;
  spin?: number;
  thickness?: number;
  warp?: number;
  streaks?: number;
  depth?: number;
  blur?: number;
  glow?: number;
  brightness?: number;
  grain?: number;
  fade?: number;
  variation?: number;
  opacity?: number;
  intro?: boolean;
  mouseInteraction?: boolean;
  mouseStrength?: number;
  clickBurst?: boolean;
  lightMode?: boolean;
  paused?: boolean;
  /** 1 is the speed it was written at. */
  timeScale?: number;
  dpr?: number;
}

export default function LineSpiral(props: LineSpiralProps): JSX.Element;
