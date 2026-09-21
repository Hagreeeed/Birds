package ua.birds.auth;

import jakarta.validation.Valid;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/auth")
public class AuthController {
    private final AuthService auth;

    public AuthController(AuthService auth) {
        this.auth = auth;
    }

    @PostMapping("/register")
    @ResponseStatus(HttpStatus.CREATED)
    AuthService.Tokens register(@Valid @RequestBody Credentials body) {
        return auth.register(body.email(), body.password(), body.nickname());
    }

    @PostMapping("/login")
    AuthService.Tokens login(@Valid @RequestBody Credentials body) {
        return auth.login(body.email(), body.password());
    }

    @PostMapping("/refresh")
    AuthService.Tokens refresh(@Valid @RequestBody Refresh body) {
        return auth.refresh(body.refreshToken());
    }

    @PostMapping("/logout")
    void logout(@Valid @RequestBody Refresh body) {
        auth.logout(body.refreshToken());
    }

    public record Credentials(
        @NotBlank @Email String email,
        @NotBlank @Size(min = 8, max = 100) String password,
        @Size(max = 80) String nickname
    ) {}

    public record Refresh(@NotBlank String refreshToken) {}
}
