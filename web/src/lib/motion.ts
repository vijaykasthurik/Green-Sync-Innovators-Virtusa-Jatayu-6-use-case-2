import type { Transition, Variants } from 'framer-motion';

export const EASE = [0.2, 0.8, 0.2, 1] as const;
export const SCENE: Transition = { duration: 0.55, ease: EASE };
export const UI: Transition = { duration: 0.3, ease: EASE };

/** Scene zoom: going deeper, the old scene recedes (scale .92, blur 12) and the new one arrives. */
export const sceneVariants: Variants = {
  initial: (dir: number) => ({ opacity: 0, scale: dir >= 0 ? 1.04 : 0.94, filter: 'blur(10px)' }),
  animate: { opacity: 1, scale: 1, filter: 'blur(0px)', transition: SCENE },
  exit: (dir: number) => ({ opacity: 0, scale: dir >= 0 ? 0.92 : 1.05, filter: 'blur(12px)', transition: { duration: 0.4, ease: EASE } }),
};

export const reducedScene: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: { duration: 0.2 } },
  exit: { opacity: 0, transition: { duration: 0.15 } },
};

/** Staggered entry of a scene's contents (40 ms apart). */
export const stagger: Variants = { animate: { transition: { staggerChildren: 0.04, delayChildren: 0.12 } } };
export const rise: Variants = {
  initial: { opacity: 0, y: 8, filter: 'blur(6px)' },
  animate: { opacity: 1, y: 0, filter: 'blur(0px)', transition: UI },
};
