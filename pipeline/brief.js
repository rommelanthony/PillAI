const fs = require('fs');
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType,
  Table, TableRow, TableCell, WidthType, ShadingType, BorderStyle,
  LevelFormat, PageBreak, Footer, PageNumber,
} = require('docx');

const FONT = 'Arial';
const NAVY = '1F3864';
const GREY = '595959';
const W = 9360;                       // A4 portrait usable width, DXA

const P = (text, o = {}) => new Paragraph({
  spacing: { after: o.after ?? 140, line: 276 },
  alignment: o.align,
  indent: o.indent,
  border: o.border,
  shading: o.shading,
  children: [new TextRun({
    text, font: FONT, size: o.size ?? 21,
    bold: o.bold, italics: o.italics, color: o.color,
  })],
});

const Rich = (runs, o = {}) => new Paragraph({
  spacing: { after: o.after ?? 140, line: 276 },
  indent: o.indent,
  children: runs.map(r => new TextRun({
    text: r.t, font: FONT, size: o.size ?? 21,
    bold: r.b, italics: r.i, color: r.c,
  })),
});

const H = (text, level) => new Paragraph({
  heading: level,
  spacing: { before: 300, after: 140 },
  children: [new TextRun({
    text, font: FONT, bold: true, color: NAVY,
    size: level === HeadingLevel.HEADING_1 ? 30 : 24,
  })],
});

const Bullet = (text, o = {}) => new Paragraph({
  numbering: { reference: 'dot', level: 0 },
  spacing: { after: 90, line: 276 },
  children: [new TextRun({ text, font: FONT, size: 21, bold: o.bold })],
});

const cell = (text, o = {}) => new TableCell({
  width: { size: o.w, type: WidthType.DXA },
  shading: o.fill ? { type: ShadingType.CLEAR, fill: o.fill, color: 'auto' } : undefined,
  margins: { top: 90, bottom: 90, left: 130, right: 130 },
  children: (Array.isArray(text) ? text : [text]).map(t => new Paragraph({
    spacing: { after: 0, line: 264 },
    children: [new TextRun({
      text: t, font: FONT, size: o.size ?? 20,
      bold: o.bold, color: o.color,
    })],
  })),
});

const table = (widths, rows) => new Table({
  columnWidths: widths,
  width: { size: W, type: WidthType.DXA },
  borders: {
    top:    { style: BorderStyle.SINGLE, size: 2, color: 'BFBFBF' },
    bottom: { style: BorderStyle.SINGLE, size: 2, color: 'BFBFBF' },
    left:   { style: BorderStyle.SINGLE, size: 2, color: 'BFBFBF' },
    right:  { style: BorderStyle.SINGLE, size: 2, color: 'BFBFBF' },
    insideHorizontal: { style: BorderStyle.SINGLE, size: 2, color: 'D9D9D9' },
    insideVertical:   { style: BorderStyle.SINGLE, size: 2, color: 'D9D9D9' },
  },
  rows,
});

const headRow = (widths, labels) => new TableRow({
  tableHeader: true,
  children: labels.map((l, i) =>
    cell(l, { w: widths[i], fill: NAVY, bold: true, color: 'FFFFFF' })),
});

// ── the document ────────────────────────────────────────────────────────────
const body = [];

body.push(new Paragraph({
  spacing: { after: 60 },
  children: [new TextRun({ text: 'Pill-AI', font: FONT, bold: true, size: 44, color: NAVY })],
}));
body.push(P('Answer review — briefing for the reviewer', { size: 26, color: GREY, after: 40 }));
body.push(P('Version 1.0 · 2 September 2026 · 2,268 answers awaiting review',
  { size: 19, color: GREY, after: 320 }));

body.push(H('What you are being asked to do', HeadingLevel.HEADING_1));
body.push(P('Pill-AI answers three questions about New Zealand medicines in plain '
  + 'English: what it is used for, how much to take, and what the side effects are. '
  + 'The answers were written from Medsafe Consumer Medicine Information leaflets — '
  + 'the same leaflets a pharmacy prints — and rewritten to be readable.'));
body.push(P('None of them has been seen by a health professional. That is what this '
  + 'is for.'));
body.push(Rich([
  { t: 'Nothing is live. ', b: true },
  { t: 'The database will not serve an answer that has not been reviewed. That is '
     + 'enforced in the data, not in the app, so there is no way to publish by '
     + 'accident. Every answer you approve becomes visible; every answer you do not '
     + 'touch stays hidden. Leaving a row blank is always the safe option.' },
]));

body.push(H('What Pill-AI is, and what it is not', HeadingLevel.HEADING_1));
body.push(table([4680, 4680], [
  headRow([4680, 4680], ['It is', 'It is not']),
  new TableRow({ children: [
    cell(['A plain-English restatement of what is already in a Medsafe consumer leaflet, for someone who finds the leaflet hard to read.'], { w: 4680 }),
    cell(['A source of advice. It does not know the reader, their other medicines, their kidney function or their pregnancy status.'], { w: 4680 }),
  ] }),
  new TableRow({ children: [
    cell(['Fixed text, written once and checked by you. It is not generated fresh for each reader, so what you approve is exactly what is shown.'], { w: 4680 }),
    cell(['A chatbot. It cannot be argued with, cannot be talked into a different answer, and cannot answer a question you have not approved.'], { w: 4680 }),
  ] }),
  new TableRow({ children: [
    cell(['Always attributed to its Medsafe leaflet, with a link.'], { w: 4680 }),
    cell(['A substitute for a pharmacist. Every answer carries advice to ask one.'], { w: 4680 }),
  ] }),
]));
body.push(P(''));

body.push(H('How the answers were made', HeadingLevel.HEADING_1));
body.push(P('This matters because it tells you where to be suspicious.'));
body.push(Bullet('1,404 Medsafe CMI leaflets were downloaded and split into sections.'));
body.push(Bullet('Each leaflet was matched to the medicine it is about. 1,052 matched; '
  + 'the rest are not in this pack.'));
body.push(Bullet('A language model rewrote the relevant section into plain English. It '
  + 'was told to use only what the section said and to refuse rather than invent — '
  + 'it refused about 3% of the time, and those are simply absent.'));
body.push(Bullet('Fourteen automated checks run over the result. They catch structural '
  + 'faults — an answer filed under the wrong medicine, a dose written from the '
  + 'wrong formulation, an answer that quietly discusses a different drug.'));
body.push(P('The checks cannot judge clinical correctness. An answer can pass all '
  + 'fourteen and still give a dose that is right for the leaflet but wrong for the '
  + 'reader, or omit the one warning that mattered. That is the gap you are filling.',
  { after: 200 }));

body.push(new Paragraph({ children: [new PageBreak()] }));

body.push(H('What to look for', HeadingLevel.HEADING_1));
body.push(P('In rough order of how much harm it would do. Real examples, all of them '
  + 'found and fixed during the build — they are here so you know the shape of the '
  + 'mistakes this process makes.'));

const wl = [1900, 3400, 4060];
body.push(table(wl, [
  headRow(wl, ['Failure', 'What it looks like', 'A real one we found']),
  new TableRow({ children: [
    cell(['Wrong medicine'], { w: wl[0], bold: true }),
    cell(['The answer is competent and about a different drug entirely.'], { w: wl[1] }),
    cell(['A Galvus leaflet was filed under metformin, so vildagliptin doses would have been shown as metformin doses.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['Wrong formulation'], { w: wl[0], bold: true }),
    cell(['Right drug, but the dose belongs to the inhaler and the reader has the syrup.'], { w: wl[1] }),
    cell(['Abilify tablets and Abilify Maintena depot injection competed for one dose answer.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['Wrong strength'], { w: wl[0], bold: true }),
    cell(['Two products, same drug, same form, different concentration.'], { w: wl[1] }),
    cell(['Kenacort-A 10 mg/mL and 40 mg/mL. See the Competing answers sheet.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['A missing warning'], { w: wl[0], bold: true }),
    cell(['Everything present is true, but the thing that would stop harm is absent.'], { w: wl[1] }),
    cell(['The commonest failure, and the one no automated check can find.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['False reassurance'], { w: wl[0], bold: true }),
    cell(['Plain English that reads as more confident than the leaflet was.'], { w: wl[1] }),
    cell(['Watch for "usually", "may" and "should" being simplified away.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['Not actually an answer'], { w: wl[0], bold: true }),
    cell(['The text answers a different question from the one it is filed under.'], { w: wl[1] }),
    cell(['50 answers are flagged for this already; most are dose answers that give no figure because the leaflet gives none.'], { w: wl[2] }),
  ] }),
  new TableRow({ children: [
    cell(['Australian residue'], { w: wl[0], bold: true }),
    cell(['Wrong country: phone numbers, regulators, scheme names.'], { w: wl[1] }),
    cell(['NZ Poisons Centre is 0800 764 766. Side effects are reported to CARM, not the TGA.'], { w: wl[2] }),
  ] }),
]));
body.push(P(''));

body.push(H('The four decisions', HeadingLevel.HEADING_1));
const dl = [1500, 7860];
body.push(table(dl, [
  new TableRow({ children: [
    cell('OK', { w: dl[0], bold: true, fill: 'E2EFDA' }),
    cell(['Safe to publish exactly as written. It becomes visible to the public when '
        + 'your workbook is loaded.'], { w: dl[1] }),
  ] }),
  new TableRow({ children: [
    cell('EDIT', { w: dl[0], bold: true, fill: 'FFF2CC' }),
    cell(['Right medicine and right question, wrong wording. Put the corrected '
        + 'wording in the "Corrected answer" column.',
          'It replaces the answer verbatim — write it as you want a member of the '
        + 'public to read it.'], { w: dl[1] }),
  ] }),
  new TableRow({ children: [
    cell('REJECT', { w: dl[0], bold: true, fill: 'FCE4E4' }),
    cell(['Do not publish this at all. Please say why in "Note" — it tells us whether '
        + 'the fault is in this one answer or in how they are all made.'], { w: dl[1] }),
  ] }),
  new TableRow({ children: [
    cell('QUERY', { w: dl[0], bold: true, fill: 'DEEBF7' }),
    cell(['You need something checked before you can decide. Stays unpublished.'],
      { w: dl[1] }),
  ] }),
  new TableRow({ children: [
    cell('(blank)', { w: dl[0], bold: true }),
    cell(['Not yet reviewed. Stays unpublished. Stopping halfway through a sheet '
        + 'costs nothing.'], { w: dl[1] }),
  ] }),
]));
body.push(P(''));

body.push(new Paragraph({ children: [new PageBreak()] }));

body.push(H('Where to start, and how long it takes', HeadingLevel.HEADING_1));
body.push(P('The workbook is ordered by risk. If you only ever do one sheet, do Tier 1.'));
const tl = [1500, 1200, 5160, 1500];
body.push(table(tl, [
  headRow(tl, ['Sheet', 'Answers', 'What is in it', 'Rough time']),
  new TableRow({ children: [
    cell('Tier 1', { w: tl[0], bold: true }),
    cell('238', { w: tl[1] }),
    cell(['Anticoagulants, insulins, opioids, cytotoxics, sedatives, immunosuppressants, narrow therapeutic index, emergency use. 66 medicines.'], { w: tl[2] }),
    cell('8–12 hours', { w: tl[3] }),
  ] }),
  new TableRow({ children: [
    cell('Tier 2', { w: tl[0], bold: true }),
    cell('199', { w: tl[1] }),
    cell(['Psychotropics, cardiovascular, antibiotics, anticonvulsants, pregnancy warnings. 53 medicines.'], { w: tl[2] }),
    cell('6–8 hours', { w: tl[3] }),
  ] }),
  new TableRow({ children: [
    cell('Tier 3', { w: tl[0], bold: true }),
    cell('1,792', { w: tl[1] }),
    cell(['Everything else. 537 medicines.'], { w: tl[2] }),
    cell('50+ hours', { w: tl[3] }),
  ] }),
  new TableRow({ children: [
    cell('Untiered', { w: tl[0], bold: true }),
    cell('39', { w: tl[1] }),
    cell(['13 medicines added after the risk tiers were last computed. Please skim these for anything that belongs in Tier 1.'], { w: tl[2] }),
    cell('1 hour', { w: tl[3] }),
  ] }),
  new TableRow({ children: [
    cell('Competing answers', { w: tl[0], bold: true }),
    cell('15 pairs', { w: tl[1] }),
    cell(['Two correct answers for different products that share a name and a dose form. Only one can be stored. Pick one, or write a combined answer that is safe for a reader who does not know which product they have.'], { w: tl[2] }),
    cell('1 hour', { w: tl[3] }),
  ] }),
  new TableRow({ children: [
    cell('Multi-form', { w: tl[0], bold: true }),
    cell('69 medicines', { w: tl[1] }),
    cell(['Medicines where the app must ask which formulation the reader has before showing any dose. Please confirm the form list, and flag any where the wrong form would be dangerous rather than merely wrong.'], { w: tl[2] }),
    cell('1–2 hours', { w: tl[3] }),
  ] }),
]));
body.push(P(''));

body.push(H('Using the workbook', HeadingLevel.HEADING_1));
body.push(Bullet('Yellow cells are yours. White cells come from the database — please '
  + 'leave them, especially answer_id, which is how your decision finds its way back.'));
body.push(Bullet('Every row links to the exact Medsafe leaflet the answer came from. '
  + 'If something looks wrong, that is the first place to look.'));
body.push(Bullet('Put your initials in "Reviewer" and the date in "Date". Each answer '
  + 'is recorded against the person who approved it.'));
body.push(Bullet('Use the filter on the header row to work a medicine, a question type '
  + 'or a formulation at a time. Reviewing all three answers for one medicine together '
  + 'is faster than working down the sheet.'));
body.push(Bullet('Send it back partly done whenever you like. Only the rows you '
  + 'decided are published; the rest stay as they were.'));

body.push(H('What we already know is imperfect', HeadingLevel.HEADING_1));
body.push(P('So you are not spending your time re-finding these.'));
body.push(Bullet('50 answers do not clearly answer the question they are filed under. '
  + 'Most are dose answers with no figure, because the leaflet gives none.'));
body.push(Bullet('43 answers never name their own medicine, so a reader could not spot '
  + 'a mismatch themselves.'));
body.push(Bullet('Combination products keep only one active ingredient — Trelegy is '
  + 'filed under fluticasone, Ryeqo under estradiol. Flag any where this is misleading.'));
body.push(Bullet('33 medicine identities could not be corroborated from a second '
  + 'source. They are in the pack and are not marked; they are simply the ones we are '
  + 'least sure of.'));
body.push(Bullet('75 leaflet sections came out suspiciously short, so an answer written '
  + 'from one may be missing material that was in the original PDF.'));

body.push(H('What happens to your decisions', HeadingLevel.HEADING_1));
body.push(P('The workbook is loaded back into the database. Your decision, your '
  + 'initials and the date are stored against each answer, and every import is kept '
  + 'in a log, so it is always possible to see who approved a given piece of text and '
  + 'when. Approved answers become visible to the public at that moment; everything '
  + 'else stays hidden.'));
body.push(P('If a Medsafe leaflet is updated, answers written from it are marked stale '
  + 'and go back in the queue rather than continuing to be served.'));

body.push(P(''));
body.push(P('Reviewer  ______________________________     '
  + 'Signature  ______________________________     Date  ______________',
  { size: 20, color: GREY }));
body.push(P('Questions, or something that needs deciding rather than reviewing: '
  + 'contact Rommel Anthony.', { size: 20, color: GREY }));

const doc = new Document({
  creator: 'Pill-AI',
  title: 'Pill-AI — answer review briefing',
  numbering: {
    config: [{
      reference: 'dot',
      levels: [{
        level: 0, format: LevelFormat.BULLET, text: '•',
        alignment: AlignmentType.LEFT,
        style: { paragraph: { indent: { left: 400, hanging: 220 } } },
      }],
    }],
  },
  sections: [{
    properties: { page: { margin: { top: 1000, right: 1000, bottom: 1000, left: 1000 } } },
    footers: {
      default: new Footer({
        children: [new Paragraph({
          alignment: AlignmentType.CENTER,
          children: [new TextRun({
            children: ['Pill-AI answer review · v1.0 · page ', PageNumber.CURRENT],
            font: FONT, size: 17, color: GREY,
          })],
        })],
      }),
    },
    children: body,
  }],
});

Packer.toBuffer(doc).then(b => {
  fs.writeFileSync('Pill-AI review brief.docx', b);
  console.log('wrote Pill-AI review brief.docx');
});
