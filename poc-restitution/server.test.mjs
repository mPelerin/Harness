import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, test } from 'node:test';
import { fauxHermes, hermesReel } from './hermes.mjs';
import { chargerCible, createDispatcher } from './server.mjs';

const dossierTemp = mkdtempSync(join(tmpdir(), 'poc06-'));
after(() => rmSync(dossierTemp, { recursive: true, force: true }));

function fichier(contenu) {
  const chemin = join(dossierTemp, randomUUID());
  writeFileSync(chemin, contenu);
  return chemin;
}

const fichierCible = fichier(JSON.stringify({
  profil_hermes: 'orchestrator',
  projet_hermes: { id: 'p_test_synthetique_pont', slug: 'essai', dossier: '/srv/essai/espace' },
}));
const cible = chargerCible(fichierCible);
const brief = 'Dire bonjour.';
const reference = {
  projet_id: 'p_test_synthetique_pont', dossier: '/exemple-synthetique/test-pont', profil: 'orchestrator',
};
const filA = { 'openai/session': 'fil-a', 'openai/subject': 'personne' };
const filB = { 'openai/session': 'fil-b', 'openai/subject': 'personne' };

function pont({ hermes = fauxHermes(), ...options } = {}) {
  const traces = [];
  const dispatch = createDispatcher({ cible, hermes, declencheur: hermes, trace: (e) => traces.push(e), ...options });
  const outil = async (name, args, meta = filA) => (await dispatch({
    jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args, _meta: meta },
  })).result;
  return { dispatch, hermes, traces, outil, ouvrir: (args, meta) => outil('hermes_mission_ouvrir', args, meta) };
}

async function outilsHermes(dispatch) {
  const { result } = await dispatch({ jsonrpc: '2.0', id: 2, method: 'tools/list' });
  return result.tools.filter((t) => t.name.startsWith('hermes_'));
}

function refus(reponse, code) {
  assert.equal(reponse.isError, true);
  assert.equal(reponse.structuredContent.code, code);
}

test('la cible se charge par chemin explicite, jamais par défaut', () => {
  assert.deepEqual(cible, { projet_id: 'p_test_synthetique_pont', dossier: '/srv/essai/espace', profil: 'orchestrator' });
  assert.throws(() => chargerCible(), /CIBLE_ABSENTE/);
  assert.throws(() => chargerCible(fichier('{"profil_hermes":"orchestrator"}')), /CIBLE_INCOMPLETE/);
  assert.throws(() => createDispatcher({ hermes: fauxHermes() }), /CIBLE_ABSENTE/);
  assert.throws(() => createDispatcher({ cible }), /HERMES_ABSENT/);
});

test('un mauvais fichier passé comme cible ne ressort pas dans l\'erreur', () => {
  const secret = randomUUID().replaceAll('-', '');
  assert.throws(() => chargerCible(fichier(secret)), (erreur) => {
    assert.match(erreur.message, /CIBLE_ILLISIBLE/);
    return !`${erreur.stack}${erreur.cause}`.includes(secret.slice(0, 6));
  });
});

test('outils Hermès, tous bornés par un schéma strict', async () => {
  const { dispatch } = pont();
  const outils = await outilsHermes(dispatch);
  assert.deepEqual(outils.map((t) => t.name),
    ['hermes_mission_ouvrir', 'hermes_mission_etat', 'hermes_mission_resultat', 'hermes_test_declencher']);
  for (const { inputSchema, outputSchema } of outils) {
    assert.equal(inputSchema.additionalProperties, false);
    assert.equal(outputSchema.additionalProperties, false);
  }
  assert.equal(outils[0].inputSchema.properties.cible.additionalProperties, false);
});

test('cible exacte acceptée : trajet complet avec le faux Hermès', async () => {
  const { ouvrir, outil, hermes, traces } = pont();
  const { structuredContent: vue } = await ouvrir({ cible, brief });
  assert.match(vue.mission_id, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.equal(vue.session_hermes, `poc06-${vue.mission_id}`);
  assert.equal(vue.projet_id, 'p_test_synthetique_pont');
  assert.equal(vue.dossier, '/srv/essai/espace');
  assert.equal(vue.restitution, 'consultation');
  assert.equal(vue.hermes, 'faux');
  assert.equal(hermes.executions.size, 1);
  const [envoi] = hermes.executions.values();
  assert.equal(envoi.session, vue.session_hermes);
  assert.deepEqual(envoi.cible, cible);
  const args = { mission_id: vue.mission_id };
  assert.equal((await outil('hermes_mission_etat', args)).structuredContent.etat, 'terminee');
  const { structuredContent: fin } = await outil('hermes_mission_resultat', args);
  assert.match(fin.resultat, /faux Hermès/);
  assert.equal(fin.restitution, 'consultation');
  const ouverte = traces.find((t) => t.evenement === 'mission_ouverte');
  assert.equal(ouverte.mission_id, vue.mission_id);
  assert.equal(ouverte.session_hermes, vue.session_hermes);
  assert.equal(ouverte.projet_id, 'p_test_synthetique_pont');
  assert.equal(ouverte.dossier, '/srv/essai/espace');
});

test('résultat absent tant que la mission est en cours', async () => {
  const { ouvrir, outil } = pont({ hermes: fauxHermes({ delaiMs: 60_000 }) });
  const { mission_id } = (await ouvrir({ cible, brief })).structuredContent;
  const { structuredContent } = await outil('hermes_mission_resultat', { mission_id });
  assert.equal(structuredContent.etat, 'en_cours');
  assert.equal('resultat' in structuredContent, false);
});

test('cible différente refusée, champ par champ, sans action', async () => {
  const { ouvrir, hermes } = pont();
  for (const autre of [{ projet_id: 'p_autre' }, { dossier: cible.dossier + '/' }, { profil: 'verifier' }]) {
    refus(await ouvrir({ cible: { ...cible, ...autre }, brief }), 'CIBLE_DIFFERENTE');
  }
  assert.equal(hermes.executions.size, 0);
});

test('cible absente ou implicite refusée, sans action', async () => {
  const { ouvrir, hermes } = pont();
  refus(await ouvrir({ brief }), 'CIBLE_ABSENTE');
  refus(await ouvrir({ cible: null, brief }), 'CIBLE_ABSENTE');
  for (const implicite of [{}, 'p_test_synthetique_pont', { projet_id: cible.projet_id },
    { ...cible, dossier: '' }, { projet_id: cible.projet_id, dossier: cible.dossier }]) {
    refus(await ouvrir({ cible: implicite, brief }), 'CIBLE_IMPLICITE');
  }
  assert.equal(hermes.executions.size, 0);
});

test('entrée mal formée refusée, sans action', async () => {
  const { ouvrir, outil, hermes } = pont();
  for (const args of [
    { cible }, { cible, brief: '' }, { cible, brief: '   ' }, { cible, brief: 12 },
    { cible, brief: 'a'.repeat(501) }, { cible, brief, extra: 1 },
    { cible: { ...cible, extra: 1 }, brief }, { cible, brief, mission_id: 'pas-un-uuid' },
    { cible, brief, mission_id: null },
  ]) refus(await ouvrir(args), 'ENTREE_INVALIDE');
  refus(await ouvrir(undefined), 'CIBLE_ABSENTE');
  for (const args of [undefined, null, [], {}, { mission_id: 1 }, { mission_id: randomUUID(), extra: 1 }]) {
    refus(await outil('hermes_mission_etat', args), 'ENTREE_INVALIDE');
    refus(await outil('hermes_mission_resultat', args), 'ENTREE_INVALIDE');
  }
  refus(await outil('inconnu', {}), 'OUTIL_INCONNU');
  for (const meta of [undefined, {}, { 'openai/session': '' }, { 'openai/session': 'x'.repeat(1025) }]) {
    refus(await outil('hermes_mission_ouvrir', { cible, brief }, meta ?? null), 'FIL_ABSENT');
  }
  assert.equal(hermes.executions.size, 0);
});

test('fil sans session et sujet non vides : même refus aux trois outils, aucune exécution', async () => {
  const { outil, hermes, traces } = pont();
  const reponses = [];
  for (const meta of [{ 'openai/session': 'fil-a' }, { 'openai/subject': 'personne' },
    { ...filA, 'openai/subject': '' }, { ...filA, 'openai/subject': 12 },
    { ...filA, 'openai/subject': 'x'.repeat(1025) }]) {
    const mission_id = randomUUID();
    reponses.push(await outil('hermes_mission_ouvrir', { cible, brief }, meta),
      await outil('hermes_mission_etat', { mission_id }, meta),
      await outil('hermes_mission_resultat', { mission_id }, meta));
  }
  for (const reponse of reponses) {
    refus(reponse, 'FIL_ABSENT');
    assert.deepEqual(reponse, reponses[0]);
  }
  assert.doesNotMatch(reponses[0].content[0].text, /session|subject|sujet/i);
  assert.equal(hermes.executions.size, 0);
  assert.equal(traces.some((t) => t.evenement === 'mission_ouverte'), false);
});

test('la limite du brief compte les caractères, un emoji vaut un', async () => {
  const { ouvrir, hermes } = pont();
  assert.equal((await ouvrir({ cible, brief: '\u{1F600}'.repeat(500) })).isError, undefined);
  refus(await ouvrir({ cible, brief: '\u{1F600}'.repeat(501) }), 'ENTREE_INVALIDE');
  assert.equal(hermes.executions.size, 1);
});

test('implémentation réelle : refus faute de preuve, zéro requête réseau', async (t) => {
  let requetes = 0;
  const serveur = createServer((_, reponse) => { requetes += 1; reponse.end('{}'); });
  await new Promise((resolve) => serveur.listen(0, '127.0.0.1', resolve));
  t.after(() => serveur.close());
  const url = `http://127.0.0.1:${serveur.address().port}/p/orchestrator/v1/runs`;
  const { ouvrir, outil } = pont({ cible: reference, hermes: hermesReel({ cheminCle: fichier('inutile'), url }) });
  refus(await ouvrir({ cible: reference, brief }), 'RATTACHEMENT_NON_PROUVE');
  const mission_id = randomUUID();
  refus(await ouvrir({ cible: reference, brief, mission_id }), 'RATTACHEMENT_NON_PROUVE');
  refus(await outil('hermes_mission_etat', { mission_id }), 'MISSION_INDISPONIBLE');
  assert.equal(requetes, 0);
});

test('mode réel : seule la cible de référence est admise, une autre n\'atteint jamais le port', async () => {
  let appels = 0;
  const compter = () => { appels += 1; return false; };
  const hermes = { mode: 'reel', rattachement_prouve: compter, soumettre: compter, suivre: compter, resultat: compter };
  for (const autre of [{ projet_id: 'p_essai' }, { dossier: '/srv/essai/espace' }, { profil: 'verifier' }]) {
    assert.throws(() => createDispatcher({ cible: { ...reference, ...autre }, hermes }), /CIBLE_NON_CONFORME/);
  }
  const { ouvrir } = pont({ cible: reference, hermes });
  refus(await ouvrir({ cible: { ...reference, projet_id: 'p_essai' }, brief }), 'CIBLE_DIFFERENTE');
  assert.equal(appels, 0);
});

test('une preuve autre que le booléen vrai reste un refus', async () => {
  for (const preuve of [undefined, 'oui', 1]) {
    const hermes = { ...fauxHermes(), rattachement_prouve: () => preuve };
    refus(await pont({ hermes }).ouvrir({ cible, brief }), 'RATTACHEMENT_NON_PROUVE');
    assert.equal(hermes.executions.size, 0);
  }
});

test('un autre fil ne distingue pas une mission étrangère d\'une mission inexistante', async () => {
  const { ouvrir, outil, hermes } = pont();
  const { mission_id } = (await ouvrir({ cible, brief })).structuredContent;
  const inconnue = randomUUID();
  const autreSujet = { ...filA, 'openai/subject': 'quelqu-un-d-autre' };
  for (const meta of [filB, autreSujet]) {
    for (const nom of ['hermes_mission_etat', 'hermes_mission_resultat']) {
      const etrangere = await outil(nom, { mission_id }, meta);
      assert.equal(etrangere.content[0].text, 'Mission indisponible dans ce fil.');
      assert.deepEqual(etrangere, await outil(nom, { mission_id: inconnue }, meta));
    }
    assert.deepEqual(await ouvrir({ cible, brief, mission_id }, meta),
      await ouvrir({ cible, brief, mission_id: inconnue }, meta));
  }
  assert.equal(hermes.executions.size, 1);
  const { structuredContent } = await ouvrir({ cible, brief }, filB);
  assert.notEqual(structuredContent.mission_id, mission_id);
});

test('idempotence : une seule exécution, autre brief refusé', async () => {
  const { ouvrir, hermes } = pont();
  const [un, deux] = await Promise.all([ouvrir({ cible, brief }), ouvrir({ cible, brief })]);
  const { mission_id } = un.structuredContent;
  assert.equal(deux.structuredContent.mission_id, mission_id);
  assert.equal((await ouvrir({ cible, brief, mission_id })).structuredContent.mission_id, mission_id);
  refus(await ouvrir({ cible, brief: 'Autre demande.', mission_id }), 'BRIEF_DIFFERENT');
  assert.equal(hermes.executions.size, 1);
});

test('mission expirée : indisponible, et son identifiant ne relance rien', async () => {
  let maintenant = 0;
  const { ouvrir, outil, hermes } = pont({ clock: () => maintenant });
  const { mission_id, expire_a } = (await ouvrir({ cible, brief })).structuredContent;
  assert.equal(expire_a, new Date(60 * 60 * 1000).toISOString());
  maintenant = 60 * 60 * 1000;
  refus(await outil('hermes_mission_etat', { mission_id }), 'MISSION_INDISPONIBLE');
  refus(await outil('hermes_mission_resultat', { mission_id }), 'MISSION_INDISPONIBLE');
  refus(await ouvrir({ cible, brief, mission_id }), 'MISSION_INDISPONIBLE');
  assert.equal(hermes.executions.size, 1);
});

test('le faux Hermès ne garde aucune copie du brief après expiration', async () => {
  let maintenant = 0;
  const { ouvrir, outil, hermes } = pont({ clock: () => maintenant });
  const { mission_id } = (await ouvrir({ cible, brief })).structuredContent;
  maintenant = 60 * 60 * 1000;
  refus(await outil('hermes_mission_etat', { mission_id }), 'MISSION_INDISPONIBLE');
  assert.ok(!JSON.stringify([...hermes.executions.values()]).includes(brief));
});

test('envoi au sort inconnu : état incertain, jamais de second envoi', async () => {
  let envois = 0;
  const hermes = { ...fauxHermes(), soumettre: async () => { envois += 1; throw new Error('coupure'); } };
  const { ouvrir, outil } = pont({ hermes });
  const { structuredContent: vue } = await ouvrir({ cible, brief });
  assert.equal(vue.etat, 'incertaine');
  await ouvrir({ cible, brief });
  assert.equal(envois, 1);
  const args = { mission_id: vue.mission_id };
  assert.equal((await outil('hermes_mission_resultat', args)).structuredContent.etat, 'incertaine');
});

test('lecture Hermès en échec : code stable, mission conservée', async () => {
  const hermes = { ...fauxHermes(), suivre: async () => { throw new Error('coupure'); } };
  const { ouvrir, outil } = pont({ hermes });
  const { mission_id } = (await ouvrir({ cible, brief })).structuredContent;
  refus(await outil('hermes_mission_etat', { mission_id }), 'HERMES_INDISPONIBLE');
  assert.equal((await ouvrir({ cible, brief, mission_id })).structuredContent.mission_id, mission_id);
});

test('capacité bornée', async () => {
  const { ouvrir, hermes } = pont();
  for (let i = 0; i < 100; i += 1) await ouvrir({ cible, brief: `Essai ${i}` });
  refus(await ouvrir({ cible, brief }), 'CAPACITE_ATTEINTE');
  assert.equal(hermes.executions.size, 100);
});

test('rien n\'annonce une publication automatique', async () => {
  const { dispatch, ouvrir } = pont();
  const expose = JSON.stringify([
    await dispatch({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }),
    await outilsHermes(dispatch),
    await ouvrir({ cible, brief }),
  ]);
  assert.doesNotMatch(expose, /automati|notification|publi|ui:\/\/|outputTemplate/i);
});
