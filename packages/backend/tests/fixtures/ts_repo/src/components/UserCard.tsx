import React from "react";
import type { User } from "../models";

interface UserCardProps {
  user: User;
  onDelete?: (id: number) => void;
  compact?: boolean;
}

export function UserCard({ user, onDelete, compact = false }: UserCardProps) {
  return (
    <div className={`card ${compact ? "card--compact" : ""}`}>
      <h3>{user.name}</h3>
      {!compact && <p>{user.email}</p>}
      {user.roles.map((role) => (
        <span key={role} className="badge">
          {role}
        </span>
      ))}
      {onDelete && (
        <button onClick={() => onDelete(user.id)} aria-label="Delete user">
          Delete
        </button>
      )}
    </div>
  );
}

export default UserCard;
