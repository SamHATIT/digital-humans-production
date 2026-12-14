import { useEffect, useState } from 'react';
import { Clock, Star } from 'lucide-react';
import { api } from '../../services/api';
import { useLang } from '../../contexts/LangContext';
import { useExecutionTracker } from '../../contexts/ExecutionTrackerContext';
import { compteurCredits, lignePacks } from './compteurCredits';

function formatElapsed(seconds: number): string {
  if (seconds < 60) return `${Math.max(0, Math.round(seconds))}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  if (m < 60) return s > 0 ? `${m}m ${s}s` : `${m}m`;
  const h = Math.floor(m / 60);
  const rm = m % 60;
  return rm > 0 ? `${h}h ${rm}m` : `${h}h`;
}

/**
 * Backend `/api/billing/balance` shape (CreditService.get_balance) :
 *   - tier              : str
 *   - included_credits  : int (monthly allowance)
 *   - used_credits      : int
 *   - overage_credits   : int
 *   - available         : int (current spendable balance)
 *   - daily_cap         : int | null
 *   - daily_used        : int
 *   - last_reset_at, next_reset_at
 *
 * Le précédent `CreditCounter` lisait `credits_remaining` / `monthly_quota`,
 * qui n'existent pas — d'où le silent fallback "hors-ligne".
 */
interface BillingBalance {
  available: number;
  included_credits: number;
  used_credits: number;
  overage_credits: number;
  daily_cap: number | null;
  daily_used: number;
  tier: string;
  // Packs de recharge (14/12/2026), à part des inclus du mois.
  packs_credits: number;
  packs_expiration_proche: string | null;
  packs_utilisables: boolean;
}

const REFRESH_MS = 60_000;

export default function CreditCounter() {
  const { t } = useLang();
  const [balance, setBalance] = useState<BillingBalance | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);

  useEffect(() => {
    let mounted = true;

    const fetchBalance = async () => {
      try {
        const data = await api.get('/api/billing/balance');
        if (!mounted) return;
        setBalance({
          available: Number(data?.available ?? 0),
          included_credits: Number(data?.included_credits ?? 0),
          used_credits: Number(data?.used_credits ?? 0),
          overage_credits: Number(data?.overage_credits ?? 0),
          daily_cap: data?.daily_cap == null ? null : Number(data.daily_cap),
          daily_used: Number(data?.daily_used ?? 0),
          tier: typeof data?.tier === 'string' ? data.tier : 'free',
          packs_credits: Number(data?.packs_credits ?? 0),
          packs_expiration_proche: typeof data?.packs_expiration_proche === 'string' ? data.packs_expiration_proche : null,
          packs_utilisables: data?.packs_utilisables !== false,
        });
        setError(false);
      } catch {
        if (!mounted) return;
        setBalance(null);
        setError(true);
      } finally {
        if (mounted) setLoading(false);
      }
    };

    fetchBalance();
    const id = window.setInterval(fetchBalance, REFRESH_MS);
    return () => {
      mounted = false;
      window.clearInterval(id);
    };
  }, []);

  // 08/12/2026 (Sam) : le compteur montre le CONSOMMÉ sur le quota, la barre suit le consommé
  // (avant : le restant, lu comme une consommation). Free : quota du jour. Voir compteurCredits.ts.
  const isFreeTier = balance ? balance.daily_cap != null && balance.included_credits === 0 : false;
  const { consomme, quota, restant, ratio } = balance
    ? compteurCredits(balance)
    : { consomme: 0, quota: 0, restant: 0, ratio: 0 };
  const packs = balance && !error ? lignePacks(balance) : null;

  // Active execution tracker → live elapsed counter (1s tick)
  const { active } = useExecutionTracker();
  const [now, setNow] = useState<number>(() => Date.now());
  useEffect(() => {
    if (!active?.startedAt) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [active?.startedAt]);
  const elapsedSec = active?.startedAt
    ? Math.max(0, (now - new Date(active.startedAt).getTime()) / 1000)
    : null;

  return (
    <div
      className="hidden md:flex items-center gap-3 px-3 py-1.5 border border-brass/30"
      title={balance && quota > 0 ? `${restant.toLocaleString()} ${t('credits remaining', 'crédits restants')}` : undefined}
    >
      <Star className="w-3.5 h-3.5 text-brass" />
      <div className="flex flex-col leading-tight min-w-[88px]">
        <span className="font-mono text-[11px] tracking-eyebrow uppercase text-bone-3">
          {isFreeTier ? t('Credits used today', 'Crédits consommés aujourd’hui') : t('Credits used', 'Crédits consommés')}
        </span>
        <span className="font-mono text-sm text-brass whitespace-nowrap">
          {loading
            ? '— —'
            : error
              ? t('offline', 'hors-ligne')
              : quota > 0
                ? `${consomme.toLocaleString()} / ${quota.toLocaleString()}`
                : consomme.toLocaleString()}
        </span>
        {quota > 0 && !error && (
          <div className="mt-1 w-full h-[2px] bg-bone/15 overflow-hidden" aria-hidden>
            <div
              className="h-full bg-sage transition-[width] duration-500"
              style={{ width: `${ratio * 100}%` }}
            />
          </div>
        )}
        {packs && (
          <span className="mt-1 font-mono text-[10px] text-bone-3 whitespace-nowrap" data-testid="compteur-packs">
            {t('Packs', 'Packs')} {packs.credits.toLocaleString()}
            {packs.expiration ? ` · ${t('exp.', 'exp.')} ${packs.expiration}` : ''}
            {packs.gele ? ` · ${t('frozen', 'gelés')}` : ''}
          </span>
        )}
      </div>
      {elapsedSec !== null && (
        <span className="flex items-center gap-2 pl-2">
          <span className="w-px h-6 bg-brass/20" aria-hidden />
          <Clock className="w-3 h-3 text-brass/70" />
          <span className="flex flex-col leading-tight min-w-[64px]">
            <span className="font-mono text-[10px] tracking-eyebrow uppercase text-bone-4">
              {t('Elapsed', 'Écoulé')}
            </span>
            <span className="font-mono text-sm text-bone-2 whitespace-nowrap">
              {formatElapsed(elapsedSec)}
            </span>
          </span>
        </span>
      )}
    </div>
  );
}
