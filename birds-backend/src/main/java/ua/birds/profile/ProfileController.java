package ua.birds.profile;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.security.Principal;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/profile")
public class ProfileController {
    private final ProfileService profiles;
    public ProfileController(ProfileService profiles) { this.profiles = profiles; }

    @GetMapping
    ProfileService.Profile view(Principal principal) { return profiles.view(principal.getName()); }

    @PatchMapping
    ProfileService.Profile rename(@Valid @RequestBody Rename body, Principal principal) {
        return profiles.rename(principal.getName(), body.nickname());
    }

    public record Rename(@NotBlank @Size(min = 2, max = 80) String nickname) {}
}
