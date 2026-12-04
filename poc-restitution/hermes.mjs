// Port Hermès : rattachement_prouve(), soumettre({ mission_id, session, cible, brief }) -> { run_id },
// suivre(run_id) -> { etat }, resultat(run_id) -> { texte }.
// Port du déclencheur : declencher(mission_id) -> { run_id }, suivre, resultat.
import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';

export const URL_RUNS = 'http://127.0.0.1:8642/p/orchestrator/v1/runs';
export const BRIEF_FIXE = 'Dire bonjour.';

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

// Seul output est recopié vers ChatGPT : s'il contient la clé, la réponse entière est refusée.
// shortcut: seule la valeur exacte est reconnue, découpée ou encodée elle passe ; seul un confinement côté Hermès fermerait ce cas.
function sansCle(corps, cle) {
  if (typeof corps?.output === 'string' && corps.output.includes(cle)) throw new Error();
  return corps;
}

function lecteurs(lire) {
  return {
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
      return sansCle(await reponse.json(), cle);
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
    ...lecteurs(lire),
  };
  return port;
}

// Seul envoi réel ouvert : tout est figé ici, seul l'identifiant créé par le serveur varie.
// /v1/runs n'offre aucune restriction d'exécution et ne rattache pas la mission à un projet.
export function declencheurReel({ cheminCle, envoyer = fetch, delaiMs = 8000 }) {
  function lireCle() {
    let cle = '';
    try {
      cle = readFileSync(cheminCle, 'utf8').trim();
    } catch {
      // Absente ou illisible : même refus que vide.
    }
    // Contrôlée avant tout envoi, pour qu'aucune requête ne parte sans clé bien formée.
    if (!/^[\x21-\x7e]+$/.test(cle)) throw new ErreurHermes('CLE_INDISPONIBLE');
    return cle;
  }
  async function appel(adresse, { headers, ...options } = {}) {
    const cle = lireCle();
    try {
      const reponse = await envoyer(adresse, {
        ...options, redirect: 'error', signal: AbortSignal.timeout(delaiMs),
        headers: { ...headers, Authorization: `Bearer ${cle}` },
      });
      if (!reponse.ok) throw new Error();
      const blocs = [];
      let taille = 0;
      for await (const bloc of reponse.body) {
        taille += bloc.length;
        if (taille > 64 * 1024) throw new Error();
        blocs.push(bloc);
      }
      return sansCle(JSON.parse(Buffer.concat(blocs).toString('utf8')), cle);
    } catch {
      throw new ErreurHermes('HERMES_INDISPONIBLE');
    }
  }
  return {
    mode: 'reel',
    async declencher(missionId) {
      const corps = await appel(URL_RUNS, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Idempotency-Key': missionId },
        body: JSON.stringify({ input: BRIEF_FIXE, session_id: `poc06-${missionId}` }),
      });
      // Ni point ni barre : l'identifiant reçu ne peut pas changer l'adresse lue ensuite.
      if (typeof corps?.run_id !== 'string' || !/^[A-Za-z0-9_-]{1,128}$/.test(corps.run_id)) {
        throw new ErreurHermes('HERMES_INDISPONIBLE');
      }
      return { run_id: corps.run_id };
    },
    ...lecteurs((runId) => appel(`${URL_RUNS}/${encodeURIComponent(runId)}`)),
  };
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
    declencher(missionId) {
      return this.soumettre({ session: `poc06-${missionId}` });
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
