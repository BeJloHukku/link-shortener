export class ApiError extends Error {
  constructor(status, code) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

export function createApi(fetchRequest = globalThis.fetch) {
  async function request(path, method = "GET", data) {
    const options = { method, credentials: "same-origin", cache: "no-store" };
    if (data !== undefined) {
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify(data);
    }

    let response;
    try {
      response = await fetchRequest(path, options);
    } catch {
      throw new ApiError(0, "network_error");
    }
    if (response.status === 204) return;

    let payload;
    try {
      payload = await response.json();
    } catch {
      throw new ApiError(response.status, "invalid_response");
    }
    if (!response.ok) throw new ApiError(response.status, payload?.error);
    return payload;
  }

  const linksPath = "/api/links";
  const linkPath = (code) => `${linksPath}/${encodeURIComponent(code)}`;
  return {
    register: (data) => request("/api/auth/register", "POST", data),
    login: (data) => request("/api/auth/login", "POST", data),
    listLinks: () => request(linksPath),
    createLink: (data) => request(linksPath, "POST", data),
    changeLink: (code, targetUrl) => request(linkPath(code), "PATCH", { target_url: targetUrl }),
    deleteLink: (code) => request(linkPath(code), "DELETE"),
    statistics: (code) => request(`${linkPath(code)}/stats`),
  };
}

export class Cabinet {
  constructor(api) {
    this.api = api;
    this.account = null;
    this.links = [];
  }

  register(credentials) {
    return this.api.register(credentials);
  }

  async signIn(credentials) {
    this.account = await this.api.login(credentials);
    await this.load();
  }

  async load() {
    this.links = await this.api.listLinks();
  }

  clear() {
    this.account = null;
    this.links = [];
  }

  async createLink(targetUrl, code) {
    const data = { target_url: targetUrl };
    if (code) data.code = code;
    const link = await this.api.createLink(data);
    this.links = [...this.links, link];
  }

  async changeLink(code, targetUrl) {
    const updated = await this.api.changeLink(code, targetUrl);
    this.links = this.links.map((link) => link.code === code ? updated : link);
  }

  async deleteLink(code) {
    await this.api.deleteLink(code);
    this.links = this.links.filter((link) => link.code !== code);
  }

  statistics(code) {
    return this.api.statistics(code);
  }
}
