"""
pharm_fixes_2026_12_13c.py - round 3 (13 Dec, after "Fix" on the open high-risk items).

1. Pregnancy warnings for teratogens whose used_for/dose answers never mentioned
   pregnancy (carbamazepine, topiramate, phenytoin, methotrexate, warfarin,
   leflunomide, finasteride). Wording is from each product's own Medsafe CMI.
2. Toujeo (now its own medicine): the 300 units/mL and "never draw out with a
   syringe" warnings, from the Toujeo Max CMI.
3. Remsima SC dose answer now leads with Remsima SC; the IV-brand note moves to
   the end (it was a stopgap while the two shared one medicine).
4. Every dose answer whose "Key points" opens on overdose advice: the overdose
   sentence moves to the end of the answer, nothing is dropped.

Snapshot label pre-pharm-fixes-2026-12-13c. Never sets reviewed_at.

    python pharm_fixes_2026_12_13c.py [--apply]
"""
import re
import sys
import psycopg
import pharm_fixes_2026_12_13 as base
from pharm_fixes_2026_12_13 import ins, rep, chain, before_emergency
sys.path.insert(0, 'patient_layer')
import db

base.LABEL = 'pre-pharm-fixes-2026-12-13c'

TEGRETOL = ('Pregnancy: Tegretol may cause harm or abnormalities in your baby. If you are pregnant or plan to become '
            'pregnant, tell your doctor, but do not stop taking it on your own.')
TOPIRAMATE = ('Pregnancy: topiramate can harm an unborn baby. It must not be taken for migraine if you are pregnant. If you '
              'could become pregnant, use effective contraception and talk to your doctor. For epilepsy, do not stop it '
              'or your contraception without talking to your doctor first.')
DILANTIN = ('Pregnancy: if you are pregnant or plan to become pregnant, tell your doctor promptly. Do not stop Dilantin '
            'on your own, because seizures can be dangerous to you and the baby. If you could become pregnant, ask '
            'your doctor about effective birth control.')
MTX = ('Pregnancy: methotrexate may harm an unborn baby and cause birth defects or miscarriage if either partner is '
       'taking it. Do not take it if you are pregnant. Talk to your doctor about reliable contraception if you or '
       'your partner could become pregnant.')
WARF = ('Pregnancy: do not take warfarin if you are pregnant. It may harm your developing baby. If you are planning a '
        'pregnancy, talk to your doctor first.')
ARAVA = ('Pregnancy: do not take Arava if you are pregnant, plan to become pregnant, are breastfeeding, or are not using '
         'reliable birth control. Men wishing to father a child should also talk to their doctor first.')
PROPECIA = ('Women who are pregnant or may be pregnant must not take PROPECIA, and must not handle crushed or broken '
            'tablets. It can cause abnormalities of the sex organs in a male baby.')
TOUJEO = ('Toujeo is a stronger insulin glargine (300 units/mL). Do not use it together with Lantus (100 units/mL). '
          'When you change from or to another insulin, your doctor will check your blood sugar closely. Never use a '
          'syringe to draw insulin out of the pen.')

FIX = {
    2025: ins(TEGRETOL), 2027: ins(TEGRETOL),
    2130: ins(TOPIRAMATE), 2132: ins(TOPIRAMATE),
    1707: ins(DILANTIN), 1709: ins(DILANTIN),
    1340: ins(MTX), 1341: ins(MTX), 1344: ins(MTX), 1345: ins(MTX),
    2279: ins(WARF), 2281: ins(WARF),
    1205: ins(ARAVA), 1207: ins(ARAVA),
    866: ins(PROPECIA), 868: ins(PROPECIA),
    17872: ins(TOUJEO),
    1113: chain(
        rep('Key points: Remicade and Renflexis are given only as a drip into a vein, not under the skin. For rheumatoid '
            'arthritis the usual drip dose is 3 mg per kg at the start, at 2 and 6 weeks, then every 8 weeks. The details '
            'below are for REMSIMA SC. REMSIMA SC starts',
            'Key points: REMSIMA SC starts'),
        ins('Remicade, Renflexis and Inflectra are different infliximab products. They are given only as a drip into a '
            'vein, with weight-based doses, and are not the same as REMSIMA SC under the skin.')),
}

OVERDOSE = re.compile(r'\b(taken too much|took too much|too much|overdose|poisons centre|poisons information|dial 111|'
                      r'emergency department|urgent medical help|get help immediately)\b', re.I)


PROHIBIT = re.compile(r'\b(do not|never)\b[^.]*\b(break|chew|crush|open|dissolve|halve|split)', re.I)


def lead_with_dose(body):
    """Move overdose sentences out of the Key points paragraph to the end."""
    paras = body.split('\n\n')
    first = paras[0]
    sents = re.split(r'(?<=[.!])\s+', first)
    # "Do not crush ... this can cause an overdose" IS the key point (Tramal SR):
    # never move a how-to-take prohibition.
    stays = lambda s: not OVERDOSE.search(s) or PROHIBIT.search(s)
    keep = [s for s in sents if stays(s)]
    moved = [s for s in sents if not stays(s)]
    if not moved:
        return body
    if not keep or keep == ['Key points:']:
        # The whole first paragraph is overdose advice: take the opening sentence
        # of the next paragraph as the key point instead.
        rest = paras[1] if len(paras) > 1 else ''
        nxt = re.split(r'(?<=[.!])\s+', rest.lstrip('- '))[0]
        keep = ['Key points: ' + nxt]
    elif not keep[0].startswith('Key points:'):
        keep[0] = 'Key points: ' + keep[0]
    moved = [re.sub(r'^Key points:\s*', '', s) for s in moved]
    new = '\n\n'.join([' '.join(keep)] + paras[1:])
    return before_emergency(new, ' '.join(moved))


def overdose_first_ids(c):
    rows = c.execute("""select a.id, a.body, m.generic_name from answers a join medicines m on m.id=a.medicine_id
                        where a.intent='dose' and a.generated_by is not null and a.generated_by <> 'raw-section'""").fetchall()
    rescue = re.compile(r'naloxone|glucagon|adrenaline|epinephrine|flumazenil|atropine|activated charcoal|'
                        r'idarucizumab|andexanet|acetylcysteine', re.I)
    opens = re.compile(r'^.{0,140}?\b(taken too much|took too much|overdose|poisons centre|poisons information|'
                       r'dial 111|emergency department)\b', re.I | re.S)
    return [i for i, b, g in rows if opens.match((b or '').strip()) and not rescue.search(g or '')]


SKIP = {2145}  # Tramal SR: opens on 'do not crush - overdose', which is the right first line

if __name__ == '__main__':
    with psycopg.connect(db.dsn()) as c:
        ids = overdose_first_ids(c)
    print('overdose-first dose answers:', ids)
    for i in ids:
        f = FIX.get(i)
        if i in SKIP:
            continue
        FIX[i] = chain(f, lead_with_dose) if f else lead_with_dose
    base.FIX = FIX
    base.main('--apply' in sys.argv)
