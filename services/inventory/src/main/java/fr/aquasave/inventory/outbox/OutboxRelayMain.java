package fr.aquasave.inventory.outbox;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.StringSerializer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.PreparedStatement;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.HashMap;
import java.util.Map;
import java.util.Properties;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

/**
 * Standalone Kafka Outbox Relay for Inventory.
 * Reads unpublished events from the inventory.outbox table and publishes them to Kafka.
 * Runs as a standalone process (not Spring-managed).
 */
public class OutboxRelayMain {

    private static final Logger log = LoggerFactory.getLogger(OutboxRelayMain.class);
    private static final ObjectMapper objectMapper = new ObjectMapper();
    private static final DateTimeFormatter ISO_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSS'Z'").withZone(ZoneOffset.UTC);

    private final DataSource dataSource;
    private final String kafkaBootstrap;
    private final int pollIntervalMs;
    private final int batchSize;
    private final int maxAttempts;

    private volatile boolean running = true;
    private KafkaProducer<String, String> producer;

    public OutboxRelayMain(DataSource dataSource, String kafkaBootstrap, int pollIntervalMs, int batchSize, int maxAttempts) {
        this.dataSource = dataSource;
        this.kafkaBootstrap = kafkaBootstrap;
        this.pollIntervalMs = pollIntervalMs;
        this.batchSize = batchSize;
        this.maxAttempts = maxAttempts;
    }

    public void start() {
        log.info("Starting Inventory Outbox Relay (standalone)");
        log.info("Kafka: {}", kafkaBootstrap);
        log.info("Poll interval: {}ms, Batch size: {}", pollIntervalMs, batchSize);

        // Initialize Kafka producer
        Properties props = new Properties();
        props.put(ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, kafkaBootstrap);
        props.put(ProducerConfig.ACKS_CONFIG, "all");
        props.put(ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, "true");
        props.put(ProducerConfig.MAX_IN_FLIGHT_REQUESTS_PER_CONNECTION, 5);
        props.put(ProducerConfig.LINGER_MS_CONFIG, 5);
        props.put(ProducerConfig.COMPRESSION_TYPE_CONFIG, "snappy");
        props.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class.getName());
        props.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class.getName());
        props.put(ProducerConfig.RETRIES_CONFIG, Integer.MAX_VALUE);
        props.put(ProducerConfig.DELIVERY_TIMEOUT_MS_CONFIG, 30000);

        try {
            producer = new KafkaProducer<>(props);
            // Test connection by getting metadata
            producer.partitionsFor("inventory.events");
        } catch (Exception e) {
            log.error("Failed to initialize Kafka producer: {}", e.getMessage());
            throw new RuntimeException("Failed to initialize Kafka producer", e);
        }

        // Main processing loop
        while (running) {
            processOutbox();
            try {
                Thread.sleep(pollIntervalMs);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }
    }

    public void stop() {
        log.info("Stopping Inventory Outbox Relay");
        running = false;
        if (producer != null) {
            producer.flush();
            producer.close();
        }
        if (dataSource instanceof HikariDataSource) {
            ((HikariDataSource) dataSource).close();
        }
        log.info("Inventory Outbox Relay stopped");
    }

    private void processOutbox() {
        Connection conn = null;
        try {
            conn = dataSource.getConnection();
            conn.setAutoCommit(false);

            // Fetch unpublished events
            String selectSql = """
                SELECT event_id, event_type, event_time, aggregate_id, correlation_id, payload, attempts
                FROM inventory.outbox
                WHERE NOT published
                ORDER BY event_time
                LIMIT ?
                FOR UPDATE SKIP LOCKED
                """;

            try (PreparedStatement stmt = conn.prepareStatement(selectSql)) {
                stmt.setInt(1, batchSize);
                try (ResultSet rs = stmt.executeQuery()) {
                    while (rs.next()) {
                        UUID eventId = UUID.fromString(rs.getString("event_id"));
                        String eventType = rs.getString("event_type");
                        Instant eventTime = rs.getTimestamp("event_time").toInstant();
                        String aggregateId = rs.getString("aggregate_id");
                        UUID correlationId = UUID.fromString(rs.getString("correlation_id"));
                        String payloadJson = rs.getString("payload");
                        int attempts = rs.getInt("attempts");

                        try {
                            publishEvent(eventId, eventType, eventTime, aggregateId, correlationId, payloadJson);
                            markPublished(conn, eventId);
                            conn.commit();
                            log.info("Published {} for aggregate {}", eventType, aggregateId);
                        } catch (Exception e) {
                            conn.rollback();
                            incrementAttempts(conn, eventId, e.getMessage());
                            conn.commit();
                            log.error("Failed to publish event {}: {}", eventId, e.getMessage());
                        }
                    }
                }
            }
        } catch (Exception e) {
            log.error("Error processing outbox: {}", e.getMessage(), e);
        } finally {
            if (conn != null) {
                try {
                    conn.close();
                } catch (SQLException e) {
                    log.error("Failed to close connection", e);
                }
            }
        }
    }

    private void publishEvent(UUID eventId, String eventType, Instant eventTime, String aggregateId, UUID correlationId, String payloadJson) {
        String topic;
        switch (eventType) {
            case "stock_reserved":
            case "stock_confirmed":
            case "stock_released":
                topic = "inventory.events";
                break;
            default:
                log.warn("Unknown event type: {}", eventType);
                return;
        }

        Map<String, Object> eventPayload = new HashMap<>();
        eventPayload.put("event_id", eventId.toString());
        eventPayload.put("event_type", eventType);
        eventPayload.put("schema_version", 1);
        eventPayload.put("event_time", ISO_FORMATTER.format(eventTime));
        eventPayload.put("aggregate_id", aggregateId);
        eventPayload.put("correlation_id", correlationId.toString());

        // Parse the payload JSON and add it
        Map<String, Object> payload;
        try {
            payload = objectMapper.readValue(payloadJson, Map.class);
        } catch (Exception e) {
            throw new RuntimeException("Failed to parse payload JSON", e);
        }
        eventPayload.put("payload", payload);

        String value;
        try {
            value = objectMapper.writeValueAsString(eventPayload);
        } catch (Exception e) {
            throw new RuntimeException("Failed to serialize event", e);
        }

        ProducerRecord<String, String> record = new ProducerRecord<>(topic, aggregateId, value);
        try {
            producer.send(record).get(10, TimeUnit.SECONDS);
        } catch (Exception e) {
            throw new RuntimeException("Failed to publish to Kafka", e);
        }
    }

    private void markPublished(Connection conn, UUID eventId) throws SQLException {
        String sql = "UPDATE inventory.outbox SET published = TRUE, published_at = NOW() WHERE event_id = ?";
        try (PreparedStatement stmt = conn.prepareStatement(sql)) {
            stmt.setString(1, eventId.toString());
            stmt.executeUpdate();
        }
    }

    private void incrementAttempts(Connection conn, UUID eventId, String errorMsg) throws SQLException {
        String sql = "UPDATE inventory.outbox SET attempts = attempts + 1, last_error = ? WHERE event_id = ?";
        try (PreparedStatement stmt = conn.prepareStatement(sql)) {
            stmt.setString(1, errorMsg != null ? errorMsg : "Unknown error");
            stmt.setString(2, eventId.toString());
            stmt.executeUpdate();
        }
    }

    public static void main(String[] args) {
        // Configuration from environment
        String kafkaBootstrap = System.getenv().getOrDefault("KAFKA_BOOTSTRAP", "kafka:9092");
        String jdbcUrl = System.getenv().getOrDefault("INVENTORY_DB_URL", "jdbc:postgresql://postgres:5432/aquasave");
        String jdbcUser = System.getenv().getOrDefault("INVENTORY_DB_USER", "inventory_service");
        String jdbcPassword = System.getenv().getOrDefault("INVENTORY_DB_PASSWORD", "");
        int pollIntervalMs = Integer.parseInt(System.getenv().getOrDefault("OUTBOX_POLL_INTERVAL", "1000"));
        int batchSize = Integer.parseInt(System.getenv().getOrDefault("OUTBOX_BATCH_SIZE", "100"));
        int maxAttempts = Integer.parseInt(System.getenv().getOrDefault("OUTBOX_MAX_ATTEMPTS", "10"));

        // Create DataSource
        HikariConfig config = new HikariConfig();
        config.setJdbcUrl(jdbcUrl);
        config.setUsername(jdbcUser);
        config.setPassword(jdbcPassword);
        config.setMaximumPoolSize(5);
        config.setConnectionTimeout(3000);
        config.setIdleTimeout(300000);
        config.setMaxLifetime(600000);
        HikariDataSource dataSource = new HikariDataSource(config);

        OutboxRelayMain relay = new OutboxRelayMain(dataSource, kafkaBootstrap, pollIntervalMs, batchSize, maxAttempts);

        // Signal handling for graceful shutdown
        Runtime.getRuntime().addShutdownHook(new Thread(relay::stop));

        try {
            relay.start();
        } catch (Exception e) {
            log.error("Fatal error in Outbox Relay", e);
            System.exit(1);
        }
    }
}