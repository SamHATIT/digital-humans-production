import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import mermaid from 'mermaid';
import { ZoomIn, ZoomOut, Maximize2, X } from 'lucide-react';
import { useLang } from '../contexts/LangContext';
import { identDepuisIdNoeud } from './vues/modele';

/**
 * Lot C, C2 — schéma cliquable. Sécurité : Mermaid reste en
 * `securityLevel: 'strict'` et aucune directive `click` n'est écrite dans le
 * code du schéma. Les gestionnaires sont posés par React sur le conteneur
 * (délégation) : un clic ou Entrée remonte au nœud `g.node` le plus proche et
 * son identifiant (`<rendu>-entity-<nom>-<n>`, Mermaid 11) donne l'entité.
 * Après chaque rendu du SVG, un effet rend ces nœuds focalisables et met en
 * évidence l'entité choisie et ses voisines.
 */
interface Interaction {
  entiteChoisie?: string | null;
  entitesLiees?: string[];
  onEntite?: (ident: string) => void;
}

interface MermaidRendererProps {
  content: string;
  /**
   * Correctifs du lot A, D2 — rendu à la taille naturelle du schéma (échelle
   * 1, défilement si besoin) au lieu de le rétrécir à la largeur du conteneur.
   * Un ERD de Marcus fait ~2 150 px de large : rétréci à 456 px (échelle
   * 0,21), il était illisible.
   */
  lisible?: boolean;
  /** Lot C : entité choisie, entités voisines et clic sur une entité. */
  interaction?: Interaction;
}

mermaid.initialize({
  startOnLoad: false,
  theme: 'dark',
  themeVariables: {
    primaryColor: '#1C1C1F',
    primaryTextColor: '#E5E1D8',
    primaryBorderColor: '#C8A97E',
    lineColor: '#B5B0A4',
    secondaryColor: '#141416',
    tertiaryColor: '#0A0A0B',
    fontFamily: '"Cormorant Garamond", Georgia, serif',
    fontSize: '14px',
  },
  securityLevel: 'strict',
  flowchart: { useMaxWidth: true, htmlLabels: true },
  er: { useMaxWidth: true },
  sequence: { useMaxWidth: true },
});

function extractMermaidBlocks(text: string): { type: 'text' | 'mermaid'; content: string }[] {
  const blocks: { type: 'text' | 'mermaid'; content: string }[] = [];
  const regex = /```mermaid\s*\n([\s\S]*?)```/g;
  let lastIndex = 0;
  let match;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      blocks.push({ type: 'text', content: text.slice(lastIndex, match.index) });
    }
    blocks.push({ type: 'mermaid', content: match[1].trim() });
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    blocks.push({ type: 'text', content: text.slice(lastIndex) });
  }

  return blocks;
}

let mermaidCounter = 0;

/**
 * Correctifs du lot A, D2 — le SVG à sa taille naturelle × zoom : largeur et
 * hauteur tirées du viewBox, `max-width` levé. Transformation de la chaîne,
 * pas du DOM : React réapplique `dangerouslySetInnerHTML` à chaque rendu du
 * parent (la page de suivi se rafraîchit), ce qui effaçait des attributs
 * posés après coup.
 */
function dimensionner(svg: string, zoom: number): string {
  const el = new DOMParser().parseFromString(svg, 'text/html').body.querySelector('svg');
  const vb = el?.getAttribute('viewBox')?.trim().split(/[\s,]+/).map(Number);
  if (!el || !vb || vb.length !== 4 || !(vb[2] > 0) || !(vb[3] > 0)) return svg;
  el.style.maxWidth = 'none';
  el.setAttribute('width', String(Math.round(vb[2] * zoom)));
  el.setAttribute('height', String(Math.round(vb[3] * zoom)));
  return el.outerHTML;
}

function MermaidDiagram({ code, lisible = false, pleinEcran = false, interaction }: { code: string; lisible?: boolean; pleinEcran?: boolean; interaction?: Interaction }) {
  const { t } = useLang();
  const containerRef = useRef<HTMLDivElement>(null);
  const [svg, setSvg] = useState<string>('');
  // null = pas d'erreur ; '' = erreur sans message (libellé traduit au rendu).
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [agrandi, setAgrandi] = useState(false);
  // Taille naturelle : la largeur et la hauteur du SVG suivent son viewBox ×
  // zoom (au lieu d'un `transform`, qui ne change pas la zone de défilement).
  const naturel = lisible || pleinEcran;

  const html = useMemo(
    () => ({ __html: naturel && svg ? dimensionner(svg, zoom) : svg }),
    [naturel, svg, zoom],
  );

  const onEntite = interaction?.onEntite;
  // Règle 6 : un schéma déclaré cliquable dont aucun nœud n'est reconnu le dit
  // (format d'identifiant changé par une montée de version de Mermaid, par ex.).
  const [noeudsReconnus, setNoeudsReconnus] = useState<number | null>(null);
  const choisie = interaction?.entiteChoisie ?? null;
  const liees = interaction?.entitesLiees;
  // Après chaque pose du SVG (html) : nœuds focalisables, mise en évidence.
  useEffect(() => {
    const racine = containerRef.current;
    if (!racine || !onEntite) return;
    const voisines = new Set(liees || []);
    let reconnus = 0;
    racine.querySelectorAll<SVGGElement>('g.node[id]').forEach((g) => {
      const nom = identDepuisIdNoeud(g.id);
      if (!nom) return;
      reconnus += 1;
      g.setAttribute('tabindex', '0');
      g.setAttribute('role', 'button');
      g.setAttribute('aria-label', nom);
      g.setAttribute('aria-pressed', String(nom === choisie));
      g.style.cursor = 'pointer';
      g.style.opacity = choisie && nom !== choisie && !voisines.has(nom) ? '0.35' : '';
      const cadre = g.querySelector<SVGElement>('path, rect');
      if (cadre) {
        cadre.style.stroke = nom === choisie ? '#C8A97E' : '';
        cadre.style.strokeWidth = nom === choisie ? '4px' : '';
      }
    });
    if (html.__html) setNoeudsReconnus(reconnus);
  }, [html, onEntite, choisie, liees]);

  // Entité choisie hors de la zone visible du schéma (choix depuis la liste ou
  // un lien) : on l'y amène, une fois par changement de choix.
  const dejaMontree = useRef<string | null>(null);
  useEffect(() => {
    const racine = containerRef.current;
    if (!racine || !choisie || dejaMontree.current === choisie) return;
    const g = [...racine.querySelectorAll<SVGGElement>('g.node[id]')].find((n) => identDepuisIdNoeud(n.id) === choisie);
    const zone = racine.parentElement;
    if (!g || !zone) return;
    dejaMontree.current = choisie;
    const a = g.getBoundingClientRect();
    const z = zone.getBoundingClientRect();
    if (a.left < z.left || a.right > z.right || a.top < z.top || a.bottom > z.bottom) {
      zone.scrollBy({ left: a.left - z.left - (z.width - a.width) / 2, top: a.top - z.top - (z.height - a.height) / 2 });
    }
  }, [html, choisie]);

  const entiteDe = (cible: EventTarget | null): string | null => {
    if (!(cible instanceof Element)) return null;
    const g = cible.closest('g.node[id]');
    return g && containerRef.current?.contains(g) ? identDepuisIdNoeud(g.id) : null;
  };
  const surClic = onEntite ? (e: React.MouseEvent) => { const n = entiteDe(e.target); if (n) onEntite(n); } : undefined;
  const surTouche = onEntite ? (e: React.KeyboardEvent) => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const n = entiteDe(e.target);
    if (n) { e.preventDefault(); onEntite(n); }
  } : undefined;

  useEffect(() => {
    if (!agrandi) return;
    const fermer = (e: KeyboardEvent) => { if (e.key === 'Escape') setAgrandi(false); };
    window.addEventListener('keydown', fermer);
    return () => window.removeEventListener('keydown', fermer);
  }, [agrandi]);

  useEffect(() => {
    const render = async () => {
      try {
        const id = `mermaid-diagram-${++mermaidCounter}`;
        const { svg: renderedSvg } = await mermaid.render(id, code);
        setSvg(renderedSvg);
        setError(null);
      } catch (err: any) {
        setError(err.message || '');
        // Clean up any leftover error elements mermaid may have inserted
        const errorEl = document.getElementById(`d${mermaidCounter}`);
        if (errorEl) errorEl.remove();
      }
    };
    render();
  }, [code]);

  const handleZoomIn = () => setZoom((z) => Math.min(z + 0.25, 3));
  const handleZoomOut = () => setZoom((z) => Math.max(z - 0.25, 0.25));
  const handleReset = () => setZoom(1);

  if (error !== null) {
    return (
      <div className="bg-error/10 border border-error/30 p-4 my-3">
        <p className="text-error text-sm font-mono mb-1">{t('Diagram render error', 'Erreur de rendu du schéma')}</p>
        <pre className="text-xs text-error/80 whitespace-pre-wrap">{error || t('Failed to render the diagram.', 'Le schéma n’a pas pu être rendu.')}</pre>
        <details className="mt-2">
          <summary className="text-xs text-bone-4 cursor-pointer">{t('Show source', 'Afficher la source')}</summary>
          <pre className="text-xs text-bone-3 mt-1 whitespace-pre-wrap">{code}</pre>
        </details>
      </div>
    );
  }

  if (!svg) {
    return (
      <div className="flex items-center justify-center py-6">
        <div className="w-5 h-5 border-2 border-brass border-t-transparent rounded-full animate-spin" />
        <span className="text-bone-3 ml-2 text-sm font-mono text-[11px] tracking-eyebrow uppercase">
          {t('Rendering diagram…', 'Rendu du schéma…')}
        </span>
      </div>
    );
  }

  return (
    <div className={pleinEcran ? 'flex flex-col h-full bg-ink' : 'my-3 bg-ink border border-bone/10 overflow-hidden'}>
      {/* Toolbar */}
      <div className="flex items-center justify-end gap-1 px-3 py-2 border-b border-bone/10 bg-ink-2">
        <button
          type="button"
          onClick={handleZoomOut}
          className="p-1.5 text-bone-4 hover:text-bone hover:bg-ink-3 transition-colors"
          title={t('Zoom out', 'Dézoomer')}
          aria-label={t('Zoom out', 'Dézoomer')}
        >
          <ZoomOut className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={handleReset}
          className="text-[11px] font-mono text-bone-4 hover:text-bone min-w-[3rem] text-center"
          title={t('Reset zoom', 'Réinitialiser le zoom')}
        >
          {Math.round(zoom * 100)}%
        </button>
        <button
          type="button"
          onClick={handleZoomIn}
          className="p-1.5 text-bone-4 hover:text-bone hover:bg-ink-3 transition-colors"
          title={t('Zoom in', 'Zoomer')}
          aria-label={t('Zoom in', 'Zoomer')}
        >
          <ZoomIn className="w-4 h-4" />
        </button>
        {pleinEcran ? null : (
          <button
            type="button"
            onClick={() => setAgrandi(true)}
            className="ml-1 inline-flex items-center gap-1.5 px-2 py-1 text-[11px] text-bone-3 hover:text-bone border border-bone/15 hover:border-bone/30 transition-colors"
          >
            <Maximize2 className="w-3.5 h-3.5" />
            {t('Enlarge', 'Agrandir')}
          </button>
        )}
      </div>
      {onEntite && noeudsReconnus === 0 && (
        <p className="px-3 py-1.5 text-[11px] text-ochre border-b border-bone/10" data-schema-non-cliquable>
          {t('No object of this diagram could be recognised: it cannot be clicked. Use the object list.', "Aucun objet de ce schéma n'a pu être reconnu : il n'est pas cliquable. Utilisez la liste des objets.")}
        </p>
      )}
      {/* Diagram */}
      <div className={pleinEcran ? 'overflow-auto flex-1 p-4' : 'overflow-auto max-h-[600px] p-4'}>
        <div
          ref={containerRef}
          style={naturel ? undefined : { transform: `scale(${zoom})`, transformOrigin: 'top left' }}
          className={naturel ? undefined : 'transition-transform duration-150'}
          onClick={surClic}
          onKeyDown={surTouche}
          dangerouslySetInnerHTML={html}
        />
      </div>
      {agrandi && createPortal(
        // Portail : un ancêtre transformé (animations) ferait d'un `fixed`
        // un positionnement relatif à lui, pas à la fenêtre.
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t('Diagram, full screen', 'Schéma en plein écran')}
          className="fixed inset-0 z-[100] flex flex-col bg-ink/95 backdrop-blur-sm"
        >
          <div className="flex items-center justify-between px-4 py-2 border-b border-bone/10 bg-ink-2">
            <p className="font-mono text-[11px] tracking-eyebrow uppercase text-bone-3">
              {t('Diagram — Esc to close', 'Schéma — Échap pour fermer')}
            </p>
            <button
              type="button"
              onClick={() => setAgrandi(false)}
              className="inline-flex items-center gap-1.5 px-2 py-1 text-[11px] text-bone-3 hover:text-bone border border-bone/15"
            >
              <X className="w-3.5 h-3.5" />
              {t('Close', 'Fermer')}
            </button>
          </div>
          <div className="flex-1 min-h-0">
            <MermaidDiagram code={code} pleinEcran interaction={interaction} />
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}

export default function MermaidRenderer({ content, lisible = false, interaction }: MermaidRendererProps) {
  const blocks = extractMermaidBlocks(content);

  return (
    <div>
      {blocks.map((block, i) =>
        block.type === 'mermaid' ? (
          <MermaidDiagram key={i} code={block.content} lisible={lisible} interaction={interaction} />
        ) : (
          <pre
            key={i}
            className="text-sm text-bone-2 whitespace-pre-wrap break-words font-mono"
          >
            {block.content}
          </pre>
        )
      )}
    </div>
  );
}

export { extractMermaidBlocks };
