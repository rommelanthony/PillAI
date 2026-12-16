// src/ui/TextSizeButton.jsx — one button that cycles A → A+ → A++.
import { useState } from 'react';
import { TEXT_SIZES, getTextSize, setTextSize } from './textSize';

export default function TextSizeButton() {
  const [size, setSize] = useState(() => getTextSize());
  const next = TEXT_SIZES[(TEXT_SIZES.findIndex((s) => s.key === size.key) + 1) % TEXT_SIZES.length];
  return (
    <button
      type="button"
      className="text-size-btn"
      onClick={() => setSize(setTextSize(next.key))}
      aria-label={`Text size: ${size.name}. Tap for ${next.name.toLowerCase()}.`}
      title="Text size"
    >{size.label}</button>
  );
}
