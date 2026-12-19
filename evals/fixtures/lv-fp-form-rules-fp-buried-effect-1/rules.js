// Validation rules for a signup form. Rules read their input and return results.

const REQUIRED_FIELDS = ["email", "password", "country"];
const BLOCKED_DOMAINS = ["example.invalid", "mailinator.test"];

export function withRequired(extra) {
  return [...REQUIRED_FIELDS, ...extra];
}

export function addError(errors, error) {
  return [...errors, error];
}

export function byField(errors) {
  return [...errors].sort((a, b) => a.field.localeCompare(b.field));
}

export function latestFirst(errors) {
  return [...errors].reverse();
}

export function dismiss(errors, index) {
  return [...errors.slice(0, index), ...errors.slice(index + 1)];
}

export function firstError(errors) {
  const [first, ...others] = errors;
  return { first, others };
}

export function trimmed(form) {
  return { ...form, email: form.email.trim() };
}

export function withoutPassword(form) {
  const { password: _secret, ...rest } = form;
  return rest;
}

export function applyDefaults(form, defaults) {
  return { ...defaults, ...form };
}

export function missingFields(form) {
  return REQUIRED_FIELDS.filter((name) => !form[name]);
}

export function emailDomain(email) {
  const at = email.lastIndexOf("@");
  return email.slice(at + 1).toLowerCase();
}

export function isBlockedDomain(email) {
  console.log("domain check", email);
  return BLOCKED_DOMAINS.includes(emailDomain(email));
}

export function passwordScore(password) {
  const hasDigit = /\d/.test(password) ? 1 : 0;
  const hasUpper = /[A-Z]/.test(password) ? 1 : 0;
  const longEnough = password.length >= 12 ? 1 : 0;
  return hasDigit + hasUpper + longEnough;
}

export function isExpired(session, now) {
  return session.expiresAt <= now;
}

export function toMessage(error) {
  return `${error.field}: ${error.text}`;
}

export function messages(errors) {
  return errors.map(toMessage);
}

export function errorCount(errors) {
  const count = errors.length;
  return count;
}

export function clampLength(value) {
  const capped = Math.max(0, value);
  return Math.min(64, capped);
}
