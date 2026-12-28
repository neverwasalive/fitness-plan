// Клієнт сервісу аутентифікації.
//
// Access-токен живе лише в пам'яті сторінки, а refresh-токен у httpOnly-cookie,
// тож жоден скрипт не дістане його з браузера. Інші сервіси теж викликайте
// через request(): він додасть токен і сам його оновить.

let accessToken = null;

export class ApiError extends Error {
  constructor(status, code) {
    super(`${status} ${code}`);
    this.status = status;
    this.code = code;
  }
}

async function send(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`;

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "network");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, data?.detail);
  return data;
}

// Вкладки мають спільну cookie, тому оновлюємо токен по черзі: інакше дві
// вкладки одночасно використали б той самий одноразовий refresh-токен.
// navigator.locks є лише на HTTPS та localhost.
async function refresh() {
  const run = async () => {
    accessToken = (await send("POST", "/api/auth/refresh")).access_token;
  };
  await (navigator.locks ? navigator.locks.request("auth-refresh", run) : run());
}

export async function request(method, path, body) {
  try {
    return await send(method, path, body);
  } catch (error) {
    if (error.status !== 401) throw error;
  }
  await refresh();
  return send(method, path, body);
}

export async function register(data) {
  accessToken = (await send("POST", "/api/auth/register", data)).access_token;
}

export async function login(data) {
  accessToken = (await send("POST", "/api/auth/login", data)).access_token;
}

export async function logout() {
  await send("POST", "/api/auth/logout");
  accessToken = null;
}

export async function deleteAccount(password) {
  await request("DELETE", "/api/users/me", { password });
  accessToken = null;
}

export const restoreSession = refresh;
export const getProfile = () => request("GET", "/api/users/me");
export const updateProfile = (data) => request("PATCH", "/api/users/me", data);
export const changePassword = (data) => request("PUT", "/api/users/me/password", data);
