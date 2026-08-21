export interface User {
  id: number;
  name: string;
  email: string;
  roles: string[];
}

export interface Post {
  id: number;
  title: string;
  body: string;
  authorId: number;
  tags: string[];
}

export interface Comment {
  id: number;
  postId: number;
  authorId: number;
  text: string;
}

export class UserEntity implements User {
  id: number;
  name: string;
  email: string;
  roles: string[];

  constructor(data: User) {
    this.id = data.id;
    this.name = data.name;
    this.email = data.email;
    this.roles = data.roles;
  }

  isAdmin(): boolean {
    return this.roles.includes("admin");
  }

  fullLabel(): string {
    return `${this.name} <${this.email}>`;
  }
}

export class PostEntity implements Post {
  id: number;
  title: string;
  body: string;
  authorId: number;
  tags: string[];

  constructor(data: Post) {
    this.id = data.id;
    this.title = data.title;
    this.body = data.body;
    this.authorId = data.authorId;
    this.tags = data.tags;
  }

  wordCount(): number {
    return this.body.split(/\s+/).length;
  }

  summary(maxWords = 20): string {
    return this.body.split(/\s+/).slice(0, maxWords).join(" ");
  }
}
