package com.example.app;

public class Animal extends Post implements Speaker {
    public Animal(String title, User author) {
        super(title, author);
    }

    public String speak() {
        return this.summary();
    }

    private static void helper() {
        System.out.println("helper");
    }
}
