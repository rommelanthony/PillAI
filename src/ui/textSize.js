// src/ui/textSize.js
//
// Text size setting for older eyes. Scales the root font size, so everything
// sized in rem/em grows with it. Kept on this phone only.

export const TEXT_SIZES = [
  { key: 'normal', label: 'A', scale: 1, name: 'Normal text' },
  { key: 'large', label: 'A+', scale: 1.15, name: 'Large text' },
  { key: 'xlarge', label: 'A++', scale: 1.3, name: 'Extra large text' },
];
const KEY = 'pillai:textSize';

export function getTextSize() {
  try { return TEXT_SIZES.find((s) => s.key === localStorage.getItem(KEY)) || TEXT_SIZES[0]; } catch { return TEXT_SIZES[0]; }
}

export function applyTextSize(size = getTextSize()) {
  if (typeof document === 'undefined') return;
  document.documentElement.style.fontSize = `${Math.round(size.scale * 100)}%`;
  document.documentElement.dataset.textSize = size.key;
}

export function setTextSize(key) {
  const size = TEXT_SIZES.find((s) => s.key === key) || TEXT_SIZES[0];
  try { localStorage.setItem(KEY, size.key); } catch { /* private mode */ }
  applyTextSize(size);
  return size;
}
