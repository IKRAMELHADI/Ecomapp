package fr.aquasave.inventory.config;

import org.springframework.boot.availability.AvailabilityChangeEvent;
import org.springframework.boot.availability.ReadinessState;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@EnableScheduling
public class ReadinessStateUpdater {

    private final JdbcTemplate jdbcTemplate;
    private final ApplicationEventPublisher eventPublisher;

    public ReadinessStateUpdater(JdbcTemplate jdbcTemplate, ApplicationEventPublisher eventPublisher) {
        this.jdbcTemplate = jdbcTemplate;
        this.eventPublisher = eventPublisher;
    }

    @Scheduled(fixedRate = 10000)
    public void updateReadiness() {
        boolean ready = false;
        try {
            jdbcTemplate.queryForObject("SELECT 1", Integer.class);
            String jwtKey = System.getenv("AQUASAVE_JWT_SECRET");
            if (jwtKey != null && jwtKey.getBytes().length >= 32) {
                ready = true;
            }
        } catch (Exception ignored) {
        }
        AvailabilityChangeEvent.publish(eventPublisher, this, ready ? ReadinessState.ACCEPTING_TRAFFIC : ReadinessState.REFUSING_TRAFFIC);
    }
}
