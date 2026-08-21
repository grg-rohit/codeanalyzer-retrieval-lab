import { useUser } from "./hooks";

export function UserCard(props) {
  const state = useUser(props.userId);
  renderCard(state);
  return state;
}

function renderCard(state) {
  console.log(state);
}

export const Avatar = (props) => {
  return props.url;
};
