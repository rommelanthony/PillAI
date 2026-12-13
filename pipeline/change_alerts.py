"""
change_alerts.py - the "your medicine's leaflet changed" feed.

Called by refresh_scheduled.py only after a run has PASSED (a rolled-back run
writes nothing). One row per leaflet per kind per run date in
public.medicine_changes, which anyone can read: the phone downloads the whole
feed and checks it against its own medicine list, so the server never learns
which medicines a person takes.

  leaflet_updated    Medsafe's leaflet text changed (byte-only changes and
                     leaflets whose parse was refused are not alerts)
  leaflet_withdrawn  Medsafe no longer serves the leaflet and no replacement
                     was found (the document is marked withdrawn)

Brand changes come from pharmacist-reviewed public.brand_switches rows and are
not written here. The words patients see are fixed templates in the app
(api/_lib/changes.js), not stored text.

To pull an alert: update medicine_changes set published = false where id = ...
"""
import re


def product_label(filename):
    stem = re.sub(r'\.pdf$', '', filename or '', flags=re.I)
    return stem.replace('_', ' ').strip() or None


def record(cur, today, changed_files, withdrawn_files):
    """Insert the alerts for one refresh run. Returns {'leaflet_updated': n, 'leaflet_withdrawn': n}."""
    out = {'leaflet_updated': 0, 'leaflet_withdrawn': 0}
    for kind, files, live in (('leaflet_updated', changed_files, True),
                              ('leaflet_withdrawn', withdrawn_files, False)):
        if not files:
            continue
        cur.execute(f"""select id, medicine_id, source_filename, source_url from cmi_documents
                        where source_filename = any(%s)
                          and withdrawn_at is {'null' if live else 'not null'}""", (sorted(files),))
        for did, mid, fn, url in cur.fetchall():
            cur.execute("""insert into medicine_changes (medicine_id, kind, document_id, product, source_url, detected_on)
                           values (%s, %s, %s, %s, %s, %s)
                           on conflict (document_id, kind, detected_on) do nothing""",
                        (mid, kind, did, product_label(fn), url, today))
            out[kind] += cur.rowcount
    return out
