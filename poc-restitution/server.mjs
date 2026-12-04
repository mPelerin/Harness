import { createHmac, randomBytes, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createDispatcher as creerSynthetique } from './synthetique.mjs';

const versions = new Set(['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25']);
const duree = 60 * 60 * 1000;
const capacite = 100;
const champsCible = ['projet_id', 'dossier', 'profil'];
// Figée ici : un autre fichier --cible ne doit pas pouvoir rediriger le port réel.
const cibleReference = Object.freeze({
  projet_id: 'p_test_synthetique_pont', dossier: '/exemple-synthetique/test-pont', profil: 'orchestrator',
});

const schema = (properties, required = Object.keys(properties)) => ({
  type: 'object', properties, required, additionalProperties: false,
});
const chaine = (maxLength, autres = {}) => ({ type: 'string', minLength: 1, maxLength, ...autres });
const enumeration = (...values) => ({ type: 'string', enum: values });
const uuid = chaine(36, {
  format: 'uuid', pattern: '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
});
const schemaCible = schema(Object.fromEntries(champsCible.map((champ) => [champ, chaine(4096)])));
const entreeOuvrir = schema(
  { cible: schemaCible, brief: chaine(500, { pattern: '\\S' }), mission_id: uuid }, ['cible', 'brief'],
);
const entreeMission = schema({ mission_id: uuid });
const entreeVide = schema({});
const vueMission = {
  mission_id: uuid, session_hermes: { type: 'string' }, ...schemaCible.properties,
  etat: enumeration('en_cours', 'terminee', 'echouee', 'incertaine'),
  restitution: enumeration('consultation'), hermes: enumeration('faux', 'reel'),
  expire_a: { type: 'string', format: 'date-time' },
};
const sortie = schema(vueMission);
const sortieResultat = schema({ ...vueMission, resultat: { type: 'string' } }, Object.keys(vueMission));
const sortieDeclenchement = schema({ ...vueMission, rattachement_projet: enumeration('non_prouve') });

const tool = (name, description, inputSchema, outputSchema, readOnlyHint) => ({
  name, description, inputSchema, outputSchema,
  annotations: { readOnlyHint, destructiveHint: false, idempotentHint: true, openWorldHint: false },
});
const tools = [
  tool('hermes_mission_ouvrir',
    'Ouvrir une mission de test inoffensive sur la cible donnée explicitement, sur demande de la personne. '
    + 'Redonner mission_id pour retrouver la même mission. Le résultat se lit seulement par consultation.',
    entreeOuvrir, sortie, false),
  tool('hermes_mission_etat', 'Consulter l\'état d\'une mission ouverte dans ce fil.',
    entreeMission, sortie, true),
  tool('hermes_mission_resultat', 'Lire à la demande le résultat d\'une mission ouverte dans ce fil.',
    entreeMission, sortieResultat, true),
  tool('hermes_test_declencher',
    'Lancer l\'essai Hermès figé de ce fil, sans argument, sur demande de la personne. Rappeler l\'outil retrouve '
    + 'la même mission. Le rattachement natif au projet n\'est pas prouvé. Le résultat se lit seulement par consultation.',
    entreeVide, sortieDeclenchement, false),
];

const messages = {
  FIL_ABSENT: 'Fil non identifié. Aucune opération effectuée.',
  OUTIL_INCONNU: 'Outil inconnu.',
  ENTREE_INVALIDE: 'Entrée invalide. Aucune opération effectuée.',
  CIBLE_ABSENTE: 'Cible absente. Aucune opération effectuée.',
  CIBLE_IMPLICITE: 'Cible incomplète : projet_id, dossier et profil sont tous obligatoires.',
  CIBLE_DIFFERENTE: 'Cible différente de la cible préparée. Aucune opération effectuée.',
  RATTACHEMENT_NON_PROUVE: 'Envoi refusé : le rattachement natif au projet n\'est pas prouvé.',
  MISSION_INDISPONIBLE: 'Mission indisponible dans ce fil.',
  BRIEF_DIFFERENT: 'Cette mission existe avec un autre brief. Aucune nouvelle exécution.',
  CAPACITE_ATTEINTE: 'Capacité de test atteinte.',
  HERMES_INDISPONIBLE: 'Lecture Hermès indisponible. Réessayez la consultation.',
  CLE_INDISPONIBLE: 'Clé Hermès indisponible. Aucune requête envoyée.',
};
const refus = (code) => ({
  isError: true, structuredContent: { code }, content: [{ type: 'text', text: messages[code] }],
});

// Couvre les seuls mots-clés JSON Schema employés par les entrées ci-dessus.
function conforme(regle, valeur) {
  if (regle.type === 'string') {
    if (typeof valeur !== 'string') return false;
    // JSON Schema compte des caractères : un emoji en vaut un, pas deux unités UTF-16.
    const longueur = [...valeur].length;
    return longueur >= regle.minLength && longueur <= regle.maxLength
      && (!regle.pattern || new RegExp(regle.pattern).test(valeur));
  }
  return valeur !== null && typeof valeur === 'object' && !Array.isArray(valeur)
    && regle.required.every((cle) => Object.hasOwn(valeur, cle))
    && Object.keys(valeur).every((cle) => Object.hasOwn(regle.properties, cle)
      && conforme(regle.properties[cle], valeur[cle]));
}

export function chargerCible(chemin) {
  if (!chemin) throw new Error('CIBLE_ABSENTE : indiquez le chemin de cible.json.');
  const texte = readFileSync(chemin, 'utf8');
  let note;
  try {
    note = JSON.parse(texte);
  } catch {
    // L'erreur de JSON.parse cite le contenu : un fichier de clé passé par erreur ressortirait.
    throw new Error('CIBLE_ILLISIBLE : le fichier cible n\'est pas du JSON.');
  }
  const cible = { projet_id: note?.projet_hermes?.id, dossier: note?.projet_hermes?.dossier, profil: note?.profil_hermes };
  if (!conforme(schemaCible, cible)) throw new Error('CIBLE_INCOMPLETE : cible.json ne décrit pas toute la cible.');
  return Object.freeze(cible);
}

export function createDispatcher({ cible, hermes, declencheur, clock = Date.now, trace = () => {} } = {}) {
  if (!conforme(schemaCible, cible)) throw new Error('CIBLE_ABSENTE');
  if (!hermes) throw new Error('HERMES_ABSENT');
  if (hermes.mode !== 'faux' && champsCible.some((champ) => cible[champ] !== cibleReference[champ])) {
    throw new Error('CIBLE_NON_CONFORME : hors faux Hermès, seule la cible de référence est admise.');
  }
  if (!declencheur) throw new Error('DECLENCHEUR_ABSENT');
  // shortcut: missions en mémoire, un redémarrage les oublie ; les persister avant tout envoi réel.
  const missions = new Map();
  // Une entrée par fil, jamais retirée : une seule exécution par fil tant que le serveur tourne.
  // shortcut: un redémarrage rend un essai à chaque fil ; persister avant tout usage au-delà du test.
  const declenchements = new Map();
  const sel = randomBytes(32);
  // Code repris du serveur servi, avec ses propres missions et son propre sel : rien n'est partagé.
  const synthetique = creerSynthetique({ clock, trace });

  function empreinteFil(meta) {
    const fil = [meta?.['openai/session'], meta?.['openai/subject']];
    if (!fil.every((v) => typeof v === 'string' && v.length > 0 && v.length <= 1024)) return null;
    return createHmac('sha256', sel).update(JSON.stringify(fil)).digest('hex');
  }

  // Les missions du déclencheur portent la cible figée et leur propre port.
  const identifiants = ({ mission_id, visee = cible }) => ({
    mission_id, session_hermes: `poc06-${mission_id}`, projet_id: visee.projet_id, dossier: visee.dossier,
  });

  function vue(mission, supplement = {}) {
    const { port = hermes, visee } = mission;
    const reserve = visee ? ' Rattachement natif au projet non prouvé.' : '';
    const essai = port.mode === 'faux' ? ' Essai avec un faux Hermès, aucune exécution réelle.' : '';
    return {
      structuredContent: {
        ...identifiants(mission), profil: (visee ?? cible).profil, etat: mission.etat, restitution: 'consultation',
        hermes: port.mode, expire_a: new Date(mission.expireA).toISOString(), ...supplement,
      },
      content: [{ type: 'text', text: `Mission ${mission.etat}. Restitution par consultation : `
        + `le résultat se lit quand ce fil le demande.${reserve}${essai}` }],
    };
  }

  async function declencher(args, fil, now) {
    if (args !== undefined && !conforme(entreeVide, args)) return refus('ENTREE_INVALIDE');
    // Aucun await entre la recherche et l'inscription : un fil ne produit qu'un envoi.
    let mission = declenchements.get(fil);
    if (mission && now >= mission.expireA) return refus('MISSION_INDISPONIBLE');
    if (!mission) {
      if (declenchements.size >= capacite) return refus('CAPACITE_ATTEINTE');
      mission = {
        mission_id: randomUUID(), fil, etat: 'incertaine', expireA: now + duree,
        port: declencheur, visee: cibleReference,
      };
      declenchements.set(fil, mission);
      const ids = identifiants(mission);
      trace({ at: now, evenement: 'declenchement', ...ids, hermes: declencheur.mode });
      mission.envoi = (async () => {
        try {
          mission.run_id = (await declencheur.declencher(mission.mission_id)).run_id;
          mission.etat = 'en_cours';
        } catch (erreur) {
          // Sans clé rien n'est parti : le fil garde son essai. Tout autre échec interdit un renvoi.
          if (erreur?.code === 'CLE_INDISPONIBLE') {
            declenchements.delete(fil);
            return erreur.code;
          }
          trace({ at: now, evenement: 'envoi_incertain', ...ids });
        }
        return null;
      })();
    }
    const echec = await mission.envoi;
    return echec ? refus(echec) : vue(mission, { rattachement_projet: 'non_prouve' });
  }

  async function ouvrir(args, fil, now) {
    const demandee = args?.cible;
    if (demandee === undefined || demandee === null) return refus('CIBLE_ABSENTE');
    if (champsCible.some((champ) => typeof demandee[champ] !== 'string' || demandee[champ] === '')) {
      return refus('CIBLE_IMPLICITE');
    }
    if (!conforme(entreeOuvrir, args)) return refus('ENTREE_INVALIDE');
    if (champsCible.some((champ) => demandee[champ] !== cible[champ])) return refus('CIBLE_DIFFERENTE');
    if (await hermes.rattachement_prouve() !== true) return refus('RATTACHEMENT_NON_PROUVE');

    // Aucun await entre la recherche et l'inscription : deux appels simultanés ne lancent qu'une exécution.
    // shortcut: sans mission_id, un même brief dans un même fil désigne la même mission pendant sa durée de vie.
    const mission_id = args.mission_id;
    let mission = mission_id ? missions.get(mission_id)
      : [...missions.values()].find((m) => m.fil === fil && m.brief === args.brief);
    // Seul le serveur crée les identifiants : inconnu et étranger reçoivent la même réponse.
    if (mission_id && mission?.fil !== fil) return refus('MISSION_INDISPONIBLE');
    if (mission && mission.brief !== args.brief) return refus('BRIEF_DIFFERENT');
    if (!mission) {
      if (missions.size >= capacite) return refus('CAPACITE_ATTEINTE');
      mission = { mission_id: randomUUID(), fil, brief: args.brief, etat: 'incertaine', expireA: now + duree };
      missions.set(mission.mission_id, mission);
      const ids = identifiants(mission);
      trace({ at: now, evenement: 'mission_ouverte', ...ids, hermes: hermes.mode });
      mission.envoi = (async () => {
        try {
          const { run_id } = await hermes.soumettre({
            mission_id: mission.mission_id, session: ids.session_hermes, cible, brief: mission.brief,
          });
          mission.run_id = run_id;
          mission.etat = 'en_cours';
        } catch {
          // Le sort de l'envoi est inconnu : la mission reste inscrite pour ne jamais la renvoyer.
          trace({ at: now, evenement: 'envoi_incertain', ...ids });
        }
      })();
    }
    await mission.envoi;
    return vue(mission);
  }

  async function consulter(name, args, fil, now) {
    if (!conforme(entreeMission, args)) return refus('ENTREE_INVALIDE');
    const mission = missions.get(args.mission_id)
      ?? [...declenchements.values()].find((m) => m.mission_id === args.mission_id);
    if (!mission || mission.fil !== fil || now >= mission.expireA) return refus('MISSION_INDISPONIBLE');
    const { port = hermes } = mission;
    try {
      if (mission.run_id) mission.etat = (await port.suivre(mission.run_id)).etat;
      if (name !== 'hermes_mission_resultat' || mission.etat !== 'terminee') return vue(mission);
      return vue(mission, { resultat: (await port.resultat(mission.run_id)).texte });
    } catch {
      return refus('HERMES_INDISPONIBLE');
    }
  }

  async function call({ name, arguments: args, _meta: meta }) {
    const fil = empreinteFil(meta);
    const now = clock();
    const outil = tools.some((t) => t.name === name) ? name : 'inconnu';
    trace({ at: now, outil, fil_present: Boolean(fil) });
    for (const [cle, mission] of missions) {
      if (now >= mission.expireA) missions.delete(cle);
    }
    let reponse;
    if (!fil) reponse = refus('FIL_ABSENT');
    else if (outil === 'inconnu') reponse = refus('OUTIL_INCONNU');
    else if (outil === 'hermes_mission_ouvrir') reponse = await ouvrir(args, fil, now);
    else if (outil === 'hermes_test_declencher') reponse = await declencher(args, fil, now);
    else reponse = await consulter(outil, args, fil, now);
    if (reponse.isError) trace({ at: now, evenement: 'refus', outil, code: reponse.structuredContent.code });
    return reponse;
  }

  return async function dispatch(request) {
    const { id, method, params = {} } = request;
    if (id === undefined) return null;
    const envelope = { jsonrpc: '2.0', id };
    let result;
    switch (method) {
      case 'initialize': {
        const protocolVersion = versions.has(params.protocolVersion) ? params.protocolVersion : '2025-11-25';
        result = { protocolVersion, capabilities: { tools: {}, resources: {} }, serverInfo: { name: 'paseo-phase06-pont', version: '0.3.0' } };
        break;
      }
      case 'ping':
        result = {};
        break;
      case 'tools/list':
        result = { tools: [...synthetique(request).result.tools, ...tools] };
        break;
      case 'tools/call':
        if (typeof params?.name === 'string' && params.name.startsWith('mission_test_')) return synthetique(request);
        result = await call(params);
        break;
      case 'resources/list':
      case 'resources/templates/list':
      case 'resources/read':
        return synthetique(request);
      default:
        return { ...envelope, error: { code: -32601, message: 'Méthode inconnue.' } };
    }
    return { ...envelope, result };
  };
}
