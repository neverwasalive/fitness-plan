// Сторінка «Цілі»: працює із сервісом goals-service.

import { request } from "./api.js";
import { $, count, localIsoDate } from "./util.js";

const TYPE_TEXT = {
  lose_weight: "Схуднення",
  gain_muscle: "Набір м’язової маси",
  maintain_health: "Підтримка здоров’я",
};
const DAYS = { one: "день", few: "дні", many: "днів" };
const WORKOUTS = { one: "тренування", few: "тренування", many: "тренувань" };

const kg = new Intl.NumberFormat("uk", { maximumFractionDigits: 2 });
const signedKg = new Intl.NumberFormat("uk", { maximumFractionDigits: 2, signDisplay: "always" });
const longDate = new Intl.DateTimeFormat("uk", { day: "numeric", month: "long", year: "numeric" });

const form = $("#goal-form");
const fields = form.elements;

let goals = [];
let edited = null; // ціль, яку зараз змінюють у формі
let visit = 0; // зростає під час входу й виходу, щоб відкинути запізнілі відповіді

// Дати приходять як "2027-03-20". new Date(рядок) означало б північ за UTC,
// тому збираємо місцеву дату самі.
function parseDate(isoDate) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function daysLeft(deadline) {
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((parseDate(deadline) - today) / 86_400_000);
}

function deadlineText(goal) {
  const day = longDate.format(parseDate(goal.deadline));
  if (goal.status === "achieved") return `Планували до ${day}`;
  const left = daysLeft(goal.deadline);
  if (left < 0) return `Строк минув ${day}`;
  if (left === 0) return "Сьогодні останній день";
  return `До ${day}, ще ${count(left, DAYS)}`;
}

function planText(goal) {
  const parts = [];
  if (goal.weekly_change_kg !== null) {
    parts.push(`${kg.format(goal.start_weight_kg)} → ${kg.format(goal.target_weight_kg)} кг`);
    parts.push(`${signedKg.format(goal.weekly_change_kg)} кг на тиждень`);
  }
  parts.push(`${count(goal.workouts_per_week, WORKOUTS)} на тиждень`);
  return parts.join(", ");
}

// Список

function goalCard(goal) {
  const card = $("#goal-template").content.cloneNode(true).firstElementChild;
  $(".goal-type", card).textContent = TYPE_TEXT[goal.type];
  $("h3", card).textContent = goal.title;
  $(".goal-plan", card).textContent = planText(goal);
  const deadline = $(".goal-deadline", card);
  deadline.textContent = deadlineText(goal);
  deadline.classList.toggle("overdue", goal.status === "active" && daysLeft(goal.deadline) < 0);

  const achieved = goal.status === "achieved";
  const status = $("[data-action=status]", card);
  status.textContent = achieved ? "Повернути в роботу" : "Досягнуто";
  $("[data-action=edit]", card).hidden = achieved;
  for (const button of card.querySelectorAll("button")) {
    button.dataset.goal = goal.id;
    // Без цього читач з екрана чув би однакові «Змінити» для всіх цілей.
    button.setAttribute("aria-label", `${button.textContent}: ${goal.title}`);
  }
  return card;
}

function render() {
  const groups = {
    short: goals.filter((goal) => goal.status === "active" && goal.horizon === "short"),
    long: goals.filter((goal) => goal.status === "active" && goal.horizon === "long"),
    achieved: goals.filter((goal) => goal.status === "achieved"),
  };
  for (const [name, items] of Object.entries(groups)) {
    const group = $(`[data-group="${name}"]`);
    group.hidden = items.length === 0;
    $("ul", group).replaceChildren(...items.map(goalCard));
  }
  $("#goals-empty").hidden = goals.length > 0;
}

function showListError(text) {
  $("#goals-error").hidden = !text;
  $("#goals-error-text").textContent = text ?? "";
}

// Форма

function syncForm() {
  const usesWeight = fields.type.value !== "maintain_health";
  $("#goal-weight").hidden = !usesWeight;
  for (const input of [fields.start_weight_kg, fields.target_weight_kg]) {
    input.required = usesWeight;
    if (!usesWeight) input.value = "";
  }
  const start = edited ? parseDate(edited.start_date) : new Date();
  const limit = (days) =>
    localIsoDate(new Date(start.getFullYear(), start.getMonth(), start.getDate() + days));
  fields.deadline.min = limit(1);
  fields.deadline.max = limit(5 * 365);
}

function fillForm(goal) {
  edited = goal;
  form.reset();
  if (goal) {
    for (const name of ["title", "type", "start_weight_kg", "target_weight_kg", "workouts_per_week", "deadline"]) {
      fields[name].value = goal[name] ?? "";
    }
  }
  $("#goal-form-title").textContent = goal ? "Зміна цілі" : "Нова ціль";
  $("#goal-save").textContent = goal ? "Зберегти зміни" : "Додати ціль";
  $("#goal-cancel").hidden = !goal;
  syncForm();
}

function weightProblem(data) {
  const start = Number(data.start_weight_kg);
  const target = Number(data.target_weight_kg);
  if (data.type === "lose_weight" && target >= start) {
    return "Щоб схуднути, цільова вага має бути меншою за початкову.";
  }
  if (data.type === "gain_muscle" && target <= start) {
    return "Щоб набрати масу, цільова вага має бути більшою за початкову.";
  }
  return null;
}

// app.js передає сюди свої спільні функції форм і помилок.
export function setupGoals({ onSubmit, clearMessages, showFormError, handleFailure }) {
  async function load() {
    const current = visit;
    showListError(null);
    try {
      const loaded = await request("GET", "/api/goals");
      if (current !== visit) return;
      goals = loaded;
      render();
    } catch (error) {
      if (current === visit) handleFailure(error, showListError);
    }
  }

  onSubmit("#goal-form", async (data) => {
    const problem = weightProblem(data);
    if (problem) return showFormError(form, problem);

    const body = {
      title: data.title,
      type: data.type,
      workouts_per_week: Number(data.workouts_per_week),
      deadline: data.deadline,
      start_weight_kg: data.start_weight_kg ? Number(data.start_weight_kg) : null,
      target_weight_kg: data.target_weight_kg ? Number(data.target_weight_kg) : null,
    };
    const done = edited ? "Зміни збережено" : "Ціль додано";
    if (edited) await request("PUT", `/api/goals/${edited.id}`, body);
    else await request("POST", "/api/goals", body);
    fillForm(null);
    $(".form-done", form).textContent = done;
    await load();
  });

  fields.type.addEventListener("change", syncForm);
  $("#goal-cancel").addEventListener("click", () => {
    clearMessages(form);
    fillForm(null);
  });
  $("#goals-retry").addEventListener("click", load);

  $("#goals-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-goal]");
    if (!button) return;
    const goal = goals.find((item) => item.id === button.dataset.goal);

    if (button.dataset.action === "edit") {
      clearMessages(form);
      fillForm(goal);
      form.scrollIntoView({ block: "nearest" });
      fields.title.focus();
      return;
    }
    if (button.dataset.action === "delete" && !confirm(`Видалити ціль «${goal.title}»?`)) return;

    button.disabled = true;
    showListError(null);
    try {
      if (button.dataset.action === "delete") {
        await request("DELETE", `/api/goals/${goal.id}`);
      } else {
        const status = goal.status === "achieved" ? "active" : "achieved";
        await request("PUT", `/api/goals/${goal.id}/status`, { status });
      }
      // Цілі, яку щойно змінювали у формі, могло вже не стати.
      if (edited?.id === goal.id) fillForm(null);
      await load();
    } catch (error) {
      button.disabled = false;
      handleFailure(error, showListError);
    }
  });

  return {
    open() {
      visit += 1;
      fillForm(null);
      load();
    },
    // Після виходу на сторінці не має лишитися даних попереднього користувача.
    close() {
      visit += 1;
      goals = [];
      render();
      showListError(null);
      fillForm(null);
    },
  };
}
