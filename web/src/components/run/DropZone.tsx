import clsx from 'clsx';
import { UploadCloud } from 'lucide-react';
import { useRef, useState } from 'react';

export function DropZone({ onFile, disabled, compact }: { onFile: (f: File) => void; disabled?: boolean; compact?: boolean }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files?.[0];
        if (f && !disabled) onFile(f);
      }}
      className={clsx(
        'flex flex-col items-center justify-center gap-3 rounded-card border-2 border-dashed text-center transition-colors duration-150',
        compact ? 'px-6 py-8' : 'px-6 py-14',
        over ? 'border-accent bg-accent-soft' : 'border-line bg-subtle',
        disabled && 'opacity-60',
      )}
    >
      <span className={clsx('flex h-12 w-12 items-center justify-center rounded-full', over ? 'bg-white text-accent' : 'bg-white text-ink-500')}>
        <UploadCloud className="h-6 w-6" aria-hidden />
      </span>
      <div>
        <p className="font-medium text-ink-900">Drop the circular PDF here</p>
        <p className="text-sm text-ink-500">or</p>
      </div>
      <button
        type="button"
        disabled={disabled}
        onClick={() => input.current?.click()}
        className="rounded-lg border border-line bg-white px-4 py-2 text-sm font-medium text-ink-900 hover:bg-subtle"
      >
        Choose a file
      </button>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        className="sr-only"
        aria-label="Choose a circular PDF"
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) onFile(f);
          e.target.value = '';
        }}
      />
    </div>
  );
}
