'use strict';
const ru = document.documentElement.lang === 'ru';
const byId = id => document.getElementById(id);
const heart = byId('heart');
const bug = byId('bug');
const login = byId('login');
const result = byId('result');
const start = result.textContent;
let saved = false;
function show(message, state = '') {
  heart.setAttribute('aria-pressed', String(saved));
  heart.querySelector('span').textContent = saved ? (ru ? 'Убрать' : 'Remove') : (ru ? 'В избранное' : 'Save');
  byId('count').textContent = saved ? '1' : '0';
  login.disabled = !saved;
  result.textContent = message;
  result.dataset.state = state;
}
heart.addEventListener('click', () => {
  saved = !saved;
  show(saved ? (ru ? 'Шаг 2. Выйдите и войдите снова. В списке должен остаться один рюкзак.' : 'Step 2. Sign out and back in. There should still be one backpack in Favorites.') : start);
});
login.addEventListener('click', () => {
  if (!saved) return;
  saved = !bug.checked;
  if (saved) {
    show(ru ? 'Пройдено. В списке остался один рюкзак. Теперь включите ошибку и повторите проверку.' : 'Passed. One backpack is still there. Now simulate the bug and try again.', 'pass');
  } else {
    show(ru ? 'Ошибка. Ожидали один рюкзак, получили пустой список. Требование REQ-01 не выполнено.' : 'Failed. Expected one backpack, found an empty list. REQ-01 is unmet.', 'fail');
  }
});
function restart() {
  saved = false;
  show(start);
}
bug.addEventListener('change', restart);
byId('reset').addEventListener('click', () => {
  bug.checked = false;
  restart();
});
bug.checked = false;
restart();
