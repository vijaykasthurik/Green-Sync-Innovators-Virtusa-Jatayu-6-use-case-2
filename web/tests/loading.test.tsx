import { act, render, screen } from '@testing-library/react';
import { lazy } from 'react';
import { Loading, PageWait, PageWaiting, useWait } from '@/ui/kit';

const tick = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

function Panel({ busy }: { busy: boolean }) {
  const wait = useWait(busy);
  return wait ? <Loading wait={wait} label="Loading things" /> : <p>content</p>;
}

describe('Loading', () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('shows nothing when the data arrives within 300ms', () => {
    const { rerender } = render(<Panel busy />);
    tick(299);
    expect(screen.queryByRole('status')).toBeNull();
    expect(document.querySelector('img')).toBeNull();
    rerender(<Panel busy={false} />);
    expect(screen.getByText('content')).toBeInTheDocument();
    tick(1000);
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('once shown, stays 500ms even if the data is there', () => {
    const { rerender } = render(<Panel busy />);
    tick(300);
    expect(screen.getByRole('status', { name: 'Loading things' })).toBeInTheDocument();
    tick(100);
    rerender(<Panel busy={false} />);
    tick(399);
    expect(screen.queryByText('content')).toBeNull();
    tick(1);
    expect(screen.getByText('content')).toBeInTheDocument();
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('leaves at once when it has already been up longer than 500ms', () => {
    const { rerender } = render(<Panel busy />);
    tick(300);
    tick(2000);
    rerender(<Panel busy={false} />);
    tick(0);
    expect(screen.getByText('content')).toBeInTheDocument();
  });

  it('hides the picture from screen readers, and is a still one under reduced motion', () => {
    const { unmount } = render(<Loading wait="shown" label="x" />);
    const img = () => document.querySelector('img');
    expect(img()).toHaveAttribute('aria-hidden', 'true');
    expect(img()?.getAttribute('src')).toMatch(/\.gif$/);
    unmount();
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
    render(<Loading wait="shown" label="x" />);
    expect(img()?.getAttribute('src')).toMatch(/\.png$/);
  });

  it('treats the session check and the page code as one wait', async () => {
    let arrive: (m: { default: () => JSX.Element }) => void = () => {};
    const Page = lazy(() => new Promise<{ default: () => JSX.Element }>((r) => (arrive = r)));
    const { rerender } = render(<PageWait><PageWaiting /></PageWait>);
    tick(200);
    rerender(<PageWait><Page /></PageWait>);
    tick(100); // 300ms in all, though neither part took 300ms alone
    expect(screen.getByRole('status', { name: 'Loading page' })).toBeInTheDocument();
    await act(async () => arrive({ default: () => <p>page</p> }));
    expect(screen.getByText('page')).not.toBeVisible();
    tick(500);
    expect(screen.getByText('page')).toBeVisible();
    expect(screen.queryByRole('status')).toBeNull();
  });
});
