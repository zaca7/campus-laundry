const passwordToggle = document.querySelector("[data-password-toggle]");
const passwordInput = document.getElementById(
  passwordToggle.getAttribute("aria-controls"),
);

passwordToggle.hidden = false;
passwordToggle.addEventListener("click", () => {
  const showPassword = passwordInput.type === "password";
  passwordInput.type = showPassword ? "text" : "password";
  passwordToggle.textContent = showPassword ? "隐藏密码" : "显示密码";
});

const signInError =
  document.querySelector("[data-signin-error]") ??
  document.querySelector('[aria-invalid="true"]');
signInError?.focus();
