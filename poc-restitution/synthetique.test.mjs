// Outils synthétiques et carte repris du serveur servi : ils doivent rester identiques.
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { fauxHermes } from './hermes.mjs';
import { createDispatcher } from './server.mjs';

const empreinte = (donnee) => createHash('sha256').update(donnee).digest('hex');
const cible = { projet_id: 'p_essai', dossier: '/srv/essai/espace', profil: 'orchestrator' };
const uri = 'ui://paseo-phase06/mission.html';
const filA = { 'openai/session': 'fil-a', 'openai/subject': 'personne' };
const filB = { 'openai/session': 'fil-b', 'openai/subject': 'personne' };

function pont() {
  const horloge = { maintenant: 0 };
  const hermes = fauxHermes();
  const dispatch = createDispatcher({ cible, hermes, declencheur: hermes, clock: () => horloge.maintenant });
  const rpc = (method, params) => dispatch({ jsonrpc: '2.0', id: 7, method, params });
  const outil = async (name, args, meta = filA) => (await rpc('tools/call', { name, arguments: args, _meta: meta })).result;
  return { horloge, hermes, rpc, outil };
}

const demarrage = { channel: 'ui/message', automatic: false, delaySeconds: 5 };
const texte = (reponse) => reponse.content[0].text;

test('définitions des outils synthétiques identiques à celles du serveur servi', async () => {
  const { rpc } = pont();
  const synthetiques = (await rpc('tools/list')).result.tools.filter((t) => t.name.startsWith('mission_test_'));
  assert.equal(empreinte(JSON.stringify(synthetiques)), '890bf1133a6f3498476d81cc06cc8a4454fedadf99f4aa0e293be463b5eac5ac');
});

test('carte servie à l\'identique par resources/list et resources/read', async () => {
  const { rpc } = pont();
  assert.deepEqual((await rpc('initialize', {})).result.capabilities, { tools: {}, resources: {} });
  assert.deepEqual((await rpc('resources/list')).result,
    { resources: [{ uri, name: 'Suivi de la mission de test', mimeType: 'text/html;profile=mcp-app' }] });
  assert.deepEqual((await rpc('resources/templates/list')).result, { resourceTemplates: [] });
  const [contenu] = (await rpc('resources/read', { uri })).result.contents;
  assert.equal(contenu.text, readFileSync(new URL('./mission.html', import.meta.url), 'utf8'));
  assert.equal(empreinte(contenu.text), 'be49572403ef7b8aa306063f962b5570fd291bf470ce7350f7cbcbfc4beb9aca');
  assert.deepEqual((await rpc('resources/read', { uri: 'ui://autre' })).error, { code: -32002, message: 'Ressource inconnue.' });
});

test('trajet synthétique inchangé : une réservation, mêmes refus', async () => {
  const { horloge, outil, hermes } = pont();
  const { structuredContent: mission } = await outil('mission_test_demarrer', demarrage);
  const { missionId } = mission;
  assert.equal(mission.state, 'pending');
  assert.equal(texte(await outil('mission_test_reserver', { missionId })), 'Remise indisponible ou déjà engagée.');
  horloge.maintenant = 5000;
  assert.match((await outil('mission_test_etat', { missionId })).structuredContent.marker, /^PASEO-TEST-[0-9a-f]{10}$/);
  const { reservation } = (await outil('mission_test_reserver', { missionId })).structuredContent;
  assert.equal(texte(await outil('mission_test_reserver', { missionId })), 'Remise indisponible ou déjà engagée.');
  const confirmation = { missionId, reservation, result: 'accepted', visibilityAtSend: 'visible' };
  assert.deepEqual((await outil('mission_test_confirmer', confirmation)).structuredContent, { delivery: 'accepted' });
  assert.equal(texte(await outil('mission_test_confirmer', confirmation)), 'Confirmation indisponible.');
  assert.deepEqual(await outil('mission_test_etat', { missionId }, filB),
    { isError: true, content: [{ type: 'text', text: 'Mission indisponible dans ce fil.' }] });
  assert.equal(texte(await outil('mission_test_demarrer', undefined)), 'Paramètres de mission synthétique invalides.');
  assert.equal(texte(await outil('mission_test_demarrer', demarrage, {})),
    'Métadonnée openai/session absente. Aucune opération effectuée.');
  // Comme sur le serveur servi, la carte n'exige que la session.
  assert.equal((await outil('mission_test_demarrer', demarrage, { 'openai/session': 'seule' })).isError, undefined);
  assert.equal(hermes.executions.size, 0);
});

test('les deux jeux d\'outils ne partagent aucune mission', async () => {
  const { outil } = pont();
  const synthetique = (await outil('mission_test_demarrer', demarrage)).structuredContent.missionId;
  const hermes = (await outil('hermes_mission_ouvrir', { cible, brief: 'Dire bonjour.' })).structuredContent.mission_id;
  assert.equal((await outil('hermes_mission_etat', { mission_id: synthetique })).structuredContent.code, 'MISSION_INDISPONIBLE');
  assert.equal(texte(await outil('mission_test_etat', { missionId: hermes })), 'Mission indisponible dans ce fil.');
  assert.equal(texte(await outil('mission_test_etat', { missionId: randomUUID() })), 'Mission indisponible dans ce fil.');
});
