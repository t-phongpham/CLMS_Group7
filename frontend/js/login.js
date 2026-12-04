document.getElementById("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const errorBox = document.getElementById("login-error");
  errorBox.hidden = true;

  const email = document.getElementById("email").value;
  const password = document.getElementById("password").value;

  try {
    const token = await Api.request("/api/v1/auth/login", { method: "POST", body: { email, password } });
    Api.setToken(token.access_token);
    window.location.href = "dashboard.html";
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  }
});
