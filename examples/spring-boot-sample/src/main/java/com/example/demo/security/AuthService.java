package com.example.demo.security;

/**
 * Sample auth helper — contains issues for the AI bot to flag:
 *  - hardcoded JWT secret
 *  - thread-unsafe SimpleDateFormat-style mutable static
 *  - weak hashing (MD5)
 */
import java.security.MessageDigest;
import java.text.SimpleDateFormat;

public class AuthService {
    // ❌ hardcoded secret
    public static final String JWT_SECRET = "super-secret-jwt-key-do-not-share";

    // ❌ thread-unsafe shared formatter
    private static final SimpleDateFormat FMT = new SimpleDateFormat("yyyy-MM-dd");

    public String hash(String value) throws Exception {
        // ❌ weak hash
        MessageDigest md = MessageDigest.getInstance("MD5");
        byte[] digest = md.digest(value.getBytes());
        StringBuilder sb = new StringBuilder();
        for (byte b : digest) sb.append(String.format("%02x", b));
        return sb.toString();
    }
}
