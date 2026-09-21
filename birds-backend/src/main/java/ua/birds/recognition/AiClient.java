package ua.birds.recognition;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.web.client.RestTemplate;
import ua.birds.config.BirdsProperties;

@Service
public class AiClient {
    private final BirdsProperties properties;
    private final RestTemplate rest;

    public AiClient(BirdsProperties properties, RestTemplate rest) {
        this.properties = properties;
        this.rest = rest;
    }

    public JsonNode dualPredict(
        byte[] image,
        String filename,
        String contentType
    ) {
        var resource = new ByteArrayResource(image) {
            @Override
            public String getFilename() {
                return filename == null ? "bird.jpg" : filename;
            }
        };

        var fileHeaders = new HttpHeaders();
        fileHeaders.setContentType(MediaType.parseMediaType(
            contentType == null ? MediaType.IMAGE_JPEG_VALUE : contentType
        ));

        var body = new LinkedMultiValueMap<String, Object>();
        body.add("file", new HttpEntity<>(resource, fileHeaders));

        var headers = new HttpHeaders();
        headers.setContentType(MediaType.MULTIPART_FORM_DATA);

        JsonNode response = rest.postForObject(
            properties.aiUrl(),
            new HttpEntity<>(body, headers),
            JsonNode.class
        );
        if (response == null) {
            throw new IllegalStateException("AI service returned an empty response");
        }
        return response;
    }
}
