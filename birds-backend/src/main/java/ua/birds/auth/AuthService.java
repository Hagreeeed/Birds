package ua.birds.auth;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.HexFormat;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.userdetails.User;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.core.userdetails.UsernameNotFoundException;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;
import ua.birds.config.BirdsProperties;
import ua.birds.security.JwtService;

@Service
public class AuthService implements UserDetailsService {
    private static final String HASH_ALGORITHM = "SHA-256";

    private final UserAccountRepository users;
    private final RefreshTokenRepository refreshTokens;
    private final PasswordEncoder passwords;
    private final JwtService jwt;
    private final BirdsProperties properties;

    public AuthService(
        UserAccountRepository users,
        RefreshTokenRepository refreshTokens,
        PasswordEncoder passwords,
        JwtService jwt,
        BirdsProperties properties
    ) {
        this.users = users;
        this.refreshTokens = refreshTokens;
        this.passwords = passwords;
        this.jwt = jwt;
        this.properties = properties;
    }

    @Override
    public User loadUserByUsername(String email) throws UsernameNotFoundException {
        var account = users.findByEmailIgnoreCase(email)
            .orElseThrow(() -> new UsernameNotFoundException(email));
        return new User(account.getEmail(), account.getPasswordHash(), List.of());
    }

    @Transactional
    public Tokens register(String email, String password, String nickname) {
        String normalizedEmail = normalizeEmail(email);
        if (users.existsByEmailIgnoreCase(normalizedEmail)) {
            throw new ResponseStatusException(HttpStatus.CONFLICT, "Email already registered");
        }

        var account = new UserAccount(
            normalizedEmail,
            passwords.encode(password),
            nickname
        );
        return issue(users.save(account));
    }

    public Tokens login(String email, String password) {
        var account = users.findByEmailIgnoreCase(normalizeEmail(email))
            .orElseThrow(this::unauthorized);
        if (!passwords.matches(password, account.getPasswordHash())) {
            throw unauthorized();
        }
        return issue(account);
    }

    @Transactional
    public Tokens refresh(String token) {
        var stored = refreshTokens.findByTokenHash(hash(token))
            .orElseThrow(this::unauthorized);
        if (!stored.isActive()) {
            throw unauthorized();
        }

        stored.revoke();
        refreshTokens.save(stored);
        return issue(stored.getUser());
    }

    @Transactional
    public void logout(String token) {
        refreshTokens.findByTokenHash(hash(token)).ifPresent(stored -> {
            stored.revoke();
            refreshTokens.save(stored);
        });
    }

    public UserAccount account(String email) {
        return users.findByEmailIgnoreCase(normalizeEmail(email))
            .orElseThrow(this::unauthorized);
    }

    private Tokens issue(UserAccount account) {
        String rawRefresh = UUID.randomUUID() + "." + UUID.randomUUID();
        Instant expiresAt = Instant.now().plus(
            properties.refreshTokenDays(),
            ChronoUnit.DAYS
        );
        refreshTokens.save(new RefreshToken(account, hash(rawRefresh), expiresAt));
        return new Tokens(
            jwt.createAccessToken(account.getEmail()),
            rawRefresh,
            account.getEmail(),
            account.getNickname()
        );
    }

    private String hash(String token) {
        try {
            byte[] digest = MessageDigest.getInstance(HASH_ALGORITHM)
                .digest(token.getBytes(StandardCharsets.UTF_8));
            return HexFormat.of().formatHex(digest);
        } catch (NoSuchAlgorithmException exception) {
            throw new IllegalStateException(HASH_ALGORITHM + " is unavailable", exception);
        }
    }

    private String normalizeEmail(String email) {
        return email.trim().toLowerCase(Locale.ROOT);
    }

    private ResponseStatusException unauthorized() {
        return new ResponseStatusException(
            HttpStatus.UNAUTHORIZED,
            "Invalid credentials"
        );
    }

    public record Tokens(
        String accessToken,
        String refreshToken,
        String email,
        String nickname
    ) {}
}
