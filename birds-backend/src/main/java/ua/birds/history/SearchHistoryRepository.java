package ua.birds.history;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import ua.birds.auth.UserAccount;

public interface SearchHistoryRepository extends JpaRepository<SearchHistory, UUID> {
    List<SearchHistory> findTop50ByUserOrderByCreatedAtDesc(UserAccount user);
    Optional<SearchHistory> findFirstByUserOrderByCreatedAtDesc(UserAccount user);
    long deleteByUser(UserAccount user);
}
