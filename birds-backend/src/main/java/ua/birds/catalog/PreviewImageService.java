package ua.birds.catalog;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.util.UriUtils;
import ua.birds.config.BirdsProperties;

@Service
public class PreviewImageService {
    private static final int MAX_PHOTOS = 10;
    private static final Pattern PHOTO_FILENAME = Pattern.compile(
        "\\d+\\.(?:jpg|jpeg|png)",
        Pattern.CASE_INSENSITIVE
    );

    private final Path root;

    public PreviewImageService(BirdsProperties properties) {
        this.root = properties.previewDatasetPath().toAbsolutePath().normalize();
    }

    public List<String> urls(String speciesName) {
        Path directory = speciesDirectory(speciesName);
        if (!Files.isDirectory(directory)) {
            return List.of();
        }

        try (Stream<Path> files = Files.list(directory)) {
            return files
                .filter(Files::isRegularFile)
                .filter(path -> PHOTO_FILENAME.matcher(path.getFileName().toString()).matches())
                .sorted(Comparator
                    .comparingLong(this::photoId)
                    .thenComparing(path -> path.getFileName().toString()))
                .limit(MAX_PHOTOS)
                .map(path -> publicUrl(speciesName, path.getFileName().toString()))
                .toList();
        } catch (IOException exception) {
            throw new IllegalStateException(
                "Unable to read preview images for " + speciesName,
                exception
            );
        }
    }

    public Resource load(String speciesName, String filename) {
        if (!PHOTO_FILENAME.matcher(filename).matches()) {
            throw notFound();
        }

        Path directory = speciesDirectory(speciesName);
        Path image = directory.resolve(filename).normalize();
        if (!image.startsWith(directory) || !Files.isRegularFile(image)) {
            throw notFound();
        }
        return new FileSystemResource(image);
    }

    private Path speciesDirectory(String speciesName) {
        Path directory = root.resolve(speciesName).normalize();
        if (!directory.startsWith(root)) {
            throw notFound();
        }
        return directory;
    }

    private String publicUrl(String speciesName, String filename) {
        return "/api/species/photos/"
            + UriUtils.encodePathSegment(speciesName, StandardCharsets.UTF_8)
            + "/"
            + UriUtils.encodePathSegment(filename, StandardCharsets.UTF_8);
    }

    private long photoId(Path path) {
        String filename = path.getFileName().toString().toLowerCase(Locale.ROOT);
        int extension = filename.lastIndexOf('.');
        try {
            return Long.parseLong(filename.substring(0, extension));
        } catch (NumberFormatException exception) {
            return Long.MAX_VALUE;
        }
    }

    private ResponseStatusException notFound() {
        return new ResponseStatusException(HttpStatus.NOT_FOUND, "Preview image not found");
    }
}
