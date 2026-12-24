// Every sentence of the page, [English, French].
const T = {
  all: ["All tasks", "Toutes les tâches"], older: ["Older tasks", "Tâches plus anciennes"],
  tasks: ["Tasks", "Tâches"], show: ["Show", "Afficher"], none: ["No task here", "Aucune tâche ici"],
  wire: ["Wire a task", "Câbler une tâche"], other: ["Français", "English"],
  otherLabel: ["Afficher en français", "Switch to English"],
  model: ["Model", "Modèle"], closed: ["closed", "fermé"], open: ["open", "ouvert"], idle: ["not reached", "non atteint"],
  wait: ["waiting", "en attente"], syntax: ["Syntax", "Syntaxe"], allowed: ["Allowed code", "Code permis"],
  run: ["Execution", "Exécution"], circuit: ["Verification circuit", "Circuit de vérification"],
  accepted: ["Accepted", "Accepté"], cut: ["Cut", "Coupé"], running: ["Running", "En cours"],
  attempts: ["Attempts", "Essais"], time: ["Time", "Temps"], budget: ["Budget", "Budget"], attempt: ["Attempt", "Essai"],
  replay: ["Replay", "Rejouer"], stop: ["Stop", "Arrêt"], stopping: ["Stopping…", "Arrêt demandé…"],
  redo: ["Edit and run again", "Modifier et relancer"], compare: ["Compare attempts", "Comparer les essais"],
  back: ["Back to the circuit", "Retour au circuit"], download: ["Download", "Télécharger"],
  codeOf: ["Code of attempt {0}", "Code de l'essai {0}"], first: ["first answer of the model", "première réponse du modèle"],
  changed1: ["1 line changed", "1 ligne changée"], changed: ["{0} lines changed", "{0} lignes changées"],
  removedOnly: ["lines removed only", "seulement des lignes retirées"],
  same: ["Same code as attempt {0}: no contact could move.", "Code identique à l'essai {0} : aucun contact ne pouvait bouger."],
  noCode: ["The model did not return usable code.", "Le modèle n'a pas renvoyé de code utilisable."],
  writing: ["The model is working on attempt {0}.", "Le modèle travaille sur l'essai {0}."],
  writingMore: ["The contacts will move as soon as its code has been judged.", "Les contacts bougeront dès que son code aura été jugé."],
  queued: ["Waiting for a free worker.", "En attente d'une place libre."],
  got: ["Got", "Obtenu"], expected: ["Expected", "Attendu"], error: ["Error", "Erreur"],
  noError: ["no error", "aucune erreur"], theTest: ["The test", "Le test"], fullMessage: ["Full message", "Message complet"],
  passes: ["This test passes.", "Ce test réussit."], notReached: ["This check did not run: the circuit was cut before it.", "Ce contrôle n'a pas été fait : le circuit a été coupé avant."],
  syntaxOk: ["Python can read this code.", "Python peut lire ce code."],
  allowedOk: ["No prohibited import or call. The code may run in the container.", "Aucun import ni appel interdit. Le code peut tourner dans le conteneur."],
  allowedBad: ["This code was refused and never ran.", "Ce code a été refusé et n'a jamais été exécuté."],
  runOk: ["The code ran in its isolated container for {0} s.", "Le code a tourné {0} s dans son conteneur isolé."],
  end: ["End:", "Fin :"], notProof: ["Your tests pass. That is evidence, not proof that the code is right.", "Vos tests passent. C'est un indice, pas une preuve que le code est juste."],
  need: ["What the code must do", "Ce que le code doit faire"], tests: ["Acceptance tests (pytest)", "Tests d'acceptation (pytest)"],
  testsHint: ["Import from solution. Each test you write adds a contact to the circuit.", "Importez depuis solution. Chaque test que vous écrivez ajoute un contact au circuit."],
  maxAttempts: ["Attempts (1 to 10)", "Essais (1 à 10)"], maxTime: ["Time (s)", "Temps (s)"], maxCost: ["Budget (USD)", "Budget (USD)"],
  modelKey: ["Provider (empty: default)", "Fournisseur (vide : par défaut)"], requirements: ["Requirements, one per line", "Exigences, une par ligne"],
  go: ["Power on", "Mettre sous tension"], needTests: ["Write at least one test function, for example def test_add().", "Écrivez au moins une fonction de test, par exemple def test_add()."],
  needShort: ["Describe the task in at least 10 characters.", "Décrivez la tâche en 10 caractères au moins."],
  spread: ["Spread the sheets", "Écarter les feuilles"], sheets: ["Sheets on the table (3 at most)", "Feuilles sur la table (3 au plus)"],
  allBlack: ["All black: the model returned the same code.", "Tout est noir : le modèle a rendu le même code."],
  colours: ["Black: the code that was kept. In colour: what changed.", "Noir : le code gardé. En couleur : ce qui change."],
  oneSheet: ["Put a second sheet on the table to compare.", "Posez une deuxième feuille pour comparer."],
  perAttempt: ["Contacts closed by attempt", "Contacts fermés par essai"],
  down: ["The API does not answer. This page will try again.", "L'API ne répond pas. La page va réessayer."],
  noSandbox: ["The sandbox is not available, so no code can be judged: {0}", "Le bac à sable n'est pas disponible, aucun code ne peut être jugé : {0}"],
  limit: ["Too many requests. This page will try again in {0} s.", "Trop de demandes. La page réessaiera dans {0} s."],
  gone: ["This task no longer exists.", "Cette tâche n'existe plus."],
  token: ["Access token", "Jeton d'accès"], tokenWhy: ["This server asks for the value of SAFELOOP_API_TOKEN. It is kept until you close this tab.", "Ce serveur demande la valeur de SAFELOOP_API_TOKEN. Elle est gardée jusqu'à la fermeture de cet onglet."],
  tokenBad: ["This token was refused.", "Ce jeton a été refusé."], enter: ["Continue", "Continuer"],
  PENDING: ["Waiting", "En attente"], RUNNING: ["Running", "En cours"], SUCCESS: ["Accepted", "Acceptées"],
  FAILED_VERIFICATION: ["Tests failed", "Tests ratés"], BUDGET_EXHAUSTED: ["Budget used up", "Budget épuisé"],
  DEADLINE_EXCEEDED: ["Out of time", "Temps écoulé"], BLOCKED_BY_POLICY: ["Prohibited code", "Code interdit"],
  PROVIDER_ERROR: ["Model error", "Erreur du modèle"], SANDBOX_ERROR: ["Sandbox error", "Erreur du bac à sable"], CANCELLED: ["Stopped", "Arrêtées"],
  ACCEPTANCE_CRITERIA_MET: ["every contact is closed.", "tous les contacts sont fermés."], MAX_ATTEMPTS_REACHED: ["all attempts are used.", "tous les essais sont utilisés."],
  COST_LIMIT: ["the budget does not allow another attempt.", "le budget ne permet pas un autre essai."], DEADLINE: ["the time is used up.", "le temps est écoulé."],
  STAGNATION: ["the model returned code it had already tried.", "le modèle a rendu un code déjà essayé."], POLICY_VIOLATION: ["the last code was still prohibited.", "le dernier code était encore interdit."],
  NON_REPAIRABLE_FAILURE: ["this failure cannot be repaired.", "cet échec ne peut pas être réparé."], PROVIDER_FAILURE: ["the model did not answer.", "le modèle n'a pas répondu."],
  SANDBOX_UNAVAILABLE: ["the sandbox is not available.", "le bac à sable n'est pas disponible."], USER_CANCELLED: ["you stopped it.", "vous l'avez arrêtée."],
};
let lang = 0;
try { lang = +(localStorage.getItem("safeloop-lang") ?? (navigator.language.startsWith("fr") ? 1 : 0)); } catch { /* storage refused */ }
document.documentElement.lang = lang ? "fr" : "en";
export function switchLanguage() {
  lang = 1 - lang;
  document.documentElement.lang = lang ? "fr" : "en";
  try { localStorage.setItem("safeloop-lang", lang); } catch { /* storage refused */ }
}
export const t = (key, ...values) => (T[key]?.[lang] ?? key).replace(/\{(\d)\}/g, (_, i) => values[i]);
export const number = (x, digits = 0) => x.toLocaleString(lang ? "fr" : "en", { maximumFractionDigits: digits });

// Text coming from the model or the API only ever goes through these two: it is never parsed as HTML.
function fill(node, attributes, children) {
  for (const [k, v] of Object.entries(attributes ?? {})) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k.startsWith("aria-") && typeof v === "boolean") node.setAttribute(k, String(v));
    else if (v === true) node.setAttribute(k, "");
    else if (v !== false && v != null) node.setAttribute(k, v);
  }
  node.append(...children.flat(9).filter((c) => c != null && c !== false));
  return node;
}
export const h = (tag, attributes, ...children) => fill(document.createElement(tag), attributes, children);
export const g = (tag, attributes, ...children) => fill(document.createElementNS("http://www.w3.org/2000/svg", tag), attributes, children);

export function lines(a, b) { // longest common subsequence: [[i, j]...], null where a line has no partner
  const m = Array.from({ length: a.length + 1 }, () => new Uint32Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--)
    m[i][j] = a[i] === b[j] ? m[i + 1][j + 1] + 1 : Math.max(m[i + 1][j], m[i][j + 1]);
  const out = [];
  for (let i = 0, j = 0; i < a.length || j < b.length;) {
    if (i < a.length && j < b.length && a[i] === b[j]) out.push([i++, j++]);
    else if (j >= b.length || (i < a.length && m[i + 1][j] >= m[i][j + 1])) out.push([i++, null]);
    else out.push([null, j++]);
  }
  return out;
}
