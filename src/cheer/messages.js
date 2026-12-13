// src/cheer/messages.js
// The words of every Cheer Squad message live here, not on the server: the
// server only stores a kind and a preset key, so nobody can send (or store)
// free text about their health.

export const PRESETS = {
  CHEER: [
    ['got_this', "You've got this!"],
    ['proud', 'So proud of you.'],
    ['every_dose', 'Every dose counts. Keep going.'],
    ['high_five', 'High five! 🙌'],
  ],
  NUDGE: [
    ['friendly', 'Friendly nudge: have you had your meds?'],
    ['thinking', 'Thinking of you. Don’t forget your meds.'],
  ],
  CHECKED: [
    ['checking_in', 'Just checking in. How are you going?'],
    ['here', 'I’m here if you need anything.'],
  ],
};

export const KIND_LABEL = { CHEER: 'Cheer', NUDGE: 'Nudge', CHECKED: 'Check-in' };

const PRESET_TEXT = Object.fromEntries(
  Object.values(PRESETS).flat().map(([k, text]) => [k, text])
);

// One line for the feed, from what the server sends.
export function eventText(ev) {
  switch (ev.kind) {
    case 'NUDGE_REQUEST':
      return `${ev.from || 'Your friend'} missed a dose and could use a nudge.`;
    case 'CHEER_REQUEST':
      return ev.milestone === 100
        ? `${ev.from || 'Your friend'} finished their course! Send a cheer.`
        : `${ev.from || 'Your friend'} is ${ev.milestone}% of the way through their course.`;
    default:
      return PRESET_TEXT[ev.preset] || (ev.kind === 'NUDGE' ? 'Friendly nudge.' : ev.kind === 'CHECKED' ? 'Checking in.' : "You've got this!");
  }
}

export const ERROR_TEXT = {
  offline: 'You seem to be offline. Try again when you have a connection.',
  unavailable: 'Cheer Squad is not available right now. Please try again shortly.',
  not_configured: 'Cheer Squad is not available right now. Please try again shortly.',
  no_nickname: 'Pick a nickname first.',
  bad_nickname: 'Nicknames are 1 to 30 characters.',
  bad_code: 'That code didn’t work. It may be wrong, used already, or more than 48 hours old.',
  own_code: 'That’s your own code. Send it to a friend instead.',
  too_many_tries: 'Too many wrong codes. Please wait an hour and try again.',
  slow_down: 'You’ve sent a lot of messages this hour. Try again a bit later.',
  not_in_squad: 'That person isn’t in your Cheer Squad any more.',
};

export function errorText(e) {
  return ERROR_TEXT[e?.code] || ERROR_TEXT.unavailable;
}
