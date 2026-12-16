// A safety line in the chosen language and in English.
import React from 'react';

/**
 * A safety line in the chosen language AND in English, so a weak draft
 * translation can never hide it. `parts` comes from s.both(key).
 */
export function Both({ parts, as = 'span', className }) {
  const Tag = as;
  if (parts.length === 1) return <Tag className={className}>{parts[0]}</Tag>;
  return (
    <Tag className={className}>
      {parts[0]}
      <span className="i18n-en" lang="en-NZ" style={{ opacity: 0.85 }}><br />{parts[1]}</span>
    </Tag>
  );
}
