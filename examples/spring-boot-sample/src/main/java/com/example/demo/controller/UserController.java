package com.example.demo.controller;

import com.example.demo.service.UserService;
import com.example.demo.model.User;

import org.springframework.web.bind.annotation.*;

import java.util.List;

/**
 * Sample controller — intentionally contains issues that the AI bot
 * is expected to detect and (where safe) auto-fix:
 *  - missing input validation
 *  - using a logger that is `System.out`
 *  - exposing internal Exception details
 *  - hardcoded API key (security)
 */
@RestController
@RequestMapping("/api/users")
public class UserController {

    // ❌ hardcoded secret
    private static final String API_KEY = "sk-live-1234567890abcdefABCDEF";

    private final UserService service;

    public UserController(UserService service) {
        this.service = service;
    }

    @GetMapping("/{id}")
    public User get(@PathVariable String id) {
        try {
            return service.findById(id);
        } catch (Exception e) {
            // ❌ swallowed exception + leaks internals via println
            e.printStackTrace();
            return null;
        }
    }

    @GetMapping("/search")
    public List<User> search(@RequestParam String name) {
        // ❌ passes user input directly to repository (potential SQLi via concatenation in service)
        return service.searchByName(name);
    }

    @PostMapping
    public User create(@RequestBody User user) {
        System.out.println("Creating user: " + user); // ❌ System.out instead of logger
        return service.save(user);
    }
}
