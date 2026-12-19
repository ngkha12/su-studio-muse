import { useMemo } from 'react';

// Bầu trời nền: ban ngày có mặt trời và mây trôi, ban đêm có trăng và sao.
// Vị trí sao cố định theo seed để không nhảy khi render lại.
function field(count, seed) {
  let s = seed;
  const rand = () => (s = (s * 16807) % 2147483647) / 2147483647;
  return Array.from({ length: count }, (_, i) => ({
    id: i,
    x: rand() * 100,
    // Sao dày ở phía trên, thưa dần về đường chân trời.
    y: Math.pow(rand(), 1.7) * 92,
    r: 0.45 + Math.pow(rand(), 3) * 1.25,
    o: 0.35 + rand() * 0.6,
    twinkle: rand() < 0.24,
    delay: -rand() * 7,
  }));
}

const CLOUD =
  'M26 60h132c14 0 24-9 24-21s-10-21-23-21c-3 0-6 .5-8 1.5C147 8 134 0 119 0 102 0 88 11 85 26c-4-2-8-3-13-3-13 0-24 9-25 21h-1C35 44 26 51 26 60Z';

export default function Sky({ dark, compact = false, count = 150 }) {
  const stars = useMemo(() => field(count, compact ? 41 : 7), [count, compact]);
  return (
    <div className={'sky' + (compact ? ' compact' : '')} aria-hidden="true">
      {dark ? (
        <>
          <svg className="stars" width="100%" height="100%">
            {stars.map((st) => (
              <circle
                key={st.id}
                cx={st.x + '%'}
                cy={st.y + '%'}
                r={st.r}
                opacity={st.o}
                className={st.twinkle ? 'twinkle' : undefined}
                style={st.twinkle ? { animationDelay: st.delay + 's' } : undefined}
              />
            ))}
          </svg>
          <span className="moon" />
        </>
      ) : (
        <>
          <span className="sun" />
          {[
            [8, 0.9, -40],
            [22, 0.62, -140],
            [4, 0.45, -95],
          ].map(([top, scale, delay], i) => (
            <svg
              key={i}
              className="cloud"
              viewBox="0 0 184 62"
              style={{ top: top + '%', '--s': scale, animationDelay: delay + 's' }}
            >
              <path d={CLOUD} />
            </svg>
          ))}
        </>
      )}
    </div>
  );
}
