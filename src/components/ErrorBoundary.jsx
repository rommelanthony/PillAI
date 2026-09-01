// src/components/ErrorBoundary.jsx
// Without this, any thrown error — a bad JSON.parse of a localStorage value, a
// null dereference in an effect — unmounts the whole tree and leaves a white
// screen with no way back. Several localStorage reads in App.jsx are unguarded,
// and Safari private mode throws on setItem, so this is not hypothetical.
//
// TODO(i18n): English-only, like most strings outside the 22 translated keys.

import React from 'react';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error('💥 Uncaught error in Pill-AI:', error, info?.componentStack);
  }

  handleReload = () => {
    window.location.reload();
  };

  // Last resort for a corrupted local state that crashes on every load.
  handleReset = () => {
    try {
      Object.keys(localStorage)
        .filter((k) => k.startsWith('pillai:') || k === 'activeReminder' || k === 'doseSchedule')
        .forEach((k) => localStorage.removeItem(k));
    } catch (err) {
      console.warn('Could not clear app data:', err);
    }
    window.location.reload();
  };

  render() {
    if (!this.state.error) return this.props.children;

    return (
      <div
        role="alert"
        style={{
          maxWidth: 520,
          margin: '10vh auto',
          padding: '24px',
          fontFamily: 'system-ui, sans-serif',
          lineHeight: 1.5,
        }}
      >
        <h1 style={{ fontSize: '1.4rem', marginTop: 0 }}>Something went wrong</h1>
        <p>
          Pill-AI ran into a problem and had to stop. Your reminders are still saved.
        </p>
        <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 20 }}>
          <button
            type="button"
            onClick={this.handleReload}
            style={{
              minHeight: 44,
              padding: '0 18px',
              border: 0,
              borderRadius: 8,
              background: '#c24a00',
              color: '#fff',
              fontSize: '1rem',
              cursor: 'pointer',
            }}
          >
            Reload
          </button>
          <button
            type="button"
            onClick={this.handleReset}
            style={{
              minHeight: 44,
              padding: '0 18px',
              borderRadius: 8,
              border: '1px solid #999',
              background: '#fff',
              fontSize: '1rem',
              cursor: 'pointer',
            }}
          >
            Reset app data and reload
          </button>
        </div>
        <p style={{ marginTop: 24, fontSize: '0.9rem', color: '#555' }}>
          If this keeps happening, always follow the advice of your doctor or pharmacist
          rather than waiting for the app.
        </p>
      </div>
    );
  }
}
