const byId = (id) => document.getElementById(id);
const number = (value) => String(value).padStart(2, '0');
const serverName = (id) => `srv-${String(id).padStart(3, '0')}`;
const scores = (score) => score.toFixed(3);
const localActions = document.body.dataset.localActions === 'enabled';
const modelLevel = (scenario) => ({ column: 'col', 'false-alarm': 'col', miss: 'bank' }[scenario] || scenario);

async function refreshLive() {
  const status = byId('live-status');
  const content = byId('live-content');
  byId('live-refresh').disabled = true;
  status.textContent = 'Loading live fleet data...';
  try {
    const response = await fetch('/api/live', { cache: 'no-store' });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || 'Live fleet data is unavailable.');
    const counts = body.summary.status_counts || {};
    byId('live-summary').textContent = `Pending approvals: ${counts.PENDING_APPROVAL || 0} · Automatic actions: ${counts.AUTO_ACTIONED || 0} · Approved actions: ${counts.APPROVED_ACTIONED || 0}`;
    const container = byId('live-scores');
    container.replaceChildren();
    for (const level of ['row', 'col', 'bank']) {
      const data = body.levels[level];
      const group = document.createElement('section');
      group.className = 'live-level';
      const heading = document.createElement('h2');
      heading.textContent = level === 'col' ? 'Column' : level[0].toUpperCase() + level.slice(1);
      const hour = document.createElement('p');
      hour.className = 'live-hour';
      hour.textContent = data.hour ? `Scored ${data.hour}` : 'No scored hour';
      const list = document.createElement('ul');
      for (const item of data.items || []) {
        const row = document.createElement('li');
        const title = document.createElement('strong');
        title.textContent = `${item.server_id} · ${String(item.alert) === '1' ? 'Alert' : 'No alert'}`;
        const details = document.createElement('span');
        details.textContent = `Score ${item.score} / threshold ${item.threshold}`;
        const entity = document.createElement('small');
        entity.textContent = item.entity_id;
        row.append(title, details, entity);
        list.append(row);
      }
      if (!list.children.length) list.textContent = 'No scores available.';
      group.append(heading, hour, list);
      container.append(group);
    }
    updateLiveApprovals(body.pending);
    content.hidden = false;
    status.textContent = 'Connected to AWS · refresh to see the latest scores.';
  } catch (error) {
    content.hidden = true;
    status.textContent = error.message || 'Live fleet data is unavailable.';
  } finally {
    byId('live-refresh').disabled = false;
  }
}
const actionLabels = { row: 'Row retired', column: 'Pages offlined', bank: 'Bank isolated' };
const statuses = { healthy: 'No alert', watch: 'Watch', alert: 'Alert', action: 'Action taken', crashed: 'Crashed' };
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
let liveApprovalKeys = new Set();
let liveItems = [];
let liveModalItem = null;
let liveNotice = null; // a request we have not announced yet because another dialog was open

const itemKey = (item) => JSON.stringify([item.entity_id, item.event_time]);
// Only demo requests can be decided here, and only when real actions are on; real fleet banks stay view-only.
const isDemoItem = (item) => localActions && String(item.entity_id).startsWith('demo-bank-');
const describeItem = (item) => `${item.server_id || 'Unknown server'} · ${item.entity_id} · score ${item.score} · ${item.event_time}`;
const nextDemoItem = () => liveItems.find(isDemoItem);

function openLiveApproval(item) {
  const modal = byId('live-approval-modal');
  if (modal.open || byId('approval-modal').open) return false;
  const demo = isDemoItem(item);
  const waiting = liveItems.filter((other) => isDemoItem(other) && itemKey(other) !== itemKey(item)).length;
  liveModalItem = item;
  byId('live-approval-eyebrow').textContent = demo ? 'AWS · Demo bank · your decision' : 'AWS · Real fleet bank · view only';
  byId('live-approval-title').textContent = demo ? 'Approve isolating this bank?' : 'A real fleet bank is waiting';
  byId('live-approval-detail').textContent = describeItem(item);
  byId('live-approval-explanation').textContent = demo
    ? 'The approval workflow is paused for this choice, and the on-call list was emailed. Your decision is recorded in the audit log. It records the intended action; it does not touch real hardware.'
    : 'Real fleet requests are decided in the signed operator dashboard, not on this page.';
  byId('live-approval-remaining').textContent = demo && waiting ? `${waiting} more demo request(s) are waiting in the list below.` : '';
  byId('live-approval-status').textContent = '';
  byId('live-approval-approve').hidden = !demo;
  byId('live-approval-reject').hidden = !demo;
  byId('live-approval-close').textContent = demo ? 'Decide later' : 'Got it';
  for (const id of ['live-approval-approve', 'live-approval-reject', 'live-approval-close']) byId(id).disabled = false;
  modal.showModal();
  return true;
}

function showLiveApproval() {
  // Announce a request that arrived while another dialog was open, unless it was decided in the meantime.
  if (!liveNotice) return;
  const stillPending = liveItems.find((item) => itemKey(item) === itemKey(liveNotice));
  if (!stillPending) { liveNotice = null; return; }
  if (openLiveApproval(stillPending)) liveNotice = null;
}

function applyLiveDecision(item, decision) {
  // Show the real decision on the replay tile that started this request, found by its server and observation ids.
  // The outcome shown is still simulated; the decision itself is recorded in AWS.
  const match = /^demo-server-(\d+)$/.exec(String(item.server_id));
  const server = match && fleet.find(({ id }) => id === Number(match[1]));
  const run = server && server.run;
  if (!run || !run.observationId || !String(item.entity_id).startsWith(`demo-bank-${run.observationId}-`)) return;
  if (decision === 'approve') {
    // Live runs stop at workflow start, so account for the simulated saving here, once per replay.
    if (!run.avoidedCostCounted) {
      totals.avoided++;
      run.avoidedCostCounted = true;
    }
    run.decision = 'approved';
    server.status = 'action';
    announce(server, 'Operator approved bank isolation · recorded in AWS · simulated crash avoided', 'good');
  } else {
    run.decision = 'rejected';
    server.status = 'crashed';
    announce(server, 'Operator kept the bank in service · recorded in AWS · simulated server crashed', 'bad');
  }
  render();
}

async function decideLive(decision) {
  const item = liveModalItem;
  if (!item || !isDemoItem(item)) return;
  const controls = ['live-approval-approve', 'live-approval-reject', 'live-approval-close'];
  const status = byId('live-approval-status');
  controls.forEach((id) => { byId(id).disabled = true; });
  status.textContent = 'Sending your decision to AWS...';
  let finished = false;
  let recorded = false;
  let message;
  try {
    const response = await fetch('/api/live/decision', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ entity_id: item.entity_id, event_time: item.event_time, decision }),
    });
    const body = await response.json().catch(() => ({}));
    // A 409 means it expired or someone already decided: nothing more to do for this request.
    finished = response.ok || response.status === 409;
    recorded = response.ok;
    message = response.ok
      ? `Recorded: ${decision === 'approve' ? 'bank isolation approved' : 'bank kept in service'} for ${item.entity_id}.`
      : (body.error || 'The decision was not recorded. Check live approvals.');
  } catch {
    message = 'Decision outcome unknown. Check live approvals before retrying.';
  }
  controls.forEach((id) => { byId(id).disabled = false; });
  if (!finished) {
    status.textContent = message; // stay open so the choice can be retried
    return;
  }
  await pollLiveApprovals();
  byId('live-approval-modal').close();
  byId('approval-poll-status').textContent = message;
  if (recorded) applyLiveDecision(item, decision);
  const next = nextDemoItem();
  if (next) openLiveApproval(next); // keep the demo flowing to the next waiting request
}

function updateLiveApprovals(data) {
  const pendingList = byId('live-pending');
  pendingList.replaceChildren();
  const items = data.items || [];
  liveItems = items;
  for (const item of items) {
    const demo = isDemoItem(item);
    const card = document.createElement('div');
    card.className = demo ? 'live-request demo' : 'live-request';
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = demo ? 'Demo · you decide' : 'Real fleet · view only';
    const text = document.createElement('p');
    text.textContent = describeItem(item);
    card.append(badge, text);
    if (demo) {
      // A dismissed request stays here, so it can be reopened until it is approved or kept in service.
      const review = document.createElement('button');
      review.type = 'button';
      review.className = 'primary';
      review.textContent = 'Review and decide';
      review.addEventListener('click', () => openLiveApproval(item));
      card.append(review);
    }
    pendingList.append(card);
  }
  if (!items.length) pendingList.textContent = 'No pending approvals.';
  const current = new Set(items.map(itemKey));
  const unseen = items.filter((item) => !liveApprovalKeys.has(itemKey(item)));
  liveApprovalKeys = current;
  if (unseen.length) {
    liveNotice = unseen.find(isDemoItem) || unseen[0]; // a demo request that needs a decision comes first
    showLiveApproval();
  }
}

async function pollLiveApprovals() {
  try {
    const response = await fetch('/api/live/approvals', { cache: 'no-store' });
    if (!response.ok) throw new Error('unavailable');
    updateLiveApprovals(await response.json());
    byId('approval-poll-status').textContent = 'Checking for live approvals every 30 seconds.';
  } catch {
    byId('approval-poll-status').textContent = 'Live approval updates unavailable. Check your connection and refresh.';
  }
}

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
      label.textContent = serverName(id);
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
    reading.textContent = value ?? (score === null ? 'No score' : scores(score));
    button.setAttribute('aria-label', `${serverName(id)}, ${statuses[status]}${score === null ? '' : `, score ${scores(score)}`}`);
  }

  const server = fleet[selected - 1];
  const detail = server.score === null
    ? (server.run ? 'Waiting for the first replay score' : 'No replay score yet')
    : `${server.run.level} score ${scores(server.score)} · threshold ${scores(server.run.threshold)} · ${server.run.source === 'aws' ? `AWS model v${server.run.modelVersion}` : 'scripted score'}`;
  byId('inspection').textContent = `Selected: ${serverName(selected)} · ${statuses[server.status]} · ${detail}`;
  byId('step').disabled = !activeCount || Boolean(pending);
  const used = (server.run && !server.run.finished) || server.status === 'crashed';
  byId('inject').disabled = Boolean(used);
  byId('inject').textContent = server.status === 'crashed' ? 'Server crashed' : used ? 'Replay in progress' : 'Inject failure';
}

function renderApprovals() {
  const waiting = fleet.filter(({ run }) => run?.decision === 'pending');
  const modal = byId('approval-modal');
  if (!waiting.length) {
    if (modal.open) modal.close();
    showLiveApproval();
    return;
  }
  const server = waiting[0];
  byId('approval-detail').textContent = `${serverName(server.id)} · Bank score ${scores(server.score)} · Threshold ${scores(server.run.threshold)}`;
  byId('approval-remaining').textContent = waiting.length > 1 ? `${waiting.length - 1} more approval(s) waiting.` : '';
  if (!modal.open && !byId('live-approval-modal').open) modal.showModal();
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
  schedule();
}

function applyReading(server, reading) {
  const { run } = server;
  const { level, score, threshold, finished, failure } = reading;
  server.score = score;
  Object.assign(run, { level, threshold, finished, source: reading.source, modelVersion: reading.model_version });
  run.nextHour++;
  if (reading.action_status === 'STARTED') {
    run.finished = true;
    run.executionArn = reading.execution_arn;
    if (level !== 'bank') {
      // Row and column actions are automatic: a started workflow is the action, so account for the simulated saving once.
      run.decision = 'approved';
      server.status = 'action';
      if (!run.avoidedCostCounted) {
        totals.avoided++;
        run.avoidedCostCounted = true;
      }
      announce(server, `AWS ${level} action workflow started · automatic audit record · simulated crash avoided`, 'good');
      refreshLive();
      return;
    }
    server.status = 'alert';
    announce(server, 'AWS approval workflow started · check live approvals and email delivery', 'warning');
    pollLiveApprovals();
    return;
  }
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
  if (speed && !pending && active().length && !fleet.some(({ run }) => run?.decision === 'pending')) timer = setTimeout(advance, speed);
}

async function advance() {
  clearTimeout(timer);
  const runs = active();
  if (pending || !runs.length) return;
  const request = new AbortController();
  pending = request;
  render();
  try {
    const snapshots = runs.map(({ run, id }) => {
      const snapshot = { scenario: run.scenario, hour: run.nextHour };
      if (localActions) {
        snapshot.entity_id = `demo-${modelLevel(run.scenario)}-${run.observationId}-h${run.nextHour}`;
        snapshot.server_id = `demo-server-${id}`;
        snapshot.event_time = run.eventTime;
      }
      return snapshot;
    });
    const response = await fetch('/api/replay', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ snapshots }),
      signal: request.signal,
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || `HTTP ${response.status}`);
    const { readings } = body;
    if (pending !== request) return;
    if (!Array.isArray(readings) || readings.length !== runs.length) throw new Error('Incomplete scoring response');
    hour++;
    feedback('');
    runs.forEach((server, index) => applyReading(server, readings[index]));
    renderApprovals();
  } catch (error) {
    if (pending === request) {
      feedback(error.message || 'Scoring request failed. Check live approvals before retrying.');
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
  if (localActions && modelLevel(scenario) === 'bank' && fleet.some(({ run }) => run && modelLevel(run.scenario) === 'bank' && !run.finished)) {
    feedback('Finish the active bank scenario before starting another.');
    return;
  }
  server.run = { scenario, nextHour: 0, alertHour: null, decision: null, finished: false };
  if (localActions) {
    server.run.observationId = crypto.randomUUID();
    server.run.eventTime = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
  }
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
byId('approval-modal').addEventListener('cancel', (event) => event.preventDefault());
byId('approval-approve').addEventListener('click', () => {
  const server = fleet.find(({ run }) => run?.decision === 'pending');
  if (server) decide(server, 'approved');
});
byId('approval-reject').addEventListener('click', () => {
  const server = fleet.find(({ run }) => run?.decision === 'pending');
  if (server) decide(server, 'rejected');
});
byId('live-approval-close').addEventListener('click', () => byId('live-approval-modal').close());
byId('live-approval-approve').addEventListener('click', () => decideLive('approve'));
byId('live-approval-reject').addEventListener('click', () => decideLive('reject'));
// The close event arrives after close() returns, by which time the next request may already be open: only clear
// the current request when the dialog really is closed.
byId('live-approval-modal').addEventListener('close', () => {
  if (!byId('live-approval-modal').open) liveModalItem = null;
  renderApprovals();
});
byId('live-refresh').addEventListener('click', refreshLive);
buildRacks();
reset();
refreshLive();
setInterval(pollLiveApprovals, 30000);
