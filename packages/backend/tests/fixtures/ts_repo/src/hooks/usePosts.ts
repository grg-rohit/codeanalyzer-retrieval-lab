import { useEffect, useState, useCallback } from "react";
import type { Post } from "../models";
import { getPosts, createPost } from "../api";

interface UsePostsReturn {
  posts: Post[];
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
}

export function usePosts(): UsePostsReturn {
  const [posts, setPosts] = useState<Post[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getPosts();
      setPosts(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unknown error");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return { posts, loading, error, refresh };
}

export function usePostDetail(id: number | null) {
  const [post, setPost] = useState<Post | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (id === null) return;
    setLoading(true);
    import("../api")
      .then(({ getPost }) => getPost(id))
      .then(setPost)
      .finally(() => setLoading(false));
  }, [id]);

  return { post, loading };
}
