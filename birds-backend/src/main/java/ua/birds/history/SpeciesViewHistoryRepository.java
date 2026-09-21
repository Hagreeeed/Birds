package ua.birds.history;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import ua.birds.auth.UserAccount;

public interface SpeciesViewHistoryRepository extends JpaRepository<SpeciesViewHistory, UUID> {
    List<SpeciesViewHistory> findTop50ByUserOrderByCreatedAtDesc(UserAccount user);
    Optional<SpeciesViewHistory> findFirstByUserOrderByCreatedAtDesc(UserAccount user);
    long deleteByUser(UserAccount user);
}
