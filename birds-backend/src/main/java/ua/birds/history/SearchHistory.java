package ua.birds.history;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;
import ua.birds.auth.UserAccount;

@Entity @Table(name = "search_history")
public class SearchHistory {
    @Id private UUID id;
    @ManyToOne(optional = false) @JoinColumn(name = "user_id") private UserAccount user;
    @Column(nullable = false) private String query;
    @Column(name = "result_count", nullable = false) private int resultCount;
    @Column(name = "created_at", nullable = false) private Instant createdAt;
    protected SearchHistory() {}
    public SearchHistory(UserAccount user, String query, int resultCount) { this.id = UUID.randomUUID(); this.user = user; this.query = query; this.resultCount = resultCount; this.createdAt = Instant.now(); }
    public UUID getId() { return id; } public String getQuery() { return query; } public int getResultCount() { return resultCount; } public Instant getCreatedAt() { return createdAt; }
}
