import { fetchUser } from "./services";

export function useUser(id) {
  const state = { user: null, loading: true };
  fetchUser(id).then((user) => {
    state.user = user;
    state.loading = false;
  });
  return state;
}

export const useToggle = (initial) => {
  let value = initial;
  const toggle = () => {
    value = !value;
  };
  return [value, toggle];
};
