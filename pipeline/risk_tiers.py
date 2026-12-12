#!/usr/bin/env python3
"""
risk_tiers.py — spend pharmacist hours where a wrong answer does harm.

Reviewing 1,976 answers uniformly is the wrong shape of effort. A wrong
paracetamol side-effect list is an inconvenience. A wrong warfarin dose is a
bleed. Same reviewer, same hour, wildly different stakes.

So: tier every medicine by the harm a wrong answer could do, review TIER 1
exhaustively, and sample the rest. The tiers below are the classes that appear
on medication-safety lists — narrow therapeutic index, anticoagulants,
insulins, opioids, chemotherapy, immunosuppressants — plus anything used in an
emergency, where a person acts immediately on what they read.

    python3 risk_tiers.py --dsn postgresql://...            # tag and report
    python3 risk_tiers.py --dsn ... --plan                  # review plan only

This is a PRIORITISATION tool. It does not decide clinical content and it does
not let anything skip review: tier 3 is still reviewed, just sampled. Have a
pharmacist check the tier list itself before you rely on it.
"""

import argparse
import re
import sys

try:
    import psycopg
except ImportError:
    sys.exit("pip install 'psycopg[binary]'")


# Tier 1 — a wrong answer can kill or cause serious harm quickly.
TIER1 = {
    'anticoagulant': r'warfarin|dabigatran|rivaroxaban|apixaban|enoxaparin|heparin|clopidogrel',
    'insulin/diabetes': r'insulin|glargine|glulisine|aspart|isophane|metformin|gliclazide|glipizide',
    'narrow therapeutic index': r'lithium|digoxin|phenytoin|carbamazepine|theophylline|'
                                r'ciclosporin|cyclosporin|tacrolimus|amiodarone',
    'methotrexate/cytotoxic': r'methotrexate|azathioprine|mercaptopurine|hydroxycarbamide|'
                              r'cyclophosphamide|cisplatin|carboplatin|fluorouracil|'
                              r'capecitabine|doxorubicin|paclitaxel|vincristine|vinorelbine',
    'opioid': r'morphine|oxycodone|fentanyl|methadone|buprenorphine|tramadol|codeine|pethidine',
    'emergency use': r'adrenaline|epinephrine|glyceryl trinitrate|salbutamol|naloxone|glucagon',
    'sedative': r'clozapine|lithium|midazolam|diazepam|lorazepam|clonazepam|zopiclone',
    'immunosuppressant': r'prednisone|prednisolone|adalimumab|infliximab|rituximab|etanercept',
    # Dec 2026 pharmacist review: uterotonics and prostaglandins used for labour
    # induction and postpartum haemorrhage are ISMP high-alert medicines. Carboprost
    # and Dinoprostone were sitting in tier 3.
    'obstetric high-alert': r'carboprost|dinoprostone|oxytocin|ergometrine',
    # Dec 2026, review of the 172 medicines linked from unlinked leaflets:
    # ISMP high-alert classes the rules above did not yet name.
    'thrombolytic/antiplatelet': r'alteplase|tenecteplase|ticagrelor|prasugrel',
    'cytotoxic (more)': r'chlorambucil|cytarabine|thiotepa|irinotecan|pemetrexed|pegaspargase|'
                        r'imatinib|pazopanib',
    'teratogen (REMS)': r'thalidomide|lenalidomide|pomalidomide',
    'immunosuppressant (more)': r'sirolimus|everolimus',
    'neuromuscular blocker': r'rocuronium|vecuronium|atracurium|mivacurium|suxamethonium',
}

# Exact-name exceptions, checked BEFORE the class patterns. A substring rule
# cannot tell a systemic steroid from a skin cream: 'prednisolone' matches
# Methylprednisolone Aceponate (Advantan, topical), which put a cream in tier 1.
EXACT = {
    'methylprednisolone aceponate': (3, 'topical corticosteroid'),
}

# Tier 2 — harm is real but slower or less severe.
TIER2 = {
    'cardiovascular': r'amlodipine|atenolol|metoprolol|bisoprolol|candesartan|losartan|'
                      r'cilazapril|enalapril|quinapril|furosemide|frusemide|spironolactone|'
                      r'atorvastatin|simvastatin|rosuvastatin',
    'psychotropic': r'fluoxetine|citalopram|escitalopram|sertraline|paroxetine|venlafaxine|'
                    r'amitriptyline|nortriptyline|quetiapine|olanzapine|risperidone|'
                    r'aripiprazole|haloperidol',
    'antibiotic': r'amoxicillin|flucloxacillin|cefalexin|cephalexin|doxycycline|'
                  r'erythromycin|clarithromycin|ciprofloxacin|trimethoprim|nitrofurantoin',
    'anticonvulsant': r'sodium valproate|valproate|lamotrigine|levetiracetam|gabapentin|pregabalin',
    'pregnancy risk': r'isotretinoin|acitretin|thalidomide|lenalidomide|mycophenolate|misoprostol',
}


def tier_of(name):
    n = (name or '').lower()
    if n.strip() in EXACT:
        return EXACT[n.strip()]
    for label, rx in TIER1.items():
        if re.search(rx, n):
            return 1, label
    for label, rx in TIER2.items():
        if re.search(rx, n):
            return 2, label
    return 3, 'general'


DDL = """
alter table medicines add column if not exists risk_tier smallint;
alter table medicines add column if not exists risk_reason text;
create index if not exists medicines_risk on medicines (risk_tier);
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dsn', required=True)
    ap.add_argument('--plan', action='store_true', help='print the review plan only')
    ap.add_argument('--sample-tier2', type=float, default=0.5)
    ap.add_argument('--sample-tier3', type=float, default=0.15)
    args = ap.parse_args()

    with psycopg.connect(args.dsn) as conn:
        cur = conn.cursor()
        cur.execute(DDL)
        cur.execute("select id, generic_name from medicines")
        rows = cur.fetchall()
        updates = []
        for mid, gen in rows:
            t, why = tier_of(gen)
            updates.append((t, why, mid))
        cur.executemany("update medicines set risk_tier=%s, risk_reason=%s where id=%s",
                        updates)
        conn.commit()

        cur.execute("""select m.risk_tier, count(distinct m.id), count(a.id)
                       from medicines m left join answers a on a.medicine_id = m.id
                       group by 1 order by 1""")
        stats = cur.fetchall()

        print('=== RISK TIERS ' + '=' * 47)
        print(f'  {"tier":<6}{"medicines":>11}{"answers":>10}   review policy')
        policy = {1: 'EVERY answer, by a pharmacist',
                  2: f'sample {args.sample_tier2:.0%}, plus every flagged answer',
                  3: f'sample {args.sample_tier3:.0%}, plus every flagged answer'}
        total_review = 0
        for tier, nmed, nans in stats:
            frac = 1.0 if tier == 1 else (args.sample_tier2 if tier == 2 else args.sample_tier3)
            total_review += int(nans * frac)
            print(f'  {tier:<6}{nmed:>11}{nans:>10}   {policy.get(tier, "")}')

        cur.execute("select count(*) from answers")
        all_answers = cur.fetchone()[0]
        print(f'\n  answers in total            {all_answers}')
        print(f'  answers needing review      {total_review} '
              f'({total_review/max(1,all_answers):.0%})')
        print(f'  reviewer hours at 20/hour   ~{total_review/20:.0f}')
        print(f'\n  Uniform review would be     {all_answers} '
              f'(~{all_answers/20:.0f} hours) for the same safety at the top.')

        print('\n=== TIER 1 — every answer reviewed ' + '=' * 27)
        cur.execute("""select m.risk_reason, count(*) from medicines m
                       where m.risk_tier=1 group by 1 order by 2 desc""")
        for why, n in cur.fetchall():
            print(f'    {why:<28} {n} medicines')
        cur.execute("""select m.generic_name from medicines m
                       where m.risk_tier=1 order by m.generic_name limit 18""")
        print('    e.g. ' + ', '.join(r[0] for r in cur.fetchall()))

        print('\n  Note: tiers are a prioritisation heuristic built from published')
        print('  high-alert medicine classes. Have a pharmacist review the tier')
        print('  list itself — a medicine in the wrong tier is a real risk, and')
        print('  nothing here lets an answer skip review entirely.')


if __name__ == '__main__':
    main()
