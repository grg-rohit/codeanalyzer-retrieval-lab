import { User } from "./models";

export async function fetchUser(id) {
  const response = await fetch(`/api/users/${id}`);
  const json = await response.json();
  return User.fromJSON(json);
}

export function logEvent(name, payload) {
  console.log(name, payload);
  recordMetric(name);
}

function recordMetric(name) {
  console.log("metric", name);
}
