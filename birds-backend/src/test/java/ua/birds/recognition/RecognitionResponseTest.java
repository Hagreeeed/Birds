package ua.birds.recognition;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.junit.jupiter.api.Test;

class RecognitionResponseTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void omitsHistoryIdForAnonymousRecognition() {
        var response = new RecognitionResponse(
            json.createObjectNode().put("status", "confident"),
            null,
            null,
            List.of(),
            json.createArrayNode(),
            null
        );

        var tree = json.valueToTree(response);

        assertThat(tree.has("decision")).isTrue();
        assertThat(tree.has("winner")).isTrue();
        assertThat(tree.has("confidence")).isTrue();
        assertThat(tree.has("alternatives")).isTrue();
        assertThat(tree.has("modelRuns")).isTrue();
        assertThat(tree.has("historyId")).isFalse();
    }
}
