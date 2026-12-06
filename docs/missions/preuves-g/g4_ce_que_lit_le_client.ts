/**
 * G4 — ce que lit le client sur l'écran de couverture du studio, rendu par la logique même de
 * l'écran (frontend/src/studio/logique/ecrans.ts). Rendu textuel : ce n'est pas une capture.
 * usage : node --experimental-strip-types docs/missions/preuves-g/g4_ce_que_lit_le_client.ts FICHIER.json...
 */
import { readFileSync } from 'node:fs';
import { ecranEcartsEmma, phraseCouverture } from '../../../frontend/src/studio/logique/ecrans.ts';

for (const f of process.argv.slice(2)) {
  const brut = JSON.parse(readFileSync(f, 'utf8'));
  const e = ecranEcartsEmma(brut.content ?? brut);
  console.log(`\n=== ${f}`);
  console.log(phraseCouverture(e, 'fr'));
  console.log(`Carte « Écarts confirmés » (${e.verdict}) — 5 premiers affichés, lien « ${e.ecarts.length === 1 ? "Voir l'écart" : `Voir les ${e.ecarts.length} écarts`} » :`);
  for (const g of e.ecarts.slice(0, 5)) console.log(`  [${g.severite}] ${g.id} ${g.manque}`);
  if (e.ecarts.length > 5) console.log(`  … ${e.ecarts.length - 5} autres dans la vue complète`);
  if (e.leves.length) {
    console.log(`Section repliée « ${e.leves.length} levé(s) par une citation de la conception » :`);
    for (const l of e.leves) console.log(`  ${l.element}${l.source === 'marcus' ? ' · répondu par Marcus' : ''} — « ${l.citation} »`);
  } else console.log('Aucune section repliée (aucune levée).');
}
