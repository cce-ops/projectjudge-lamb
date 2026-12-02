/* herramientas-ingenieria-lamb — JS común para las páginas de herramientas */
(function () {
  function $id(id) { return document.getElementById(id); }

  async function postJSON(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => "");
      throw new Error("HTTP " + res.status + (txt ? ": " + txt : ""));
    }
    return res.json();
  }

  function showResult(containerId, html) {
    const el = $id(containerId);
    if (el) el.innerHTML = html;
  }

  window.tools = { $id, postJSON, showResult };
})();
