package ua.birds.recognition;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.security.Principal;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;
import ua.birds.catalog.SpeciesService;
import ua.birds.catalog.SpeciesService.SpeciesDetail;
import ua.birds.history.HistoryService;

@Service
public class RecognitionService {
    private static final Logger logger = LoggerFactory.getLogger(RecognitionService.class);

    private final AiClient ai;
    private final SpeciesService species;
    private final HistoryService history;
    private final ThumbnailService thumbnails;
    private final ObjectMapper json;

    public RecognitionService(
        AiClient ai,
        SpeciesService species,
        HistoryService history,
        ThumbnailService thumbnails,
        ObjectMapper json
    ) {
        this.ai = ai;
        this.species = species;
        this.history = history;
        this.thumbnails = thumbnails;
        this.json = json;
    }

    public RecognitionResponse recognize(MultipartFile file, Principal principal) {
        validateImage(file);

        try {
            byte[] image = file.getBytes();
            JsonNode inference = ai.dualPredict(
                image,
                file.getOriginalFilename(),
                file.getContentType()
            );
            JsonNode winnerNode = inference.path("winner");
            Integer winnerId = nullableInt(winnerNode, "species_id");
            Double confidence = nullableDouble(winnerNode, "probability");
            SpeciesDetail winner = winnerId == null ? null : species.detail(winnerId);
            UUID historyId = storeHistory(
                principal,
                image,
                inference,
                winnerId,
                confidence
            );

            return new RecognitionResponse(
                inference.path("decision"),
                winner,
                confidence,
                alternatives(inference.path("alternatives")),
                inference.path("runs"),
                historyId
            );
        } catch (ResponseStatusException exception) {
            throw exception;
        } catch (Exception exception) {
            throw new ResponseStatusException(
                HttpStatus.BAD_GATEWAY,
                "AI prediction failed",
                exception
            );
        }
    }

    private void validateImage(MultipartFile file) {
        String contentType = file.getContentType();
        if (file.isEmpty() || contentType == null || !contentType.startsWith("image/")) {
            throw new ResponseStatusException(
                HttpStatus.UNPROCESSABLE_ENTITY,
                "Image file required"
            );
        }
    }

    private UUID storeHistory(
        Principal principal,
        byte[] image,
        JsonNode inference,
        Integer winnerId,
        Double confidence
    ) throws Exception {
        if (principal == null) {
            return null;
        }

        var saved = history.storeRecognition(
            principal.getName(),
            thumbnails.jpeg(image),
            winnerId,
            inference.path("decision").path("status").asText("unknown"),
            confidence,
            json.writeValueAsString(inference),
            runIds(inference.path("runs"))
        );
        return saved.getId();
    }

    private List<SpeciesDetail> alternatives(JsonNode predictions) {
        List<SpeciesDetail> result = new ArrayList<>();
        for (JsonNode prediction : predictions) {
            int speciesId = prediction.path("species_id").asInt();
            try {
                result.add(species.detail(speciesId));
            } catch (ResponseStatusException exception) {
                logger.debug("Ignoring stale species {} in model response", speciesId);
            }
        }
        return result;
    }

    private String runIds(JsonNode runs) {
        List<String> ids = new ArrayList<>();
        for (JsonNode run : runs) {
            ids.add(run.path("run_id").asText());
        }
        return String.join(",", ids);
    }

    private Integer nullableInt(JsonNode node, String field) {
        return node.hasNonNull(field) ? node.get(field).asInt() : null;
    }

    private Double nullableDouble(JsonNode node, String field) {
        return node.hasNonNull(field) ? node.get(field).asDouble() : null;
    }
}
