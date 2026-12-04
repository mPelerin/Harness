// Port Hermès : rattachement_prouve(), soumettre({ mission_id, session, cible, brief }) -> { run_id },
// suivre(run_id) -> { etat }, resultat(run_id) -> { texte }.
import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';

export const URL_RUNS = 'http://127.0.0.1:8642/p/orchestrator/v1/runs';

// Statuts de la documentation Hermes. Tout autre statut reste "incertaine".
const etats = new Map([
  ...['started', 'queued', 'running', 'stopping', 'waiting_for_approval'].map((s) => [s, 'en_cours']),
  ['completed', 'terminee'],
  ...['failed', 'cancelled', 'interrupted'].map((s) => [s, 'echouee']),
]);

export class ErreurHermes extends Error {
  constructor(code) {
    super(code);
    this.code = code;
  }
}

// shortcut: format HTTP tiré de la documentation, jamais essayé contre le service, à vérifier avec la preuve native.
export function hermesReel({ cheminCle, url = URL_RUNS }) {
  async function appel(adresse, { headers, ...options } = {}) {
    if (await port.rattachement_prouve() !== true) throw new ErreurHermes('RATTACHEMENT_NON_PROUVE');
    try {
      const cle = readFileSync(cheminCle, 'utf8').trim();
      const reponse = await fetch(adresse, {
        ...options, redirect: 'error', signal: AbortSignal.timeout(10_000),
        headers: { ...headers, Authorization: `Bearer ${cle}`, 'Content-Type': 'application/json' },
      });
      if (!reponse.ok) throw new Error();
      return await reponse.json();
    } catch {
      // La cause n'est jamais transmise : fetch recopie un en-tête refusé, donc la clé.
      throw new ErreurHermes('HERMES_INDISPONIBLE');
    }
  }
  const lire = (runId) => appel(`${url}/${encodeURIComponent(runId)}`);

  const port = {
    mode: 'reel',
    // /v1/runs n'accepte ni projet ni dossier : aucune preuve native de rattachement n'existe.
    rattachement_prouve: () => false,
    async soumettre({ mission_id, session, cible, brief }) {
      if (cible.profil !== 'orchestrator') throw new ErreurHermes('PROFIL_NON_PRIS_EN_CHARGE');
      const corps = await appel(url, {
        method: 'POST', headers: { 'Idempotency-Key': mission_id },
        body: JSON.stringify({ input: brief, session_id: session }),
      });
      if (typeof corps?.run_id !== 'string') throw new ErreurHermes('HERMES_INDISPONIBLE');
      return { run_id: corps.run_id };
    },
    async suivre(runId) {
      const corps = await lire(runId);
      return { etat: etats.get(corps?.status) ?? 'incertaine' };
    },
    async resultat(runId) {
      const corps = await lire(runId);
      if (corps?.status !== 'completed' || typeof corps.output !== 'string') {
        throw new ErreurHermes('HERMES_INDISPONIBLE');
      }
      return { texte: corps.output };
    },
  };
  return port;
}

export function fauxHermes({ delaiMs = 0, clock = Date.now } = {}) {
  const executions = new Map();
  const finie = (runId) => clock() >= executions.get(runId).prete;
  return {
    mode: 'faux',
    executions,
    rattachement_prouve: () => true,
    // Le brief n'est pas gardé : il survivrait à l'expiration de la mission.
    async soumettre({ session, cible }) {
      const runId = 'faux-' + randomUUID();
      executions.set(runId, { session, cible, prete: clock() + delaiMs });
      return { run_id: runId };
    },
    async suivre(runId) {
      return { etat: finie(runId) ? 'terminee' : 'en_cours' };
    },
    async resultat(runId) {
      if (!finie(runId)) throw new ErreurHermes('HERMES_INDISPONIBLE');
      return { texte: 'Réponse du faux Hermès. Essai local, aucune exécution réelle.' };
    },
  };
}
