/**
 * Navigation entre les vues interactives (lot C) : tout passe par l'URL de
 * la page `/execution/:id/vues`, pour que chaque lien soit un état partageable.
 */
export interface Navigation {
  versCarte(f: { acteur?: string; objet?: string; br?: string; texte?: string; uc?: string }): void;
  versSchema(f: { objet?: string; section?: string }): void;
  versCouverture(f: { ecart?: string; br?: string; source?: string }): void;
}
