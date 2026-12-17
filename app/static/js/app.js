(function () {
  "use strict";

  var THEME_KEY = "era-theme";

  function getPreferredTheme() {
    try {
      var stored = localStorage.getItem(THEME_KEY);
      if (stored === "light" || stored === "dark") {
        return stored;
      }
    } catch (_) {
      // Ignore storage restrictions
    }
    if (
      window.matchMedia &&
      window.matchMedia("(prefers-color-scheme: dark)").matches
    ) {
      return "dark";
    }
    return "light";
  }

  function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    var labels = document.querySelectorAll("[data-theme-label]");
    labels.forEach(function (el) {
      el.textContent = theme === "dark" ? "Light mode" : "Dark mode";
    });
  }

  function toggleTheme() {
    var current = document.documentElement.dataset.theme || "light";
    var next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (_) {
      // Ignore storage restrictions
    }
  }

  // Apply theme immediately to avoid flash of unstyled content
  applyTheme(getPreferredTheme());

  document.addEventListener("DOMContentLoaded", function () {
    applyTheme(getPreferredTheme());

    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", toggleTheme);
    });

    var appShell = document.getElementById("app-shell");
    var sidebarToggle = document.getElementById("sidebar-toggle");
    var sidebarBackdrop = document.getElementById("sidebar-backdrop");

    if (appShell && sidebarToggle) {
      sidebarToggle.addEventListener("click", function () {
        var isMobile = window.matchMedia("(max-width: 768px)").matches;
        if (isMobile) {
          appShell.classList.toggle("sidebar-open");
        } else {
          appShell.classList.toggle("sidebar-collapsed");
        }
      });
    }

    if (appShell && sidebarBackdrop) {
      sidebarBackdrop.addEventListener("click", function () {
        appShell.classList.remove("sidebar-open");
      });
    }

    var chatScrollArea = document.getElementById("chat-scroll-area");
    var chatMessages = document.getElementById("chat-messages");
    var chatForm = document.getElementById("chat-form");
    var chatInput = document.getElementById("chat-input");
    var chatSubmitBtn = document.getElementById("chat-submit-btn");

    function scrollToBottom() {
      if (chatScrollArea) {
        chatScrollArea.scrollTop = chatScrollArea.scrollHeight;
      }
    }

    function autoResizeInput() {
      if (!chatInput) {
        return;
      }
      chatInput.style.height = "auto";
      chatInput.style.height = Math.min(chatInput.scrollHeight, 160) + "px";
    }

    if (chatInput) {
      chatInput.addEventListener("input", autoResizeInput);

      chatInput.addEventListener("keydown", function (event) {
        if (
          event.key === "Enter" &&
          !event.shiftKey &&
          !event.isComposing
        ) {
          event.preventDefault();
          if (chatForm && chatForm.dataset.submitting !== "true") {
            chatForm.requestSubmit();
          }
        }
      });
    }

    // Event delegation for suggested questions (persists across Clear Chat swaps)
    if (chatMessages && chatForm && chatInput) {
      chatMessages.addEventListener("click", function (event) {
        var btn = event.target.closest("[data-suggested-question]");
        if (!btn) {
          return;
        }
        var question = btn.getAttribute("data-suggested-question") || "";
        if (!question.trim() || chatForm.dataset.submitting === "true") {
          return;
        }
        chatInput.value = question;
        autoResizeInput();
        chatForm.requestSubmit();
      });
    }

    // Prevent duplicate chat submissions and reset composer only on success
    if (chatForm) {
      chatForm.addEventListener("htmx:beforeRequest", function (event) {
        if (chatForm.dataset.submitting === "true") {
          event.preventDefault();
          return;
        }
        chatForm.dataset.submitting = "true";
        if (chatSubmitBtn) {
          chatSubmitBtn.disabled = true;
        }
      });

      chatForm.addEventListener("htmx:afterRequest", function (event) {
        chatForm.dataset.submitting = "false";
        if (chatSubmitBtn) {
          chatSubmitBtn.disabled = false;
        }
        if (event.detail && event.detail.successful && chatInput) {
          chatInput.value = "";
          autoResizeInput();
          chatInput.focus();
        }
      });
    }

    // Scroll to latest message whenever HTMX swaps chat content
    document.body.addEventListener("htmx:afterSwap", function (event) {
      if (
        event.detail &&
        event.detail.target &&
        event.detail.target.id === "chat-messages"
      ) {
        scrollToBottom();
      }
    });

    // Display a safe client-side alert if a network error prevents reaching FastAPI
    document.body.addEventListener("htmx:sendError", function (event) {
      var targetId =
        event.detail &&
        event.detail.elt &&
        event.detail.elt.id === "chat-form"
          ? "chat-error"
          : "auth-error";
      var slot = document.getElementById(targetId);
      if (!slot) {
        return;
      }
      slot.replaceChildren();
      var alertEl = document.createElement("div");
      alertEl.className = "alert alert-error";
      alertEl.setAttribute("role", "alert");
      alertEl.textContent =
        "Unable to reach the server. Please check your connection and try again.";
      slot.appendChild(alertEl);
    });
  });
})();
