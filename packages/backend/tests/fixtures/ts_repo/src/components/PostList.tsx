import React, { useState } from "react";
import type { Post } from "../models";
import { truncate } from "../utils";

interface PostListProps {
  posts: Post[];
  onSelect?: (post: Post) => void;
}

function PostItem({ post, onSelect }: { post: Post; onSelect?: (p: Post) => void }) {
  return (
    <article
      className="post-item"
      onClick={() => onSelect?.(post)}
      role="button"
      tabIndex={0}
    >
      <h4>{post.title}</h4>
      <p>{truncate(post.body, 120)}</p>
      <div className="post-tags">
        {post.tags.map((tag) => (
          <span key={tag} className="tag">
            {tag}
          </span>
        ))}
      </div>
    </article>
  );
}

export function PostList({ posts, onSelect }: PostListProps) {
  const [filter, setFilter] = useState("");

  const filtered = posts.filter(
    (p) =>
      p.title.toLowerCase().includes(filter.toLowerCase()) ||
      p.body.toLowerCase().includes(filter.toLowerCase())
  );

  return (
    <div className="post-list">
      <input
        type="search"
        placeholder="Filter posts…"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        aria-label="Filter posts"
      />
      {filtered.map((post) => (
        <PostItem key={post.id} post={post} onSelect={onSelect} />
      ))}
    </div>
  );
}

export default PostList;
