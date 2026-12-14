/* ZyTerra — retorno contextual entre módulos */
(() => {
  const path = window.location.pathname;
  const publicPages = ["/", "/cadastro"];
  if (publicPages.includes(path) || path === "/painel") return;

  document.querySelectorAll(
    ".zy-global-nav, .sidebar, .sidebar-inner, #sidebar, .sidebar-placeholder, .topnav"
  ).forEach(el => el.remove());

  const main = document.querySelector(".main, main, .container") || document.body;
  if (document.querySelector("[data-zy-back]")) return;

  const fallback = path === "/pecuaria" ? "/painel" : "/pecuaria";
  const back = document.createElement("a");
  back.href = fallback;
  back.className = "zy-back-link";
  back.dataset.zyBack = "true";
  back.textContent = "Voltar";
  back.setAttribute("aria-label", "Voltar à página anterior");
  back.addEventListener("click", event => {
    const referrer = document.referrer;
    if (window.history.length > 1 && referrer) {
      try {
        if (new URL(referrer).origin === window.location.origin) {
          event.preventDefault();
          window.history.back();
        }
      } catch (_) {}
    }
  });
  main.prepend(back);
})();