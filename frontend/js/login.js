const loginForm = document.getElementById("login-form");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const loginButton = document.getElementById("login-button");
const loginError = document.getElementById("login-error");
const loginInfo = document.getElementById("login-info");

function showLoginError(message) {
  loginError.textContent = message;
  loginError.hidden = !message;
}

function setLoading(loading) {
  loginButton.disabled = loading;
  loginButton.innerHTML = loading ? '<span class="spinner"></span>Signing in' : "Sign in";
}

async function redirectIfSignedIn() {
  if (!Api.getToken()) return;
  try {
    await Api.request("/api/v1/me");
    window.location.replace("dashboard.html");
  } catch (error) {
    Api.clearToken();
  }
}

if (new URLSearchParams(window.location.search).get("expired")) {
  loginInfo.textContent = "Your session has ended. Please sign in again.";
  loginInfo.hidden = false;
}

document.querySelectorAll(".demo-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    emailInput.value = chip.dataset.email;
    passwordInput.value = chip.dataset.password;
    showLoginError("");
    loginButton.focus();
  });
});

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  showLoginError("");
  const email = emailInput.value.trim();
  const password = passwordInput.value;
  if (!email || !password) {
    showLoginError("Enter your email and password.");
    return;
  }
  setLoading(true);
  try {
    const token = await Api.request(LOGIN_PATH, { method: "POST", body: { email, password } });
    Api.setToken(token.access_token);
    window.location.replace("dashboard.html");
  } catch (error) {
    showLoginError(error.message);
    setLoading(false);
  }
});

redirectIfSignedIn();
