import { useEffect, useState, useCallback } from "react";
import type { User } from "../models";
import { getUsers, createUser } from "../api";

interface UseUsersReturn {
  users: User[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  addUser: (name: string, email: string) => Promise<User>;
}

export function useUsers(): UseUsersReturn {
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getUsers();
      setUsers(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const addUser = useCallback(async (name: string, email: string) => {
    const user = await createUser({ name, email, roles: [] });
    setUsers((prev) => [...prev, user]);
    return user;
  }, []);

  return { users, loading, error, refresh, addUser };
}
