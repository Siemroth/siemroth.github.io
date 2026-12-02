(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  let state = null, pending = true, submitting = false, responseRendered = false;
  let receivedAt = 0, watchdog, animationTimer;
  let requestId = 0, pendingRequest = 0;
  const WORD_INTERVAL_MS = 70;
  const motionPreference = window.matchMedia('(prefers-reduced-motion: reduce)');
  function controls() {
    for (const id of ['reveal', 'ask', 'delegate']) {
      const el = byId(id);
      if (el) el.disabled = pending || !state || state.expired || (id !== 'reveal' && !!state.action);
    }
    document.querySelectorAll('input[name="choice"]').forEach(el => { el.disabled = pending || !!state?.expired; });
    byId('submit-answer').disabled = pending || !state?.selected || !!state?.expired;
  }
  function send(type, extra = {}) {
    if (submitting) return;
    const id = ++requestId;
    if (!type.startsWith('display_')) {
      pending = true;
      pendingRequest = id;
      controls();
      clearTimeout(watchdog);
      watchdog = setTimeout(() => {
        byId('status').textContent = 'Connection interrupted. Reconnect to recover your saved answer and actions.';
        byId('retry').hidden = false;
      }, 5000);
    }
    try { liveSend({ type, request_id: id, ...extra }); }
    catch (_) { byId('retry').hidden = false; }
  }
  function submit() {
    if (submitting) return;
    submitting = true;
    clearTimeout(animationTimer);
    const confirmation = byId('delegate-confirmation');
    if (confirmation?.open) confirmation.close();
    document.getElementById('form').submit();
  }
  function updateClock() {
    if (!state || submitting) return;
    if (state.remaining === null) {
      const clock = byId('clock');
      if (clock) clock.textContent = 'Connecting…';
      return;
    }
    const since = (performance.now() - receivedAt) / 1000;
    const value = Math.max(0, Math.ceil(state.remaining - since));
    const clock = byId('clock');
    if (clock) {
      clock.textContent = `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')} remaining`;
      clock.classList.toggle('urgent', value <= 15);
    }
    if (state.remaining - since <= 0) submit();
  }
  function paintQuestion(question) {
    if (!byId('question').hidden) return;
    byId('unrevealed').hidden = true;
    byId('question').hidden = false;
    byId('prompt').textContent = question.prompt;
    for (const [letter, text] of Object.entries(question.options)) {
      byId(`option-text-${letter}`).textContent = text;
    }
  }
  function createOptions() {
    for (const letter of ['A', 'B', 'C', 'D']) {
      const label = document.createElement('label');
      label.className = 'option';
      const radio = document.createElement('input');
      radio.type = 'radio'; radio.name = 'choice'; radio.value = letter; radio.disabled = true;
      radio.addEventListener('change', () => { byId('answer').value = letter; send('select', { answer: letter }); });
      const key = document.createElement('span'); key.className = 'letter'; key.textContent = letter;
      const body = document.createElement('span'); body.className = 'option-text'; body.id = `option-text-${letter}`;
      label.append(radio, key, body); byId('options').append(label);
    }
  }
  function showResponse(response, alreadyComplete) {
    if (responseRendered) return;
    const reducedMotion = motionPreference.matches;
    responseRendered = true;
    byId('assistant-empty').hidden = true;
    byId('ai-actions').hidden = true;
    byId('ai-note').textContent = 'Choose and submit your own answer. You can agree or disagree with LabGPT.';
    const heading = byId('ai-heading'), explanation = byId('explanation');
    if (alreadyComplete) {
      byId('response').hidden = false;
      heading.textContent = `The correct answer: ${response.answer}`;
      explanation.textContent = response.explanation;
      return;
    }
    byId('thinking').hidden = false;
    animationTimer = setTimeout(() => {
      byId('thinking').hidden = true;
      byId('response').hidden = false;
      byId('response').setAttribute('aria-busy', 'true');
      heading.textContent = `The correct answer: ${response.answer}`;
      heading.classList.add('word');
      send('display_started', { reduced_motion: reducedMotion });
      const words = response.explanation.split(/\s+/);
      const cursor = document.createElement('span'); cursor.className = 'stream-cursor'; cursor.setAttribute('aria-hidden', 'true');
      explanation.append(cursor);
      let index = 0;
      function tick() {
        if (submitting) return;
        if (index < words.length) {
          const word = document.createElement('span'); word.className = 'word'; word.textContent = words[index++] + ' ';
          explanation.insertBefore(word, cursor);
          animationTimer = setTimeout(tick, WORD_INTERVAL_MS);
        } else {
          cursor.remove(); byId('response').setAttribute('aria-busy', 'false');
          byId('status').textContent = 'LabGPT’s response is ready. Choose your answer when ready.';
          send('display_completed', { reduced_motion: reducedMotion });
        }
      }
      tick();
    }, 300);
  }
  window.liveRecv = data => {
    if (data.withdrawn) { window.location.reload(); return; }
    if (data.type !== 'state' || submitting) return;
    if (pending && data.request_id < pendingRequest) return;
    state = data; receivedAt = performance.now(); pending = false;
    updateClock();
    clearTimeout(watchdog); byId('retry').hidden = true;
    byId('status').textContent = '';
    if (data.question) paintQuestion(data.question);
    byId('answer').value = data.selected || '';
    document.querySelectorAll('input[name="choice"]').forEach(el => { el.checked = el.value === data.selected; });
    if (data.submit) { byId('status').textContent = 'LabGPT’s answer has been adopted. Moving on…'; submit(); return; }
    if (data.expired) { submit(); return; }
    if (data.response) showResponse(data.response, data.display_completed);
    controls();
  };
  window.addEventListener('DOMContentLoaded', () => {
    createOptions();
    byId('reveal').addEventListener('click', () => send('reveal'));
    byId('ask')?.addEventListener('click', () => send('ask'));
    const confirmation = byId('delegate-confirmation');
    byId('delegate')?.addEventListener('click', () => {
      if (!pending && state && !state.action && !state.expired && !submitting) confirmation.showModal();
    });
    byId('cancel-delegate')?.addEventListener('click', () => confirmation.close());
    byId('confirm-delegate')?.addEventListener('click', () => {
      confirmation.close();
      updateClock();
      if (!pending && state && !state.action && !state.expired && !submitting) send('delegate');
    });
    byId('retry').addEventListener('click', () => send('restore'));
    byId('form').addEventListener('submit', ev => {
      if (!state || (pending && !state.expired) || (!state.selected && !state.expired)) { ev.preventDefault(); return; }
      submitting = true;
    });
    send('restore');
    setInterval(updateClock, 200);
  });
})();
