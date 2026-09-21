package ua.birds.history;

import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;
import ua.birds.auth.UserAccount;

@Entity @Table(name = "recognition_history")
public class RecognitionHistory {
    @Id private UUID id;
    @ManyToOne(optional = false) @JoinColumn(name = "user_id") private UserAccount user;
    @Column(name = "created_at", nullable = false) private Instant createdAt;
    @Column(columnDefinition = "bytea") private byte[] thumbnail;
    @Column(name = "thumbnail_content_type") private String thumbnailContentType;
    @Column(name = "winner_species_id") private Integer winnerSpeciesId;
    @Column(name = "selected_species_id") private Integer selectedSpeciesId;
    @Column(name = "decision_status", nullable = false) private String decisionStatus;
    private Double confidence;
    @JdbcTypeCode(SqlTypes.JSON) @Column(name = "ai_snapshot", nullable = false, columnDefinition = "jsonb") private String aiSnapshot;
    @Column(name = "model_run_ids", nullable = false) private String modelRunIds;
    protected RecognitionHistory() {}
    public RecognitionHistory(UserAccount user, byte[] thumbnail, Integer winnerSpeciesId, String decisionStatus, Double confidence, String aiSnapshot, String modelRunIds) { this.id = UUID.randomUUID(); this.user = user; this.createdAt = Instant.now(); this.thumbnail = thumbnail; this.thumbnailContentType = "image/jpeg"; this.winnerSpeciesId = winnerSpeciesId; this.decisionStatus = decisionStatus; this.confidence = confidence; this.aiSnapshot = aiSnapshot; this.modelRunIds = modelRunIds; }
    public UUID getId() { return id; } public Instant getCreatedAt() { return createdAt; } public byte[] getThumbnail() { return thumbnail; }
    public Integer getWinnerSpeciesId() { return winnerSpeciesId; } public Integer getSelectedSpeciesId() { return selectedSpeciesId; }
    public String getDecisionStatus() { return decisionStatus; } public Double getConfidence() { return confidence; } public String getAiSnapshot() { return aiSnapshot; }
    public void select(int speciesId) { this.selectedSpeciesId = speciesId; }
}
