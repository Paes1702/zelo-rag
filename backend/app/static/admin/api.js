window.ZeloApi = (function () {
  async function request(path, options) {
    const response = await fetch(path, {
      credentials: "same-origin",
      ...options,
      headers: { "Content-Type": "application/json", ...(options && options.headers) },
    });
    if (response.status === 204) return null;
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      body = null;
    }
    if (!response.ok) {
      if (response.status === 401) window.ZeloApp.showLogin();
      const message = (body && body.detail) || `Erro ${response.status}`;
      throw new Error(typeof message === "string" ? message : JSON.stringify(message));
    }
    return body;
  }

  function get(path) {
    return request(path, { method: "GET" });
  }
  function post(path, body) {
    return request(path, { method: "POST", body: JSON.stringify(body || {}) });
  }
  function patch(path, body) {
    return request(path, { method: "PATCH", body: JSON.stringify(body || {}) });
  }
  function del(path) {
    return request(path, { method: "DELETE" });
  }
  async function upload(path, formData) {
    const response = await fetch(path, { method: "POST", credentials: "same-origin", body: formData });
    let body = null;
    try {
      body = await response.json();
    } catch (err) {
      body = null;
    }
    if (!response.ok) {
      if (response.status === 401) window.ZeloApp.showLogin();
      const message = (body && body.detail) || `Erro ${response.status}`;
      throw new Error(typeof message === "string" ? message : JSON.stringify(message));
    }
    return body;
  }

  return { get, post, patch, del, upload };
})();
