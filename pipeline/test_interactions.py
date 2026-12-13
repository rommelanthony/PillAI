"""
Tests for interaction_mentions.py. The first fixture starts with Marevan.pdf's
own layout (allergy list, conditions, "Taking other medicines"); the bullet
list after "These include:" is shortened and partly made up, for the test only.
"""
from interaction_mentions import Names, candidates, passages, quote_in_text

MEDS = [
    (1, 'warfarin-sodium', 'Warfarin Sodium'),
    (2, 'aspirin', 'Aspirin'),
    (3, 'ibuprofen', 'Ibuprofen'),
    (4, 'amiodarone-hydrochloride', 'Amiodarone Hydrochloride'),
    (5, 'penicillin', 'Penicillin'),
    (6, 'paracetamol', 'Paracetamol'),
    (7, 'available', 'Available'),            # junk name in the corpus
    (8, 'warfarin', 'Warfarin'),              # bare shell of 1
    (9, 'diclofenac-sodium', 'Diclofenac Sodium'),
]
NAMES = [
    (1, 'Marevan', 'brand'), (3, 'Nurofen', 'brand'), (4, 'Cordarone X', 'brand'),
    (6, 'Panadol', 'brand'), (9, 'Voltaren', 'brand'),
]
CLASSES = [
    {'phrase': r'non-?steroidal anti-?inflammatory|NSAIDs?', 'members': ['ibuprofen', 'diclofenac'], 'approved': True},
    {'phrase': r'medicines? (?:used )?for depression', 'members': ['sertraline'], 'approved': False},
]

MAREVAN = """Tell your doctor if:
1. you have allergies to:
• Any other medicines including warfarin
• penicillin or other antibiotics
2. you have, or have had, the following
medical conditions:
• bleeding tendencies
If you have not told your doctor about any of the
above, tell them before you start taking
MAREVAN.

Taking other medicines
Tell your doctor if you are taking any other
medicines, including any medicines, vitamins or
supplements that you buy without a prescription.
Some medicines may interfere with MAREVAN
and affect how it works. These include:
• aspirin
• medications called non-steroidal anti-
inflammatory drugs (NSAIDs), such as Nurofen
• amiodarone (Cordarone X), used to treat
irregular heart beat
• paracetamol, if taken regularly
These medicines may be affected by MAREVAN.
How to take MAREVAN
Take it with water. Available as tablets. Do not take with aspirin unless told.
"""

N = Names(MEDS, NAMES, CLASSES)


def by_other(rows):
    out = {}
    for r in rows:
        out.setdefault(r['other_medicine_id'], []).append(r)
    return out


def test_marevan():
    rows = by_other(candidates(MAREVAN, 1, N))
    # named in the passage
    assert set(rows) >= {2, 3, 4, 6}, rows.keys()
    # the class line names Nurofen, so ibuprofen comes from the name, not the class
    assert all(r['match_kind'] == 'name' for r in rows[3])
    # diclofenac only through the approved NSAID class
    assert rows[9][0]['match_kind'] == 'class'
    # allergy list (penicillin) and the storage/how-to lines are not interactions
    assert 5 not in rows
    assert 7 not in rows
    # never itself, nor its bare shell
    assert 1 not in rows and 8 not in rows
    q = rows[4][0]['quote']
    assert 'Some medicines may interfere with MAREVAN' in q
    assert 'amiodarone (Cordarone X), used to treat irregular heart beat' in q
    assert quote_in_text(q, MAREVAN)


def test_unapproved_class_ignored():
    text = 'Taking other medicines\nSome medicines may interfere with X. These include:\n• medicines used for depression\n'
    assert candidates(text, 1, N) == []


def test_sentences_without_bullets():
    text = ('Taking other medicines\nTell your doctor if you take other medicines. '
            'Ibuprofen may increase the risk of bleeding. Store below 25 degrees.\n')
    rows = candidates(text, 1, N)
    assert [r['other_medicine_id'] for r in rows] == [3]
    assert rows[0]['quote'] == 'Ibuprofen may increase the risk of bleeding.'


def test_whole_words_only():
    text = 'Taking other medicines\nThese include:\n• paracetamolx and aspirine\n'
    assert candidates(text, 1, N) == []


def test_quote_must_be_in_text():
    assert not quote_in_text('aspirin … made up words', MAREVAN)


def test_passages_stop_at_next_heading():
    ps = list(passages(MAREVAN))
    joined = ' '.join(' '.join(items) for _, items in ps)
    assert 'Take it with water' not in joined


MOTILIUM = """Do not take MOTILIUM if:
• you have an allergy to MOTILIUM, or any of the ingredients.
• you have problems with your heart, including abnormal heart beat
• an antibiotic, such as erythromycin
Before you start to take it
Tell your doctor if you have an allergy to penicillin.
"""


def test_contraindication_list_is_read():
    meds = MEDS + [(20, 'domperidone', 'Domperidone'), (21, 'erythromycin', 'Erythromycin')]
    rows = candidates(MOTILIUM, 20, Names(meds, NAMES))
    assert [r['other_medicine_id'] for r in rows] == [21]
    assert 'Do not take MOTILIUM if' in rows[0]['quote']


def test_condition_words_and_own_product_skipped():
    meds = MEDS + [(30, 'nicotine', 'Nicotine'), (31, 'lithium-carbonate', 'Lithium Carbonate'), (32, 'fluticasone', 'Fluticasone')]
    names = NAMES + [(32, 'Rexair', 'brand')]
    n = Names(meds, names)
    text = ('Taking other medicines\nThese include:\n• bupropion, a medicine for nicotine dependence\n'
            '• lithium, used for mood\n• Rexair Inhaler\n')
    got = {r['other_medicine_id'] for r in candidates(text, 1, n, 'rexair.pdf')}
    assert got == {31}, got


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
    print('interaction_mentions: all tests passed')
