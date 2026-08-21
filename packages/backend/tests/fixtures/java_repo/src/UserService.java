package com.example.app;

import java.util.ArrayList;
import java.util.List;

public class UserService {
    private List<User> users;

    public UserService() {
        this.users = new ArrayList<>();
    }

    public User createUser(String name, String email) {
        User user = new User(name, email);
        this.users.add(user);
        return user;
    }

    public int countUsers() {
        return this.users.size();
    }
}
