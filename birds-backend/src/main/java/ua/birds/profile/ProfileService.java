package ua.birds.profile;

import java.time.Instant;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import ua.birds.auth.AuthService;
import ua.birds.auth.UserAccountRepository;

@Service
public class ProfileService {
    private final AuthService auth;
    private final UserAccountRepository users;
    private final JdbcTemplate jdbc;

    public ProfileService(AuthService auth, UserAccountRepository users, JdbcTemplate jdbc) {
        this.auth = auth;
        this.users = users;
        this.jdbc = jdbc;
    }

    public Profile view(String email) {
        var user = auth.account(email);
        var stats = jdbc.queryForMap("""
            select
              (select count(*) from recognition_history where user_id = ?) as recognitions,
              (select count(*) from search_history where user_id = ?) as searches,
              (select count(*) from species_view_history where user_id = ?) as views,
              (select count(distinct coalesce(selected_species_id, winner_species_id))
                 from recognition_history where user_id = ? and coalesce(selected_species_id, winner_species_id) is not null) as species,
              (select count(distinct activity_date) from (
                 select created_at::date activity_date from recognition_history where user_id = ?
                 union select created_at::date activity_date from search_history where user_id = ?
                 union select created_at::date activity_date from species_view_history where user_id = ?
               ) activity) as days
            """, user.getId(), user.getId(), user.getId(), user.getId(), user.getId(), user.getId(), user.getId());
        return new Profile(user.getEmail(), user.getNickname(), user.getCreatedAt(),
            ((Number) stats.get("recognitions")).longValue(), ((Number) stats.get("searches")).longValue(), ((Number) stats.get("views")).longValue(),
            ((Number) stats.get("species")).longValue(), ((Number) stats.get("days")).longValue());
    }

    @Transactional
    public Profile rename(String email, String nickname) {
        var user = auth.account(email);
        user.rename(nickname);
        users.save(user);
        return view(email);
    }

    public record Profile(String email, String nickname, Instant createdAt, long recognitionCount,
                          long searchCount, long viewCount, long speciesCount, long activeDays) {}
}
