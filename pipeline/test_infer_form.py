"""Test set for formulation.infer_form, from real leaflet text in the corpus."""
import re
from collections import defaultdict
src = open('formulation.py', encoding='utf-8').read()
blk = re.search(r'# DECISIVE phrases.*?\n    return best\n', src, re.S).group(0)
g = {'re': re, 'defaultdict': defaultdict}
exec(compile(blk, '<t>', 'exec'), g)
infer_form = g['infer_form']

CASES = [
 # "Do not swallow ... the tablets" must not count as evidence FOR swallowing.
 # This is the real Suboxone answer; sublingual is the whole point of the drug.
 ('suboxone-real.pdf','sublingual','Place each tablet under your tongue and let it dissolve. This may take 2-10 minutes. You may take the tablets all at once, or in two lots. Do not swallow, chew, split or break the tablets. Do not eat or drink until the tablet has completely dissolved. Do not inject Suboxone.'),
 # The REAL Suboxone dose answer, bullets and all. The truncated version of
 # this case passed while the real one failed, because the bullet prefix
 # stopped the negation stripper from seeing "Do not swallow".
 ('suboxone-verbatim.pdf','sublingual',
  "Your doctor will tell you how much Suboxone to take. Always follow their instructions. "
  "It is for adults and children over 16 years.\n\n"
  "- On the first day, the usual starting amount is 4-8 mg, with an additional 4 mg if your treating doctor decides you need it.\n"
  "- Place each tablet under your tongue and let it dissolve. This may take 2-10 minutes.\n"
  "- You may take the tablets all at once, or in two lots. If taking two lots, wait until the first has dissolved.\n"
  "- Do not swallow, chew, split or break the tablets.\n"
  "- Do not eat or drink until the tablet has completely dissolved.\n"
  "- Do not inject Suboxone.\n\n"
  "Ask your doctor or pharmacist if you are unsure how much to take or how to use it."),
 ('azonaire.pdf','nasal','Adults and children 12 years and over: two sprays into each nostril once a day. Blow your nose gently before use. Shake the bottle before each use.'),
 ('dymista.pdf','nasal','One spray into each nostril twice a day, morning and evening. Tilt your head forward slightly and spray into your nose.'),
 ('suboxone.pdf','sublingual','Place the film under your tongue and let it dissolve completely. Do not chew or swallow the film, as the medicine will not work properly.'),
 ('nyxoid.pdf','nasal','Give one spray into one nostril. If there is no response after 2 to 3 minutes, give a second spray into the other nostril.'),
 # a nasal spray must NOT read as an oral liquid just because it says suspension
 ('nasal-not-oral.pdf','nasal','This nasal spray suspension is for use in the nose only. Prime the pump before first use, then spray once into each nostril.'),
 ('aubagiotab.pdf','oral_solid','Swallow the tablet whole with a full glass of water. If you forget to use Aubagio, Aubagio should be used regularly at the same time each day. If you think you have used too much you may need urgent medical attention.'),
 ('Atacand.pdf','oral_solid','The usual adult dose is either one 8 mg tablet or one 16 mg tablet each day. Sometimes an increase in dose to 32 mg once daily is needed. It is best to take your tablet at the same time each day.'),
 ('Diane35ED.pdf','oral_solid','Take one tablet daily at about the same time every day. Swallow the tablet whole with a full glass of water. Each blister pack is marked with the day of the week.'),
 ('cafergot.pdf','oral_solid','At the first sign of a migraine attack, swallow two Cafergot tablets. Do not take more than 6 tablets in one day. Do not take more than 10 tablets in one week.'),
 ('clomipramineteva.pdf','oral_solid','treatment is usually started with a low dose of one 25 mg capsules 2 to 3 times daily. The dose can be raised slowly up to 4 to 6 capsules of 25 mg each day, usually down to 2 to 4 of the 25 mg capsules.'),
 ('ibugesic.pdf','oral_solid','2 tablets then 1 or 2 tablets every 4 to 6 hours, as necessary. Do not take more than 6 tablets in 24 hours. Swallow IBUGESIC with a glass of water. Do not crush, chew or suck the tablets.'),
 ('Evista.pdf','oral_solid','EVISTA tablets should be swallowed whole with a glass of water. You may take EVISTA with or without food.'),
 ('midodrine.pdf','oral_solid','The usual starting dose is 2.5 mg, three times daily. Swallow the prescribed dose of tablets with a glass of water. Midodrine hydrochloride tablets should not be taken after evening meals.'),
 # an ORAL syringe measures a liquid by mouth -- it is not an injection.
 # Pregabalin oral solution was flagged as an injection because of this.
 ('pregabalin-oral.pdf','oral_liquid','Take Pregabalin by mouth using the supplied oral syringe. Draw up the amount your doctor has prescribed and swallow it. Rinse the syringe with water after each use.'),
 ('ferodan.pdf','oral_liquid','Children 6 to 12 years: 5 to 20 mL (for example, 5 mL three times daily). Shake the bottle well and accurately measure the dose with a medicine measure.'),
 ('SporanoxOralSoln.pdf','oral_liquid','two measuring cups (200 mg or 20 mL) once a day or one measuring cup (100 mg or 10 mL) twice a day. SPORANOX Oral Solution is usually taken up to 8 weeks.'),
 ('Cubicin.pdf','injection','Cubicin will be given to you by a doctor or a nurse as it needs to be given as an injection or infusion into a vein. Cubicin is given directly into your blood stream by intravenous injection over about 2 minutes or by infusion (drip).'),
 ('Comirnaty.pdf','injection','COMIRNATY will be given as an injection into the muscle of your upper arm by a doctor, nurse or pharmacist. You will be given one dose as a booster dose.'),
 ('fasenra.pdf','injection','Fasenra is given as an injection into the fat layer just under the skin (subcutaneous). Each pack of Fasenra prefilled syringes has an Instructions for Use booklet.'),
 ('inflectra.pdf','injection','INFLECTRA is given in a drip into a vein (called an infusion) over at least 2 hours. The recommended starting dose is an infusion of 3 mg/kg.'),
 ('mylanmidazolam.pdf','injection','MIDAZOLAM VIATRIS solution for injection may be given to you as an injection into a vein or muscle, or as an infusion into a vein.'),
 ('octreotidedepot.pdf','injection','Your doctor or nurse will inject Octreotide Depot into your buttocks. The usual starting dose is 20 mg, injected every 4 weeks. you may also need to continue injecting short-acting octreotide acetate injection under the skin.'),
 ('ProstinVR.pdf','injection','Prostin VR will be given to your child by a doctor, nurse, or other trained person. It is diluted and given by continuous infusion into the bloodstream. Prostin VR Injection is generally not given for more than 2-3 days.'),
 ('Riximyo.pdf','injection','RIXIMYO concentrated solution is diluted with sterile saline before it is given as a slow infusion into a vein (intravenous infusion) by a healthcare professional.'),
 ('EstradiolTransdermal.pdf','topical','You will usually start with estradiol 0.025 mg/day transdermal patches. A leaflet in the carton contains pictures and information on how to apply the patch properly. You will have a patch on all the time.'),
 # ── must stay None: the dose text does not say what the thing is ────────────
 ('Oramorph.pdf',None,'ORAMORPH may enhance the action of neuromuscular blocking agents and affect your breathing. ORAMORPH may increase the anticoagulant activity of coumarin and other anticoagulants.'),
 ('trinomia.pdf',None,'You should not take Trinomia if you are pregnant. You may feel dizzy while taking Trinomia. Trinomia contains a sugar called lactose and soya lecithin.'),
 ('scopoderm.pdf',None,'Tell your doctor or pharmacist if you are taking any other medicines. Some medicines may interfere with Scopoderm. These include some allergy medicines and some antidepressants.'),
 ('strattera.pdf',None,'the usual starting dose is approximately 0.5 mg/kg once a day. After a minimum of 3 days the dose may be increased to approximately 1.2 mg/kg once daily in the morning.'),
 # ── must stay None: genuinely BOTH, which is what `multiple` is for ─────────
 ('both.pdf',None,'Ventolin is available as tablets, as a syrup and as an inhaler. Swallow the tablet with water, measure the syrup with the medicine measure, or breathe in one puff from the inhaler.'),
]

def run(verbose=True):
    bad = []
    for fn, want, text in CASES:
        got = infer_form(text)
        if got != want:
            bad.append((fn, want, got))
        if verbose:
            print(f"  {'ok  ' if got == want else 'FAIL'} {fn:<28} "
                  f"want={str(want):<15} got={got}")
    print(f'\n{len(CASES)-len(bad)}/{len(CASES)} pass')
    return bad

if __name__ == '__main__':
    import sys
    sys.exit(1 if run() else 0)
