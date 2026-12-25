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
    render(<Preloader ready={false} />);
    wait(2200);
    expect(cover()).not.toBeNull();
    wait(100);
    wait(200);
    expect(cover()).toBeNull();
  });

  it('finishes assembling, then leaves without waiting for the cap when the app is ready', () => {
    render(<Preloader ready />);
    wait(1200);
    expect(cover()?.dataset.preloader).toBe('shown');
    wait(400);
    expect(cover()?.dataset.preloader).toBe('leaving');
    wait(200);
    expect(cover()).toBeNull();
  });

  it('shows once per browser, unless the address asks for it', () => {
    render(<Preloader ready={false} />).unmount();
    expect(window.localStorage.getItem(KEY)).toBe('1');
    render(<Preloader ready={false} />).unmount();
    expect(cover()).toBeNull();
    window.history.pushState({}, '', '/?preloader=1');
    render(<Preloader ready />);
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
    render(<Preloader ready={false} />);
    expect(cover()).not.toBeNull();
    wait(2300);
    wait(200);
    expect(cover()).toBeNull();
  });

  it('with reduced motion, shows the finished wordmark with nothing set to move, then goes', () => {
    reduceMotion();
    render(<Preloader ready />);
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
    render(<Preloader ready={false} />);
    expect(cover()).toHaveClass('pointer-events-none');
    expect(document.querySelectorAll('[data-preloader] polygon').length).toBeLessThan(60);
    expect(document.querySelectorAll('[data-preloader] path')).toHaveLength(0);
  });
});
