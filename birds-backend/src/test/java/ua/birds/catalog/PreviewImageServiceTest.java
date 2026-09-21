package ua.birds.catalog;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import ua.birds.config.BirdsProperties;

class PreviewImageServiceTest {
    @TempDir
    Path root;

    @Test
    void returnsAtMostTenPhotosInNumericOrder() throws Exception {
        Path species = Files.createDirectory(root.resolve("Test species"));
        for (String filename : List.of(
            "100.jpg",
            "2.jpg",
            "30.jpg",
            "4.jpg",
            "5.jpg",
            "6.jpg",
            "7.jpg",
            "8.jpg",
            "9.jpg",
            "10.jpg",
            "11.jpg",
            "notes.txt"
        )) {
            Files.writeString(species.resolve(filename), "test");
        }

        var properties = new BirdsProperties(
            "http://trainer",
            Duration.ofSeconds(1),
            Duration.ofSeconds(1),
            root,
            "*",
            "test-secret",
            20,
            30
        );
        var previews = new PreviewImageService(properties);

        assertThat(previews.urls("Test species"))
            .hasSize(10)
            .first()
            .asString()
            .endsWith("/2.jpg");
        assertThat(previews.urls("Test species"))
            .last()
            .asString()
            .endsWith("/30.jpg");
    }
}
