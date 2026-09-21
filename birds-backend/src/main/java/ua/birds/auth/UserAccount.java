package ua.birds.auth;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;

@Entity @Table(name = "app_users")
public class UserAccount {
    @Id private UUID id;
    @Column(nullable = false, unique = true) private String email;
    @Column(name = "password_hash", nullable = false) private String passwordHash;
    @Column(name = "nickname") private String nickname;
    @Column(name = "created_at", nullable = false) private Instant createdAt;
    protected UserAccount() {}
    public UserAccount(String email, String passwordHash, String nickname) { this.id = UUID.randomUUID(); this.email = email; this.passwordHash = passwordHash; this.nickname = normalize(nickname); this.createdAt = Instant.now(); }
    public UUID getId() { return id; } public String getEmail() { return email; } public String getPasswordHash() { return passwordHash; } public String getNickname() { return nickname; } public Instant getCreatedAt() { return createdAt; }
    public void rename(String nickname) { this.nickname = normalize(nickname); }
    private String normalize(String value) { if (value == null || value.isBlank()) return null; return value.trim(); }
}
