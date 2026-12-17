package fr.aquasave.inventory.catalog;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import fr.aquasave.inventory.repository.InventoryRepository;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.time.Duration;
import java.util.List;
import java.util.Properties;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.common.errors.WakeupException;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

// Stock initial d'un produit créé dans le catalogue : Catalog publie, Inventory écoute, aucun des deux n'appelle l'autre.
@Component
public class CatalogEventsListener {
    private static final Logger log = LoggerFactory.getLogger(CatalogEventsListener.class);
    private static final ObjectMapper json = new ObjectMapper();

    private final InventoryRepository repository;
    private volatile boolean running = true;
    private KafkaConsumer<String, String> consumer;
    private Thread thread;

    public CatalogEventsListener(InventoryRepository repository) {
        this.repository = repository;
    }

    @PostConstruct
    public void start() {
        if (!"true".equalsIgnoreCase(System.getenv("CATALOG_EVENTS_ENABLED"))) return;
        thread = new Thread(this::run, "inventory-catalog-events");
        thread.setDaemon(true);
        thread.start();
    }

    @PreDestroy
    public void stop() {
        running = false;
        if (consumer != null) consumer.wakeup();
    }

    private void run() {
        Properties props = new Properties();
        props.put(ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, System.getenv().getOrDefault("KAFKA_BOOTSTRAP", "kafka:9092"));
        props.put(ConsumerConfig.GROUP_ID_CONFIG, "inventory-initial-stock");
        props.put(ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest");
        props.put(ConsumerConfig.ENABLE_AUTO_COMMIT_CONFIG, "false");
        props.put(ConsumerConfig.KEY_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class.getName());
        props.put(ConsumerConfig.VALUE_DESERIALIZER_CLASS_CONFIG, StringDeserializer.class.getName());
        while (running) {
            try (var kafka = new KafkaConsumer<String, String>(props)) {
                consumer = kafka;
                kafka.subscribe(List.of("catalog.events"));
                while (running) {
                    var records = kafka.poll(Duration.ofSeconds(1));
                    for (var record : records) handle(record.value());
                    // Position validée après l'écriture en base : un événement relu ne crée rien de plus.
                    if (!records.isEmpty()) kafka.commitSync();
                }
            } catch (WakeupException stopping) {
                return;
            } catch (RuntimeException failure) {
                // Base ou Kafka indisponible : on repart de la dernière position validée.
                log.warn("catalog_events_retry reason={}", failure.getMessage());
                pause();
            }
        }
    }

    public void handle(String value) {
        JsonNode event;
        try {
            event = json.readTree(value);
        } catch (Exception unreadable) {
            log.warn("catalog_event_ignored reason=illisible");
            return;
        }
        String type = event.path("event_type").asText();
        JsonNode id = event.path("payload").path("product_id");
        if (!id.canConvertToInt() || id.asInt() < 1) {
            if (type.equals("product_created") || type.equals("product_deleted")) {
                log.warn("catalog_event_ignored type={} reason=product_id", type);
            }
            return;
        }
        int productId = id.asInt();
        if (type.equals("product_created") && repository.createEmptyStock(productId)) {
            log.info("initial_stock_created product_id={}", productId);
        } else if (type.equals("product_deleted")) {
            log.info("empty_stock_removed product_id={} rows={}", productId, repository.deleteEmptyStock(productId));
        }
    }

    private void pause() {
        try {
            Thread.sleep(5000);
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            running = false;
        }
    }
}
