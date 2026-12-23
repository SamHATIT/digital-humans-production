/**
 * Navigation interne d'un document affiché dans la visionneuse (`iframe` + `srcdoc`).
 *
 * Constat de Sam (23/12/2026) : toute ligne du sommaire du SDS donnait une page blanche. Un document
 * `srcdoc` hérite de l'adresse de la page qui le contient : `href="#sub-8-3"` y vaut
 * « /project/144#sub-8-3 », et le cadre quittait le SDS pour charger le studio, inerte dans son bac
 * à sable. Le clic est donc traité dans le document : on défile jusqu'à la cible.
 */
export const SCRIPT_NAVIGATION = `<script>
document.addEventListener('click', function (e) {
  if (e.defaultPrevented || e.button !== 0) return;
  var a = e.target && e.target.closest ? e.target.closest('a[href^="#"]') : null;
  if (!a) return;
  e.preventDefault();
  var id = a.getAttribute('href').slice(1);
  try { id = decodeURIComponent(id); } catch (_) { /* cible lue telle quelle */ }
  var cible = id ? document.getElementById(id) || document.getElementsByName(id)[0] : document.documentElement;
  if (cible) cible.scrollIntoView();
});
</script>`;

/** Ajoute la navigation interne au document, avant `</body>` s'il existe. */
export function avecNavigationInterne(html: string): string {
  const fin = html.toLowerCase().lastIndexOf('</body>');
  return fin < 0 ? html + SCRIPT_NAVIGATION : html.slice(0, fin) + SCRIPT_NAVIGATION + html.slice(fin);
}
