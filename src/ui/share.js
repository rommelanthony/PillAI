// src/ui/share.js
//
// Share text or a file. The installed app uses the native share sheet
// (@capacitor/share); the Android WebView has no Web Share API, so without it
// Share could only copy. Web falls back to navigator.share, then the clipboard.

import { Capacitor } from '@capacitor/core';

const isNative = () => { try { return Capacitor.isNativePlatform(); } catch { return false; } };

/** Share some text. Returns 'shared' | 'cancelled' | 'copied' | 'failed'. */
export async function shareText(title, text) {
  if (isNative()) {
    try {
      const { Share } = await import('@capacitor/share');
      await Share.share({ title, text, dialogTitle: title });
      return 'shared';
    } catch (e) {
      if (/cancel/i.test(String(e?.message || e))) return 'cancelled';
    }
  }
  try {
    if (navigator.share) { await navigator.share({ title, text }); return 'shared'; }
  } catch (e) {
    if (e?.name === 'AbortError') return 'cancelled';
  }
  try { await navigator.clipboard.writeText(text); return 'copied'; } catch { return 'failed'; }
}

/**
 * Save a text file the user can keep (a backup). Installed app: written to the
 * app's cache folder and handed to the share sheet, so the user picks where it
 * goes (Drive, email, Files). Web: a normal download.
 * Returns 'shared' | 'cancelled' | 'downloaded' | 'failed'.
 */
export async function saveTextFile(filename, text, mime = 'application/json') {
  if (isNative()) {
    try {
      const { Filesystem, Directory, Encoding } = await import('@capacitor/filesystem');
      const { Share } = await import('@capacitor/share');
      const { uri } = await Filesystem.writeFile({ path: filename, data: text, directory: Directory.Cache, encoding: Encoding.UTF8 });
      try {
        await Share.share({ title: filename, files: [uri], dialogTitle: 'Save your Pill-AI backup' });
        return 'shared';
      } catch (e) {
        return /cancel/i.test(String(e?.message || e)) ? 'cancelled' : 'failed';
      } finally {
        // The share sheet has its own copy by now; don't leave the file behind.
        setTimeout(() => { Filesystem.deleteFile({ path: filename, directory: Directory.Cache }).catch(() => {}); }, 60_000);
      }
    } catch {
      return 'failed';
    }
  }
  try {
    const url = URL.createObjectURL(new Blob([text], { type: mime }));
    const a = document.createElement('a');
    a.href = url; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
    return 'downloaded';
  } catch {
    return 'failed';
  }
}
