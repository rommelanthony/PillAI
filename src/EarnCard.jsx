import React, { useEffect, useState } from 'react';
import { getXP, calculateLevel, subscribe } from './utils/xp.js';
import { AVATARS } from './gamification/schema.js';
import { getSelectedAvatarId, selectAvatar } from './gamification/avatars.js';
import { earnedBadges } from './gamification/actions.js';

// The Perks store is a demo with made-up partners and no redemption. It stays
// hidden until there are real partners; flip this to show it again.
const SHOW_PERKS_DEMO = false;
const PerksStoreDemo = SHOW_PERKS_DEMO
  ? React.lazy(() => import('./components/PerksStoreDemo'))
  : null;

export default function EarnCard() {
  const [xp, setXp] = useState(() => getXP());
  const [level, setLevel] = useState(() => calculateLevel(getXP()));
  const [selectedId, setSelectedId] = useState(() => getSelectedAvatarId());
  const [openStore, setOpenStore] = useState(false);
  const [progress, setProgress] = useState(() => earnedBadges());


  useEffect(() => {
    const unsub = subscribe((newXP) => {
      setXp(newXP);
      setLevel(calculateLevel(newXP));
      setProgress(earnedBadges());
    });
    return unsub;
  }, []);

  function handleSelect(id, xpCost) {
    if (xp < xpCost) return; // locked
    selectAvatar(id);
    setSelectedId(id);
  }

  return (
    <div className="card earn-card">
      <h3>🏆 Earn</h3>
      <p>
        <strong>🎖 Level:</strong> {level} &nbsp;|&nbsp; <strong>XP:</strong> {xp}
      </p>
      <progress value={xp % 100} max="100" />

      <p style={{ marginTop: 8 }}>
        <strong>🔥 Streak:</strong> {progress.streakDays} {progress.streakDays === 1 ? 'day' : 'days'} with every dose taken
      </p>
      <div className="badge-row" style={{ display: 'flex', flexWrap: 'wrap', gap: 8, margin: '8px 0 12px' }}>
        {progress.badges.length === 0 ? (
          <span style={{ opacity: 0.75 }}>
            No badges yet. Take every dose for 7 days, or get a quiz question right, to earn your first.
          </span>
        ) : (
          progress.badges.map(b => (
            <span key={b.id} className="badge-chip" title={b.name}
              style={{ padding: '4px 10px', borderRadius: 999, background: 'rgba(255,102,0,0.12)', fontWeight: 600 }}>
              {b.icon} {b.name}
            </span>
          ))
        )}
      </div>

      <div className="avatar-grid">
        {AVATARS.map(av => {
          const locked = xp < av.xpCost;
          const isSelected = selectedId === av.id;
          return (
            <button
              key={av.id}
              onClick={() => handleSelect(av.id, av.xpCost)}
              disabled={locked}
              className={[
                'avatar-tile',
                locked ? 'locked' : '',
                isSelected ? 'selected' : ''
              ].join(' ').trim()}
              title={locked ? `Locked · requires ${av.xpCost} XP` : `Select ${av.name}`}
            >
              <img src={av.img} alt={av.name} className="avatar-img" />
              <div className="avatar-name">{av.name}</div>
              <div className="avatar-sub">
                {locked ? `🔒 ${av.xpCost} XP` : (isSelected ? '✅ Selected' : 'Unlockable')}
              </div>
            </button>
          );
        })}
      </div>
      {SHOW_PERKS_DEMO && (
        <>
          <div style={{ marginTop: 12 }}>
            <button onClick={() => setOpenStore(true)}>🏪 Open Health Perks Store (Demo)</button>
          </div>
          <React.Suspense fallback={null}>
            <PerksStoreDemo open={openStore} onClose={() => setOpenStore(false)} />
          </React.Suspense>
        </>
      )}
    </div>
  );
}