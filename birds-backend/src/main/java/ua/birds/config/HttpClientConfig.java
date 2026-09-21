package ua.birds.config;

import org.springframework.boot.web.client.RestTemplateBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.client.RestTemplate;

@Configuration
public class HttpClientConfig {
    @Bean
    RestTemplate aiRestTemplate(
        RestTemplateBuilder builder,
        BirdsProperties properties
    ) {
        return builder
            .setConnectTimeout(properties.aiConnectTimeout())
            .setReadTimeout(properties.aiReadTimeout())
            .build();
    }
}
