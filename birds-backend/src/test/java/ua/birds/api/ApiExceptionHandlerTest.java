package ua.birds.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import jakarta.servlet.http.HttpServletRequest;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.server.ResponseStatusException;

class ApiExceptionHandlerTest {
    private final ApiExceptionHandler handler = new ApiExceptionHandler();
    private final HttpServletRequest request = mock(HttpServletRequest.class);

    @Test
    void preservesStatusReasonAndRequestPath() {
        when(request.getRequestURI()).thenReturn("/api/species/404");

        var response = handler.handleStatus(
            new ResponseStatusException(HttpStatus.NOT_FOUND, "Species not found"),
            request
        );

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().message()).isEqualTo("Species not found");
        assertThat(response.getBody().path()).isEqualTo("/api/species/404");
    }

    @Test
    void reportsUploadLimitWithStablePayload() {
        when(request.getRequestURI()).thenReturn("/api/recognitions");

        var response = handler.handleUploadLimit(
            new MaxUploadSizeExceededException(10 * 1024 * 1024),
            request
        );

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.PAYLOAD_TOO_LARGE);
        assertThat(response.getBody()).isNotNull();
        assertThat(response.getBody().status()).isEqualTo(413);
        assertThat(response.getBody().message()).contains("10 MB");
    }
}
