/* ZyTerra — cabeçalho enxuto por página */
(() => {
  const path = window.location.pathname;
  const publicPages = ["/", "/cadastro"];
  if (publicPages.includes(path) || path === "/painel") return;

  // Remove a navegação global e barras antigas que repetiam os módulos.
  document.querySelectorAll(
    ".zy-global-nav, .sidebar, .sidebar-inner, #sidebar, .sidebar-placeholder, .topnav"
  ).forEach(el => el.remove());

  // Mantém o título original da página; o cabeçalho só oferece retorno à área de trabalho.
  const main = document.querySelector(".main, main, .container") || document.body;
  const existingBack = document.querySelector("[data-zy-back]");
  if (existingBack) existingBack.remove();

  const back = document.createElement("a");
  back.href = "/painel";
  back.className = "zy-back-link";
  back.dataset.zyBack = "true";
  back.textContent = "← Voltar à área de trabalho";
  main.prepend(back);

  // Padroniza eventuais controles de retorno já existentes sem mexer nos demais links.
  document.querySelectorAll("a,button").forEach(el => {
    if (el === back) return;
    const label = (el.textContent || "").trim().toLowerCase();
    if (/^(←\\s*)?voltar(\\s|$)/.test(label)) {
      if (el.tagName === "A") el.href = "/painel";
      else el.addEventListener("click", () => { window.location.href = "/painel"; });
    }
  });
})();
