const byId = (id) => document.getElementById(id);
const number = (value) => String(value).padStart(2, '0');
const serverName = (id) => `srv-${String(id).padStart(3, '0')}`;
const scores = (score) => score.toFixed(3);
const actionLabels = { row: 'Row retired', column: 'Pages offlined', bank: 'Bank isolated' };
const statuses = { healthy: 'Healthy', watch: 'Watch', alert: 'Alert', action: 'Action taken', crashed: 'Crashed' };
const surprise = ['bank', 'row', 'column', 'miss', 'false-alarm'];
const targets = byId('server');
const eventLog = byId('event-log');
const speedButtons = document.querySelectorAll('[data-speed]');
const fleet = [];
let selected = 47;
let hour = 0;
let speed = 5000;
let timer;
let pending;
let totals;

function buildRacks() {
  for (let rack = 1; rack <= 10; rack++) {
    const group = document.createElement('section');
    group.className = 'rack';
    const heading = document.createElement('h3');
    heading.textContent = `Rack ${rack}`;
    group.append(heading);
    for (let slot = 1; slot <= 10; slot++) {
      const id = (rack - 1) * 10 + slot;
      const button = document.createElement('button');
      button.type = 'button';
      const label = document.createElement('strong');
      label.textContent = serverName(id).slice(4);
      const reading = document.createElement('span');
      button.append(label, reading);
      button.addEventListener('click', () => selectServer(id));
      group.append(button);
      targets.add(new Option(serverName(id), id));
      fleet.push({ id, button, reading });
    }
    byId('racks').append(group);
  }
}

function selectServer(id) {
  selected = id;
  targets.value = id;
  render();
}

function reset() {
  pending?.abort();
  pending = null;
  hour = 0;
  totals = { injected: 0, caught: 0, missed: 0, falseAlarms: 0, avoided: 0, leadHours: 0 };
  for (const server of fleet) {
    server.run = null;
    server.status = 'healthy';
    server.score = null;
  }
  eventLog.replaceChildren();
  byId('empty-log').hidden = false;
  feedback('');
  selectServer(47);
  renderApprovals();
  schedule();
}

function feedback(message) {
  const node = byId('feedback');
  node.textContent = message;
  node.hidden = !message;
}

function announce(server, message, tone) {
  const entry = document.createElement('li');
  const time = document.createElement('time');
  time.textContent = `h${number(hour)}`;
  const content = document.createElement('span');
  if (tone) content.className = tone;
  content.textContent = `${serverName(server.id)} · ${message}`;
  entry.append(time, content);
  eventLog.prepend(entry);
  if (eventLog.children.length > 80) eventLog.lastElementChild.remove();
  byId('empty-log').hidden = true;
}

function active() {
  return fleet.filter(({ run }) => run && !run.finished);
}

function render() {
  const activeCount = active().length;
  byId('hour').textContent = number(hour);
  byId('injected').textContent = totals.injected;
  byId('active-count').textContent = `${activeCount} in progress`;
  byId('caught').textContent = totals.caught;
  byId('lead-time').textContent = totals.caught
    ? `${(totals.leadHours / totals.caught).toFixed(1)}h average warning`
    : 'No completed warnings';
  byId('missed').textContent = totals.missed;
  byId('false-alarms').textContent = totals.falseAlarms;
  byId('avoided').textContent = totals.avoided ? `$${(totals.avoided * 65).toLocaleString()}K` : '$0';

  for (const server of fleet) {
    const { button, id, reading, score, status } = server;
    button.className = status;
    button.setAttribute('aria-pressed', id === selected);
    const value = { action: 'MITIGATED', crashed: 'CRASHED', alert: 'ALERT' }[status];
    reading.textContent = value ?? (score === null ? '—' : scores(score));
    button.setAttribute('aria-label', `${serverName(id)}, ${statuses[status]}${score === null ? '' : `, score ${scores(score)}`}`);
  }

  const server = fleet[selected - 1];
  const detail = server.score === null
    ? (server.run ? 'Waiting for the first replay score' : 'No replay score yet')
    : `${server.run.level} score ${scores(server.score)} · threshold ${scores(server.run.threshold)}`;
  byId('inspection').textContent = `${serverName(selected)} · ${statuses[server.status]} · ${detail}`;
  byId('step').disabled = !activeCount || Boolean(pending);
  const used = (server.run && !server.run.finished) || server.status === 'crashed';
  byId('inject').disabled = Boolean(used);
  byId('inject').textContent = server.status === 'crashed' ? 'Server crashed' : used ? 'Replay in progress' : 'Inject failure';
}

function renderApprovals() {
  const waiting = fleet.filter(({ run }) => run?.decision === 'pending');
  byId('approvals').hidden = !waiting.length;
  byId('approval-count').textContent = waiting.length;
  const list = byId('approval-list');
  const existing = new Set(waiting.map((server) => String(server.id)));
  for (const card of list.children) {
    if (!existing.has(card.dataset.server)) card.hidden = true;
  }
  for (const card of list.querySelectorAll('[hidden]')) card.remove();
  for (const server of waiting) {
    if (list.querySelector(`[data-server="${server.id}"]`)) continue;
    const card = document.createElement('div');
    card.className = 'approval';
    card.dataset.server = server.id;
    const detail = document.createElement('p');
    detail.textContent = `${serverName(server.id)} · Bank alert at ${scores(server.score)}`;
    const actions = document.createElement('div');
    actions.className = 'approval-actions';
    for (const [decision, label] of [['approved', 'Approve isolation'], ['rejected', 'Keep in service']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary';
      button.textContent = label;
      button.addEventListener('click', () => decide(server, decision));
      actions.append(button);
    }
    card.append(detail, actions);
    list.append(card);
  }
}

function decide(server, decision) {
  const { run } = server;
  if (run.decision !== 'pending') return;
  run.decision = decision;
  if (decision === 'approved') {
    server.status = 'action';
    announce(server, 'Operator approved bank isolation', 'good');
  } else {
    announce(server, 'Operator kept the bank in service', 'warning');
  }
  renderApprovals();
  render();
}

function applyReading(server, reading) {
  const { run } = server;
  const { level, score, threshold, finished, failure } = reading;
  server.score = score;
  Object.assign(run, { level, threshold, finished });
  run.nextHour++;
  if (!run.alertHour && score >= threshold && !failure) {
    run.alertHour = hour;
    if (level === 'bank') {
      server.status = 'alert';
      run.decision = 'pending';
      announce(server, 'Bank alert · awaiting operator approval', 'warning');
    } else {
      server.status = 'action';
      run.decision = 'approved';
      announce(server, `${actionLabels[level]} automatically`, 'good');
    }
  } else if (!run.alertHour) {
    const status = score >= 0.60 ? 'watch' : 'healthy';
    if (status === 'watch' && server.status !== 'watch') announce(server, `Rising ${level} risk`, 'warning');
    server.status = status;
  }

  if (failure) {
    if (run.alertHour) {
      const lead = hour - run.alertHour;
      totals.caught++;
      totals.leadHours += lead;
      if (run.decision === 'approved') {
        totals.avoided++;
        announce(server, `Caught ${lead}h early · simulated crash avoided`, 'good');
      } else {
        announce(server, `Caught ${lead}h early · server crashed without isolation`, 'bad');
      }
    } else {
      totals.missed++;
      announce(server, 'Missed · server crashed without an earlier warning', 'bad');
    }
    if (run.decision !== 'approved') server.status = 'crashed';
    if (run.decision === 'pending') run.decision = 'expired';
  } else if (finished && run.alertHour) {
    totals.falseAlarms++;
    announce(server, 'False alarm · no failure followed', 'warning');
  }
}

function schedule() {
  clearTimeout(timer);
  if (speed && !pending && active().length) timer = setTimeout(advance, speed);
}

async function advance() {
  clearTimeout(timer);
  const runs = active();
  if (pending || !runs.length) return;
  const request = new AbortController();
  pending = request;
  render();
  try {
    const snapshots = runs.map(({ run }) => ({ scenario: run.scenario, hour: run.nextHour }));
    const response = await fetch('/api/score', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ snapshots }),
      signal: request.signal,
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { readings } = await response.json();
    if (pending !== request) return;
    if (!Array.isArray(readings) || readings.length !== runs.length) throw new Error('Incomplete scoring response');
    hour++;
    feedback('');
    runs.forEach((server, index) => applyReading(server, readings[index]));
    renderApprovals();
  } catch {
    if (pending === request) {
      feedback('Scoring request failed. Resume playback or step to retry this hour.');
      setSpeed(0);
    }
  } finally {
    if (pending === request) {
      pending = null;
      render();
      schedule();
    }
  }
}

function setSpeed(value) {
  speed = value;
  for (const button of speedButtons) button.setAttribute('aria-pressed', Number(button.dataset.speed) === speed);
  schedule();
}

byId('inject-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const server = fleet[selected - 1];
  if (byId('inject').disabled) return;
  const choice = new FormData(event.currentTarget).get('scenario');
  const scenario = choice === 'surprise' ? surprise[Math.floor(Math.random() * surprise.length)] : choice;
  server.run = { scenario, nextHour: 0, alertHour: null, decision: null, finished: false };
  server.status = 'healthy';
  server.score = null;
  totals.injected++;
  announce(server, `${choice === 'surprise' ? 'Random' : choice[0].toUpperCase() + choice.slice(1)} replay queued`);
  feedback('');
  render();
  schedule();
});

targets.addEventListener('change', () => selectServer(Number(targets.value)));
byId('bank-score-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const result = byId('bank-score-result');
  const button = event.currentTarget.querySelector('button');
  let features;
  try {
    features = JSON.parse(byId('bank-features').value);
  } catch {
    result.textContent = 'Enter a valid JSON object of bank features.';
    return;
  }
  button.disabled = true;
  result.textContent = 'Scoring snapshot...';
  try {
    const response = await fetch('/api/bank-score', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ features }),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'Bank scoring is unavailable.');
    result.textContent = `Model v${body.model_version} · score ${scores(body.score)} · threshold ${scores(body.threshold)} · ${body.alert ? 'alert' : 'no alert'}. No action was started.`;
  } catch (error) {
    result.textContent = error.message || 'Bank scoring is unavailable.';
  } finally {
    button.disabled = false;
  }
});
for (const button of speedButtons) button.addEventListener('click', () => setSpeed(Number(button.dataset.speed)));
byId('step').addEventListener('click', advance);
byId('reset').addEventListener('click', reset);
buildRacks();
reset();
