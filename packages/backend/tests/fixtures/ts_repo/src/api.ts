import type { User, Post, Comment } from "./models";

const BASE = "/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, init);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

export async function getUsers(): Promise<User[]> {
  return request<User[]>("/users");
}

export async function getUser(id: number): Promise<User> {
  return request<User>(`/users/${id}`);
}

export async function createUser(data: Omit<User, "id">): Promise<User> {
  return request<User>("/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function getPosts(): Promise<Post[]> {
  return request<Post[]>("/posts");
}

export async function getPost(id: number): Promise<Post> {
  return request<Post>(`/posts/${id}`);
}

export async function createPost(data: Omit<Post, "id">): Promise<Post> {
  return request<Post>("/posts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function getComments(postId: number): Promise<Comment[]> {
  return request<Comment[]>(`/posts/${postId}/comments`);
}
