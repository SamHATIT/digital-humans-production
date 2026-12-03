// Sépare le texte et le programme d'une réponse « inline » OpenUI.
// Même expression que frontend/scripts/openui-valider.mjs (contrôle serveur).
const BLOC = /```(?:openui-lang|openui)[^\n]*\n([\s\S]*?)(?:```|$)/g;

export function decouper(contenu: string): { programme: string | null; avant: string; apres: string } {
  const blocs = [...contenu.matchAll(BLOC)];
  if (blocs.length === 0) return { programme: null, avant: contenu, apres: '' };
  const dernier = blocs[blocs.length - 1];
  const debut = dernier.index ?? 0;
  return {
    programme: dernier[1].trim(),
    avant: contenu.slice(0, debut).replace(BLOC, '').trim(),
    apres: contenu.slice(debut + dernier[0].length).trim(),
  };
}
