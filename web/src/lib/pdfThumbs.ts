// Render PDF pages to small canvases with pdf.js (client-side) for the 3D page stack / carousel.
import { PALETTE } from '@/theme/palette';

let lib: Promise<typeof import('pdfjs-dist')> | null = null;
function pdfjs() {
  if (!lib) {
    lib = (async () => {
      const m = await import('pdfjs-dist');
      const w = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
      m.GlobalWorkerOptions.workerSrc = w.default;
      return m;
    })();
  }
  return lib;
}

const cache = new Map<string, Promise<HTMLCanvasElement[]>>();

/** Up to `max` page thumbnails, `width` px wide. Source: a File (New Analysis) or a URL (run document). */
export function renderThumbs(key: string, src: File | string, max = 48, width = 220): Promise<HTMLCanvasElement[]> {
  const hit = cache.get(key);
  if (hit) return hit;
  const job = (async () => {
    const m = await pdfjs();
    const data = typeof src === 'string' ? undefined : new Uint8Array(await src.arrayBuffer());
    const doc = await m.getDocument(data ? { data, isEvalSupported: false } : { url: src as string, withCredentials: true, isEvalSupported: false }).promise;
    const out: HTMLCanvasElement[] = [];
    for (let i = 1; i <= Math.min(doc.numPages, max); i++) {
      const page = await doc.getPage(i);
      const base = page.getViewport({ scale: 1 });
      const vp = page.getViewport({ scale: width / base.width });
      const c = document.createElement('canvas');
      c.width = Math.round(vp.width);
      c.height = Math.round(vp.height);
      const ctx = c.getContext('2d');
      if (!ctx) continue;
      ctx.fillStyle = PALETTE.surface;
      ctx.fillRect(0, 0, c.width, c.height);
      await page.render({ canvasContext: ctx, viewport: vp }).promise;
      out.push(c);
    }
    await doc.destroy();
    return out;
  })();
  cache.set(key, job);
  job.catch(() => cache.delete(key));
  return job;
}

export function adoptThumbs(fromKey: string, toKey: string) {
  const hit = cache.get(fromKey);
  if (hit) cache.set(toKey, hit);
}
