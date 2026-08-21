import { validateEmail } from "./validators";
import EventEmitter from "events";

export class User extends EventEmitter {
  constructor(name, email) {
    super();
    this.name = name;
    this.email = email;
  }

  isValidEmail() {
    return validateEmail(this.email);
  }

  static fromJSON(json) {
    return new User(json.name, json.email);
  }
}

export class Post {
  constructor(title, author) {
    this.title = title;
    this.author = author;
  }

  summary() {
    return this.title.slice(0, 50);
  }
}

export class Comment extends Post {
  constructor(title, author, parentPost) {
    super(title, author);
    this.parentPost = parentPost;
  }
}
