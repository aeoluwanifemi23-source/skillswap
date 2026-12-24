// AI assistance: this file was written with Claude (Anthropic's AI assistant), following the author's PRD and design decisions. Cited as the CS50 final project instructions require.
// Small behaviours shared by every page.

// Success and info messages fade away on their own. Errors and warnings stay until dismissed.
document.querySelectorAll(".alert-success, .alert-info").forEach(function (alertBox) {
    setTimeout(function () {
        bootstrap.Alert.getOrCreateInstance(alertBox).close();
    }, 6000);
});

// Helper for later phases: send the CSRF token with fetch() requests that change data.
// Usage: fetch(url, { method: "POST", headers: csrfHeaders(), body: ... })
function csrfHeaders() {
    var token = document.querySelector('meta[name="csrf-token"]').content;
    return { "X-CSRFToken": token };
}

// Forms marked data-confirm ask "are you sure?" before they send.
document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
        if (!window.confirm(form.dataset.confirm)) {
            event.preventDefault();
        }
    });
});

// Textareas with data-counter show how many characters are left.
document.querySelectorAll("textarea[data-counter]").forEach(function (box) {
    var counter = document.getElementById(box.dataset.counter);
    function update() {
        counter.textContent = (box.maxLength - box.value.length) + " characters left";
    }
    box.addEventListener("input", update);
    update();
});

// After a form is sent, switch its buttons off so a double-click can't send it twice.
document.querySelectorAll('form[method="post"]').forEach(function (form) {
    form.addEventListener("submit", function (event) {
        if (event.defaultPrevented) { return; }   // the "are you sure?" box was cancelled
        setTimeout(function () {
            form.querySelectorAll('button[type="submit"]').forEach(function (button) { button.disabled = true; });
        }, 0);
    });
});
// If the browser restores the page from its back/forward cache, make the buttons usable again.
window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
        document.querySelectorAll('form[method="post"] button[type="submit"]').forEach(function (button) { button.disabled = false; });
    }
});
