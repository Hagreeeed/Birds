package ua.birds.config;

import java.nio.file.Path;
import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "birds")
public record BirdsProperties(
    String aiUrl,
    Duration aiConnectTimeout,
    Duration aiReadTimeout,
    Path previewDatasetPath,
    String corsOrigins,
    String jwtSecret,
    long accessTokenMinutes,
    long refreshTokenDays
) {}
