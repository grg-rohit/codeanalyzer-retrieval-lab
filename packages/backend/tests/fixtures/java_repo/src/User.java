package com.example.app;

import java.util.Objects;

public class User {
    private String name;
    private String email;
    public static int instanceCount = 0;

    public User(String name, String email) {
        this.name = name;
        this.email = email;
        instanceCount++;
    }

    public String getName() {
        return this.name;
    }

    public boolean isValidEmail() {
        return Objects.nonNull(this.email);
    }
}
