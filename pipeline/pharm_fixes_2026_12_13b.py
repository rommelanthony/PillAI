"""
pharm_fixes_2026_12_13b.py - round 2: critical gaps found in the 13 Dec three-lens
deep review (GP / pharmacist / medication safety). All text is from the Medsafe CMI
in cmi_sections. Snapshot label pre-pharm-fixes-2026-12-13b. Never sets reviewed_at.

    python pharm_fixes_2026_12_13b.py [--apply]
"""
import sys
import pharm_fixes_2026_12_13 as base
from pharm_fixes_2026_12_13 import ins, rep, chain

base.LABEL = 'pre-pharm-fixes-2026-12-13b'

VINO = ('Oral vinorelbine is taken ONCE A WEEK at most. Never take it more than once a week. The total dose must '
        'never be more than 160 mg in a week.')
NITR = ('Never take it if you use any nitrate medicine for angina or chest pain, such as glyceryl trinitrate (GTN) '
        'spray, tablets or patches, or isosorbide. Together they can cause a severe, dangerous drop in blood pressure.')
VALP = ('Epilim can seriously harm an unborn baby. If you could become pregnant, you must use effective contraception '
        'during your whole treatment. If you want a baby or think you may be pregnant, see your doctor urgently, but do '
        'not stop Epilim on your own.')
MYCO = ('Do not take it if you are pregnant or breastfeeding. If you could become pregnant, you must use two reliable '
        'forms of contraception. It can harm an unborn baby.')

base.FIX = {
  2259: chain(rep('Key points: Take Vinorelbine by mouth exactly as your doctor tells you.',
                  'Key points: Take Vinorelbine by mouth exactly as your doctor tells you, usually ONCE A WEEK.'), ins(VINO)),
  15254: chain(rep('Key points: Take Vinorelbine by mouth, exactly as your doctor tells you.',
                   'Key points: Take Vinorelbine by mouth, exactly as your doctor tells you, usually ONCE A WEEK.'), ins(VINO)),
  15252: ins('Vinorelbine is taken no more than ONCE A WEEK. Never take an extra dose on another day to catch up.'),
  1929: rep('Key points: ', 'Key points: ' + NITR + ' '), 14741: rep('Key points: ', 'Key points: ' + NITR + ' '),
  1932: rep('Key points: ', 'Key points: ' + NITR + ' '), 14746: rep('Key points: ', 'Key points: ' + NITR + ' '),
  1146: ins('Do not take medicines for erectile dysfunction, such as sildenafil (Viagra), tadalafil (Cialis) or vardenafil, while using Duride: together they can cause a dangerous drop in blood pressure.'),
  13539: ins('Do not take sildenafil (Viagra), tadalafil (Cialis) or vardenafil with Duride.'),
  1951: ins(VALP), 1955: ins(VALP), 14781: ins(VALP),
  1460: ins(MYCO), 1462: ins(MYCO),
}

if __name__ == '__main__':
    base.main('--apply' in sys.argv)
