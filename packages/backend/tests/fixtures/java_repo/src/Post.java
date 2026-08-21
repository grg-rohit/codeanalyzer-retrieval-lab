package com.example.app;

public class Post {
    private String title;
    private User author;

    public Post(String title, User author) {
        this.title = title;
        this.author = author;
    }

    public String summary() {
        return this.title;
    }
}
