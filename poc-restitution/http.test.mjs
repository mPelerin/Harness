import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { randomBytes, randomUUID } from 'node:crypto';
import { once } from 'node:events';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { request } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { fileURLToPath } from 'node:url';

const ici = (nom) => fileURLToPath(new URL(nom, import.meta.url));
const dossierTemp = mkdtempSync(join(tmpdir(), 'poc06-'));
after(() => rmSync(dossierTemp, { recursive: true, force: true }));

function fichier(contenu) {
  const chemin = join(dossierTemp, randomUUID());
  writeFileSync(chemin, contenu, { mode: 0o600 });
  return chemin;
}

const fichierDeCible = ({ projet_id, dossier, profil }) => fichier(JSON.stringify({
  profil_hermes: profil, projet_hermes: { id: projet_id, dossier },
}));
const cible = { projet_id: 'p_1cebc2e2', dossier: '/srv/essai/espace', profil: 'orchestrator' };
const fichierCible = fichierDeCible(cible);
const reference = { ...cible, dossier: '/srv/paseo-phase-06/lot2-espace-test' };

async function demarrer(t, options) {
  const enfant = spawn(process.execPath, [ici('http.mjs'), ...options], { env: { PASEO_POC_PORT: '0' } });
  t.after(() => enfant.kill());
  const serveur = { sortie: '' };
  for (const flux of [enfant.stdout, enfant.stderr]) flux.on('data', (bloc) => { serveur.sortie += bloc; });
  while (!serveur.sortie.includes('\n')) await once(enfant.stderr, 'data');
  const ecoute = JSON.parse(serveur.sortie.split('\n')[0]);
  assert.equal(ecoute.hote, '127.0.0.1');
  serveur.url = `http://127.0.0.1:${ecoute.port}`;
  serveur.arreter = async () => { enfant.kill(); await once(enfant, 'close'); return serveur.sortie; };
  return serveur;
}

function poster(url, corps, headers = {}) {
  return fetch(`${url}/mcp`, {
    method: 'POST', headers: { 'Content-Type': 'application/json', ...headers },
    body: typeof corps === 'string' ? corps : JSON.stringify(corps),
  });
}

async function outil(url, name, args, meta) {
  const reponse = await poster(url, {
    jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args, _meta: meta },
  });
  return (await reponse.json()).result;
}

const secretsDeFil = () => ({
  'openai/session': randomBytes(16).toString('hex'), 'openai/subject': randomBytes(16).toString('hex'),
});

test('trajet complet sur /mcp avec le faux Hermès, trace sans secret', async (t) => {
  const serveur = await demarrer(t, ['--faux', '--cible', fichierCible]);
  const meta = secretsDeFil();
  const brief = `Brief ${randomBytes(8).toString('hex')}`;
  const ouverte = (await outil(serveur.url, 'hermes_mission_ouvrir', { cible, brief }, meta)).structuredContent;
  assert.equal(ouverte.hermes, 'faux');
  await outil(serveur.url, 'hermes_mission_etat', { mission_id: ouverte.mission_id }, meta);
  await outil(serveur.url, 'hermes_mission_resultat', { mission_id: ouverte.mission_id }, meta);
  await outil(serveur.url, 'hermes_mission_ouvrir', { cible: { ...cible, dossier: brief }, brief }, meta);
  const sortie = await serveur.arreter();
  for (const ligne of sortie.trim().split('\n')) JSON.parse(ligne);
  for (const attendu of [ouverte.mission_id, ouverte.session_hermes, cible.projet_id, cible.dossier, 'CIBLE_DIFFERENTE']) {
    assert.ok(sortie.includes(attendu), attendu);
  }
  for (const secret of [...Object.values(meta), brief]) assert.ok(!sortie.includes(secret));
});

test('mode réel : envoi refusé, la clé n\'apparaît nulle part', async (t) => {
  const cle = randomBytes(24).toString('hex');
  const serveur = await demarrer(t, ['--cle', fichier(cle), '--cible', fichierDeCible(reference)]);
  const reponse = await outil(serveur.url, 'hermes_mission_ouvrir', { cible: reference, brief: 'Dire bonjour.' }, secretsDeFil());
  assert.equal(reponse.structuredContent.code, 'RATTACHEMENT_NON_PROUVE');
  const sortie = await serveur.arreter();
  assert.ok(!`${sortie}${JSON.stringify(reponse)}`.includes(cle));
});

test('protocole HTTP : origine, chemin, méthode, type, taille, JSON', async (t) => {
  const { url } = await demarrer(t, ['--faux', '--cible', fichierCible]);
  const ping = { jsonrpc: '2.0', id: 1, method: 'ping' };
  assert.equal((await fetch(`${url}/health`)).status, 200);
  assert.equal((await poster(url, ping)).status, 200);
  assert.equal((await poster(url, ping, { Origin: 'https://chatgpt.com' })).status, 200);
  assert.equal((await poster(url, ping, { Origin: 'https://example.com' })).status, 403);
  assert.equal((await fetch(`${url}/autre`)).status, 404);
  assert.equal((await fetch(`${url}/mcp`)).status, 405);
  assert.equal((await poster(url, ping, { 'Content-Type': 'text/plain' })).status, 415);
  assert.equal((await poster(url, 'x'.repeat(65 * 1024))).status, 413);
  assert.equal((await poster(url, '{')).status, 400);
  assert.equal((await poster(url, { method: 'ping' })).status, 400);
  assert.equal((await poster(url, { jsonrpc: '2.0', id: 1, method: 'tools/call', params: null })).status, 400);
  assert.equal((await poster(url, { jsonrpc: '2.0', method: 'notifications/initialized' })).status, 202);
});

test('démarrage sans choix explicite : refus', () => {
  const lancer = (options, port = '0') => spawnSync(process.execPath, [ici('http.mjs'), ...options],
    { env: { PASEO_POC_PORT: port }, encoding: 'utf8', timeout: 5000 });
  for (const [options, motif, port] of [
    [['--faux'], /CIBLE_ABSENTE/],
    [['--cible', fichierCible], /Mode explicite requis/],
    [['--cible', fichierCible, '--faux', '--cle', 'x'], /Mode explicite requis/],
    [['--cible', fichierCible, '--faux'], /18761 est réservé/, '18761'],
  ]) {
    const { status, stderr } = lancer(options, port);
    assert.equal(status, 1);
    assert.match(stderr, motif);
  }
  const script = spawnSync('sh', [ici('lancer-essai.sh')], { encoding: 'utf8', timeout: 5000 });
  assert.notEqual(script.status, 0);
  assert.match(script.stderr, /cible\.json/);
});

test('une autre cible bloque le démarrage réel et reste admise avec le faux Hermès', async (t) => {
  for (const autre of [{ projet_id: 'p_essai' }, { dossier: '/srv/essai/espace' }]) {
    const { status, stderr } = spawnSync(process.execPath,
      [ici('http.mjs'), '--cle', join(dossierTemp, 'absente'), '--cible', fichierDeCible({ ...reference, ...autre })],
      { env: { PASEO_POC_PORT: '0' }, encoding: 'utf8', timeout: 5000 });
    assert.equal(status, 1);
    assert.match(stderr, /CIBLE_NON_CONFORME/);
  }
  const essai = { ...reference, projet_id: 'p_essai' };
  const serveur = await demarrer(t, ['--faux', '--cible', fichierDeCible(essai)]);
  const reponse = await outil(serveur.url, 'hermes_mission_ouvrir', { cible: essai, brief: 'Dire bonjour.' }, secretsDeFil());
  assert.equal(reponse.structuredContent.projet_id, 'p_essai');
});
