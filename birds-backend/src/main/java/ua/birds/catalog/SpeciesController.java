package ua.birds.catalog;

import java.security.Principal;
import java.time.Duration;
import java.util.List;
import org.springframework.core.io.Resource;
import org.springframework.http.CacheControl;
import org.springframework.http.MediaType;
import org.springframework.http.MediaTypeFactory;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import ua.birds.history.HistoryService;

@RestController
@RequestMapping("/api/species")
public class SpeciesController {
    private final SpeciesService species;
    private final HistoryService history;
    private final PreviewImageService previews;

    public SpeciesController(
        SpeciesService species,
        HistoryService history,
        PreviewImageService previews
    ) {
        this.species = species;
        this.history = history;
        this.previews = previews;
    }

    @GetMapping("/search")
    List<SpeciesService.SpeciesSummary> search(
        @RequestParam(defaultValue = "") String q,
        @RequestParam(defaultValue = "true") boolean save,
        Principal principal
    ) {
        if (q.trim().length() < 2) {
            return List.of();
        }

        var found = species.search(q);
        return found;
    }

    @GetMapping("/photos/{speciesName}/{filename:.+}")
    ResponseEntity<Resource> photo(
        @PathVariable String speciesName,
        @PathVariable String filename
    ) {
        Resource image = previews.load(speciesName, filename);
        MediaType contentType = MediaTypeFactory.getMediaType(image)
            .orElse(MediaType.APPLICATION_OCTET_STREAM);
        return ResponseEntity.ok()
            .cacheControl(CacheControl.maxAge(Duration.ofMinutes(5)).cachePublic())
            .contentType(contentType)
            .body(image);
    }

    @GetMapping("/{id}")
    SpeciesService.SpeciesDetail detail(@PathVariable int id) {
        return species.detail(id);
    }
}
