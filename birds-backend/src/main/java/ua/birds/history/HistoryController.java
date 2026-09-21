package ua.birds.history;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Positive;
import java.security.Principal;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/history")
public class HistoryController {
    private final HistoryService history;
    public HistoryController(HistoryService history) { this.history = history; }

    @GetMapping List<HistoryItem> list(Principal principal) { return history.list(principal.getName()); }

    @PostMapping("/views/{speciesId}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void view(@PathVariable @Positive int speciesId, Principal principal) {
        history.storeView(principal.getName(), speciesId);
    }

    @DeleteMapping
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void clear(Principal principal) { history.clear(principal.getName()); }

    @GetMapping("/recognitions/{id}")
    HistoryItem.Recognition detail(@PathVariable UUID id, Principal principal) {
        return history.recognition(principal.getName(), id);
    }

    @PatchMapping("/recognitions/{id}/selection")
    HistoryItem.Recognition select(@PathVariable UUID id, @Valid @RequestBody Selection body, Principal principal) {
        return history.select(principal.getName(), id, body.speciesId());
    }

    public record Selection(@Positive int speciesId) {}
}
