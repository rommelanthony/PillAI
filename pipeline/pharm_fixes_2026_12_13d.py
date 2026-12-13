"""
pharm_fixes_2026_12_13d.py - the three NORMAL items from the 13 Dec review, wording
from each product's own Medsafe CMI. Snapshot pre-pharm-fixes-2026-12-13d. Never
sets reviewed_at.

    python pharm_fixes_2026_12_13d.py [--apply]
"""
import sys
import pharm_fixes_2026_12_13 as base
from pharm_fixes_2026_12_13 import ins

base.LABEL = 'pre-pharm-fixes-2026-12-13d'


def ace(brand):
    return (f'Get urgent help (call 111) if you get swelling of the face, lips, tongue or throat, or trouble breathing '
            f'or swallowing. This is a rare but serious reaction to {brand}. Do not take it if this has happened before '
            f'with any ACE inhibitor.')


def nsaid(brand, lowest=True):
    first = (f'Use the lowest dose of {brand} that relieves your pain, for the shortest time possible. This keeps the '
             f'risk of heart and blood vessel side effects as small as possible. ') if lowest else ''
    return (first + f'Tell your doctor first if you have had a stomach ulcer, bleeding or black stools, or have '
            f'kidney, liver or heart problems.')


TMP = ('Tell your doctor or pharmacist if you take blood pressure medicines that can increase potassium in your blood, '
       'or if you have kidney problems.')

base.FIX = {
    1683: ins(ace('Coversyl')), 1685: ins(ace('Coversyl')),
    4666: ins(ace('Arrow-Quinapril')), 1796: ins(ace('quinapril')),
    7131: ins(ace('Accuretic')), 7132: ins(ace('Accuretic')),
    644: ins(nsaid('Diclofenac Sandoz')), 650: ins(nsaid('Diclofenac Sandoz')),
    645: ins(nsaid('Voltaren', False)), 651: ins(nsaid('Voltaren', False)),
    4610: ins(nsaid('Mobiflam 25 Fast', False)), 146: ins(nsaid('Mobiflam 25 Fast', False)),
    2190: ins(TMP), 2192: ins(TMP),
}

if __name__ == '__main__':
    base.main('--apply' in sys.argv)
