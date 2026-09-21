package ua.birds.history;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.Base64;
import java.util.Comparator;
import java.util.List;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import ua.birds.auth.AuthService;
import ua.birds.catalog.SpeciesService;
import ua.birds.catalog.SpeciesService.SpeciesDetail;

@Service
public class HistoryService {
    private static final Logger logger = LoggerFactory.getLogger(HistoryService.class);
    private final AuthService auth;
    private final RecognitionHistoryRepository recognitions;
    private final SearchHistoryRepository searches;
    private final SpeciesViewHistoryRepository views;
    private final SpeciesService species;
    private final ObjectMapper json;

    public HistoryService(AuthService auth, RecognitionHistoryRepository recognitions,
                          SearchHistoryRepository searches, SpeciesViewHistoryRepository views,
                          SpeciesService species, ObjectMapper json) {
        this.auth = auth;
        this.recognitions = recognitions;
        this.searches = searches;
        this.views = views;
        this.species = species;
        this.json = json;
    }

    public void storeView(String email, int speciesId) {
        species.detail(speciesId);
        var user = auth.account(email);
        boolean sameAsLast = views.findFirstByUserOrderByCreatedAtDesc(user)
            .map(item -> item.getSpeciesId() == speciesId).orElse(false);
        if (!sameAsLast) views.save(new SpeciesViewHistory(user, speciesId));
    }

    public RecognitionHistory storeRecognition(String email, byte[] thumbnail, Integer winnerSpeciesId,
                                                 String status, Double confidence, String snapshot, String runIds) {
        return recognitions.save(new RecognitionHistory(auth.account(email), thumbnail, winnerSpeciesId,
            status, confidence, snapshot, runIds));
    }

    public List<HistoryItem> list(String email) {
        var user = auth.account(email);
        List<HistoryItem> rows = new ArrayList<>();
        recognitions.findTop50ByUserOrderByCreatedAtDesc(user).stream()
            .map(this::recognitionItem).forEach(rows::add);
        views.findTop50ByUserOrderByCreatedAtDesc(user).stream()
            .map(item -> new HistoryItem.Viewed("viewed", item.getId(), item.getCreatedAt(), safeSpecies(item.getSpeciesId())))
            .filter(item -> item.species() != null).forEach(rows::add);
        return rows.stream().sorted(Comparator.comparing(HistoryItem::createdAt).reversed()).limit(50).toList();
    }

    @Transactional
    public void clear(String email) {
        var user = auth.account(email);
        recognitions.deleteByUser(user);
        searches.deleteByUser(user);
        views.deleteByUser(user);
    }

    public HistoryItem.Recognition recognition(String email, UUID id) { return recognitionItem(owned(email, id)); }

    public HistoryItem.Recognition select(String email, UUID id, int speciesId) {
        species.detail(speciesId);
        var item = owned(email, id);
        item.select(speciesId);
        return recognitionItem(recognitions.save(item));
    }

    private RecognitionHistory owned(String email, UUID id) {
        return recognitions.findByIdAndUser(id, auth.account(email))
            .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
    }

    private HistoryItem.Recognition recognitionItem(RecognitionHistory item) {
        String thumbnail = item.getThumbnail() == null ? null : Base64.getEncoder().encodeToString(item.getThumbnail());
        return new HistoryItem.Recognition("recognition", item.getId(), item.getCreatedAt(),
            item.getDecisionStatus(), item.getConfidence(), safeSpecies(item.getWinnerSpeciesId()),
            safeSpecies(item.getSelectedSpeciesId()), thumbnail, snapshot(item));
    }

    private JsonNode snapshot(RecognitionHistory item) {
        try { return json.readTree(item.getAiSnapshot()); }
        catch (Exception exception) {
            logger.warn("Invalid AI snapshot in recognition history {}", item.getId());
            return json.createObjectNode();
        }
    }

    private SpeciesDetail safeSpecies(Integer id) {
        if (id == null) return null;
        try { return species.detail(id); }
        catch (ResponseStatusException exception) {
            logger.debug("Species {} referenced by history no longer exists", id);
            return null;
        }
    }
}
