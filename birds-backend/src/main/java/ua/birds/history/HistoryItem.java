package ua.birds.history;

import com.fasterxml.jackson.databind.JsonNode;
import java.time.Instant;
import java.util.UUID;
import ua.birds.catalog.SpeciesService.SpeciesDetail;

public sealed interface HistoryItem permits HistoryItem.Recognition, HistoryItem.Viewed {
    String type();
    UUID id();
    Instant createdAt();

    record Recognition(String type, UUID id, Instant createdAt, String decisionStatus, Double confidence,
                       SpeciesDetail winner, SpeciesDetail selected, String thumbnailBase64,
                       JsonNode aiSnapshot) implements HistoryItem {}

    record Viewed(String type, UUID id, Instant createdAt, SpeciesDetail species) implements HistoryItem {}
}
