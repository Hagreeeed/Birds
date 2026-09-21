package ua.birds.recognition;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;
import java.util.UUID;
import ua.birds.catalog.SpeciesService.SpeciesDetail;

public record RecognitionResponse(
    JsonNode decision,
    SpeciesDetail winner,
    Double confidence,
    List<SpeciesDetail> alternatives,
    JsonNode modelRuns,
    UUID historyId
) {
    @Override
    @JsonInclude(JsonInclude.Include.NON_NULL)
    public UUID historyId() {
        return historyId;
    }
}
