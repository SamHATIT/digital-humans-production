// Rejoue la logique des vues (modele.ts) sur toutes les exécutions extraites de dh_ui_db.
// Usage : node --experimental-strip-types mesure_formes.ts /tmp/lotC/donnees
import fs from 'node:fs';
import path from 'node:path';
import * as M from '/root/workspace/wt-ui-vues/frontend/src/components/vues/modele.ts';
import { unwrap, isObject, asObjects, asText, pickText } from '/root/workspace/wt-ui-vues/frontend/src/components/deliverables/json.ts';
import { relationsDe, erdDepuisJson } from '/root/workspace/wt-ui-vues/frontend/src/components/deliverables/erd.ts';

const racine = process.argv[2];
const lire = (e: string, id: number | null) => {
  if (id === null) return null;
  const r = JSON.parse(fs.readFileSync(path.join(racine, e, `d_${id}.json`), 'utf8'));
  let p: unknown = null; try { p = JSON.parse(r.content); } catch { p = null; }
  const u = unwrap(p); return u.parseError ? null : u.data;
};
const T: Record<string, number> = {};
const inc = (k: string, n = 1) => { T[k] = (T[k] || 0) + n; };
const lignes: string[] = [];
for (const e of fs.readdirSync(racine).sort((a, b) => Number(a) - Number(b))) {
  try {
    const choix = M.choisirLivrables(JSON.parse(fs.readFileSync(path.join(racine, e, 'previews.json'), 'utf8')));
    const ba = lire(e, choix.useCases);
    let items: M.UseCaseItem[] = JSON.parse(fs.readFileSync(path.join(racine, e, 'use_cases.json'), 'utf8')).use_cases;
    if (ba && asText(ba.storage) !== 'database-first' && asObjects(ba.use_cases).length) {
      items = asObjects(ba.use_cases).map((uc, i) => ({ item_id: pickText(uc, 'id') || `UC-${i + 1}`, parent_ref: pickText(uc, 'parent_br') || null, item_type: 'use_case', parse_success: true, content: uc, content_raw: null }));
      inc('exec_uc_en_ligne');
    }
    const ucs = M.lireUcs(items);
    const ind = M.indicateursCarte(ucs, ba?.total_ucs);
    let conception = null;
    for (const id of choix.conceptions) { const d = lire(e, id); if (d && isObject(d.data_model)) { conception = d; break; } }
    const dm = conception && isObject(conception.data_model) ? conception.data_model : undefined;
    const objets = M.objetsDuModele(dm);
    const rels = dm ? relationsDe(dm) : [];
    const erd = dm ? erdDepuisJson(dm) : null;
    const ctx = { brDeUc: new Map(ucs.map((u) => [u.id, u.br])), objetsConnus: objets.map((o) => o.api) };
    const cov = lire(e, choix.couverture);
    const gap = lire(e, choix.ecarts);
    const eE = cov ? M.ecartsEmma(cov, ctx) : [];
    const eM = gap ? M.ecartsMarcus(gap, ctx) : [];
    const famille = !cov ? '-' : cov.coverage_report ? 'F3' : cov.coverage_by_requirement ? 'F2' : 'F1';
    const ucLies = ucs.filter((u) => u.objets.some((o) => objets.some((x) => x.cle === M.cleObjet(o)))).length;
    const objAvecUc = objets.filter((o) => M.ucsCitantObjet(ucs, o.api).length).length;
    const objAvecAuto = objets.filter((o) => M.automationsDeObjet(isObject(conception?.automation_design) ? conception!.automation_design as never : undefined, o.api).length).length;
    const parBr = M.couvertureParBr(M.trierEcarts([...eE, ...eM]), ucs, cov || {});
    if (ucs.length) inc('exec_avec_uc');
    if (dm) inc('exec_avec_modele');
    if (erd) inc('exec_avec_erd');
    if (cov) inc(`couverture_${famille}`);
    if (gap) inc('exec_avec_ecarts_marcus');
    inc('uc', ucs.length); inc('uc_non_parses', ind.nonParses); if (ind.ecart) inc('exec_ecart_annonce');
    inc('uc_citant_objet_du_modele', ucLies);
    inc('objets_modele', objets.length); inc('objets_cites_par_uc', objAvecUc); inc('objets_avec_automatisation', objAvecAuto);
    inc('ecarts_emma', eE.length); inc('ecarts_emma_avec_br', eE.filter((x) => x.brs.length).length);
    inc('ecarts_emma_avec_uc', eE.filter((x) => x.ucs.length).length);
    inc('ecarts_emma_avec_objet', eE.filter((x) => x.objets.length).length); inc('ecarts_emma_avec_section', eE.filter((x) => x.section).length);
    inc('ecarts_emma_sans_aucun_lien', eE.filter((x) => !x.brs.length && !x.ucs.length && !x.objets.length && !x.section).length);
    inc('ecarts_marcus', eM.length); inc('ecarts_marcus_avec_br', eM.filter((x) => x.brs.length).length);
    inc('ecarts_marcus_avec_objet', eM.filter((x) => x.objets.length).length); inc('ecarts_marcus_avec_section', eM.filter((x) => x.section).length);
    inc('ecarts_marcus_avec_severite', eM.filter((x) => x.severite).length);
    inc('br_avec_score_uc', parBr.filter((b) => b.score !== null).length);
    if (cov && M.scoreGlobal(cov) === null) inc('couverture_sans_score_global');
    if (cov && !M.scoresParSection(cov).length) inc('couverture_sans_score_section');
    lignes.push([e, ucs.length, ind.nonParses, ind.ecart ?? '', objets.length, rels.length, erd ? 'erd' : '-', famille, eE.length, eE.filter((x) => x.brs.length).length, eM.length, eM.filter((x) => x.brs.length).length].join('\t'));
  } catch (err) { inc('exceptions'); lignes.push(`${e}\tEXCEPTION ${err}`); }
}
console.log('exec\tuc\tnonParses\tecartAnnonce\tobjets\trels\terd\tfamille\tecartsEmma\temmaAvecBr\tecartsMarcus\tmarcusAvecBr');
console.log(lignes.join('\n'));
console.log(JSON.stringify(T, null, 1));
