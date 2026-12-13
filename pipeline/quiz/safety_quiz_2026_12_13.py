"""
safety_quiz_2026_12_13.py - hand-written Learn quiz questions on the safety facts
the generated quiz never tested (13 Dec pharmacist pre-review, item 6). Each fact
is checked against the product's own Medsafe CMI section (the regex must match),
and the question is filed against that leaflet so it is shown only to people
with that product. Unreviewed: shown with the "not checked by our pharmacist
yet" label like every other question. Idempotent (skips a question text that
already exists).

    python safety_quiz_2026_12_13.py [--apply]
"""
import re
import sys
import os
import psycopg
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'patient_layer'))
sys.path.insert(0, HERE)
import db
from gen_quiz import h, section_text, join_bodies

BY = 'hand-written+pharm-prereview-2026-12-13'

Q = [
  ('Chexate.pdf', r'ONCE A WEEK', 'How often is Chexate (methotrexate) usually taken for psoriasis?',
   ['Once a day', 'Twice a day', 'Once a week', 'Whenever the skin flares'], 2,
   'Methotrexate is taken only ONCE A WEEK for psoriasis. Taking it more often can cause serious reactions and death.'),
  ('methotrexatesandoz.pdf', r'once weekly injection', 'How often is a Methotrexate Sandoz injection usually given?',
   ['Every day', 'Once a week', 'Twice a day', 'Once a year'], 1,
   'Methotrexate Sandoz is usually given as a once-weekly injection. Never use it more often than your doctor prescribed.'),
  ('vinorelbineTeArai.pdf', r'weekly dose, taken in a single dose', 'How often is a dose of Vinorelbine Te Arai usually taken?',
   ['Once a week, as a single dose', 'Every morning', 'Three times a day', 'Only when you feel sick'], 0,
   'The usual dose is a weekly dose, taken in a single dose. Never take it more than once a week.'),
  ('Marevan.pdf', r'blood tests in order to check how well your blood is clotting', 'How does your doctor work out how much Marevan (warfarin) you need?',
   ['It is the same dose for everyone', 'From blood tests that check how well your blood is clotting', 'From your blood pressure', 'From your weight only'], 1,
   'Your doctor uses blood tests that check how well your blood is clotting. Your dose may change, so keep every blood test appointment.'),
  ('Coumadin.pdf', r'Do not take Coumadin during pregnancy', 'Can Coumadin (warfarin) be taken during pregnancy?',
   ['Yes, it is safe', 'No, it may harm the developing baby', 'Only in the last month', 'Only with food'], 1,
   'Do not take Coumadin during pregnancy: it may harm the developing baby. If you are planning a pregnancy, talk to your doctor.'),
  ('viagra.pdf', r'NITRATES', 'Which medicines must you NEVER take with Viagra?',
   ['Paracetamol', 'Nitrate medicines for angina, such as glyceryl trinitrate (GTN)', 'Vitamin C', 'Antacids'], 1,
   'Viagra with a nitrate medicine (such as GTN spray or tablets for angina) can cause a severe drop in blood pressure that may be difficult to treat.'),
  ('silvasta.pdf', r'nitrate medication', 'Which medicines must you NEVER take with Silvasta (sildenafil)?',
   ['Nitrate medicines for angina, such as GTN', 'Paracetamol', 'Antihistamines', 'Multivitamins'], 0,
   'Silvasta with any nitrate medicine can cause a severe drop in blood pressure that may be difficult to treat.'),
  ('tramal-sr.pdf', r'broken, chewed, crushed or dissolved', 'Why must Tramal SR tablets be swallowed whole?',
   ['They taste bitter', 'A broken, chewed or crushed tablet can release all the medicine at once and cause a fatal overdose', 'So they work faster', 'Because they are too big to break'], 1,
   'Tramal SR is slow-release. Breaking, chewing, crushing or dissolving it can release all of it at once, which can cause an overdose that may be fatal.'),
  ('arrowtramadol.pdf', r'cannabis and alcohol may result in severe drowsiness, decreased awareness, breathing problems, coma and death',
   'What can happen if you take tramadol with alcohol, cannabis or other medicines that make you drowsy?',
   ['Better pain relief with no risk', 'Nothing at all', 'Severe drowsiness, breathing problems, coma and death', 'A mild headache only'], 2,
   'Together they can cause severe drowsiness, decreased awareness, breathing problems, coma and death. Ask your doctor or pharmacist before combining them.'),
  ('Optisulin.pdf', r'carry some form of sugar to treat hypoglycaemia', 'What should you carry with you in case of a hypo (low blood sugar) while using Optisulin?',
   ['A bottle of water', 'Extra insulin', 'Some sugar, such as sugar sachets or jelly beans', 'A salty snack'], 2,
   'Carry some form of sugar, such as sugar sachets or jelly beans, to treat a hypo straight away.'),
  ('NovoRapid.pdf', r'Alcohol may mask the symptoms of hypos', 'How can alcohol affect you while you use NovoRapid?',
   ['It can hide the signs of a hypo and make your blood sugar rise or fall', 'It makes insulin work better with no risk', 'It has no effect', 'It cures diabetes'], 0,
   'Alcohol may hide the symptoms of a hypo, and your blood sugar may rise or fall. Check your blood sugar carefully if you drink.'),
  ('Epilim.pdf', r'seriously harm an unborn child', 'If you are able to have a baby, what does the Epilim leaflet say?',
   ['No precautions are needed', 'Use an effective method of birth control: Epilim can seriously harm an unborn child', 'Only take it in the evening', 'Stop it as soon as you feel well'], 1,
   'Epilim can seriously harm an unborn child. Use effective contraception, and if you want a baby or may be pregnant, see your doctor urgently. Do not stop Epilim on your own.'),
  ('epipen.pdf', r'outer mid-thigh', 'Where do you inject an EpiPen?',
   ['Into the arm', 'Into the outer middle part of the thigh', 'Into the stomach', 'Into a vein'], 1,
   'Inject into the outer mid-thigh, holding the leg firmly. Then call 111.'),
  ('ToujeoMax.pdf', r'Do NOT use a syringe', 'Can you use a syringe to draw insulin out of a Toujeo pen?',
   ['Yes, any time', 'Only if the pen is broken', 'No, never', 'Only for a double dose'], 2,
   'Never use a syringe to take insulin out of a Toujeo pen. Toujeo is 300 units/mL, so a syringe dose could be three times too strong.'),
]


def main(apply):
    with psycopg.connect(db.dsn()) as c:
        have = {r[0] for r in c.execute('select question from quiz_questions')}
        rows = []
        for fn, rx, q, ch, ci, ex in Q:
            assert len(ch) == 4 and 0 <= ci < 4
            d = c.execute("select id, medicine_id, source_url from cmi_documents where source_filename=%s and withdrawn_at is null", (fn,)).fetchone()
            assert d, fn
            secs = c.execute("""select section_key, array_agg(body order by ordinal) from cmi_sections
                                where document_id=%s group by section_key""", (d[0],)).fetchall()
            pat = re.compile(rx.replace(' ', r'\s+'), re.I)
            order = ['dose', 'warnings', 'used_for', 'side_effects', 'storage']
            secs.sort(key=lambda r: order.index(r[0]) if r[0] in order else 9)
            hit = [(k, join_bodies(b)) for k, b in secs if pat.search(join_bodies(b))]
            if not hit:
                raw = c.execute('select raw_text from cmi_documents where id=%s', (d[0],)).fetchone()[0] or ''
                assert pat.search(raw), f'{fn}: fact not in the leaflet: {rx}'
                print(f'  ({fn}: fact is in the leaflet text but not in a parsed section; filed without a section)')
                hit = [(None, None)]
            assert hit, f'{fn}: fact not in any section: {rx}'
            key, text = hit[0]
            if q in have:
                print('exists', q[:60]); continue
            rows.append((d[1], q, ch, ci, ex, d[2], [key] if key else None,
                         h(section_text({key: text}, [key])) if key else None, BY))
            print(f'{fn:<26} [{key}] {q}')
        print(len(rows), 'to insert')
        if apply and rows:
            with c.transaction():
                for r in rows:
                    c.execute("""insert into quiz_questions (medicine_id, question, choices, correct_index, explanation,
                                 source_url, source_sections, source_hash, generated_by, generated_at, is_stale)
                                 values (%s,%s,%s,%s,%s,%s,%s,%s,%s, now(), false)""", r)
            print('inserted (unreviewed)')


if __name__ == '__main__':
    main('--apply' in sys.argv)
