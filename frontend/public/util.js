// Дрібниці, потрібні кільком сторінкам.

export const $ = (selector, root = document) => root.querySelector(selector);

export function localIsoDate(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

const pluralRules = new Intl.PluralRules("uk");

// count(5, { one: "день", few: "дні", many: "днів" }) → "5 днів"
export const count = (n, words) => `${n} ${words[pluralRules.select(n)]}`;
