// pdf.js viewer: renders one page and outlines the quoted text using the backend's page + bbox
// (PDF points, top-left origin as produced by the backend's PDF reader).
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { PDFDocumentProxy, RenderTask } from 'pdfjs-dist';
import { Button, ErrorCard, Skeleton } from '@/components/ui';

let pdfjsPromise: Promise<typeof import('pdfjs-dist')> | null = null;
async function loadPdfjs() {
  if (!pdfjsPromise) {
    pdfjsPromise = (async () => {
      const lib = await import('pdfjs-dist');
      const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
      lib.GlobalWorkerOptions.workerSrc = worker.default;
      return lib;
    })();
  }
  return pdfjsPromise;
}

export interface Box {
  page: number;
  bbox: number[];
}

export function PdfViewer({ url, page: initialPage, boxes, scanned = false }: { url: string; page: number; boxes: Box[]; scanned?: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(initialPage);
  const [zoom, setZoom] = useState(1);
  const [size, setSize] = useState<{ w: number; h: number; scale: number } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const wrap = useRef<HTMLDivElement>(null);

  useEffect(() => setPage(initialPage), [initialPage]);

  useEffect(() => {
    let cancelled = false;
    let loaded: PDFDocumentProxy | null = null;
    void (async () => {
      try {
        const lib = await loadPdfjs();
        const task = lib.getDocument({ url, withCredentials: true, isEvalSupported: false });
        loaded = await task.promise;
        if (!cancelled) setDoc(loaded);
      } catch {
        if (!cancelled) setError('The document could not be opened.');
      }
    })();
    return () => {
      cancelled = true;
      void loaded?.destroy();
    };
  }, [url]);

  useEffect(() => {
    if (!doc || !canvas.current) return;
    let task: RenderTask | null = null;
    let cancelled = false;
    void (async () => {
      const p = await doc.getPage(Math.min(Math.max(1, page), doc.numPages));
      const base = p.getViewport({ scale: 1 });
      const avail = (wrap.current?.clientWidth ?? 640) - 2;
      const scale = (avail / base.width) * zoom;
      const vp = p.getViewport({ scale });
      const dpr = window.devicePixelRatio || 1;
      const c = canvas.current;
      if (!c || cancelled) return;
      c.width = Math.floor(vp.width * dpr);
      c.height = Math.floor(vp.height * dpr);
      c.style.width = `${vp.width}px`;
      c.style.height = `${vp.height}px`;
      const ctx = c.getContext('2d');
      if (!ctx) return;
      task = p.render({ canvasContext: ctx, viewport: vp, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : undefined });
      try {
        await task.promise;
        if (!cancelled) setSize({ w: vp.width, h: vp.height, scale });
      } catch {
        /* render cancelled by a newer page/zoom */
      }
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, page, zoom]);

  if (error) return <ErrorCard message={error} />;
  const onPage = boxes.filter((b) => b.page === page && b.bbox.length === 4);
  return (
    <div>
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1">
          <Button size="sm" variant="ghost" icon={ChevronLeft} aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} />
          <span className="num text-sm text-ink-700">
            Page {page} of {doc?.numPages ?? '…'}
          </span>
          <Button size="sm" variant="ghost" icon={ChevronRight} aria-label="Next page" disabled={!doc || page >= doc.numPages} onClick={() => setPage((p) => p + 1)} />
        </div>
        <div className="flex items-center gap-1">
          <Button size="sm" variant="ghost" icon={ZoomOut} aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.6, z - 0.2))} />
          <Button size="sm" variant="ghost" icon={ZoomIn} aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(2.4, z + 0.2))} />
        </div>
      </div>
      <div ref={wrap} className="relative overflow-auto rounded-lg border border-line bg-subtle">
        {!size && <Skeleton className="absolute inset-0 h-[600px]" />}
        <div className="relative mx-auto" style={size ? { width: size.w, height: size.h } : { minHeight: 600 }}>
          <canvas ref={canvas} aria-label={`Page ${page} of the circular`} role="img" />
          {size &&
            onPage.map((b, i) => {
              const [x0 = 0, y0 = 0, x1 = 0, y1 = 0] = b.bbox;
              return (
                <span
                  key={i}
                  data-testid="pdf-highlight"
                  className="pointer-events-none absolute rounded-sm bg-review/20 ring-2 ring-review/70"
                  style={{ left: x0 * size.scale - 2, top: y0 * size.scale - 2, width: (x1 - x0) * size.scale + 4, height: (y1 - y0) * size.scale + 4 }}
                />
              );
            })}
        </div>
      </div>
      {onPage.length === 0 && boxes.length > 0 && <p className="mt-2 text-sm text-ink-500">The quoted text is on page {boxes[0]?.page}.</p>}
      {onPage.length > 0 && scanned && (
        <p className="mt-2 text-sm text-ink-500">This page is a scanned image. The outline shows where the reading engine placed the text and may be slightly off — read the quote above it.</p>
      )}
    </div>
  );
}
