// @openuidev/react-lang monte, en mode développement, un inspecteur chargé depuis un CDN
// (cdn.jsdelivr.net, paquet @openuidev/devtools, liens vers la console Thesys). Le lot B interdit
// tout appel réseau vers Thesys : on pose le drapeau qui empêche ce montage AVANT le chargement
// de react-lang (cet import est le premier de library.tsx). L'alias Vite de @openuidev/devtools
// vers devtools-stub.ts double la garde. En production, le bloc est éliminé par le bundler.
(globalThis as Record<symbol, unknown>)[Symbol.for('openui.devtools.autoMount')] = true;
export {};
