"""
pharm_fixes_2026_12_13.py - critical/high (and simple normal) safety fixes from the
13 Dec 2026 pharmacist pre-review (pharmacist-prereview-2026-12-13.md).

Rommel approved 13 Dec 2026 ("Fix then do another deep review").
- Snapshots every touched answer into answer_snapshots first
  (label pre-pharm-fixes-2026-12-13).
- Never sets reviewed_at. Text is grounded in the Medsafe CMI in cmi_sections,
  or is standard NZ patient-safety wording (Healthify) flagged for the pharmacist.

    python pharm_fixes_2026_12_13.py            # dry run: shows what would change
    python pharm_fixes_2026_12_13.py --apply
"""
import re, sys, json
sys.path.insert(0, r'C:\Users\romme\projects\Pill-AI\pipeline\patient_layer')
import db, psycopg

LABEL = 'pre-pharm-fixes-2026-12-13'
EMERG = re.compile(r'(0800 POISON|0800 764 766|dial 111|too much)', re.I)

def before_emergency(body, text):
    """Insert text before a closing emergency/overdose paragraph (or append).
    A '- ' bullet joins the bullet list above it; plain text is its own paragraph."""
    paras = body.rstrip().split('\n\n')
    k = len(paras)
    while k > 1 and EMERG.search(paras[k - 1]) and not paras[k - 1].lstrip().startswith('- '):
        k -= 1
    head, tail = paras[:k], paras[k:]
    if text.startswith('- ') and head[-1].lstrip().startswith('- '):
        head[-1] = head[-1].rstrip() + '\n' + text
    else:
        head.append(text)
    return '\n\n'.join(head + tail)

def rep(old, new):
    def f(body):
        assert old in body, f'text not found: {old[:60]!r}'
        return body.replace(old, new, 1)
    return f

def ins(text):
    return lambda body: before_emergency(body, text)

def chain(*fs):
    def f(body):
        for g in fs:
            body = g(body)
        return body
    return f

def whole(text):
    t = re.sub(r'\s+- ', '\n- ', text)
    t = re.sub(r'([.:])  (?=\S)', r'\1\n\n', t)
    return lambda body: t.strip()

# ---- standard blocks -------------------------------------------------------
OPIOID = ('Opioid safety: too much can slow or stop your breathing. Signs include being very sleepy or hard to wake, '
          'and slow or shallow breathing. Call 111 straight away. Do not take it with alcohol, sleeping tablets or '
          'benzodiazepines (such as diazepam or lorazepam) unless your doctor says so. Keep it locked away from '
          'children and never share it.')
OPIOID_INJ = ('Opioid safety: this medicine can slow your breathing. Tell your nurse or doctor straight away if you feel '
              'very sleepy or your breathing feels slow or shallow. Do not drink alcohol or take sleeping tablets or '
              'benzodiazepines unless your doctor says so.')
METHADONE = ('Methadone stays in your body for a long time, so an overdose can happen many hours after a dose. Never share '
             'your dose; even a small amount can kill a child or someone not used to opioids. Methadone can affect your '
             'heart rhythm: tell your doctor about fainting, a racing or irregular heartbeat.')
PARA = ('Do not take any other medicine that contains paracetamol (many cold, flu and pain products do) unless your '
        'doctor or pharmacist says so. Too much paracetamol can cause serious liver damage, even if you feel well at first.')
WARF = ('Warfarin safety: your INR blood test decides your dose, so keep every test. Do not start or stop any medicine, '
        'supplement or herbal product (including aspirin, ibuprofen, antibiotics and St John\u2019s wort) without checking '
        'with your pharmacist or doctor. Keep the amount of vitamin K foods (such as leafy green vegetables) steady. '
        'Marevan and Coumadin tablets look different and are not swapped: stay on the brand your pharmacy gives you.')
HYPO = ('Low blood sugar (a hypo): if you feel shaky, sweaty, hungry, confused or dizzy, take something sugary now, such as '
        'glucose tablets or juice, then a snack. If someone is drowsy or unconscious, do not give food or drink: put them '
        'in the recovery position and call 111.')
ASTHMA = ('If your reliever is not helping, you need it again within 3 hours, or you are struggling to breathe or speak, '
          'this is an emergency: call 111.')

FIX = {
  # ===== C1 methotrexate oral =====
  1341: chain(
      rep('For psoriasis, take it only ONCE A WEEK on the same day; taking it more often can cause serious reactions and death.',
          'Most people take Chexate only ONCE A WEEK, on the same day each week. Never take it every day unless your specialist has told you to. Taking it more often than prescribed can cause serious reactions and death.'),
      rep(' The recommended daily intake is 8 glasses.', ''),
      ins('- You will need regular blood tests. If your doctor has prescribed folic acid, take it on a different day from Chexate.')),
  13849: chain(
      rep('Take Chexate exactly as your doctor prescribed. Never take it more often or in a higher dose.',
          'Take Chexate exactly as your doctor prescribed. Most people take it only ONCE A WEEK, on the same day each week. Never take it more often or in a higher dose.'),
      rep(' The recommended daily intake is 8 glasses.', '')),
  13837: rep('Never take a double dose to make up for the missed dose.',
             'Never take a double dose to make up for the missed dose. Chexate is usually taken ONCE A WEEK, so do not take it on the following days to catch up.'),
  1345: ins('Doctors also commonly prescribe methotrexate for rheumatoid arthritis and other inflammatory conditions, usually as a once-a-week dose. Ask your doctor or pharmacist why you have been prescribed it.'),

  # ===== C2 adrenaline (EpiPen 0.3 mg vs EpiPen Jr 0.15 mg) =====
  45: whole('Key points: Use your EpiPen straight away at the first signs of a severe allergic reaction, then call 111. Carry two auto-injectors at all times.  '
            'There are two strengths. Use the one your doctor or pharmacist prescribed for you:  '
            '\n- EpiPen (0.3 mg adrenaline) is for adults and children weighing 30 kg or more. '
            '\n- EpiPen Jr (0.15 mg adrenaline) is for children weighing 15 kg to 30 kg. '
            '\n- EpiPen is not used for children under 15 kg unless a doctor has assessed them. '
            '\n- It is injected into the outer thigh muscle and is for single use only. '
            '\n- Replace the auto-injector immediately after use, even if some medicine remains, and give the used pen to a doctor, pharmacist or hospital.  '
            'Ask your doctor or pharmacist to show you how to use it, and practise with a training device.'),
  11889: whole('Key points: Use your EpiPen immediately when signs of a severe allergic reaction start, then call 111. It is injected into the thigh muscle and is for single use only.  '
               '\n- EpiPen (0.3 mg) is for people weighing 30 kg or more. EpiPen Jr (0.15 mg) is for children weighing 15 kg to 30 kg. '
               '\n- Carry two auto-injectors with you at all times. '
               '\n- Ask your doctor or pharmacist to show you how to use it. You can practise with a training device that has no medicine or needle.  '
               'Replace the pen immediately after use. Do not reuse it, even if some adrenaline remains. Give the used pen to a doctor, pharmacist or hospital for safe disposal.'),
  47: chain(rep('Key points: EpiPen Jr is for', 'Key points: EpiPen and EpiPen Jr are for'),
             rep('in children.', 'in adults and children. EpiPen Jr is the children\u2019s strength, for children weighing 15 kg to 30 kg.')),

  # ===== C3 codeine how_to_take =====
  12623: rep('\n- Adolescents and children should take it only as prescribed by their doctor.',
             '\n- Do not give it to children under 12 years. Do not give it to anyone under 18 years for pain after tonsil or adenoid removal. Do not use it while breastfeeding.'),

  # ===== C4 warfarin =====
  2279: ins(WARF), 15308: ins(WARF),
  15298: ins('Heavy drinking or binge drinking can change your INR and raise your bleeding risk. Keep any drinking small and steady.'),
  2280: rep('Key points: Get urgent help for severe allergic reactions or signs of bleeding in the brain.',
            'Key points: Call 111 or go to the Emergency Department for heavy bleeding that will not stop, vomiting blood, black or bloody bowel motions, a severe headache (especially after a fall or knock), or signs of a severe allergic reaction.'),

  # ===== C5 buprenorphine injection (Temgesic merged with Sublocade) =====
  303: chain(rep('Key points: ', 'Key points: This answer is about Sublocade, a monthly injection for opioid dependence. Temgesic is a different buprenorphine injection for short-term pain, given in hospital at much smaller doses: ask your nurse or doctor about Temgesic. '),
             ins(OPIOID_INJ)),
  12290: rep('Key points: ', 'Key points: This answer is about Sublocade (monthly injection for opioid dependence), not Temgesic (a pain injection given in hospital). '),
  305: ins('Temgesic is a different buprenorphine injection used in hospital for short-term relief of severe pain.'),

  # ===== H1 paclitaxel / Abraxane =====
  1623: ins('ABRAXANE (albumin-bound paclitaxel) is not interchangeable with ordinary paclitaxel infusions: the doses and schedules are different.'),
  14278: ins('ABRAXANE is not interchangeable with ordinary paclitaxel: the doses and schedules are different.'),
  1625: ins('ABRAXANE is a special albumin-bound form of paclitaxel. Ordinary paclitaxel infusions are a different product with different doses.'),

  # ===== H2 rituximab =====
  1851: rep('\n- Your dose depends on your body weight and height.',
            '\n- Your dose depends on your condition. For rheumatoid arthritis, the usual dose is 1000 mg, followed by a second 1000 mg dose two weeks later, given with methotrexate. The doses below are for cancers of the blood.\n- For cancers, your dose depends on your body weight and height.'),
  14630: rep('\n- The usual dose when MABTHERA is given alone',
             '\n- For rheumatoid arthritis, the usual dose is 1000 mg, then a second 1000 mg dose two weeks later.\n- For cancers, the usual dose when MABTHERA is given alone'),

  # ===== H3 infliximab IV vs SC =====
  1113: rep('Key points: ', 'Key points: Remicade and Renflexis are given only as a drip into a vein, not under the skin. For rheumatoid arthritis the usual drip dose is 3 mg per kg at the start, at 2 and 6 weeks, then every 8 weeks. The details below are for REMSIMA SC. '),
  13509: rep('Key points: ', 'Key points: Remicade and Renflexis are given only as a drip into a vein in a clinic. The details below are for REMSIMA SC. '),

  # ===== H4 clonazepam: injection slot held tablet text =====
  476: whole('Key points: RIVOTRIL comes as tablets, oral drops and an injection. Take it exactly as your doctor prescribed and do not stop suddenly or lower your dose without checking with your doctor.  '
             '\n- The injection is used for severe, continuous seizures (status epilepticus). Only a doctor gives it, usually in hospital. '
             '\n- Tablets and drops: the usual adult dose is 3 to 6 mg a day. Infants and children may need less. Your doctor may start with a low dose and increase it slowly. Take it with or without food. '
             '\n- If you miss a tablet or drops dose, take it when you remember unless it is nearly time for your next dose. Do not take a double dose.  '
             'Ask your doctor or pharmacist if your dose or a missed dose is unclear. In an emergency, call the Poisons Centre on 0800 POISON (0800 764 766) or dial 111.'),
  12553: rep('Key points: Take RIVOTRIL exactly as your doctor prescribed.',
             'Key points: RIVOTRIL injection is only given by a doctor, for severe continuous seizures. For RIVOTRIL tablets or drops, take it exactly as your doctor prescribed.'),

  # ===== H5 opioid class block =====
  515: ins(OPIOID), 655: ins(OPIOID), 1328: chain(ins(OPIOID), ins(METHADONE)),
  1331: chain(ins(OPIOID), ins(METHADONE)), 1332: chain(ins(OPIOID), ins(METHADONE)),
  1466: ins(OPIOID), 1613: ins(OPIOID), 1615: ins(OPIOID_INJ), 1616: ins(OPIOID),
  1647: chain(ins(OPIOID), ins(PARA)), 1689: ins(OPIOID), 7126: ins(OPIOID),
  15862: ins(OPIOID + ' Fold used patches in half (sticky sides together) and return them to a pharmacy.'),

  # ===== H6 paracetamol in other combination/oral products =====
  15780: ins(PARA), 17548: ins(PARA), 7038: ins(PARA), 14309: ins(PARA),
  1642: ins(PARA), 15620: ins(PARA), 7121: ins(PARA), 15612: ins(PARA),
  1653: ins(PARA), 15622: ins(PARA), 7095: ins(PARA), 15598: ins(PARA),

  # ===== H7 lithium =====
  1253: ins('- Drink enough fluid every day and keep your salt intake steady. Tell your doctor straight away if you have vomiting, diarrhoea, a fever or heavy sweating, or start a diet, as lithium levels can rise quickly. Avoid anti-inflammatory painkillers such as ibuprofen, diclofenac or naproxen unless your doctor agrees. Lithium brands and slow-release tablets (such as Priadel) are not interchangeable: stay on the one you were given.'),
  13712: ins('- Drink enough fluid and keep your salt intake steady. Tell your doctor straight away about vomiting, diarrhoea, fever or heavy sweating. Avoid ibuprofen and similar anti-inflammatory painkillers unless your doctor agrees.'),

  # ===== H8 Bisolvon Dry (was raw leaflet text) =====
  626: whole('Key points: Follow the dose on the Bisolvon Dry Oral Liquid pack. Adults must not take more than 60 mL in 24 hours.  '
             '\n- Each 5 mL contains 10 mg of dextromethorphan. Use the measuring cup provided. '
             '\n- Do not give it to children under 6 years. Children aged 6 to 11 years should use it only on the advice of a doctor, pharmacist or nurse practitioner. '
             '\n- If you miss a dose and think you still need it, take your next dose when it is due. Do not take a double dose. '
             '\n- If your cough lasts more than 5 days, see your doctor before taking more. '
             '\n- Too much can cause sleepiness, confusion, agitation, hallucinations, shallow breathing or fits.  '
             'If you think you or someone else has taken too much, get help immediately, even without symptoms. In an emergency, call the Poisons Centre on 0800 POISON (0800 764 766) or dial 111.'),

  # ===== H9 insulin glargine: Toujeo =====
  1125: ins('- Toujeo is a stronger insulin glargine (300 units/mL). It is not swapped unit-for-unit with Lantus or Optisulin (100 units/mL) without your doctor\u2019s advice, and must never be drawn out of its pen with a syringe.'),
  15447: ins('- If you use Toujeo (300 units/mL), never draw it out of the pen with a syringe, and do not switch between Toujeo and Lantus or Optisulin without your doctor\u2019s advice.'),

  # ===== H10 hypo escalation =====
  1010: ins(HYPO), 262: ins(HYPO),

  # ===== NORMAL (simple wording fixes) =====
  1325: ins('- Sick days: if you are vomiting, have diarrhoea or cannot drink enough, stop metformin and contact your doctor or pharmacist. Tell your doctor you take metformin before surgery or an X-ray or scan with contrast dye.'),
  1896: ins(ASTHMA), 1899: ins(ASTHMA), 4671: ins(ASTHMA),
  130: rep('Contact your doctor immediately or go to the Emergency Department if symptoms worsen or do not go away.',
           'Call 111 or go to the Emergency Department straight away for heavy bleeding, bleeding that will not stop, vomiting blood, black or bloody stools, or signs of a severe allergic reaction. Tell your dentist or surgeon that you take ELIQUIS before any procedure.'),
  2007: ins('- Stay on the same brand of tacrolimus: brands are not interchangeable and a switch needs blood-level checks. Keep every blood test. Tell your doctor about fever, sore throat or other signs of infection.'),
  1520: rep('\n- If too much is given, you may become extremely sleepy, confused, dizzy, weak, or unconscious. Get urgent medical help, even without symptoms.',
            '\n- Staff watch for signs of too much, such as very high blood pressure, a severe headache or a slow heartbeat. Tell them straight away if you have a headache or chest pain.'),
}

def main(apply):
    with psycopg.connect(db.dsn()) as c:
        ids = list(FIX)
        rows = {r[0]: r[1] for r in c.execute('select id, body from answers where id = any(%s)', (ids,))}
        missing = set(ids) - set(rows)
        assert not missing, f'missing answers: {missing}'
        new = {}
        for i, f in FIX.items():
            b = f(rows[i])
            assert b != rows[i], f'no change for {i}'
            new[i] = b
        print(f'{len(new)} answers would change')
        if not apply:
            for i in list(new):
                print(f'--- {i}\n{new[i]}\n')
            return
        with c.transaction():
            c.execute("""insert into answer_snapshots (snapshot_label, taken_at, answer_id, medicine_id, intent, lang, form_group, body, source_url, generated_by, generated_at)
                         select %s, now(), id, medicine_id, intent, lang, form_group, body, source_url, generated_by, generated_at
                         from answers where id = any(%s)""", (LABEL, ids))
            for i, b in new.items():
                c.execute("update answers set body=%s where id=%s", (b, i))
        print(f'applied; snapshot {LABEL}')

if __name__ == '__main__':
    main('--apply' in sys.argv)
