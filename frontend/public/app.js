import * as api from "./api.js";
import { setupGoals } from "./goals.js";
import { $, count, localIsoDate } from "./util.js";

const GUEST_PAGES = ["login", "register"];
const MEMBER_PAGES = ["profile", "goals", "security"];

const ERROR_TEXT = {
  network: "Сервіс не відповідає. Перевірте з’єднання та спробуйте ще раз.",
  email_taken: "Акаунт із такою поштою вже є. Увійдіть або вкажіть іншу адресу.",
  wrong_credentials: "Неправильна пошта або пароль.",
  wrong_password: "Неправильний пароль.",
  goal_not_found: "Цієї цілі вже немає. Оновіть сторінку.",
};

let profile = null; // null, доки користувач не увійшов

// Сторінки

function showPage() {
  const pages = profile ? MEMBER_PAGES : GUEST_PAGES;
  const wanted = location.hash.slice(1);
  const page = pages.includes(wanted) ? wanted : pages[0];
  if (page !== wanted) history.replaceState(null, "", `#${page}`);

  $("#offline").hidden = true;
  $("#guest").hidden = Boolean(profile);
  $("#member").hidden = !profile;
  for (const section of document.querySelectorAll("[data-page]")) {
    section.hidden = section.dataset.page !== page;
  }
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === `#${page}`) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  const title = $(`[data-page="${page}"] h1`).textContent;
  document.title = page === "profile" ? "Профіль, Фітнес-план" : `${title}, Фітнес-план`;
}

function resetForms() {
  for (const form of document.forms) {
    form.reset();
    clearMessages(form);
  }
  $("details").open = false;
}

function enter(newProfile) {
  profile = newProfile;
  resetForms();
  fillProfile();
  goalsPage.open();
  showPage();
}

function leave() {
  profile = null;
  resetForms();
  goalsPage.close();
  showPage();
}

async function start() {
  try {
    await api.restoreSession();
    enter(await api.getProfile());
  } catch (error) {
    if (error.status === 401) return leave();
    $("#offline").hidden = false;
  }
}

// Профіль

function ageOn(today, isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  const hadBirthday =
    today.getMonth() + 1 > month || (today.getMonth() + 1 === month && today.getDate() >= day);
  return today.getFullYear() - year - (hadBirthday ? 0 : 1);
}

function yearsText(years) {
  return count(years, { one: "рік", few: "роки", many: "років" });
}

function fillProfile() {
  const facts = [];
  if (profile.birth_date) facts.push(yearsText(ageOn(new Date(), profile.birth_date)));
  if (profile.height_cm) facts.push(`${profile.height_cm} см`);
  $("#bib-name").textContent = profile.full_name;
  $("#bib-facts").textContent = facts.join(", ") || "Додайте вік і зріст";
  $("#bib-email").textContent = profile.email;

  const form = $("#profile-form").elements;
  form.birth_date.max = localIsoDate(new Date());
  for (const name of ["full_name", "birth_date", "sex", "height_cm"]) {
    form[name].value = profile[name] ?? "";
  }
  $("#password-form").elements.username.value = profile.email;
}

// Форми

function fieldProblem(input) {
  const { validity } = input;
  if (validity.valueMissing || (input.required && !input.value.trim())) return "Заповніть це поле";
  if (validity.typeMismatch) return "Вкажіть адресу на зразок name@example.com";
  // Довжину рахуємо самі: браузер не перевіряє minlength для значень, вставлених скриптом.
  if (input.minLength > 0 && input.value.length < input.minLength) {
    return `Потрібно щонайменше ${input.minLength} символів`;
  }
  if (validity.badInput || validity.rangeUnderflow || validity.rangeOverflow || validity.stepMismatch) {
    if (input.dataset.problem) return input.dataset.problem;
    return input.type === "date"
      ? "Вкажіть дату від 1900 року до сьогодні"
      : `Вкажіть ціле число від ${input.min} до ${input.max}`;
  }
  return null;
}

function setFieldError(input, text) {
  const hintId = input.dataset.hintId ?? input.getAttribute("aria-describedby") ?? "";
  input.dataset.hintId = hintId;
  input.parentElement.querySelector(".field-error")?.remove();

  if (!text) {
    input.removeAttribute("aria-invalid");
    if (hintId) input.setAttribute("aria-describedby", hintId);
    else input.removeAttribute("aria-describedby");
    return;
  }
  const message = document.createElement("p");
  message.className = "field-error";
  message.id = `${input.id}-error`;
  message.textContent = text;
  input.after(message);
  input.setAttribute("aria-invalid", "true");
  input.setAttribute("aria-describedby", `${message.id} ${hintId}`.trim());
}

function clearMessages(form) {
  form.querySelectorAll(".field input, .field select").forEach((input) => setFieldError(input, null));
  $(".form-error", form).hidden = true;
  const done = $(".form-done", form);
  if (done) done.textContent = "";
}

function errorText(error) {
  if (error.status === 429) return "Забагато спроб. Зачекайте хвилину та спробуйте ще раз.";
  if (error.status === 422) return "Сервіс не прийняв ці дані. Перевірте поля форми.";
  if (ERROR_TEXT[error.code]) return ERROR_TEXT[error.code];
  return "Сталася помилка на сервері. Спробуйте ще раз трохи пізніше.";
}

// Показує помилку або, якщо сесія завершилася, повертає на сторінку входу.
function handleFailure(error, show) {
  if (error instanceof api.ApiError && error.status === 401 && profile) {
    leave();
    showFormError($("#login-form"), "Сесія завершилася. Увійдіть ще раз.");
    return;
  }
  if (!(error instanceof api.ApiError)) console.error(error);
  show(errorText(error));
}

function onSubmit(selector, action) {
  const form = $(selector);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearMessages(form);

    const inputs = [...form.querySelectorAll(".field input, .field select")];
    for (const input of inputs) setFieldError(input, fieldProblem(input));
    const firstInvalid = inputs.find((input) => input.hasAttribute("aria-invalid"));
    if (firstInvalid) return firstInvalid.focus();

    const button = $("button", form);
    button.disabled = true;
    try {
      await action(Object.fromEntries(inputs.map((input) => [input.name, input.value])), form);
    } catch (error) {
      handleFailure(error, (text) => showFormError(form, text));
    } finally {
      button.disabled = false;
    }
  });
}

function showFormError(form, text) {
  const box = $(".form-error", form);
  box.textContent = text;
  box.hidden = false;
}

const goalsPage = setupGoals({ onSubmit, clearMessages, showFormError, handleFailure });

onSubmit("#login-form", async (data) => {
  await api.login(data);
  enter(await api.getProfile());
});

onSubmit("#register-form", async (data) => {
  await api.register(data);
  enter(await api.getProfile());
});

onSubmit("#profile-form", async (data, form) => {
  profile = await api.updateProfile({
    full_name: data.full_name,
    birth_date: data.birth_date || null,
    sex: data.sex || null,
    height_cm: data.height_cm ? Number(data.height_cm) : null,
  });
  fillProfile();
  $(".form-done", form).textContent = "Зміни збережено";
});

onSubmit("#password-form", async (data, form) => {
  await api.changePassword(data);
  form.reset();
  fillProfile();
  $(".form-done", form).textContent = "Пароль змінено";
});

onSubmit("#delete-form", async ({ password }) => {
  await api.deleteAccount(password);
  leave();
});

$("#logout").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await api.logout();
    leave();
  } catch {
    // Сесія на сервері ще жива, тому не вдаємо, що вихід відбувся.
    button.textContent = "Не вдалося, ще раз";
    return;
  } finally {
    button.disabled = false;
  }
  button.textContent = "Вийти";
});

$("#retry").addEventListener("click", start);
window.addEventListener("hashchange", showPage);
start();
