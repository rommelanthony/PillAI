// First-run flag for the welcome screen (src/ui/Welcome.jsx).
const KEY = 'pillai:welcomed';
export const needsWelcome = () => { try { return !localStorage.getItem(KEY); } catch { return false; } };
export const markWelcomeSeen = () => { try { localStorage.setItem(KEY, new Date().toISOString()); } catch { /* private mode */ } };
