// Transport fixe du déclencheur : faux serveur local, port 0, clé de fixture. Jamais le vrai Hermès.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { URL_RUNS, declencheurReel, fauxHermes } from './hermes.mjs';

const dossierTemp = mkdtempSync(join(tmpdir(), 'poc06-'));
after(() => rmSync(dossierTemp, { recursive: true, force: true }));

const cle = randomBytes(24).toString('hex');
function fichier(contenu) {
  const chemin = join(dossierTemp, randomUUID());
  writeFileSync(chemin, contenu, { mode: 0o600 });
  return chemin;
}

// Le faux serveur constate la présence de l'en-tête Authorization sans jamais conserver sa valeur.
async function fauxServeur(t, repondre = (_, reponse) => reponse.end('{"run_id":"run_1","status":"started"}')) {
  const recues = [];
  const serveur = createServer(async (requete, reponse) => {
    const blocs = [];
    for await (const bloc of requete) blocs.push(bloc);
    const { authorization, ...autres } = requete.headers;
    recues.push({
      method: requete.method, url: requete.url, entetes: autres, corps: Buffer.concat(blocs),
      autorise: authorization === `Bearer ${cle}`,
    });
    repondre(requete, reponse);
  });
  await new Promise((resolve) => serveur.listen(0, '127.0.0.1', resolve));
  t.after(() => { serveur.closeAllConnections(); serveur.close(); });
  const base = `http://127.0.0.1:${serveur.address().port}/p/orchestrator/v1/runs`;
  const adresses = [];
  // L'adresse demandée doit commencer par l'adresse figée, sinon rien ne part.
  const envoyer = (adresse, options) => {
    adresses.push(adresse);
    assert.ok(adresse.startsWith(URL_RUNS));
    return fetch(base + adresse.slice(URL_RUNS.length), options);
  };
  return { recues, adresses, envoyer };
}

test('transport : une adresse figée, clé lue dans le fichier, corps exact à l\'octet', async (t) => {
  const { recues, adresses, envoyer } = await fauxServeur(t);
  const port = declencheurReel({ cheminCle: fichier(cle + '\n'), envoyer });
  const id = randomUUID();
  assert.deepEqual(await port.declencher(id), { run_id: 'run_1' });
  assert.deepEqual(adresses, ['http://127.0.0.1:8642/p/orchestrator/v1/runs']);
  const [recue] = recues;
  assert.equal(recue.method, 'POST');
  assert.equal(recue.url, '/p/orchestrator/v1/runs');
  assert.equal(recue.autorise, true);
  assert.equal(recue.entetes['idempotency-key'], id);
  assert.equal(recue.entetes['content-type'], 'application/json');
  assert.ok(recue.corps.equals(Buffer.from(`{"input":"Dire bonjour.","session_id":"poc06-${id}"}`)));
});

test('transport : clé absente, vide ou mal formée, refus sans requête', async (t) => {
  const { recues, adresses, envoyer } = await fauxServeur(t);
  const dossier = join(dossierTemp, 'dossier');
  mkdirSync(dossier);
  for (const cheminCle of [join(dossierTemp, 'absente'), dossier, fichier(''), fichier('  \n'),
    fichier(`${cle} ${cle}`), fichier(`${cle}\nsuite`), fichier(`${cle}é`)]) {
    const port = declencheurReel({ cheminCle, envoyer });
    for (const appel of [port.declencher(randomUUID()), port.suivre('run_1'), port.resultat('run_1')]) {
      const erreur = await appel.then(() => assert.fail(), (e) => e);
      assert.equal(erreur.code, 'CLE_INDISPONIBLE');
      assert.ok(!`${erreur.stack}${erreur.cause}`.includes(cle));
    }
  }
  assert.equal(adresses.length + recues.length, 0);
});

test('transport : redirection, délai, taille et identifiant d\'exécution bornés', async (t) => {
  const cas = {
    redirection: (_, r) => { r.writeHead(307, { Location: '/ailleurs' }).end(); },
    silence: () => {},
    enorme: (_, r) => r.end(JSON.stringify({ run_id: 'run_1', bourrage: 'x'.repeat(70 * 1024) })),
    refus: (_, r) => { r.writeHead(401).end(cle); },
    illisible: (_, r) => r.end('pas du json'),
    sansIdentifiant: (_, r) => r.end('{}'),
    identifiantHostile: (_, r) => r.end('{"run_id":".."}'),
  };
  for (const [nom, repondre] of Object.entries(cas)) {
    const { recues, envoyer } = await fauxServeur(t, repondre);
    const port = declencheurReel({ cheminCle: fichier(cle), envoyer, delaiMs: 300 });
    const erreur = await port.declencher(randomUUID()).then(() => assert.fail(nom), (e) => e);
    assert.equal(erreur.code, 'HERMES_INDISPONIBLE', nom);
    assert.ok(!`${erreur.stack}${erreur.cause}`.includes(cle), nom);
    assert.equal(recues.length, 1, nom);
  }
});

test('transport : lectures sous la même adresse, identifiant hostile jamais demandé', async (t) => {
  const { recues, adresses, envoyer } = await fauxServeur(t,
    (_, r) => r.end('{"status":"completed","output":"Bonjour."}'));
  const port = declencheurReel({ cheminCle: fichier(cle), envoyer });
  assert.deepEqual(await port.suivre('run_1'), { etat: 'terminee' });
  assert.deepEqual(await port.resultat('run_1'), { texte: 'Bonjour.' });
  assert.deepEqual(adresses, [`${URL_RUNS}/run_1`, `${URL_RUNS}/run_1`]);
  assert.deepEqual(recues.map((r) => [r.method, r.autorise, r.corps.length]), [['GET', true, 0], ['GET', true, 0]]);
});

test('faux déclencheur : session dérivée, aucun brief gardé', async () => {
  const port = fauxHermes();
  const id = randomUUID();
  const { run_id } = await port.declencher(id);
  assert.equal(port.executions.get(run_id).session, `poc06-${id}`);
  assert.deepEqual(await port.suivre(run_id), { etat: 'terminee' });
});
