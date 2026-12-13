"""Unit tests for parse_datasheet.py (no PDFs needed). python test_parse_datasheet.py"""
from parse_datasheet import parse_pages, revision_date

FOOT = 'EXAMPLEPRIL Data Sheet 12 March 2025\n'

NEW = [
    FOOT + 'NEW ZEALAND DATA SHEET\n1 PRODUCT NAME\nExamplepril 10 mg tablets\n'
           '2 QUALITATIVE AND QUANTITATIVE COMPOSITION\nEach tablet contains 10 mg.\n'
           '3 PHARMACEUTICAL FORM\nWhite tablet.\n4 CLINICAL PARTICULARS\n'
           '4.1 Therapeutic indications\nTreatment of hypertension.\n'
           '4.2\nDose and method of administration\nAdults: 10 mg once daily. Maximum 40 mg daily.\n'
           'See section 4.4 for renal impairment.\n1 of 3',
    FOOT + '4.3 Contraindications\nHypersensitivity to examplepril.\n'
           '4.4 Special warnings and precautions for use\nAngioedema may occur; stop treatment.\n'
           '4.5 Interaction with other medicines and other forms of interaction\nPotassium supplements.\n'
           '4.6 Fertility, pregnancy and lactation\nDo not use in pregnancy.\n'
           '4.7 Effects on ability to drive and use machines\nDizziness may occur.\n2 of 3',
    FOOT + '4.8 Undesirable effects\nCommon: cough, dizziness.\nRare: angioedema.\n'
           '4.9 Overdose\nHypotension. Contact the National Poisons Centre.\n'
           '5 PHARMACOLOGICAL PROPERTIES\nACE inhibitor.\n6.4 Special precautions for storage\n'
           'Store below 25 C.\n10 DATE OF REVISION OF THE TEXT\n12 March 2025\n3 of 3',
]


def test_numbered():
    r = parse_pages(NEW)
    s = r['sections']
    assert r['layout'] == 'numbered', r
    assert set(s) == {'used_for', 'dose', 'side_effects', 'warnings', 'storage'}, s.keys()
    assert s['used_for']['body'] == 'Treatment of hypertension.'
    # number on its own line, title on the next
    assert 'Maximum 40 mg daily' in s['dose']['body']
    # cross-reference inside a paragraph is not a heading
    assert 'See section 4.4' in s['dose']['body']
    # overdose appended to dose
    assert 'Hypotension' in s['dose']['body'] and 'Overdose' in s['dose']['body']
    assert 'Angioedema may occur' in s['warnings']['body'] and 'Do not use in pregnancy' in s['warnings']['body']
    assert 'Dizziness may occur' in s['warnings']['body']
    # interactions are not part of warnings
    assert 'Potassium supplements' not in s['warnings']['body']
    assert 'cough' in s['side_effects']['body'] and 'ACE inhibitor' not in s['side_effects']['body']
    assert s['storage']['body'] == 'Store below 25 C.'
    # running footer and page numbers removed
    assert all('EXAMPLEPRIL Data Sheet' not in v['body'] and '2 of 3' not in v['body'] for v in s.values())
    assert r['revised'] == '2025-03-12', r['revised']
    assert r['missing'] == []


OLD = [
    'DATA SHEET\nNAME OF THE MEDICINE\nOldamol\nINDICATIONS\nRelief of pain.\n'
    'CONTRAINDICATIONS\nSevere liver disease.\nPRECAUTIONS\nUse with care in the elderly.\n'
    'ADVERSE EFFECTS\nNausea and rash.\nDOSAGE AND ADMINISTRATION\nAdults: 1 g every 4 hours, no more than 4 g a day.\n'
    'OVERDOSAGE\nLiver damage.\nPRESENTATION\nTablets.\nSTORAGE\nStore below 30 C.\n'
    'DATE OF PREPARATION\n4/7/2019',
]


def test_old_layout():
    r = parse_pages(OLD)
    s = r['sections']
    assert r['layout'] == 'old', r
    assert s['used_for']['body'] == 'Relief of pain.'
    assert 'no more than 4 g a day' in s['dose']['body'] and 'Liver damage' in s['dose']['body']
    assert 'Severe liver disease' in s['warnings']['body'] and 'elderly' in s['warnings']['body']
    assert s['side_effects']['body'] == 'Nausea and rash.'
    assert s['storage']['body'] == 'Store below 30 C.'
    assert r['revised'] == '2019-07-04', r['revised']


def test_table_rows_are_not_headings():
    pages = ['4.1 Therapeutic indications\nGout.\n4.2 Dose and method of administration\n'
             '4.1\n100 mg\n4.8 Undesirable effects\nRash.\n4.3 Contraindications\nNone.']
    s = parse_pages(pages)['sections']
    # "4.1" followed by "100 mg" is a table row, so the dose body keeps it
    assert '100 mg' in s['dose']['body'], s['dose']
    assert s['used_for']['body'] == 'Gout.'


def test_revision_formats():
    assert revision_date('10 DATE OF REVISION OF THE TEXT\nMarch 2024') == '2024-03-01'
    assert revision_date('nothing here') is None


def test_form_groups():
    from datasheet_load import form_group_of
    cases = {'Tablet': 'oral_solid', 'Film coated tablet': 'oral_solid', 'Solution for injection': 'injection',
             'Powder for injection': 'injection', 'Cream': 'topical', 'Transdermal patch': 'topical',
             'Oral solution': 'oral_liquid', 'Sublingual spray': 'sublingual', 'Eye drops, solution': 'eye_ear',
             'Nasal spray, solution': 'nasal', 'Soft gelatin capsule': 'oral_solid', 'Gel': 'topical', 'Concentrate for infusion': 'injection', '': 'unknown'}
    for t, want in cases.items():
        assert form_group_of(t) == want, (t, form_group_of(t), want)


if __name__ == '__main__':
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            fn()
            print('ok', name)
