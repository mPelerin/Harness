import { createHmac, randomBytes, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';

const uiUri = 'ui://paseo-phase06/mission.html';
const mimeType = 'text/html;profile=mcp-app';
const html = readFileSync(new URL('./mission.html', import.meta.url), 'utf8');
const capabilities = { tools: {}, resources: {} };
const versions = new Set(['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25']);
const states = ['pending', 'completed'];
const deliveries = ['available', 'reserved', 'accepted', 'uncertain'];
const channels = ['ui/message', 'sendFollowUpMessage'];
const schema = (properties, required = Object.keys(properties)) => ({
  type: 'object', properties, required, additionalProperties: false,
});
const id = { type: 'string', format: 'uuid' };
const enumeration = (...values) => ({ type: 'string', enum: values });
const bool = { type: 'boolean' };
const missionInput = schema({ missionId: id });
const missionState = schema({
  missionId: id, channel: enumeration(...channels), automatic: bool,
  state: enumeration(...states), delivery: enumeration(...deliveries),
  marker: { type: 'string' }, visibilityAtSend: enumeration('hidden', 'visible'),
}, ['missionId', 'channel', 'automatic', 'state', 'delivery']);
const tool = (name, description, inputSchema, outputSchema, readOnly, _meta) => ({
  name, description, inputSchema, outputSchema,
  annotations: { readOnlyHint: readOnly, destructiveHint: false, openWorldHint: false },
  _meta,
});
const widget = { ui: { resourceUri: uiUri }, 'openai/outputTemplate': uiUri };
const app = { ui: { visibility: ['app'] }, 'openai/widgetAccessible': true };
const tools = [
  tool('mission_test_demarrer', 'Démarrer une mission synthétique isolée sur demande explicite.',
    schema({
      channel: enumeration(...channels), automatic: bool,
      delaySeconds: { type: 'integer', minimum: 5, maximum: 180 },
    }), missionState, false, widget),
  tool('mission_test_etat', 'Consulter la mission synthétique du fil courant.',
    missionInput, missionState, true, widget),
  tool('mission_test_reserver', 'Réserver une seule tentative de restitution dans le fil courant.',
    missionInput, schema({ reservation: id, marker: { type: 'string' } }), false, app),
  tool('mission_test_confirmer', 'Consigner la réponse du pont de l’interface.',
    schema({
      missionId: id, reservation: id, result: enumeration('accepted', 'uncertain'),
      visibilityAtSend: enumeration('hidden', 'visible'),
    }),
    schema({ delivery: enumeration('accepted', 'uncertain') }), false, app),
];

const reply = (structuredContent, text) => ({
  structuredContent, content: [{ type: 'text', text }],
});
const refusal = (text) => ({ isError: true, content: [{ type: 'text', text }] });
const isUuid = (value) => typeof value === 'string'
  && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(value);

export function createDispatcher({ clock = Date.now, trace = () => {} } = {}) {
  const missions = new Map();
  const salt = randomBytes(32);
  const lifetime = 60 * 60 * 1000;

  function scopeFor(meta) {
    const session = meta?.['openai/session'];
    const subject = meta?.['openai/subject'];
    if (typeof session !== 'string' || session.length === 0 || session.length > 1024) return null;
    return createHmac('sha256', salt)
      .update(JSON.stringify([session, typeof subject === 'string' ? subject : null])).digest('hex');
  }

  function viewOf(mission, now) {
    const { missionId, channel, automatic, delivery } = mission;
    const state = now >= mission.readyAt ? 'completed' : 'pending';
    const view = { missionId, channel, automatic, state, delivery };
    if (state === 'completed') view.marker = mission.marker;
    if (mission.visibilityAtSend) view.visibilityAtSend = mission.visibilityAtSend;
    return reply(view, state === 'completed' ? 'Mission synthétique terminée.' : 'Mission synthétique en cours.');
  }

  function call({ name, arguments: args = {}, _meta: meta }) {
    const scope = scopeFor(meta);
    const now = clock();
    trace({
      at: now, tool: name, sessionPresent: Boolean(scope),
      subjectPresent: typeof meta?.['openai/subject'] === 'string',
      ...(isUuid(args.missionId) ? { missionId: args.missionId } : {}),
    });
    if (!scope) return refusal('Métadonnée openai/session absente. Aucune opération effectuée.');
    for (const [key, mission] of missions) {
      if (now >= mission.expiresAt) missions.delete(key);
    }

    if (name === 'mission_test_demarrer') {
      const { automatic, channel, delaySeconds } = args;
      if (typeof automatic !== 'boolean' || !channels.includes(channel)
          || !Number.isInteger(delaySeconds) || delaySeconds < 5 || delaySeconds > 180) {
        return refusal('Paramètres de mission synthétique invalides.');
      }
      if (missions.size >= 100) return refusal('Capacité de test atteinte.');
      const missionId = randomUUID();
      const mission = {
        missionId, scope, channel, automatic, delivery: 'available',
        marker: 'PASEO-TEST-' + randomBytes(5).toString('hex'),
        readyAt: now + delaySeconds * 1000, expiresAt: now + lifetime,
      };
      missions.set(missionId, mission);
      trace({ at: now, event: 'started', missionId, readyAt: mission.readyAt });
      return viewOf(mission, now);
    }

    const mission = isUuid(args.missionId) ? missions.get(args.missionId) : undefined;
    if (!mission || mission.scope !== scope) return refusal('Mission indisponible dans ce fil.');
    if (name === 'mission_test_etat') return viewOf(mission, now);
    if (name === 'mission_test_reserver') {
      if (now < mission.readyAt || mission.delivery !== 'available') {
        return refusal('Remise indisponible ou déjà engagée.');
      }
      mission.reservation = randomUUID();
      mission.delivery = 'reserved';
      return reply({ reservation: mission.reservation, marker: mission.marker }, 'Tentative de remise réservée.');
    }
    if (name === 'mission_test_confirmer') {
      if (mission.delivery !== 'reserved' || args.reservation !== mission.reservation
          || !['accepted', 'uncertain'].includes(args.result)
          || !['hidden', 'visible'].includes(args.visibilityAtSend)) {
        return refusal('Confirmation indisponible.');
      }
      mission.delivery = args.result;
      mission.visibilityAtSend = args.visibilityAtSend;
      trace({ at: now, event: 'bridge_response', missionId: mission.missionId,
        delivery: mission.delivery, visibilityAtSend: mission.visibilityAtSend });
      return reply({ delivery: mission.delivery }, 'Réponse du pont consignée.');
    }
    return refusal('Outil inconnu.');
  }

  return function dispatch(request) {
    const { id: requestId, method, params = {} } = request;
    if (requestId === undefined) return null;
    const envelope = { jsonrpc: '2.0', id: requestId };
    let result;
    switch (method) {
      case 'initialize': {
        const protocolVersion = versions.has(params.protocolVersion) ? params.protocolVersion : '2025-11-25';
        result = { protocolVersion, capabilities, serverInfo: { name: 'paseo-phase06-isole', version: '0.1.0' } };
        break;
      }
      case 'ping':
        result = {};
        break;
      case 'tools/list':
        result = { tools };
        break;
      case 'tools/call':
        result = call(params);
        break;
      case 'resources/list':
        result = { resources: [{ uri: uiUri, name: 'Suivi de la mission de test', mimeType }] };
        break;
      case 'resources/templates/list':
        result = { resourceTemplates: [] };
        break;
      case 'resources/read':
        if (params.uri !== uiUri) return { ...envelope, error: { code: -32002, message: 'Ressource inconnue.' } };
        result = { contents: [{ uri: uiUri, mimeType, text: html }] };
        break;
      default:
        return { ...envelope, error: { code: -32601, message: 'Méthode inconnue.' } };
    }
    return { ...envelope, result };
  };
}
