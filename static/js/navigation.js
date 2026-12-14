/* ZyTerra — navegação global e retorno contextual */
(() => {
  const path = window.location.pathname;
  const publicPages = ["/", "/cadastro"];
  if (publicPages.includes(path)) return;

  const destinations = {
    "/culturas": ["/painel", "Área de trabalho"],
    "/cultura": ["/culturas", "Culturas"],
    "/cultura-detalhe": ["/culturas", "Culturas"],
    "/analises": ["/painel", "Área de trabalho"],
    "/insumos": ["/painel", "Área de trabalho"],
    "/insumos/lista": ["/insumos", "Insumos agrícolas"],
    "/insumos-lista": ["/insumos", "Insumos agrícolas"],
    "/insumo-detalhe": ["/insumos/lista", "Lista de insumos"],
    "/pecuaria": ["/painel", "Área de trabalho"],
    "/animais": ["/pecuaria", "Pecuária"],
    "/animal-lista": ["/animais", "Animais"],
    "/animal-detalhe": ["/animal-lista", "Lista de animais"],
    "/plantas-daninhas": ["/culturas", "Culturas"],
    "/planta-detalhe": ["/plantas-daninhas", "Plantas daninhas"],
    "/perfil": ["/painel", "Área de trabalho"]
  };

  const [backHref, backLabel] = destinations[path] || ["/painel", "Área de trabalho"];
  document.querySelectorAll(".sidebar,.sidebar-inner,#sidebar,.sidebar-placeholder").forEach(el => el.remove());

  const nav = document.createElement("header");
  nav.className = "zy-global-nav";
  nav.innerHTML = `
    <a class="zy-brand" href="/painel" aria-label="ZyTerra — Área de trabalho">
      <img src="/static/brand-mark.svg" alt="">
      <span>ZyTerra</span>
    </a>
    <nav aria-label="Navegação principal">
      <a href="/culturas">Culturas</a>
      <a href="/insumos">Insumos agrícolas</a>
      <a href="/pecuaria">Pecuária</a>
      <a href="/analises">Análises de solo</a>
      <a href="/plantas-daninhas">Plantas daninhas</a>
    </nav>
    <a class="zy-profile-link" href="/perfil">Meu perfil</a>
  `;
  document.body.prepend(nav);

  const main = document.querySelector(".main, main, .container") || document.body;
  if (!document.querySelector("[data-zy-back]")) {
    const back = document.createElement("a");
    back.href = backHref;
    back.className = "zy-back-link";
    back.dataset.zyBack = "true";
    back.textContent = "← Voltar para " + backLabel;
    main.prepend(back);
  }

  document.querySelectorAll('a,button').forEach(el => {
    const label = (el.textContent || "").trim().toLowerCase();
    if (/^(←\s*)?voltar(\s|$)/.test(label)) {
      if (el.tagName === "A") el.href = backHref;
      else el.addEventListener("click", () => { window.location.href = backHref; });
    }
  });

  const active = nav.querySelectorAll("nav a");
  active.forEach(a => {
    if (a.pathname === path) a.setAttribute("aria-current", "page");
  });
})();
