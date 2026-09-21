package ua.birds.catalog;

import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

@Service
public class SpeciesService {
    private final JdbcTemplate jdbc;
    private final PreviewImageService previews;

    public SpeciesService(JdbcTemplate jdbc, PreviewImageService previews) {
        this.jdbc = jdbc;
        this.previews = previews;
    }

    public List<SpeciesSummary> search(String query) {
        String cleanQuery = query.trim();
        String pattern = "%" + cleanQuery + "%";

        return jdbc.query("""
            SELECT s.id, s.name, s.common_name, s.common_name_ua, s.conservation_status
            FROM species s
            WHERE s.name ILIKE ?
               OR COALESCE(s.common_name, '') ILIKE ?
               OR COALESCE(s.common_name_ua, '') ILIKE ?
            ORDER BY
                CASE
                    WHEN COALESCE(s.common_name_ua, s.common_name, s.name) ILIKE ?
                    THEN 0
                    ELSE 1
                END,
                COALESCE(s.common_name_ua, s.common_name, s.name)
            LIMIT 20
            """,
            (result, row) -> {
                String latinName = result.getString(2);
                return new SpeciesSummary(
                    result.getInt(1),
                    latinName,
                    result.getString(3),
                    result.getString(4),
                    result.getString(5),
                    firstPreview(latinName)
                );
            },
            pattern,
            pattern,
            pattern,
            cleanQuery + "%"
        );
    }

    public SpeciesDetail detail(int id) {
        List<SpeciesDetail> result = jdbc.query("""
            SELECT
                id,
                name,
                common_name,
                common_name_ua,
                order_name,
                order_name_ua,
                family_name,
                family_name_ua,
                conservation_status,
                description_ua,
                fun_facts_ua,
                habitat_ua,
                size_category,
                migratory,
                wiki_url
            FROM species
            WHERE id = ?
            """,
            (row, index) -> {
                String latinName = row.getString(2);
                return new SpeciesDetail(
                    row.getInt(1),
                    latinName,
                    row.getString(3),
                    row.getString(4),
                    row.getString(5),
                    row.getString(6),
                    row.getString(7),
                    row.getString(8),
                    row.getString(9),
                    row.getString(10),
                    row.getString(11),
                    row.getString(12),
                    row.getString(13),
                    row.getObject(14, Boolean.class),
                    row.getString(15),
                    previews.urls(latinName)
                );
            },
            id
        );

        if (result.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Species not found");
        }
        return result.getFirst();
    }

    private String firstPreview(String latinName) {
        return previews.urls(latinName).stream().findFirst().orElse(null);
    }

    public record SpeciesSummary(
        int id,
        String latinName,
        String commonName,
        String commonNameUa,
        String conservationStatus,
        String photoUrl
    ) {}

    public record SpeciesDetail(
        int id,
        String latinName,
        String commonName,
        String commonNameUa,
        String orderName,
        String orderNameUa,
        String familyName,
        String familyNameUa,
        String conservationStatus,
        String descriptionUa,
        String funFactsUa,
        String habitatUa,
        String sizeCategory,
        Boolean migratory,
        String wikiUrl,
        List<String> photos
    ) {}
}
