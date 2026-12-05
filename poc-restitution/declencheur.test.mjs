// Transport fixe du déclencheur : faux serveur local, port 0, clé de fixture. Jamais le vrai Hermès.
import assert from 'node:assert/strict';
import { randomBytes, randomUUID } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { URL_RUNS, declencheurReel, fauxHermes, hermesReel } from './hermes.mjs';
import { createDispatcher } from './server.mjs';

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

const reference = {
  projet_id: 'p_test_synthetique_pont', dossier: '/exemple-synthetique/test-pont', profil: 'orchestrator',
};
const filA = { 'openai/session': 'fil-a', 'openai/subject': 'personne' };
const filB = { 'openai/session': 'fil-b', 'openai/subject': 'personne' };
const outilTest = 'hermes_test_declencher';

// Pont en mode réel : port des trois outils fermé, transport du déclencheur branché sur le faux serveur.
async function pontReel(t, { repondre, cheminCle = fichier(cle) } = {}) {
  const serveur = await fauxServeur(t, repondre ?? ((requete, reponse) => reponse.end(requete.method === 'POST'
    ? '{"run_id":"run_1","status":"started"}' : '{"status":"completed","output":"Bonjour."}')));
  const horloge = { maintenant: 0 };
  const traces = [];
  const dispatch = createDispatcher({
    cible: reference, hermes: hermesReel({ cheminCle }),
    declencheur: declencheurReel({ cheminCle, envoyer: serveur.envoyer }),
    clock: () => horloge.maintenant, trace: (e) => traces.push(e),
  });
  const rpc = async (method, params) => (await dispatch({ jsonrpc: '2.0', id: 1, method, params })).result;
  const outil = (name, args, meta = filA, extra = {}) => rpc('tools/call', { name, arguments: args, _meta: meta, ...extra });
  return { ...serveur, horloge, traces, rpc, outil, declencher: (meta, args = {}) => outil(outilTest, args, meta) };
}
const postes = (recues) => recues.filter((r) => r.method === 'POST');

test('déclencheur : annoncé avec une entrée vide et stricte', async (t) => {
  const { rpc } = await pontReel(t);
  const outil = (await rpc('tools/list')).tools.find((o) => o.name === outilTest);
  assert.deepEqual(outil.inputSchema, { type: 'object', properties: {}, required: [], additionalProperties: false });
  assert.equal(outil.outputSchema.additionalProperties, false);
  assert.equal(outil._meta, undefined);
  assert.throws(() => createDispatcher({ cible: reference, hermes: fauxHermes() }), /DECLENCHEUR_ABSENT/);
});

test('déclencheur : un fil, un seul POST, même sous appels simultanés', async (t) => {
  const { declencher, recues, traces } = await pontReel(t);
  const reponses = await Promise.all([declencher(), declencher(), declencher(), declencher()]);
  reponses.push(await declencher(), await declencher(filA, undefined));
  const [premiere] = reponses;
  const vue = premiere.structuredContent;
  assert.match(vue.mission_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  for (const reponse of reponses) assert.equal(reponse.structuredContent.mission_id, vue.mission_id);
  assert.equal(postes(recues).length, 1);
  assert.equal(vue.session_hermes, `poc06-${vue.mission_id}`);
  assert.deepEqual([vue.profil, vue.projet_id, vue.dossier], [reference.profil, reference.projet_id, reference.dossier]);
  assert.deepEqual([vue.etat, vue.restitution, vue.hermes, vue.rattachement_projet],
    ['en_cours', 'consultation', 'reel', 'non_prouve']);
  assert.match(premiere.content[0].text, /Rattachement natif au projet non prouvé/);
  assert.ok(!JSON.stringify([reponses, traces]).includes(cle));
});

test('déclencheur : aucune lecture ni remise sans demande, résultat par consultation', async (t) => {
  const { declencher, outil, recues } = await pontReel(t);
  const { mission_id } = (await declencher()).structuredContent;
  await new Promise((resolve) => setTimeout(resolve, 100));
  assert.deepEqual(recues.map((r) => r.method), ['POST']);
  const etat = await outil('hermes_mission_etat', { mission_id });
  assert.equal(etat.structuredContent.etat, 'terminee');
  assert.equal('resultat' in etat.structuredContent, false);
  const fin = await outil('hermes_mission_resultat', { mission_id });
  assert.equal(fin.structuredContent.resultat, 'Bonjour.');
  assert.equal(fin.structuredContent.restitution, 'consultation');
  assert.equal('rattachement_projet' in fin.structuredContent, false);
  assert.match(fin.content[0].text, /Rattachement natif au projet non prouvé/);
  assert.equal(postes(recues).length, 1);
});

test('déclencheur : seul le fil d\'origine lit la mission', async (t) => {
  const { declencher, outil, recues } = await pontReel(t);
  const { mission_id } = (await declencher(filA)).structuredContent;
  for (const nom of ['hermes_mission_etat', 'hermes_mission_resultat']) {
    for (const meta of [filB, { ...filA, 'openai/subject': 'autre' }]) {
      const etrangere = await outil(nom, { mission_id }, meta);
      assert.equal(etrangere.content[0].text, 'Mission indisponible dans ce fil.');
      assert.deepEqual(etrangere, await outil(nom, { mission_id: randomUUID() }, meta));
    }
  }
  assert.equal(recues.length, 1);
  assert.equal((await outil('mission_test_etat', { missionId: mission_id })).content[0].text,
    'Mission indisponible dans ce fil.');
  const autre = (await declencher(filB)).structuredContent;
  assert.notEqual(autre.mission_id, mission_id);
  assert.equal(postes(recues).length, 2);
});

test('déclencheur : fil incomplet ou argument quelconque, aucune requête', async (t) => {
  const { outil, declencher, recues, adresses } = await pontReel(t);
  for (const meta of [{}, { 'openai/session': 'seule' }, { 'openai/subject': 'seul' }, { ...filA, 'openai/subject': '' }]) {
    assert.equal((await declencher(meta)).structuredContent.code, 'FIL_ABSENT');
  }
  for (const args of [null, [], 'texte', 1, { brief: 'Autre.' }, { cible: reference }, { mission_id: randomUUID() },
    { prompt: { $ne: null } }, { profil: 'verifier' }, JSON.parse('{"__proto__":{"brief":"x"}}'),
    JSON.parse('{"constructor":1}')]) {
    assert.equal((await declencher(filA, args)).structuredContent.code, 'ENTREE_INVALIDE', JSON.stringify(args));
  }
  assert.equal(adresses.length + recues.length, 0);
  assert.equal((await outil('hermes_mission_ouvrir', { cible: reference, brief: 'Dire bonjour.' }))
    .structuredContent.code, 'RATTACHEMENT_NON_PROUVE');
  assert.equal(recues.length, 0);
});

test('déclencheur : rien de l\'appelant n\'entre dans la requête', async (t) => {
  const { outil, recues, adresses } = await pontReel(t);
  const marque = 'HOSTILE-' + randomBytes(6).toString('hex');
  const meta = JSON.parse(JSON.stringify({ 'openai/session': marque, 'openai/subject': marque,
    Authorization: marque, 'Idempotency-Key': marque, brief: marque, cible: { dossier: marque } }));
  const extra = JSON.parse(`{"__proto__":{"x":"${marque}"},"headers":{"Authorization":"${marque}"},`
    + `"cible":"${marque}","session_id":"${marque}","input":"${marque}","url":"http://${marque}"}`);
  const { mission_id } = (await outil(outilTest, {}, meta, extra)).structuredContent;
  assert.deepEqual(adresses, [URL_RUNS]);
  const [recue] = recues;
  assert.ok(recue.corps.equals(Buffer.from(`{"input":"Dire bonjour.","session_id":"poc06-${mission_id}"}`)));
  assert.equal(recue.entetes['idempotency-key'], mission_id);
  assert.equal(recue.autorise, true);
  assert.ok(!JSON.stringify([recue.url, recue.entetes, String(recue.corps)]).includes(marque));
});

test('déclencheur : sans clé, refus sans requête, et le fil garde son essai', async (t) => {
  const cheminCle = join(dossierTemp, randomUUID());
  const { declencher, recues } = await pontReel(t, { cheminCle });
  for (const reponse of await Promise.all([declencher(), declencher()])) {
    assert.equal(reponse.structuredContent.code, 'CLE_INDISPONIBLE');
    assert.ok(!reponse.content[0].text.includes(cheminCle));
  }
  assert.equal(recues.length, 0);
  writeFileSync(cheminCle, cle, { mode: 0o600 });
  assert.equal((await declencher()).structuredContent.etat, 'en_cours');
  assert.equal(recues.length, 1);
});

test('déclencheur : envoi au sort inconnu, jamais renvoyé', async (t) => {
  const { declencher, recues, traces } = await pontReel(t, { repondre: (_, r) => { r.writeHead(500).end(cle); } });
  const premiere = await declencher();
  assert.equal(premiere.structuredContent.etat, 'incertaine');
  assert.equal((await declencher()).structuredContent.mission_id, premiere.structuredContent.mission_id);
  assert.equal(recues.length, 1);
  assert.ok(!JSON.stringify([premiere, traces]).includes(cle));
});

test('déclencheur : après expiration, le même fil ne relance rien', async (t) => {
  const { declencher, outil, horloge, recues } = await pontReel(t);
  const { mission_id } = (await declencher()).structuredContent;
  horloge.maintenant = 60 * 60 * 1000;
  assert.equal((await declencher()).structuredContent.code, 'MISSION_INDISPONIBLE');
  assert.equal((await outil('hermes_mission_resultat', { mission_id })).structuredContent.code, 'MISSION_INDISPONIBLE');
  assert.equal(recues.length, 1);
});

test('déclencheur : nombre total d\'exécutions borné', async (t) => {
  const { declencher, recues } = await pontReel(t);
  for (let i = 0; i < 100; i += 1) await declencher({ ...filA, 'openai/session': `fil-${i}` });
  assert.equal((await declencher()).structuredContent.code, 'CAPACITE_ATTEINTE');
  assert.equal(recues.length, 100);
});

test('déclencheur : un résultat qui contient la clé est refusé sans être recopié', async (t) => {
  for (const output of [cle, `Bearer ${cle}`, `En-tête reçu : Bearer ${cle}.`]) {
    const { declencher, outil, traces } = await pontReel(t, {
      repondre: (requete, r) => r.end(requete.method === 'POST'
        ? '{"run_id":"run_1"}' : JSON.stringify({ status: 'completed', output })),
    });
    const { mission_id } = (await declencher()).structuredContent;
    const reponse = await outil('hermes_mission_resultat', { mission_id });
    assert.ok(!JSON.stringify([reponse, traces]).includes(cle));
    assert.equal(reponse.structuredContent.code, 'HERMES_INDISPONIBLE');
    assert.ok(!JSON.stringify(await outil('hermes_mission_etat', { mission_id })).includes(cle));
  }
});
