package fr.aquasave.inventory.outbox;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

/**
 * Kafka Outbox Relay for Inventory.
 * Reads unpublished events from the inventory.outbox table and publishes them to Kafka.
 */
@Component
public class OutboxRelay {

    private final JdbcTemplate jdbc;
    private volatile boolean running = true;

    public OutboxRelay(JdbcTemplate jdbc) {
        this.jdbc = new JdbcTemplate(jdbc.getDataSource());
    }

    @PostConstruct
    public void start() {
        // TODO: Implement Kafka producer and publishing logic
        // TODO: Start scheduled executor to process outbox
    }

    public void stop() {
        // TODO: Stop scheduled executor, close Kafka producer
    }

    private void processOutbox() {
        // TODO: Implement outbox processing
        // 1. SELECT ... FROM inventory.outbox WHERE NOT published FOR UPDATE SKIP LOCKED
        // 2. For each event, publish to Kafka
        // 3. Mark as published
    }
}