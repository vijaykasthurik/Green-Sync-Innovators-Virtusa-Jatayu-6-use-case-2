import { act, render } from '@testing-library/react';
import { Preloader } from '@/scenes/Preloader';

const KEY = 'vincara_preloader_seen_v1';
const cover = () => document.querySelector<HTMLElement>('[data-preloader]');
const wait = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

function reduceMotion() {
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
}

describe('Preloader', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    window.localStorage.clear();
    window.history.pushState({}, '', '/');
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('is gone from the DOM by the cap when the app never becomes ready', () => {
    render(<Preloader ready={false} session="out" />);
    wait(2200);
    expect(cover()).not.toBeNull();
    wait(100);
    wait(200);
    expect(cover()).toBeNull();
  });

  it('finishes assembling, then leaves without waiting for the cap when the app is ready', () => {
    render(<Preloader ready session="out" />);
    wait(1200);
    expect(cover()?.dataset.preloader).toBe('shown');
    wait(400);
    expect(cover()?.dataset.preloader).toBe('leaving');
    wait(200);
    expect(cover()).toBeNull();
  });

  it('plays again on every signed-out load, but not when someone signed in reloads', () => {
    window.localStorage.setItem(KEY, '1');
    const { rerender, unmount } = render(<Preloader ready={false} session="loading" />);
    expect(cover()).toBeNull();
    rerender(<Preloader ready={false} session="out" />);
    expect(cover()).not.toBeNull();
    unmount();

    const again = render(<Preloader ready={false} session="loading" />);
    again.rerender(<Preloader ready session="in" />);
    expect(cover()).toBeNull();
    // Signing out later is not opening the site.
    again.rerender(<Preloader ready session="out" />);
    expect(cover()).toBeNull();
  });

  it('starts at once on the sign-in page, without waiting for the session', () => {
    window.localStorage.setItem(KEY, '1');
    window.history.pushState({}, '', '/signin');
    render(<Preloader ready={false} session="loading" />);
    expect(cover()).not.toBeNull();
  });

  it('can be asked for in the address when signed in', () => {
    window.localStorage.setItem(KEY, '1');
    window.history.pushState({}, '', '/?preloader=1');
    render(<Preloader ready session="in" />);
    wait(2000);
    expect(cover()?.dataset.preloader).toBe('shown');
    wait(300);
    wait(200);
    expect(cover()).toBeNull();
  });

  it('starts and ends normally when storage throws', () => {
    const boom = () => {
      throw new Error('SecurityError');
    };
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(boom);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(boom);
    render(<Preloader ready={false} session="out" />);
    expect(cover()).not.toBeNull();
    wait(2300);
    wait(200);
    expect(cover()).toBeNull();
  });

  it('with reduced motion, shows the finished wordmark with nothing set to move, then goes', () => {
    reduceMotion();
    render(<Preloader ready session="out" />);
    const shapes = [...document.querySelectorAll('[data-preloader] polygon')];
    expect(shapes.length).toBeGreaterThan(0);
    expect(shapes.every((s) => !s.getAttribute('style') && !s.getAttribute('transform'))).toBe(true);
    expect(cover()?.style.transition).toBe('');
    wait(799);
    expect(cover()?.dataset.preloader).toBe('shown');
    wait(1);
    expect(cover()).toBeNull();
  });

  it('lets clicks through and stays under 60 flat-sided shapes', () => {
    render(<Preloader ready={false} session="out" />);
    expect(cover()).toHaveClass('pointer-events-none');
    expect(document.querySelectorAll('[data-preloader] polygon').length).toBeLessThan(60);
    expect(document.querySelectorAll('[data-preloader] path')).toHaveLength(0);
  });
});
