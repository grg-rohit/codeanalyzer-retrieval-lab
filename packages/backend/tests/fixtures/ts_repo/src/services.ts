import type { User, Post } from "./models";
import { getUsers, getUser, getPosts, createPost } from "./api";

export class UserService {
  private cache = new Map<number, User>();

  async fetchUser(id: number): Promise<User> {
    if (this.cache.has(id)) return this.cache.get(id)!;
    const user = await getUser(id);
    this.cache.set(id, user);
    return user;
  }

  async fetchAll(): Promise<User[]> {
    const users = await getUsers();
    users.forEach((u) => this.cache.set(u.id, u));
    return users;
  }

  clearCache(): void {
    this.cache.clear();
  }
}

export class PostService {
  async fetchPosts(): Promise<Post[]> {
    return getPosts();
  }

  async newPost(title: string, body: string, authorId: number): Promise<Post> {
    return createPost({ title, body, authorId, tags: [] });
  }

  filterByAuthor(posts: Post[], authorId: number): Post[] {
    return posts.filter((p) => p.authorId === authorId);
  }
}
