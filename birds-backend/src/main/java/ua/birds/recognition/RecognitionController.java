package ua.birds.recognition;

import java.security.Principal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestPart;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

@RestController
@RequestMapping("/api/recognitions")
public class RecognitionController {
    private final RecognitionService recognition;

    public RecognitionController(RecognitionService recognition) {
        this.recognition = recognition;
    }

    @PostMapping
    RecognitionResponse recognize(
        @RequestPart("file") MultipartFile file,
        Principal principal
    ) {
        return recognition.recognize(file, principal);
    }
}
