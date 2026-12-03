const RopeApi = (() => {
  let token = localStorage.getItem("ropeyard_token") || "";

  function setToken(t) {
    token = t || "";
    if (token) localStorage.setItem("ropeyard_token", token);
    else localStorage.removeItem("ropeyard_token");
  }

  async function req(path, opts = {}) {
    const headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
    if (token) headers["X-Token"] = token;
    const res = await fetch(path, { ...opts, headers });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || data.detail || res.statusText);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  return {
    setToken,
    getToken: () => token,
    login: (username, password) =>
      req("/api/login", { method: "POST", body: JSON.stringify({ username, password }) }),
    logout: () => req("/api/logout", { method: "POST" }),
    me: () => req("/api/me"),
    dashboard: () => req("/api/dashboard"),
    yarnLots: () => req("/api/yarn/lots"),
    yarnCreate: (body) => req("/api/yarn/lots", { method: "POST", body: JSON.stringify(body) }),
    yarnLock: (id) => req(`/api/yarn/lots/${id}/lock`, { method: "POST" }),
    spools: (lotId) => req("/api/yarn/spools" + (lotId ? `?lot_id=${lotId}` : "")),
    spoolAdd: (body) => req("/api/yarn/spools", { method: "POST", body: JSON.stringify(body) }),
    twistBoard: () => req("/api/twist/board"),
    twistRuns: () => req("/api/twist/runs"),
    twistDetail: (id) => req(`/api/twist/runs/${id}`),
    openRun: (body) => req("/api/twist/runs", { method: "POST", body: JSON.stringify(body) }),
    addReading: (id, body) =>
      req(`/api/twist/runs/${id}/readings`, { method: "POST", body: JSON.stringify(body) }),
    closeRun: (id) => req(`/api/twist/runs/${id}/close`, { method: "POST" }),
    machines: () => req("/api/twist/machines"),
    reels: () => req("/api/reels"),
    createReel: (body) => req("/api/reels", { method: "POST", body: JSON.stringify(body) }),
    assignBay: (id, bay_code) =>
      req(`/api/reels/${id}/bay`, { method: "POST", body: JSON.stringify({ bay_code }) }),
    bays: () => req("/api/bays"),
    proofDesk: () => req("/api/proof/desk"),
    proofCreate: (body) => req("/api/proof/tests", { method: "POST", body: JSON.stringify(body) }),
    proofPromote: (id) => req(`/api/proof/tests/${id}/promote`, { method: "POST" }),
    cutDesk: () => req("/api/cut/desk"),
    cutCreate: (body) => req("/api/cut/orders", { method: "POST", body: JSON.stringify(body) }),
    cutPromote: (id) => req(`/api/cut/orders/${id}/promote`, { method: "POST" }),
    stubs: () => req("/api/stubs"),
    setTorque: (body) => req("/api/stubs/torque", { method: "POST", body: JSON.stringify(body) }),
    setDens: (body) => req("/api/stubs/dens", { method: "POST", body: JSON.stringify(body) }),
    audit: () => req("/api/audit"),
    reference: () => req("/api/reference"),
    schedule: () => req("/api/schedule"),
    scheduleCreate: (body) =>
      req("/api/schedule/shifts", { method: "POST", body: JSON.stringify(body) }),
    tips: () => req("/api/catalog/tips"),
  };
})();
