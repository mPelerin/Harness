import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { URL_RUNS, fauxHermes, hermesReel } from './hermes.mjs';

const dossierTemp = mkdtempSync(join(tmpdir(), 'poc06-'));
after(() => rmSync(dossierTemp, { recursive: true, force: true }));

function fichierCle(contenu) {
  const chemin = join(dossierTemp, randomUUID());
  writeFileSync(chemin, contenu, { mode: 0o600 });
  return chemin;
}

async function fauxServeur(t, repondre) {
  const recues = [];
  const serveur = createServer(async (requete, reponse) => {
    let corps = '';
    for await (const bloc of requete) corps += bloc;
    recues.push({ method: requete.method, url: requete.url, headers: requete.headers, corps });
    reponse.writeHead(200, { 'Content-Type': 'application/json' });
    reponse.end(JSON.stringify(repondre(requete)));
  });
  await new Promise((resolve) => serveur.listen(0, '127.0.0.1', resolve));
  t.after(() => serveur.close());
  return { recues, url: `http://127.0.0.1:${serveur.address().port}/p/orchestrator/v1/runs` };
}

const demande = () => ({
  mission_id: randomUUID(), session: 'poc06-essai', brief: 'Dire bonjour.',
  cible: { projet_id: 'p_test_synthetique_pont', dossier: '/tmp/essai', profil: 'orchestrator' },
});

test('le port réel vise le profil orchestrator sur loopback', () => {
  assert.equal(URL_RUNS, 'http://127.0.0.1:8642/p/orchestrator/v1/runs');
});

test('le port réel refuse faute de preuve de rattachement, sans aucun appel réseau', async (t) => {
  const { recues, url } = await fauxServeur(t, () => ({}));
  const port = hermesReel({ cheminCle: fichierCle('inutile'), url });
  assert.equal(port.rattachement_prouve(), false);
  for (const appel of [port.soumettre(demande()), port.suivre('run_1'), port.resultat('run_1')]) {
    await assert.rejects(appel, { code: 'RATTACHEMENT_NON_PROUVE' });
  }
  assert.equal(recues.length, 0);
});

// La preuve est forcée ici, et seulement ici, pour contrôler la forme des requêtes.
test('forme HTTP : clé lue dans le fichier, session, clé d\'idempotence, états', async (t) => {
  let status = 'running';
  const { recues, url } = await fauxServeur(t, (requete) => (requete.method === 'POST'
    ? { run_id: 'run_1', status: 'started' } : { run_id: 'run_1', status, output: 'Bonjour.' }));
  const cle = randomBytes(16).toString('hex');
  const port = hermesReel({ cheminCle: fichierCle(cle + '\n'), url });
  port.rattachement_prouve = () => true;
  const envoi = demande();
  assert.deepEqual(await port.soumettre(envoi), { run_id: 'run_1' });
  assert.equal(recues[0].url, '/p/orchestrator/v1/runs');
  assert.equal(recues[0].headers.authorization, `Bearer ${cle}`);
  assert.equal(recues[0].headers['idempotency-key'], envoi.mission_id);
  assert.deepEqual(JSON.parse(recues[0].corps), { input: envoi.brief, session_id: envoi.session });
  assert.deepEqual(await port.suivre('run_1'), { etat: 'en_cours' });
  assert.equal(recues[1].url, '/p/orchestrator/v1/runs/run_1');
  await assert.rejects(port.resultat('run_1'), { code: 'HERMES_INDISPONIBLE' });
  for (const [lu, attendu] of [['completed', 'terminee'], ['failed', 'echouee'], ['inconnu', 'incertaine']]) {
    status = lu;
    assert.deepEqual(await port.suivre('run_1'), { etat: attendu });
  }
  status = 'completed';
  assert.deepEqual(await port.resultat('run_1'), { texte: 'Bonjour.' });
  await assert.rejects(port.soumettre({ ...envoi, cible: { ...envoi.cible, profil: 'autre' } }),
    { code: 'PROFIL_NON_PRIS_EN_CHARGE' });
});

// Le port des trois outils reste fermé en production. La preuve est forcée pour contrôler sa lecture.
test('port réel : un résultat qui contient la clé est refusé', async (t) => {
  const cle = randomBytes(16).toString('hex');
  for (const output of [cle, `Bearer ${cle}`]) {
    const { url } = await fauxServeur(t, () => ({ status: 'completed', output }));
    const port = hermesReel({ cheminCle: fichierCle(cle), url });
    port.rattachement_prouve = () => true;
    const erreur = await port.resultat('run_1').then(() => assert.fail('clé recopiée'), (e) => e);
    assert.equal(erreur.code, 'HERMES_INDISPONIBLE');
    assert.ok(!`${erreur.stack}${erreur.cause}`.includes(cle));
  }
});

test('une clé refusée par fetch ne ressort pas dans l\'erreur', async (t) => {
  const { recues, url } = await fauxServeur(t, () => ({}));
  const cle = randomBytes(16).toString('hex');
  const port = hermesReel({ cheminCle: fichierCle(`${cle}\nseconde-ligne`), url });
  port.rattachement_prouve = () => true;
  const erreur = await port.soumettre(demande()).then(() => assert.fail(), (e) => e);
  assert.equal(erreur.code, 'HERMES_INDISPONIBLE');
  assert.ok(!`${erreur.stack}${JSON.stringify(erreur)}${erreur.cause}`.includes(cle));
  assert.equal(recues.length, 0);
});

test('le faux Hermès prouve le rattachement et termine après son délai', async () => {
  let maintenant = 0;
  const port = fauxHermes({ delaiMs: 10, clock: () => maintenant });
  assert.equal(port.rattachement_prouve(), true);
  const { run_id } = await port.soumettre(demande());
  assert.deepEqual(await port.suivre(run_id), { etat: 'en_cours' });
  await assert.rejects(port.resultat(run_id), { code: 'HERMES_INDISPONIBLE' });
  maintenant = 10;
  assert.deepEqual(await port.suivre(run_id), { etat: 'terminee' });
  assert.match((await port.resultat(run_id)).texte, /faux Hermès/);
});
