(() => {
  'use strict';
  const scales = {
    competition_enjoy: [1, 7, 'Strongly disagree', 'Strongly agree'],
    competition_motivate: [1, 7, 'Strongly disagree', 'Strongly agree'],
    competition_avoid: [1, 7, 'Strongly disagree', 'Strongly agree'],
    stress: [0, 10, 'No stress', 'Extreme stress'],
  };
  for (const [name, [min, max, low, high]] of Object.entries(scales)) {
    const field = document.querySelector(`[name="${name}"]`);
    const saved = field.value;
    field.type = 'hidden';
    const wrapper = document.createElement('div');
    wrapper.className = 'survey-slider';
    const slider = document.createElement('input');
    slider.type = 'range'; slider.min = min; slider.max = max; slider.step = 1;
    slider.id = `${name}-slider`;
    const label = document.querySelector(`label[for="${field.id}"]`);
    if (label) label.htmlFor = slider.id;
    const endpoints = document.createElement('div');
    endpoints.className = 'slider-endpoints'; endpoints.id = `${name}-endpoints`;
    for (const text of [`${min} — ${low}`, `${max} — ${high}`]) {
      const span = document.createElement('span'); span.textContent = text; endpoints.append(span);
    }
    slider.setAttribute('aria-describedby', endpoints.id);
    const output = document.createElement('output');
    output.htmlFor = slider.id;
    function update() {
      field.value = slider.value;
      slider.classList.remove('unanswered');
      slider.setCustomValidity('');
      slider.setAttribute('aria-valuetext', slider.value);
      output.textContent = `Selected: ${slider.value}`;
    }
    if (saved !== '') { slider.value = saved; update(); }
    else {
      slider.value = Math.round((min + max) / 2);
      slider.classList.add('unanswered');
      slider.setCustomValidity('Please choose an answer on this scale.');
      slider.setAttribute('aria-valuetext', 'No answer selected');
      output.textContent = 'No answer selected';
    }
    slider.addEventListener('input', update);
    // Clicking the browser's default midpoint must also count as a selection.
    slider.addEventListener('pointerup', update);
    slider.addEventListener('keyup', event => {
      if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End', 'PageUp', 'PageDown'].includes(event.key)) update();
    });
    wrapper.append(slider, endpoints, output);
    field.after(wrapper);
  }
  const gender = document.querySelector('[name="gender"]');
  const description = document.querySelector('[name="gender_description"]');
  const descriptionGroup = description.closest('.mb-3') || description.parentElement;
  function updateGender() {
    const selfDescribe = gender.value === 'Self-describe';
    descriptionGroup.hidden = !selfDescribe;
    if (!selfDescribe) description.value = '';
  }
  gender.addEventListener('change', updateGender);
  updateGender();
})();
