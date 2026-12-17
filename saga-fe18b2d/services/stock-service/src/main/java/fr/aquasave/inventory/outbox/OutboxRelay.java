package fr.aquasave.inventory.outbox;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.StringSerializer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import javax.sql.DataSource;
import java.sql.Connection;
import java.sql.SQLException;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;
import java.util.UUID;

/**
 * Kafka Outbox Relay for Inventory.
 * Reads unpublished events from the inventory.outbox table and publishes them to Kafka.
 */
@Component
public class OutboxRelay {

    private static final Logger log = LoggerFactory.getLogger(OutboxRelay.class);
    private static final ObjectMapper objectMapper = new ObjectMapper();

    private final DataSource dataSource;
    private final String kafkaBootstrap;
    private final int pollIntervalMs;
    private final int batchSize;

    private volatile boolean running = true;
    private KafkaProducer<String, String> producer;
    private ScheduledExecutorService scheduler;

    public OutboxRelay(DataSource dataSource) {
        this.dataSource = dataSource;
        this.kafkaBootstrap = System.getenv().getOrDefault("KAFKA_BOOTSTRAP", "kafka:9092");
        this.pollIntervalMs = Integer.parseInt(System.getenv().getOrDefault("OUTBOX_POLL_INTERVAL", "1000"));
        this.batchSize = Integer.parseInt(System.getenv().getOrDefault("OUTBOX_BATCH_SIZE", "100"));
    }

    @PostConstruct
    public void start() {
        if ("false".equalsIgnoreCase(System.getenv("OUTBOX_ENABLED"))) return;
        log.info("Starting Inventory Outbox Relay");
        log.info("Kafka: {}", kafkaBootstrap);
        log.info("Poll interval: {}ms, Batch size: {}", pollIntervalMs, batchSize);

        // Initialize Kafka producer
        Properties props = new Properties();
        props.put(ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, kafkaBootstrap);
        props.put(ProducerConfig.ACKS_CONFIG, "all");
        props.put(ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, "true");
        props.put(ProducerConfig.MAX_IN_FLIGHT_REQUESTS_PER_CONNECTION, 5);
        props.put(ProducerConfig.LINGER_MS_CONFIG, 5);
        props.put(ProducerConfig.COMPRESSION_TYPE_CONFIG, "gzip");
        props.put(ProducerConfig.KEY_SERIALIZER_CLASS_CONFIG, StringSerializer.class.getName());
        props.put(ProducerConfig.VALUE_SERIALIZER_CLASS_CONFIG, StringSerializer.class.getName());
        props.put(ProducerConfig.RETRIES_CONFIG, Integer.MAX_VALUE);
        props.put(ProducerConfig.DELIVERY_TIMEOUT_MS_CONFIG, 35000);

        try {
            producer = new KafkaProducer<>(props);

        } catch (Exception e) {
            log.warn("Kafka not available, outbox relay will not process events: {}", e.getMessage());
            producer = null;
            return;
        }

        // Start scheduled executor
        scheduler = Executors.newSingleThreadScheduledExecutor(r -> {
            Thread t = new Thread(r, "inventory-outbox-relay");
            t.setDaemon(true);
            return t;
        });

        scheduler.scheduleAtFixedRate(this::processOutbox, 0, pollIntervalMs, TimeUnit.MILLISECONDS);
    }

    @PreDestroy
    public void stop() {
        log.info("Stopping Inventory Outbox Relay");
        running = false;
        if (scheduler != null) {
            scheduler.shutdown();
            try {
                if (!scheduler.awaitTermination(30, TimeUnit.SECONDS)) {
                    scheduler.shutdownNow();
                }
            } catch (InterruptedException e) {
                scheduler.shutdownNow();
                Thread.currentThread().interrupt();
            }
        }
        if (producer != null) {
            producer.flush();
            producer.close();
        }
        log.info("Inventory Outbox Relay stopped");
    }

    private void processOutbox() {
        if (!running || producer == null) {
            return;
        }

        try (Connection conn = dataSource.getConnection()) {
            conn.setAutoCommit(false);
            for (int i = 0; running && i < batchSize; i++) {
                // Serialize publishers across JVMs. Never skip a locked predecessor.
                try (var lock = conn.prepareStatement("SELECT pg_try_advisory_xact_lock(731, 12)");
                     var result = lock.executeQuery()) {
                    result.next();
                    if (!result.getBoolean(1)) {
                        conn.rollback();
                        return;
                    }
                }
                try (var stmt = conn.prepareStatement("""
                        SELECT * FROM inventory.outbox WHERE NOT published AND rejected_at IS NULL
                        ORDER BY delivery_id LIMIT 1 FOR UPDATE
                        """); var rs = stmt.executeQuery()) {
                    if (!rs.next()) {
                        conn.commit();
                        return;
                    }
                    UUID id = rs.getObject("event_id", UUID.class);
                    try {
                        if (rs.getInt("schema_version") != 1) throw new IllegalArgumentException("Invalid version");
                        publishEvent(id, rs.getString("event_type"), rs.getTimestamp("event_time").toInstant(),
                                rs.getString("aggregate_id"), rs.getObject("correlation_id", UUID.class),
                                rs.getString("payload"));
                        markPublished(conn, id);
                    } catch (IllegalArgumentException | com.fasterxml.jackson.core.JsonProcessingException invalid) {
                        failure(conn, id, invalid, true);
                    } catch (java.util.concurrent.ExecutionException | org.apache.kafka.common.KafkaException unavailable) {
                        failure(conn, id, unavailable, false);
                        conn.commit();
                        return;
                    }
                    conn.commit();
                }
            }
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
        } catch (Exception e) {
            log.error("Outbox transaction failed", e);
        }
    }

    private void publishEvent(UUID id, String type, Instant time, String aggregate, UUID correlation, String json)
            throws com.fasterxml.jackson.core.JsonProcessingException, InterruptedException,
                   java.util.concurrent.ExecutionException {
        String topic = switch (type) {
            case "stock_reserved", "stock_released", "stock_confirmed", "stock_adjusted" -> "inventory.events";
            case "warehouse_stock_updated" -> "logistics.events";
            default -> throw new IllegalArgumentException("Unsupported event " + type);
        };
        var payload = objectMapper.readTree(json);
        boolean warehouse = topic.equals("logistics.events");
        var fields = warehouse ? List.of("warehouse_id", "stock_units", "capacity_units")
                : List.of("product_id", "warehouse_id", "quantity", "available_quantity");
        for (String field : fields) {
            var value = payload.path(field);
            if (!value.isIntegralNumber() || !value.canConvertToLong() || value.asLong() < 0
                    || (field.equals("capacity_units") && value.asLong() == 0)) {
                throw new IllegalArgumentException("Invalid " + field);
            }
        }
        if (!warehouse && !type.equals("stock_adjusted")) {
            UUID.fromString(payload.path("reservation_id").asText());
            if (!payload.path("order_id").isIntegralNumber()) throw new IllegalArgumentException("Invalid order_id");
        }
        String key = (warehouse ? "" : payload.get("product_id") + "-") + payload.get("warehouse_id");
        if (!key.equals(aggregate)) throw new IllegalArgumentException("Inconsistent aggregate");
        String value = objectMapper.writeValueAsString(Map.of("event_id", id, "event_type", type,
                "schema_version", 1, "event_time", time.toString(), "aggregate_id", aggregate,
                "correlation_id", correlation, "payload", payload));
        producer.send(new ProducerRecord<>(topic, key, value)).get();
    }

    private void failure(Connection conn, UUID id, Exception error, boolean permanent) throws SQLException {
        log.error("Outbox {} rejected={} reason={}", id, permanent, error.toString());
        try (var stmt = conn.prepareStatement("""
                UPDATE inventory.outbox SET attempts=attempts+1, last_error=?,
                rejected_at=CASE WHEN ? THEN clock_timestamp() END WHERE event_id=?
                """)) {
            stmt.setString(1, error.toString());
            stmt.setBoolean(2, permanent);
            stmt.setObject(3, id);
            stmt.executeUpdate();
        }
    }

    private void markPublished(Connection conn, UUID eventId) throws SQLException {
        String sql = "UPDATE inventory.outbox SET published = TRUE, published_at = NOW() WHERE event_id = ?";
        try (var stmt = conn.prepareStatement(sql)) {
            stmt.setObject(1, eventId);
            stmt.executeUpdate();
        }
    }

}
