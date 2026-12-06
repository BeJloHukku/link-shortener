import { Cabinet, createApi } from "./model.js";
import { busy, notice, renderLinks, renderStatistics } from "./view.js";

const model = new Cabinet(createApi());
const byId = (id) => document.getElementById(id);
const startup = byId("startup");
const auth = byId("auth");
const authFeedback = byId("auth-feedback");
const authHeading = byId("auth-heading");
const authSwitch = byId("auth-switch");
const loginForm = byId("login-form");
const registerForm = byId("register-form");
const cabinet = byId("cabinet");
const cabinetHeading = byId("cabinet-heading");
const cabinetFeedback = byId("cabinet-feedback");
const createForm = byId("create-form");
const linkList = byId("link-list");
const emptyLinks = byId("empty-links");
const editPanel = byId("edit-panel");
const editForm = byId("edit-form");
const editFeedback = byId("edit-feedback");
const deleteDialog = byId("delete-dialog");
const deleteForm = byId("delete-form");
const deleteFeedback = byId("delete-feedback");
const statsPanel = byId("stats-panel");
const statsHeading = byId("stats-heading");
const statsFeedback = byId("stats-feedback");
const statsTable = byId("stats-table");

let editingCode = null;
let deletingCode = null;
let statisticsCode = null;
let statisticsRequest = 0;
let formPending = false;

function messageFor(error, invalidMessage = "Проверьте введённые данные.") {
  switch (error.code) {
    case "login_taken": return "Этот логин уже занят.";
    case "code_taken": return "Этот код уже занят. Выберите другой.";
    case "invalid_input": return invalidMessage;
    case "link_not_found": return "Ссылка недоступна. Обновите страницу для получения списка.";
    case "network_error": return "Не удалось связаться с сервером. Проверьте подключение и повторите.";
    default:
      if (error.status === 401) return "Неверный логин или пароль.";
      if (error.status === 503) return "Операция временно недоступна. Попробуйте ещё раз.";
      return "Не удалось выполнить операцию. Попробуйте ещё раз.";
  }
}

function credentials(form) {
  const data = new FormData(form);
  return { login: data.get("login"), password: data.get("password") };
}

function showAuth(register, message = "", error = false) {
  startup.hidden = true;
  cabinet.hidden = true;
  auth.hidden = false;
  authHeading.textContent = register ? "Регистрация" : "Вход";
  authSwitch.textContent = register ? "Уже есть аккаунт? Войти" : "Создать аккаунт";
  loginForm.hidden = register;
  registerForm.hidden = !register;
  notice(authFeedback, message, error);
}

function showCabinet() {
  startup.hidden = true;
  auth.hidden = true;
  cabinet.hidden = false;
  notice(cabinetFeedback, "");
  renderLinks(linkList, emptyLinks, model.links);
}

function closeEdit() {
  editingCode = null;
  editForm.reset();
  editPanel.hidden = true;
}

function closeStatistics() {
  statisticsCode = null;
  statisticsRequest += 1;
  statsPanel.hidden = true;
}

function sessionExpired() {
  model.clear();
  closeEdit();
  closeStatistics();
  if (deleteDialog.open) deleteDialog.close();
  showAuth(false, "Сессия истекла. Войдите снова.", true);
  authHeading.focus();
}

async function submit(form, feedback, action, { authenticated = false, invalid } = {}) {
  if (formPending) return;
  formPending = true;
  busy(form, true);
  notice(feedback, "");
  try {
    await action();
  } catch (error) {
    if (authenticated && error.status === 401) sessionExpired();
    else notice(feedback, messageFor(error, invalid), true);
  } finally {
    formPending = false;
    busy(form, false);
  }
}

authSwitch.addEventListener("click", () => {
  if (formPending) return;
  const register = registerForm.hidden;
  (register ? loginForm : registerForm).elements.password.value = "";
  showAuth(register);
  (register ? registerForm : loginForm).elements.login.focus();
});

registerForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submit(registerForm, authFeedback, async () => {
    const data = credentials(registerForm);
    await model.register(data);
    registerForm.reset();
    loginForm.elements.login.value = data.login;
    loginForm.elements.password.value = "";
    showAuth(false, "Аккаунт создан. Войдите с вашим паролем.");
    loginForm.elements.password.focus();
  }, { invalid: "Проверьте логин и пароль. В логине не должно быть пробелов." });
});

loginForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submit(loginForm, authFeedback, async () => {
    await model.signIn(credentials(loginForm));
    loginForm.reset();
    showCabinet();
    cabinetHeading.focus();
  }, { invalid: "Проверьте введённые данные." });
});

createForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void submit(createForm, cabinetFeedback, async () => {
    const data = new FormData(createForm);
    await model.createLink(data.get("target_url"), data.get("code"));
    createForm.reset();
    renderLinks(linkList, emptyLinks, model.links);
    notice(cabinetFeedback, "Короткая ссылка создана.");
  }, { authenticated: true, invalid: "Укажите адрес HTTP(S) и допустимый код." });
});

editForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!editingCode) return;
  const code = editingCode;
  void submit(editForm, editFeedback, async () => {
    await model.changeLink(code, new FormData(editForm).get("target_url"));
    closeEdit();
    renderLinks(linkList, emptyLinks, model.links);
    notice(cabinetFeedback, "Адрес обновлён. Короткая ссылка сохранена.");
    cabinetHeading.focus();
    if (statisticsCode === code) void showStatistics(code);
  }, { authenticated: true, invalid: "Укажите действительный адрес HTTP(S)." });
});

byId("cancel-edit").addEventListener("click", () => {
  if (formPending) return;
  closeEdit();
  cabinetHeading.focus();
});

deleteForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!deletingCode) return;
  const code = deletingCode;
  void submit(deleteForm, deleteFeedback, async () => {
    await model.deleteLink(code);
    deleteDialog.close();
    if (statisticsCode === code) closeStatistics();
    if (editingCode === code) closeEdit();
    renderLinks(linkList, emptyLinks, model.links);
    notice(cabinetFeedback, "Ссылка удалена.");
    cabinetHeading.focus();
  }, { authenticated: true });
});

byId("cancel-delete").addEventListener("click", () => {
  if (!formPending) deleteDialog.close();
});
deleteDialog.addEventListener("cancel", (event) => {
  if (formPending) event.preventDefault();
});
deleteDialog.addEventListener("close", () => {
  deletingCode = null;
});

async function showStatistics(code, focus = false) {
  statisticsCode = code;
  const request = ++statisticsRequest;
  statsHeading.textContent = `Статистика · ${code}`;
  statsPanel.hidden = false;
  statsTable.hidden = true;
  notice(statsFeedback, "Загружаем статистику…");
  if (focus) statsHeading.focus();
  try {
    const data = await model.statistics(code);
    if (request !== statisticsRequest) return;
    renderStatistics(statsTable, byId("stats-rows"), data.versions);
    notice(statsFeedback, data.versions.length ? "" : "История версий пуста.");
  } catch (error) {
    if (request !== statisticsRequest) return;
    if (error.status === 401) sessionExpired();
    else notice(statsFeedback, messageFor(error), true);
  }
}

byId("refresh-stats").addEventListener("click", () => {
  if (statisticsCode) void showStatistics(statisticsCode);
});
byId("close-stats").addEventListener("click", () => {
  closeStatistics();
  cabinetHeading.focus();
});

linkList.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button || formPending) return;
  const link = model.links.find(({ code }) => code === button.dataset.code);
  if (!link) return;

  switch (button.dataset.action) {
    case "edit":
      editingCode = link.code;
      byId("edit-code").textContent = link.short_url;
      editForm.elements.target_url.value = link.target_url;
      notice(editFeedback, "");
      editPanel.hidden = false;
      editForm.elements.target_url.focus();
      break;
    case "delete":
      deletingCode = link.code;
      byId("delete-code").textContent = link.short_url;
      notice(deleteFeedback, "");
      deleteDialog.showModal();
      break;
    case "stats":
      await showStatistics(link.code, true);
      break;
    case "copy":
      try {
        await navigator.clipboard.writeText(link.short_url);
        notice(cabinetFeedback, "Короткая ссылка скопирована.");
      } catch {
        notice(cabinetFeedback, "Копирование недоступно. Скопируйте короткий адрес из карточки.", true);
      }
      break;
  }
});

try {
  await model.load();
  showCabinet();
} catch (error) {
  showAuth(false, error.status === 401 ? "" : messageFor(error), error.status !== 401);
}
