// Correctifs du lot A, D3 — inventaire des chaînes d'interface en dur.
// usage : node chaines_en_dur.cjs <racine frontend> [--detail]
// Parcourt l'AST TypeScript des fichiers visés et liste :
//  - les textes JSX (JsxText) contenant des lettres ;
//  - les littéraux (chaîne ou gabarit) contenant des lettres et un espace,
//    une majuscule initiale ou un accent ;
// qui ne sont PAS à l'intérieur d'un appel t(...) ni d'un attribut className,
// ni un chemin d'import, ni une clé de propriété, ni l'opérande d'une
// comparaison (=== / !==), ni un argument de pick/pickText/asText/asTextList
// (lecture de champs JSON), ni dans un appel api.get/console.*.
// Les exceptions justifiées sont listées dans EXCEPTIONS (texte exact).
const path = require('path');
const fs = require('fs');
const root = path.resolve(process.argv[2]);
const ts = require(path.join(root, 'node_modules/typescript'));
const detail = process.argv.includes('--detail');

const FICHIERS = [
  'src/components/deliverables/ArchitectureView.tsx',
  'src/components/deliverables/UseCasesView.tsx',
  'src/components/deliverables/ReadableValue.tsx',
  'src/components/deliverables/review.tsx',
  'src/components/StructuredRenderer.tsx',
  'src/components/ValidationGatePanel.tsx',
  'src/components/ArchitectureReviewPanel.tsx',
  'src/components/DeliverableViewer.tsx',
  'src/components/MermaidRenderer.tsx',
];

// Exceptions : identiques dans les deux langues, ou non visibles.
const EXCEPTIONS = new Map([
  ['OK', 'identique en anglais et en français'],
  ['UC', 'sigle identique dans les deux langues'],
  ['WBS', 'sigle identique dans les deux langues'],
  ['Flows', 'terme Salesforce, identique dans le studio en français'],
  ['Master-Detail', 'type de relation Salesforce (nom propre)'],
  ['Lookups', 'type de relation Salesforce (nom propre)'],
  ['MasterDetail', 'valeur de donnée Salesforce comparée'],
  ['Lookup', 'valeur de donnée Salesforce comparée'],
  ['Private', 'valeur de partage Salesforce (donnée)'],
  ['ControlledByParent', 'valeur de partage Salesforce (donnée)'],
  ['Decision', 'type d’élément de flow (donnée)'],
  ['Get', 'type d’élément de flow (donnée)'],
  ['Step', 'libellé de repli injecté dans le code Mermaid généré (donnée du schéma)'],
  ['OTHER', 'catégorie de repli de donnée'],
  ['Phase', '« Phase » identique en anglais et en français'],
  ['Description', 'identique en anglais et en français'],
  ['Type', 'identique en anglais et en français'],
  ['Message', 'identique en anglais et en français'],
  ['Impact', 'identique en anglais et en français'],
  ['Audience', 'identique en anglais et en français'],
  ['Module', 'identique en anglais et en français'],
  ['Source', 'identique en anglais et en français'],
  ['Trigger', 'terme Salesforce (Trigger Apex), identique'],
  ['Handler', 'terme Apex, identique'],
  ['Job', 'terme technique, identique'],
  ['Platform events', 'terme Salesforce, identique'],
  ['Custom', 'non visible si traduit ; voir rapport'],
  ['ID', 'sigle identique'],
  ['Parent', 'identique en anglais et en français'],
  ['Flow', 'terme Salesforce, identique'],
  ['Flows (${…})', 'terme Salesforce, identique'],
  ['Platform events (${…})', 'terme Salesforce, identique'],
  ['Screen flows', 'terme Salesforce, identique'],
  ['Agent', 'identique en anglais et en français'],
  ['Salesforce', 'nom propre'],
  ['Auth.', 'abréviation identique'],
  ['OK ·', '« OK » identique ; le reste de la ligne passe par t()'],
  ['${…} UC', 'sigle identique'],
]);

const LECTURE_JSON = new Set(['pick', 'pickText', 'asText', 'asTextList', 'asObjects', 'asArray', 'humanize', 'get', 'startsWith', 'includes', 'replace', 'split', 'error', 'log', 'warn', 'querySelector', 'setItem', 'getItem', 'render', 'parseFromString', 'getAttribute', 'setAttribute', 'addEventListener', 'removeEventListener', 'getElementById', 'post', 'put', 'delete']);

// Exceptions par motif (non visibles comme texte d'interface, ou données).
const MOTIFS = [
  [/^[a-z][\w\-\/:\[\].%#]*(\s+[a-z][\w\-\/:\[\].%#()]*)*$/, 'classes CSS (Tailwind)'],
  [/^\s*(flowchart|classDef|class )/, 'code Mermaid généré (donnée du schéma)'],
  [/^&\w+;$/, 'entité HTML (séparateur)'],
  [/^"Cormorant Garamond"/, 'police (configuration Mermaid)'],
  [/^(BR|TC|UC)-\$\{…\}$/, "identifiant de repli construit (donnée)"],
  [/^\$\{…\} (KB|MB)$/, 'unité de taille (KB/MB, notation internationale)'],
];

function visible(text) {
  if (!/[A-Za-zÀ-ÿ]{2,}/.test(text)) return false;
  return /\s/.test(text.trim()) || /^[A-ZÀ-Ý]/.test(text.trim()) || /[À-ÿ]/.test(text);
}

function dansT(node) {
  for (let p = node.parent; p; p = p.parent) {
    if (ts.isCallExpression(p) && ts.isIdentifier(p.expression) && ['t', 'tr'].includes(p.expression.text)) return true;
    if (ts.isJsxAttribute(p) && ['className', 'key', 'data-section', 'data-review-element', 'href', 'to', 'type', 'role'].includes(p.name.getText())) return true;
    if (ts.isImportDeclaration(p)) return true;
    if (ts.isCallExpression(p)) {
      const e = p.expression;
      const nom = ts.isIdentifier(e) ? e.text : ts.isPropertyAccessExpression(e) ? e.name.text : '';
      if (LECTURE_JSON.has(nom)) return true;
    }
    if (ts.isBinaryExpression(p) && [ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(p.operatorToken.kind)) return true;
    if (ts.isPropertyAssignment(p) && p.name === node) return true;
    if (ts.isNewExpression(p)) return true; // new Set([...clés JSON])
    if (ts.isRegularExpressionLiteral(p)) return true;
  }
  return false;
}

let total = 0;
const parFichier = {};
for (const f of FICHIERS) {
  const abs = path.join(root, f);
  if (!fs.existsSync(abs)) continue;
  const src = ts.createSourceFile(abs, fs.readFileSync(abs, 'utf8'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const trouves = [];
  const exceptes = [];
  const visit = (n) => {
    let texte = null;
    if (ts.isJsxText(n)) texte = n.text.replace(/\s+/g, ' ').trim();
    else if (ts.isStringLiteral(n) || ts.isNoSubstitutionTemplateLiteral(n)) texte = n.text;
    else if (ts.isTemplateExpression(n)) texte = n.head.text + n.templateSpans.map((s) => '${…}' + s.literal.text).join('');
    if (texte !== null && texte && (ts.isJsxText(n) ? /[A-Za-zÀ-ÿ]{2,}/.test(texte) : visible(texte)) && !dansT(n)) {
      const ligne = src.getLineAndCharacterOfPosition(n.getStart()).line + 1;
      const motif = MOTIFS.find(([re]) => re.test(texte));
      const p = n.parent;
      const paire = p && ts.isArrayLiteralExpression(p) && p.elements.length === 2
        && p.elements.every((e) => ts.isStringLiteral(e) || ts.isNoSubstitutionTemplateLiteral(e));
      if (paire) { exceptes.push({ ligne, texte, raison: 'paire [anglais, français] passée à t(...) au rendu' }); }
      else
      if (EXCEPTIONS.has(texte.trim())) exceptes.push({ ligne, texte, raison: EXCEPTIONS.get(texte.trim()) });
      else if (motif) exceptes.push({ ligne, texte, raison: motif[1] });
      else trouves.push({ ligne, texte });
    }
    if (!ts.isTemplateExpression(n)) ts.forEachChild(n, visit);
    else n.templateSpans.forEach((s) => ts.forEachChild(s.expression, visit));
  };
  visit(src);
  parFichier[f] = { restantes: trouves.length, exceptions: exceptes.length };
  total += trouves.length;
  if (detail) {
    console.log(`\n## ${f} — ${trouves.length} restante(s), ${exceptes.length} exception(s)`);
    for (const t of trouves) console.log(`  ${t.ligne}: ${JSON.stringify(t.texte)}`);
    for (const t of exceptes) console.log(`  ${t.ligne}: ${JSON.stringify(t.texte)}  [exception : ${t.raison}]`);
  }
}
console.log('\n# Résumé');
for (const [f, v] of Object.entries(parFichier)) console.log(`${String(v.restantes).padStart(4)} restantes ${String(v.exceptions).padStart(3)} exceptions  ${f}`);
console.log(`TOTAL restantes : ${total}`);
