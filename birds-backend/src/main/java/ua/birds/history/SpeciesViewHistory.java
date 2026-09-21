package ua.birds.history;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;
import ua.birds.auth.UserAccount;

@Entity
@Table(name = "species_view_history")
public class SpeciesViewHistory {
    @Id private UUID id;
    @ManyToOne(optional = false) @JoinColumn(name = "user_id") private UserAccount user;
    @Column(name = "species_id", nullable = false) private int speciesId;
    @Column(name = "created_at", nullable = false) private Instant createdAt;

    protected SpeciesViewHistory() {}
    public SpeciesViewHistory(UserAccount user, int speciesId) {
        this.id = UUID.randomUUID(); this.user = user; this.speciesId = speciesId; this.createdAt = Instant.now();
    }
    public UUID getId() { return id; }
    public int getSpeciesId() { return speciesId; }
    public Instant getCreatedAt() { return createdAt; }
}
