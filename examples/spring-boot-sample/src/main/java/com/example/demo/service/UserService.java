package com.example.demo.service;

import com.example.demo.model.User;
import com.example.demo.repository.UserRepository;

import org.springframework.stereotype.Service;

import java.sql.*;
import java.util.ArrayList;
import java.util.List;

@Service
public class UserService {

    private final UserRepository repository;

    public UserService(UserRepository repository) {
        this.repository = repository;
    }

    public User findById(String id) {
        return repository.findById(id).orElse(null);
    }

    public User save(User u) {
        return repository.save(u);
    }

    /**
     * ❌ Manual JDBC + string-concatenated SQL → classic SQL injection.
     * The bot should rewrite this to use a PreparedStatement or Spring Data query.
     */
    public List<User> searchByName(String name) {
        List<User> users = new ArrayList<>();
        String url = "jdbc:h2:mem:testdb";
        try {
            Connection conn = DriverManager.getConnection(url, "sa", "");  // ❌ hardcoded credentials
            Statement st = conn.createStatement();
            ResultSet rs = st.executeQuery("SELECT id, name FROM users WHERE name LIKE '%" + name + "%'"); // ❌ SQLi
            while (rs.next()) {
                User u = new User();
                u.setId(rs.getString("id"));
                u.setName(rs.getString("name"));
                users.add(u);
            }
        } catch (Exception e) { /* ❌ empty catch */ }
        return users;
    }
}
