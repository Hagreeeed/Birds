package ua.birds.history;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import ua.birds.auth.UserAccount;

public interface RecognitionHistoryRepository extends JpaRepository<RecognitionHistory, UUID> {
    List<RecognitionHistory> findTop50ByUserOrderByCreatedAtDesc(UserAccount user);
    Optional<RecognitionHistory> findByIdAndUser(UUID id, UserAccount user);
    long deleteByUser(UserAccount user);
}
