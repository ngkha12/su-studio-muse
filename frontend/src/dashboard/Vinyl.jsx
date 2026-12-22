import { useEffect, useRef, useState } from 'react';
import { PlayIcon, SkipBackIcon, SkipForwardIcon, SquareIcon } from '@phosphor-icons/react';
import './vinyl.css';

// YouTube Music · PLeEM2bCQgelc
// Blue hour, in playlist order. Start with the first embeddable track.
const tracks = [
  'Lv9_ExPkBjI',
  'zA8BnjZ7zZ4',
  'XwYGj7SjLl4',
  'J5NX22EMOHA',
  'ymYquQQDTmY',
  'uSKt5gzw0Io',
  '7fXGu0QTOGg',
  'OIFvifxry8c',
  'pAhaItqGXKw',
  'oNNM6XXff9A',
  'mu_7dcX5Cb4',
  'S_HBlzRJxaM',
  'aq0m0hbCjFQ',
  'X2cEtEebGPo',
  'v15-0atv0us',
  'wgf9xf6ASKA',
  'UpwlFYvdUXY',
  'TxKwApTELSo',
  'G7KCOFkH_mY',
  'kOqldb4uBuQ',
  '0t10WNRC6x0',
  'qR57shHG3zM',
  '-zm7rX-hwXU',
  'V-wbRugbfT8',
  'RpAogxZRj7A',
  'KAC5rqhqSz0',
  'l_GQBSNw8e0',
  '4LKdSdgyUR0',
  'P2ND9O6tjyE',
  'iviJWRIFAAA',
];
let api;

function loadYouTube() {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (api) return api;
  api = new Promise((resolve, reject) => {
    const script = document.createElement('script');
    const prior = window.onYouTubeIframeAPIReady;
    function finish() {
      clearTimeout(timer);
      window.onYouTubeIframeAPIReady = prior;
      if (window.YT?.Player) {
        resolve(window.YT);
        prior?.();
      } else {
        api = undefined;
        script.remove();
        reject(new Error('YouTube unavailable'));
      }
    }
    const timer = setTimeout(finish, 15000);
    window.onYouTubeIframeAPIReady = finish;
    script.onerror = finish;
    script.src = 'https://www.youtube.com/iframe_api';
    document.head.appendChild(script);
  });
  return api;
}

// Mount a single official YouTube player after Play. Neither advancing the
// selector while stopped nor opening the vinyl panel starts a connection.
function Stream({ handle, selection, report }) {
  const mount = useRef(null);
  useEffect(() => {
    const host = mount.current;
    let active = true;
    let instance;
    let direction = 1;
    const unavailable = new Set();
    function move(step) {
      if (!active) return;
      direction = step;
      if (unavailable.size >= tracks.length) return report('error');
      do {
        selection.current = (selection.current + step + tracks.length) % tracks.length;
      } while (unavailable.has(selection.current));
      report('loading');
      instance.loadVideoById(tracks[selection.current]);
    }
    const timer = setTimeout(() => active && report('error'), 20000);
    loadYouTube()
      .then((YT) => {
        if (!active) return;
        const slot = document.createElement('iframe');
        slot.allow = "autoplay; encrypted-media; picture-in-picture 'none'; fullscreen 'none'";
        slot.tabIndex = -1;
        slot.title = 'Phát nhạc';
        slot.referrerPolicy = 'strict-origin-when-cross-origin';
        const params = new URLSearchParams({
          autoplay: 1,
          playsinline: 1,
          controls: 0,
          fs: 0,
          enablejsapi: 1,
          disablekb: 1,
        });
        if (location.origin !== 'null') params.set('origin', location.origin);
        slot.src = 'https://www.youtube-nocookie.com/embed/' + tracks[selection.current] + '?' + params;
        host.append(slot);
        instance = new YT.Player(slot, {
          host: 'https://www.youtube-nocookie.com',
          events: {
            onReady() {
              if (!active) return;
              clearTimeout(timer);
              handle.current = { move, resume: () => instance.playVideo() };
            },
            onStateChange({ data }) {
              if (!active) return;
              if (data === YT.PlayerState.PLAYING) report('playing');
              if (data === YT.PlayerState.PAUSED) report('paused');
              if (data === YT.PlayerState.ENDED) move(1);
            },
            onAutoplayBlocked: () => active && report('blocked'),
            onError({ data }) {
              if (!active) return;
              if (![100, 101, 150].includes(data)) return report('error');
              unavailable.add(selection.current);
              move(direction);
            },
          },
        });
      })
      .catch(() => active && report('error'));
    return () => {
      active = false;
      clearTimeout(timer);
      handle.current = null;
      instance?.destroy();
      host.replaceChildren();
    };
  }, [handle, report, selection]);
  return <div className="vinyl-stream" aria-hidden="true" ref={mount} />;
}

export default function Vinyl({ anchor, control }) {
  const player = useRef(null);
  const selection = useRef(13);
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [status, setStatus] = useState('idle');

  useEffect(() => {
    control.current.playing = status === 'playing';
    if (status === 'error') setMounted(false);
  }, [status, control]);

  function skip(step) {
    if (mounted) player.current?.move(step);
    else selection.current = (selection.current + step + tracks.length) % tracks.length;
  }
  const resume = mounted && (status === 'blocked' || status === 'paused');
  const stop = mounted && !resume;
  function playback() {
    if (resume) return player.current?.resume();
    setStatus(stop ? 'idle' : 'loading');
    setMounted(!stop);
  }
  useEffect(() => {
    const current = control.current;
    current.toggleVinyl = () => setOpen((value) => !value);
    current.closeVinyl = () => setOpen(false);
    return () => {
      delete current.toggleVinyl;
      delete current.closeVinyl;
    };
  }, [control]);
  useEffect(() => {
    if (!open) return;
    function dismiss(e) {
      if (e.type === 'keydown') {
        if (e.key !== 'Escape') return;
      } else if (
        anchor.current?.contains(e.target) ||
        e.target === anchor.current?.parentElement.querySelector('canvas')
      )
        return;
      setOpen(false);
    }
    document.addEventListener('keydown', dismiss);
    document.addEventListener('pointerdown', dismiss);
    return () => {
      document.removeEventListener('keydown', dismiss);
      document.removeEventListener('pointerdown', dismiss);
    };
  }, [open, anchor]);

  return (
    <>
      <div className="vinyl-anchor" ref={anchor}>
        <button
          type="button"
          className="vinyl-trigger"
          aria-label="Máy hát gramophone"
          aria-expanded={open}
          onPointerOver={(e) => {
            if (e.pointerType !== 'touch') control.current.highlightVinyl?.(true);
          }}
          onPointerOut={() => control.current.highlightVinyl?.(false)}
          onClick={() => setOpen((v) => !v)}
        />
        {open && (
          <div className="vinyl-actions" role="group" aria-label="Điều khiển nhạc">
            <button type="button" aria-label="Bài trước" disabled={status === 'loading'} onClick={() => skip(-1)}>
              <SkipBackIcon />
            </button>
            <button
              type="button"
              className="vinyl-main"
              aria-label={stop ? 'Dừng nhạc' : 'Phát nhạc'}
              onClick={playback}
            >
              {stop ? <SquareIcon /> : <PlayIcon />}
            </button>
            <button
              type="button"
              aria-label="Bài tiếp theo"
              disabled={status === 'loading'}
              onClick={() => skip(1)}
            >
              <SkipForwardIcon />
            </button>
          </div>
        )}
      </div>
      {mounted && <Stream handle={player} selection={selection} report={setStatus} />}
    </>
  );
}
