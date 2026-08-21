export class ValidationError extends Error {
  constructor(public field: string, message: string) {
    super(`${field}: ${message}`);
    this.name = "ValidationError";
  }
}

export function validateEmail(email: string): string {
  const pattern = /^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$/;
  if (!pattern.test(email)) {
    throw new ValidationError("email", `Invalid email: ${email}`);
  }
  return email.toLowerCase();
}

export function validateRequired<T>(value: T, field: string): T {
  if (value === null || value === undefined || value === "") {
    throw new ValidationError(field, "This field is required");
  }
  return value;
}

export function validateRange(value: number, lo: number, hi: number, field: string): number {
  if (value < lo || value > hi) {
    throw new ValidationError(field, `Must be between ${lo} and ${hi}`);
  }
  return value;
}

export function validatePassword(password: string, minLength = 8): string {
  if (password.length < minLength) {
    throw new ValidationError("password", `Must be at least ${minLength} characters`);
  }
  return password;
}
