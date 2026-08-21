const EMAIL_PATTERN = /^[^@]+@[^@]+\.[^@]+$/;

export function validateEmail(email) {
  return EMAIL_PATTERN.test(email);
}

export function validateLength(value, min, max) {
  const len = value.length;
  return len >= min && len <= max;
}

export const isNonEmpty = (value) => value != null && value.length > 0;
