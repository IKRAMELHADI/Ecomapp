package fr.aquasave.inventory;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.assertj.core.api.Assertions.within;

import com.jayway.jsonpath.JsonPath;
import fr.aquasave.inventory.allocation.AllocationExclusionReason;
import fr.aquasave.inventory.allocation.AllocationStrategyType;
import fr.aquasave.inventory.allocation.CandidateEvaluation;
import fr.aquasave.inventory.service.AllocationService;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.postgresql.PostgreSQLContainer;

@Testcontainers
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class InventoryIntegrationTest {
    @Container
    static final PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:16")
            .withDatabaseName("aquasave").withUsername("aquasave");
    static final String servicePassword = UUID.randomUUID().toString();

    static final String jwtSecret = UUID.randomUUID().toString();

    static String auth(String role) {
        return authRoles(role);
    }

    static String authRoles(String... roles) {
        return authClaims(java.util.Map.of("roles", List.of(roles)));
    }

    static String authClaims(java.util.Map<String, Object> claimsMap) {
        try {
            var now = java.time.Instant.now();
            var builder = new com.nimbusds.jwt.JWTClaimsSet.Builder().subject("test").issuer("aquasave-auth")
                    .audience("aquasave-api").issueTime(java.util.Date.from(now))
                    .expirationTime(java.util.Date.from(now.plusSeconds(600)));
            claimsMap.forEach(builder::claim);
            var claims = builder.build();
            var jwt = new com.nimbusds.jwt.SignedJWT(new com.nimbusds.jose.JWSHeader(com.nimbusds.jose.JWSAlgorithm.HS256),claims);
            jwt.sign(new com.nimbusds.jose.crypto.MACSigner(jwtSecret));
            return "Bearer " + jwt.serialize();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) throws Exception {
        // Reuse the repository's real schema and grants in the disposable database only.
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            var directory = Path.of(System.getProperty("aquasave.root"), "database", "postgres");
            for (String file : new String[]{"00_schema_snapshot.sql", "03_create_roles.sql", "05_partitioning.sql", "10_inventory_outbox.sql", "12_inventory_delivery.sql", "15_smartstock.sql"}) {
                String sql = Files.readString(directory.resolve(file)).lines()
                        .filter(line -> !line.startsWith("\\"))
                        .collect(Collectors.joining("\n"));
                statement.execute(sql);
            }
            statement.execute("ALTER ROLE inventory_service PASSWORD '" + servicePassword + "'");
        }
        properties.add("AQUASAVE_JWT_SECRET", () -> jwtSecret);
        properties.add("spring.datasource.url", postgres::getJdbcUrl);
        properties.add("spring.datasource.username", () -> "inventory_service");
        properties.add("spring.datasource.password", () -> servicePassword);
    }

    @LocalServerPort int port;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;
    @Autowired AllocationService allocationService;
    @Autowired fr.aquasave.inventory.catalog.CatalogEventsListener catalogEvents;
    final HttpClient http = HttpClient.newHttpClient();

    @BeforeEach
    void fixtures() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("""
                    TRUNCATE inventory.outbox, inventory.stock_reservations, inventory.stock, inventory.warehouses RESTART IDENTITY CASCADE;
                    INSERT INTO inventory.warehouses(id, name, capacity_units)
                    VALUES (1, 'Paris', 100), (2, 'Lyon', 200);
                    SELECT setval('inventory.warehouses_id_seq', 2);
                    INSERT INTO inventory.stock(product_id, warehouse_id, quantity, reserved_quantity)
                    VALUES (101, 1, 10, 2), (101, 2, 5, 5), (102, 1, 0, 0);
                    """);
        }
    }

    HttpRequest.Builder authorized(URI uri) {
        return HttpRequest.newBuilder(uri).header("Authorization", auth("logistics"));
    }

    String catalogEvent(String type, Object productId) {
        return "{\"event_type\":\"" + type + "\",\"payload\":{\"product_id\":" + productId + "}}";
    }

    List<String> stockOf(int productId) {
        return jdbc.queryForList("SELECT warehouse_id || ':' || quantity FROM inventory.stock WHERE product_id = ?",
                String.class, productId);
    }

    @Test
    void catalogEventsCreateAndRemoveEmptyStock() {
        catalogEvents.handle(catalogEvent("product_created", 2001));
        catalogEvents.handle(catalogEvent("product_created", 2001));
        assertThat(stockOf(2001)).containsExactly("1:0");

        // Un produit déjà stocké garde ses lignes ; un événement illisible est ignoré.
        catalogEvents.handle(catalogEvent("product_created", 101));
        catalogEvents.handle("pas du json");
        catalogEvents.handle(catalogEvent("product_created", "\"abc\""));
        assertThat(stockOf(101)).containsExactlyInAnyOrder("1:10", "2:5");

        catalogEvents.handle(catalogEvent("product_deleted", 2001));
        catalogEvents.handle(catalogEvent("product_deleted", 101));
        assertThat(stockOf(2001)).isEmpty();
        assertThat(stockOf(101)).hasSize(2);
    }

    @Test
    void probesAndScopes() throws Exception {
        var url = URI.create("http://127.0.0.1:" + port + "/v1/inventory");
        assertThat(http.send(HttpRequest.newBuilder(url).build(), HttpResponse.BodyHandlers.discarding()).statusCode()).isEqualTo(401);
        assertThat(http.send(HttpRequest.newBuilder(url).header("Authorization",auth("customer")).build(),
                HttpResponse.BodyHandlers.discarding()).statusCode()).isEqualTo(403);
        assertThat(get("/ready").statusCode()).isEqualTo(200);
        assertThat(get("/metrics").body()).contains("aquasave_service_ready 1.0", "aquasave_http_requests_total",
                "aquasave_http_request_duration_seconds_bucket", "aquasave_outbox_events");
    }

    @Test
    void allocationReadRoles() throws Exception {
        String body = "{\"product_id\":101,\"quantity\":1}";
        for (String role : List.of("admin","analyst","logistics")) {
            assertThat(call("POST","/v1/inventory/allocation/recommend",auth(role),body).statusCode()).isEqualTo(200);
        }
        for (String role : List.of("customer","catalog_manager")) {
            assertThat(call("POST","/v1/inventory/allocation/recommend",auth(role),body).statusCode()).isEqualTo(403);
        }
    }

    HttpResponse<String> get(String path) throws Exception {
        return http.send(authorized(URI.create("http://127.0.0.1:" + port + path)).GET().build(),
                HttpResponse.BodyHandlers.ofString());
    }

    HttpResponse<String> post(String path, String body) throws Exception {
        return http.send(authorized(URI.create("http://127.0.0.1:" + port + path))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build(), HttpResponse.BodyHandlers.ofString());
    }

    HttpResponse<String> call(String method, String path, String authorization, String body) throws Exception {
        var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
                .header("Authorization", authorization);
        if (body != null) {
            builder.header("Content-Type", "application/json");
        }
        var publisher = body == null ? HttpRequest.BodyPublishers.noBody() : HttpRequest.BodyPublishers.ofString(body);
        return http.send(builder.method(method, publisher).build(), HttpResponse.BodyHandlers.ofString());
    }

    CompletableFuture<Integer> concurrentStock(String body) {
        return http.sendAsync(authorized(URI.create("http://127.0.0.1:" + port + "/v1/inventory"))
                .header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body)).build(),
                HttpResponse.BodyHandlers.ofString()).thenApply(HttpResponse::statusCode);
    }

    CompletableFuture<HttpResponse<String>> updateStock(int productId, String body) {
        return http.sendAsync(authorized(URI.create("http://127.0.0.1:" + port + "/v1/inventory/" + productId))
                .timeout(Duration.ofSeconds(15)).header("Content-Type", "application/json")
                .PUT(HttpRequest.BodyPublishers.ofString(body)).build(), HttpResponse.BodyHandlers.ofString());
    }

    String adjustment(int warehouseId, int quantity, int expected) {
        return "{\"warehouse_id\":" + warehouseId + ",\"quantity\":" + quantity + ",\"expected_quantity\":" + expected + "}";
    }

    @Test
    void adjustsPhysicalStockAndPreservesReservationsAndOtherWarehouses() {
        var increased = updateStock(101, adjustment(1, 20, 10)).join();
        assertThat(increased.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(increased.body(), "$.available_quantity")).isEqualTo(18);
        assertStock(20, 2);
        var decreased = updateStock(101, adjustment(1, 2, 20)).join();
        assertThat(decreased.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(decreased.body(), "$.available_quantity")).isZero();
        assertStock(2, 2);
        assertThat(jdbc.queryForObject("SELECT quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=2", Integer.class)).isEqualTo(5);
        assertThat(jdbc.queryForObject("SELECT reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=2", Integer.class)).isEqualTo(5);
    }

    @Test
    void zeroIsAllowedOnlyWithoutReservations() {
        assertThat(updateStock(102, adjustment(1, 0, 0)).join().statusCode()).isEqualTo(200);
        assertThat(updateStock(101, adjustment(1, 0, 10)).join().statusCode()).isEqualTo(409);
        assertStock(10, 2);
    }

    @Test
    void oldExpectedQuantityAndRepeatedPutNeverOverwriteNewStock() {
        String body = adjustment(1, 20, 10);
        assertThat(updateStock(101, body).join().statusCode()).isEqualTo(200);
        assertThat(updateStock(101, body).join().statusCode()).isEqualTo(409);
        assertThat(updateStock(101, adjustment(1, 30, 10)).join().statusCode()).isEqualTo(409);
        assertStock(20, 2);
        assertThat(updateStock(101, adjustment(1, 20, 20)).join().statusCode()).isEqualTo(200);
        assertStock(20, 2);
    }

    @Test
    void warehouseCapacityIncludesOtherProductsAndUsesLongArithmetic() {
        jdbc.update("INSERT INTO inventory.stock(product_id,warehouse_id,quantity) VALUES (103,1,60)");
        assertThat(updateStock(101, adjustment(1, 41, 10)).join().statusCode()).isEqualTo(409);
        assertThat(updateStock(101, adjustment(1, Integer.MAX_VALUE, 10)).join().statusCode()).isEqualTo(409);
        assertStock(10, 2);
        assertThat(updateStock(101, adjustment(1, 40, 10)).join().statusCode()).isEqualTo(200);
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isEqualTo(100);
    }

    @Test
    void updateNeverCreatesUnknownStockOrWarehouse() {
        assertThat(updateStock(999, adjustment(1, 10, 0)).join().statusCode()).isEqualTo(404);
        assertThat(updateStock(101, adjustment(999, 10, 0)).join().statusCode()).isEqualTo(404);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock", Integer.class)).isEqualTo(3);
        assertStock(10, 2);
    }

    @ParameterizedTest
    @ValueSource(ints = {0, -1})
    void updateRejectsNonPositiveProductId(int productId) {
        assertThat(updateStock(productId, adjustment(1, 10, 10)).join().statusCode()).isEqualTo(400);
        assertStock(10, 2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null", "[]", "{", "{}",
            "{\"warehouse_id\":1,\"quantity\":12}",
            "{\"warehouse_id\":0,\"quantity\":12,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":-1,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":12,\"expected_quantity\":-1}",
            "{\"warehouse_id\":1,\"quantity\":null,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":12.5,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":\"12\",\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":true,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":2147483648,\"expected_quantity\":10}",
            "{\"warehouse_id\":1,\"quantity\":12,\"expected_quantity\":\"10\"}",
            "{\"warehouse_id\":1,\"quantity\":12,\"expected_quantity\":10,\"reserved_quantity\":0}"})
    void invalidStockAdjustmentDoesNotWrite(String body) {
        assertThat(updateStock(101, body).join().statusCode()).isEqualTo(400);
        assertStock(10, 2);
    }

    @Test
    void concurrentAdjustmentsOfOneStockHaveOnlyOneWinner() {
        var first = updateStock(101, adjustment(1, 20, 10));
        var second = updateStock(101, adjustment(1, 30, 10));
        assertThat(List.of(first.join().statusCode(), second.join().statusCode())).containsExactlyInAnyOrder(200, 409);
        assertThat(jdbc.queryForObject("SELECT quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1", Integer.class)).isIn(20, 30);
    }

    @Test
    void concurrentAdjustmentsOfDifferentProductsRespectCapacity() {
        var first = updateStock(101, adjustment(1, 60, 10));
        var second = updateStock(102, adjustment(1, 60, 0));
        assertThat(List.of(first.join().statusCode(), second.join().statusCode())).containsExactlyInAnyOrder(200, 409);
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isLessThanOrEqualTo(100);
    }

    @Test
    void concurrentCreationAndAdjustmentShareTheCapacityLock() {
        var update = updateStock(101, adjustment(1, 60, 10));
        var create = concurrentStock("{\"product_id\":103,\"warehouse_id\":1,\"quantity\":60}");
        var codes = List.of(update.join().statusCode(), create.join());
        assertThat(codes).contains(409);
        assertThat(codes.stream().filter(code -> code == 200 || code == 201).count()).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isLessThanOrEqualTo(100);
    }

    @Test
    void concurrentReservationAndStockReductionCannotViolateReservedQuantity() {
        var update = updateStock(101, adjustment(1, 2, 10));
        var reserve = reservationCall("/v1/reservations", reservationBody(8), "reserve-during-adjustment");
        int updated = update.join().statusCode();
        int reserved = reserve.join().statusCode();
        assertThat(List.of(updated, reserved)).contains(409);
        assertThat(updated == 200 || reserved == 201).isTrue();
        assertStock(updated == 200 ? 2 : 10, updated == 200 ? 2 : 10);
    }

    @Test
    void concurrentConfirmationIsNeverLostByAdjustment() {
        String id = reservationId(reserve(3, "confirm-during-adjustment"));
        var update = updateStock(101, adjustment(1, 12, 10));
        var confirm = reservationCall("/v1/reservations/" + id + "/confirm", "", null);
        int status = update.join().statusCode();
        assertThat(status).isIn(200, 409);
        assertThat(confirm.join().statusCode()).isEqualTo(200);
        assertStock(status == 200 ? 9 : 7, 2);
    }

    @Test
    void failedUpdateReturns503WithoutChangingStockAndRecovers() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("REVOKE UPDATE ON inventory.stock FROM inventory_service");
            statement.execute("GRANT UPDATE(product_id) ON inventory.stock TO inventory_service");
            try {
                var response = updateStock(101, adjustment(1, 12, 10)).join();
                assertThat(response.statusCode()).isEqualTo(503);
                assertThat(response.body()).doesNotContain("UPDATE", "inventory.stock", servicePassword);
                assertStock(10, 2);
            } finally {
                statement.execute("REVOKE UPDATE(product_id) ON inventory.stock FROM inventory_service");
                statement.execute("GRANT UPDATE ON inventory.stock TO inventory_service");
            }
        }
        assertThat(updateStock(101, adjustment(1, 12, 10)).join().statusCode()).isEqualTo(200);
        assertStock(12, 2);
    }

    String reservationBody(int quantity) {
        return "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":" + quantity + "}";
    }

    CompletableFuture<HttpResponse<String>> reservationCall(String path, String body, String key) {
        var request = authorized(URI.create("http://127.0.0.1:" + port + path))
                .timeout(Duration.ofSeconds(15)).header("Content-Type", "application/json");
        if (key != null) {
            request.header("Idempotency-Key", key);
        }
        return http.sendAsync(request.POST(HttpRequest.BodyPublishers.ofString(body)).build(),
                HttpResponse.BodyHandlers.ofString());
    }

    HttpResponse<String> reserve(int quantity, String key) {
        return reservationCall("/v1/reservations", reservationBody(quantity), key).join();
    }

    void assertStock(int quantity, int reserved) {
        var stock = jdbc.queryForMap("SELECT quantity, reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1");
        assertThat(stock.get("quantity")).isEqualTo(quantity);
        assertThat(stock.get("reserved_quantity")).isEqualTo(reserved);
    }

    String reservationId(HttpResponse<String> response) {
        assertThat(response.statusCode()).isEqualTo(201);
        return JsonPath.read(response.body(), "$.id");
    }

    @Test
    void reservesExactlyTheAvailableStock() throws Exception {
        var created = reserve(8, "reserve-available");
        reservationId(created);
        assertThat(JsonPath.<String>read(created.body(), "$.status")).isEqualTo("reserved");
        assertStock(10, 10);
        assertThat(JsonPath.<Integer>read(get("/v1/inventory?product_id=101").body(), "$[0].available_quantity")).isZero();
    }

    @Test
    void replayReturnsSameReservationWithoutReservingAgain() {
        var first = reserve(3, "replay");
        reservationId(first);
        var second = reserve(3, "replay");
        assertThat(second.statusCode()).isEqualTo(200);
        assertThat(second.body()).isEqualTo(first.body());
        assertStock(10, 5);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isEqualTo(1);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "{\"order_id\":901,\"product_id\":101,\"warehouse_id\":1,\"quantity\":3}",
            "{\"order_id\":900,\"product_id\":102,\"warehouse_id\":1,\"quantity\":3}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":2,\"quantity\":3}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":4}"})
    void reusedKeyWithAnyChangedFieldIsConflict(String body) {
        reservationId(reserve(3, "same-key"));
        assertThat(reservationCall("/v1/reservations", body, "same-key").join().statusCode()).isEqualTo(409);
        assertStock(10, 5);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isEqualTo(1);
    }

    @Test
    void insufficientStockRollsBackReservationAndKeyThenAllowsRetry() {
        assertThat(reserve(9, "retry-after-failure").statusCode()).isEqualTo(409);
        assertStock(10, 2);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        jdbc.update("UPDATE inventory.stock SET quantity=15 WHERE product_id=101 AND warehouse_id=1");
        reservationId(reserve(9, "retry-after-failure"));
        assertStock(15, 11);
    }

    @Test
    void missingStockReturns404WithoutRetainingTheKey() {
        var body = "{\"order_id\":900,\"product_id\":999,\"warehouse_id\":1,\"quantity\":1}";
        assertThat(reservationCall("/v1/reservations", body, "missing-stock").join().statusCode()).isEqualTo(404);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertStock(10, 2);
    }

    @Test
    void automaticReservationChoosesWarehouseWhenOmittedAndReplaysWithoutReservingAgain() {
        var body = "{\"order_id\":900,\"product_id\":101,\"quantity\":5}";
        var first = reservationCall("/v1/reservations", body, "auto-missing").join();
        reservationId(first);
        assertThat(JsonPath.<Integer>read(first.body(), "$.warehouse_id")).isEqualTo(1);
        assertStock(10, 7);

        var replay = reservationCall("/v1/reservations", body, "auto-missing").join();
        assertThat(replay.statusCode()).isEqualTo(200);
        assertThat(replay.body()).isEqualTo(first.body());
        assertStock(10, 7);

        var explicitNull = reservationCall("/v1/reservations",
                "{\"order_id\":901,\"product_id\":101,\"warehouse_id\":null,\"quantity\":1}", "auto-null").join();
        reservationId(explicitNull);
        assertThat(JsonPath.<Integer>read(explicitNull.body(), "$.warehouse_id")).isEqualTo(1);
        assertStock(10, 8);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class))
                .isEqualTo(2);
    }

    @Test
    void sameAutomaticKeyAtExhaustionReturnsOneDecision() {
        var requests = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i=0; i<10; i++) requests.add(reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"quantity\":8}", "last-units"));
        var responses = requests.stream().map(CompletableFuture::join).toList();
        assertThat(responses.stream().filter(r -> r.statusCode()==201).count()).isEqualTo(1);
        assertThat(responses.stream().filter(r -> r.statusCode()==200).count()).isEqualTo(9);
        assertThat(responses.stream().map(HttpResponse::body).distinct().count()).isEqualTo(1);
        assertThat(responses.getFirst().body()).contains("SMARTSTOCK");
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.outbox WHERE event_type='stock_reserved'", Integer.class)).isOne();
        assertStock(10,10);
    }

    @Test
    void automaticReservationReplayRejectsChangedFieldsButAllowsOmittedWarehouse() {
        var first = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"quantity\":5}", "auto-replay-conflict").join();
        reservationId(first);
        var changedWarehouse = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":2,\"quantity\":5}",
                "auto-replay-conflict").join();
        assertThat(changedWarehouse.statusCode()).isEqualTo(409);
        var changedQuantity = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"quantity\":4}", "auto-replay-conflict").join();
        assertThat(changedQuantity.statusCode()).isEqualTo(409);
        var same = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":null,\"quantity\":5}",
                "auto-replay-conflict").join();
        assertThat(same.statusCode()).isEqualTo(200);
        assertThat(same.body()).isEqualTo(first.body());
        assertStock(10, 7);
    }

    @Test
    void automaticReservationMissingAndInsufficientRollBackKeyThenAllowRetry() {
        assertThat(reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":999,\"quantity\":1}", "auto-missing-stock").join().statusCode())
                .isEqualTo(404);
        assertThat(reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"quantity\":30}", "auto-too-much").join().statusCode())
                .isEqualTo(409);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertStock(10, 2);

        jdbc.update("UPDATE inventory.stock SET quantity=40 WHERE product_id=101 AND warehouse_id=1");
        var retried = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":101,\"quantity\":30}", "auto-too-much").join();
        reservationId(retried);
        assertThat(JsonPath.<Integer>read(retried.body(), "$.warehouse_id")).isEqualTo(1);
        assertStock(40, 32);
    }

    @Test
    void concurrentAutomaticReservationsSpreadAcrossWarehousesWithoutOversell() {
        jdbc.update("UPDATE inventory.stock SET quantity=20, reserved_quantity=0 WHERE product_id=101 AND warehouse_id=2");
        var requests = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < 36; i++) {
            requests.add(reservationCall("/v1/reservations",
                    "{\"order_id\":900,\"product_id\":101,\"quantity\":1}", "auto-parallel-" + i));
        }
        var responses = requests.stream().map(CompletableFuture::join).toList();
        assertThat(responses.stream().filter(response -> response.statusCode() == 201).count()).isEqualTo(28);
        assertThat(responses.stream().filter(response -> response.statusCode() == 409).count()).isEqualTo(8);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class))
                .isEqualTo(28);
        assertThat(jdbc.queryForObject("""
                SELECT sum(reserved_quantity) FROM inventory.stock WHERE product_id=101
                """, Integer.class)).isEqualTo(30);
        assertThat(jdbc.queryForObject("""
                SELECT sum(quantity) FROM inventory.stock WHERE product_id=101
                """, Integer.class)).isEqualTo(30);
        assertThat(jdbc.queryForObject("""
                SELECT count(*) FROM inventory.stock WHERE product_id=101 AND reserved_quantity > quantity
                """, Integer.class)).isZero();
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "null", "[]", "{",
            "{\"order_id\":0,\"product_id\":101,\"warehouse_id\":1,\"quantity\":1}",
            "{\"order_id\":900,\"product_id\":0,\"warehouse_id\":1,\"quantity\":1}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":0,\"quantity\":1}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":0}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":-1}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":1.5}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":\"1\"}",
            "{\"order_id\":900,\"product_id\":101,\"warehouse_id\":1,\"quantity\":1,\"status\":\"confirmed\"}"})
    void invalidReservationDoesNotWrite(String body) {
        assertThat(reservationCall("/v1/reservations", body, "invalid").join().statusCode()).isEqualTo(400);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertStock(10, 2);
    }

    @Test
    void missingBlankSpacedOrTooLongKeyIsRejected() {
        for (String key : new String[]{null, "", "two words", "x".repeat(201)}) {
            assertThat(reserve(1, key).statusCode()).isEqualTo(400);
        }
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertStock(10, 2);
    }

    @Test
    void concurrentUniqueReservationsCannotOversell() {
        var requests = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < 16; i++) {
            requests.add(reservationCall("/v1/reservations", reservationBody(1), "parallel-" + i));
        }
        var codes = requests.stream().map(CompletableFuture::join).map(HttpResponse::statusCode).toList();
        assertThat(codes.stream().filter(code -> code == 201).count()).isEqualTo(8);
        assertThat(codes.stream().filter(code -> code == 409).count()).isEqualTo(8);
        assertStock(10, 10);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isEqualTo(8);
    }

    @Test
    void concurrentSameKeyCreatesOneReservation() {
        var requests = new ArrayList<CompletableFuture<HttpResponse<String>>>();
        for (int i = 0; i < 12; i++) {
            requests.add(reservationCall("/v1/reservations", reservationBody(3), "parallel-same-key"));
        }
        var responses = requests.stream().map(CompletableFuture::join).toList();
        assertThat(responses.stream().filter(r -> r.statusCode() == 201).count()).isEqualTo(1);
        assertThat(responses.stream().filter(r -> r.statusCode() == 200).count()).isEqualTo(11);
        assertThat(responses.stream().map(HttpResponse::body).distinct().count()).isEqualTo(1);
        assertStock(10, 5);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isEqualTo(1);
    }

    @Test
    void concurrentSameKeyWithDifferentRequestsHasOneWinner() {
        var first = reservationCall("/v1/reservations", reservationBody(3), "parallel-conflict");
        var second = reservationCall("/v1/reservations", reservationBody(4), "parallel-conflict");
        assertThat(List.of(first.join().statusCode(), second.join().statusCode())).containsExactlyInAnyOrder(201, 409);
        int reserved = jdbc.queryForObject("SELECT quantity FROM inventory.stock_reservations", Integer.class);
        assertStock(10, 2 + reserved);
    }

    @Test
    void sameKeyIsUniqueEvenForConcurrentDifferentProducts() {
        jdbc.update("INSERT INTO inventory.stock(product_id,warehouse_id,quantity) VALUES (103,1,10)");
        var first = reservationCall("/v1/reservations", reservationBody(3), "global-key");
        var second = reservationCall("/v1/reservations",
                "{\"order_id\":900,\"product_id\":103,\"warehouse_id\":1,\"quantity\":3}", "global-key");
        assertThat(List.of(first.join().statusCode(), second.join().statusCode())).containsExactlyInAnyOrder(201, 409);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isEqualTo(1);
        assertThat(jdbc.queryForObject("SELECT sum(reserved_quantity) FROM inventory.stock WHERE warehouse_id=1", Integer.class)).isEqualTo(5);
    }

    @Test
    void failureToPersistFinalStatusRollsBackStockChanges() throws Exception {
        String id = reservationId(reserve(3, "rollback-final-status"));
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("REVOKE UPDATE ON inventory.stock_reservations FROM inventory_service");
            // Permit SELECT FOR UPDATE, but fail specifically on the later status UPDATE.
            statement.execute("GRANT UPDATE(id) ON inventory.stock_reservations TO inventory_service");
            try {
                var response = post("/v1/reservations/" + id + "/confirm", "");
                assertThat(response.statusCode()).isEqualTo(503);
                assertThat(response.body()).doesNotContain("UPDATE", "inventory.stock_reservations", servicePassword);
                assertStock(10, 5);
                assertThat(jdbc.queryForObject("SELECT status FROM inventory.stock_reservations WHERE id=?",
                        String.class, UUID.fromString(id))).isEqualTo("reserved");
            } finally {
                statement.execute("REVOKE UPDATE(id) ON inventory.stock_reservations FROM inventory_service");
                statement.execute("GRANT UPDATE ON inventory.stock_reservations TO inventory_service");
            }
        }
        assertThat(post("/v1/reservations/" + id + "/confirm", "").statusCode()).isEqualTo(200);
        assertStock(7, 2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"confirm", "release"})
    void stockEventsReflectCommittedState(String action) throws Exception {
        jdbc.update("UPDATE inventory.stock SET quantity=20,reserved_quantity=0 WHERE product_id=101 AND warehouse_id=1");
        String id = reservationId(reserve(5, "snapshot"));
        assertStock(20, 5);
        assertThat(post("/v1/reservations/" + id + "/" + action, "").statusCode()).isEqualTo(200);
        int physical = action.equals("confirm") ? 15 : 20;
        assertStock(physical, 0);
        assertThat(updateStock(101, adjustment(1, 4, physical)).join().statusCode()).isEqualTo(200);
        assertThat(updateStock(101, adjustment(1, 9, physical)).join().statusCode()).isEqualTo(409);
        assertThat(jdbc.queryForList("""
                SELECT event_type || ':' || (payload->>'available_quantity')
                FROM inventory.outbox WHERE aggregate_id='101-1' ORDER BY delivery_id
                """, String.class)).containsExactly("stock_reserved:15",
                action.equals("confirm") ? "stock_confirmed:15" : "stock_released:20", "stock_adjusted:4");
        assertThat(jdbc.queryForObject("""
                SELECT payload->>'stock_units' FROM inventory.outbox
                WHERE event_type='warehouse_stock_updated' ORDER BY delivery_id DESC LIMIT 1
                """, String.class)).isEqualTo("4");
    }

    @ParameterizedTest
    @ValueSource(strings = {"confirm", "release"})
    void terminalActionIsIdempotentAndCannotBeReversed(String action) throws Exception {
        String id = reservationId(reserve(3, "terminal"));
        String path = "/v1/reservations/" + id + "/" + action;
        var first = post(path, "");
        assertThat(first.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<String>read(first.body(), "$.status")).isEqualTo(action.equals("confirm") ? "confirmed" : "released");
        var replay = post(path, "");
        assertThat(replay.statusCode()).isEqualTo(200);
        assertThat(replay.body()).isEqualTo(first.body());
        assertStock(action.equals("confirm") ? 7 : 10, 2);
        assertThat(post("/v1/reservations/" + id + "/" + (action.equals("confirm") ? "release" : "confirm"), "").statusCode()).isEqualTo(409);
        var creationReplay = reserve(3, "terminal");
        assertThat(creationReplay.statusCode()).isEqualTo(200);
        assertThat(creationReplay.body()).isEqualTo(first.body());
        assertStock(action.equals("confirm") ? 7 : 10, 2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"confirm", "release"})
    void concurrentSameTerminalActionChangesStockOnce(String action) {
        String id = reservationId(reserve(3, "parallel-terminal"));
        var path = "/v1/reservations/" + id + "/" + action;
        var first = reservationCall(path, "", null);
        var second = reservationCall(path, "", null);
        assertThat(first.join().statusCode()).isEqualTo(200);
        assertThat(second.join().statusCode()).isEqualTo(200);
        assertThat(first.join().body()).isEqualTo(second.join().body());
        assertStock(action.equals("confirm") ? 7 : 10, 2);
    }

    @Test
    void concurrentConfirmAndReleaseHaveOneTerminalWinner() {
        String id = reservationId(reserve(3, "opposite-terminal"));
        var confirm = reservationCall("/v1/reservations/" + id + "/confirm", "", null);
        var release = reservationCall("/v1/reservations/" + id + "/release", "", null);
        assertThat(List.of(confirm.join().statusCode(), release.join().statusCode())).containsExactlyInAnyOrder(200, 409);
        assertStock(confirm.join().statusCode() == 200 ? 7 : 10, 2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"confirm", "release"})
    void unknownAndMalformedReservationIdsDoNotWrite(String action) throws Exception {
        assertThat(post("/v1/reservations/" + UUID.randomUUID() + "/" + action, "").statusCode()).isEqualTo(404);
        assertThat(post("/v1/reservations/not-a-uuid/" + action, "").statusCode()).isEqualTo(400);
        assertStock(10, 2);
    }

    @Test
    void createsWarehouseThenInitialStockAndCanReadThem() throws Exception {
        var warehouse = post("/v1/warehouses", """
                {"name":"  Bordeaux  ","capacity_units":50}
                """);
        assertThat(warehouse.statusCode()).isEqualTo(201);
        int id = JsonPath.read(warehouse.body(), "$.id");
        assertThat(JsonPath.<String>read(warehouse.body(), "$.name")).isEqualTo("Bordeaux");
        var stock = post("/v1/inventory", "{\"product_id\":103,\"warehouse_id\":" + id + ",\"quantity\":12}");
        assertThat(stock.statusCode()).isEqualTo(201);
        assertThat(JsonPath.<Integer>read(stock.body(), "$.reserved_quantity")).isZero();
        assertThat(JsonPath.<Integer>read(stock.body(), "$.available_quantity")).isEqualTo(12);
        var read = get("/v1/inventory?product_id=103");
        assertThat(read.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(read.body(), "$[0].warehouse_id")).isEqualTo(id);
        assertThat(JsonPath.<Integer>read(read.body(), "$[0].quantity")).isEqualTo(12);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.warehouses WHERE id = ?", Integer.class, id)).isEqualTo(1);
    }

    @Test
    void duplicateWarehouseDoesNotCreateAnotherRow() throws Exception {
        assertThat(post("/v1/warehouses", "{\"name\":\" Paris \",\"capacity_units\":100}").statusCode()).isEqualTo(409);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.warehouses", Integer.class)).isEqualTo(2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"name\":\" \" ,\"capacity_units\":1}",
            "{\"name\":\"Nice\",\"capacity_units\":0}", "{\"name\":\"Nice\",\"capacity_units\":-1}",
            "{\"name\":\"Nice\",\"capacity_units\":1.5}", "{\"name\":\"Nice\",\"capacity_units\":2147483648}",
            "{\"name\":\"Nice\",\"capacity_units\":\"10\"}",
            "{\"name\":123,\"capacity_units\":10}",
            "{\"name\":\"Nice\",\"capacity_units\":1,\"id\":99}"})
    void invalidWarehouseDoesNotPersist(String body) throws Exception {
        assertThat(post("/v1/warehouses", body).statusCode()).isEqualTo(400);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.warehouses", Integer.class)).isEqualTo(2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"product_id\":103,\"warehouse_id\":1}",
            "{\"product_id\":0,\"warehouse_id\":1,\"quantity\":1}",
            "{\"product_id\":103,\"warehouse_id\":0,\"quantity\":1}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":-1}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":null}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":1.5}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":\"1\"}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":2147483648}",
            "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":1,\"reserved_quantity\":1}"})
    void invalidStockDoesNotPersist(String body) throws Exception {
        assertThat(post("/v1/inventory", body).statusCode()).isEqualTo(400);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock", Integer.class)).isEqualTo(3);
    }

    @Test
    void missingWarehouseAndDuplicateStockDoNotModifyExistingStock() throws Exception {
        assertThat(post("/v1/inventory", "{\"product_id\":103,\"warehouse_id\":999,\"quantity\":1}").statusCode()).isEqualTo(404);
        assertThat(post("/v1/inventory", "{\"product_id\":101,\"warehouse_id\":1,\"quantity\":1}").statusCode()).isEqualTo(409);
        assertThat(jdbc.queryForObject("SELECT quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1", Integer.class)).isEqualTo(10);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock", Integer.class)).isEqualTo(3);
    }

    @Test
    void zeroQuantityIsAccepted() throws Exception {
        var response = post("/v1/inventory", "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":0}");
        assertThat(response.statusCode()).isEqualTo(201);
        assertThat(JsonPath.<Integer>read(response.body(), "$.available_quantity")).isZero();
    }

    @ParameterizedTest
    @ValueSource(strings = {"", "null", "[]", "{", "{\"quantity\":true}"})
    void malformedOrWrongShapeBodiesDoNotWrite(String body) throws Exception {
        assertThat(post("/v1/warehouses", body).statusCode()).isEqualTo(400);
        assertThat(post("/v1/inventory", body).statusCode()).isEqualTo(400);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.warehouses", Integer.class)).isEqualTo(2);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock", Integer.class)).isEqualTo(3);
    }

    @Test
    void capacityFailureLeavesStockUnchangedAndNextValidRequestWorks() throws Exception {
        assertThat(post("/v1/inventory", "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":91}").statusCode()).isEqualTo(409);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock WHERE product_id=103", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isEqualTo(10);
        assertThat(post("/v1/inventory", "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":90}").statusCode()).isEqualTo(201);
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isEqualTo(100);
    }

    @Test
    void concurrentDuplicateInitializationsCreateOnlyOneStock() {
        String body = "{\"product_id\":103,\"warehouse_id\":1,\"quantity\":10}";
        var first = concurrentStock(body);
        var second = concurrentStock(body);
        assertThat(java.util.List.of(first.join(), second.join())).containsExactlyInAnyOrder(201, 409);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock WHERE product_id=103", Integer.class)).isEqualTo(1);
    }

    @Test
    void concurrentProductsCannotExceedWarehouseCapacity() {
        var first = concurrentStock("{\"product_id\":103,\"warehouse_id\":1,\"quantity\":60}");
        var second = concurrentStock("{\"product_id\":104,\"warehouse_id\":1,\"quantity\":60}");
        assertThat(java.util.List.of(first.join(), second.join())).containsExactlyInAnyOrder(201, 409);
        assertThat(jdbc.queryForObject("SELECT sum(quantity) FROM inventory.stock WHERE warehouse_id=1", Long.class)).isEqualTo(70);
    }

    @Test
    void warehousesAreSortedAndExposeCapacity() throws Exception {
        var response = get("/v1/warehouses");
        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(response.body(), "$.length()")).isEqualTo(2);
        assertThat(JsonPath.<String>read(response.body(), "$[0].name")).isEqualTo("Paris");
        assertThat(JsonPath.<Integer>read(response.body(), "$[1].capacity_units")).isEqualTo(200);
    }

    @Test
    void globalStockCursorIsExclusiveAcrossWarehouses() throws Exception {
        assertThat(JsonPath.<Integer>read(get("/v1/inventory").body(), "$.length()")).isEqualTo(3);
        var page = get("/v1/inventory?limit=1&cursor=101-1");
        assertThat(page.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(page.body(), "$.length()")).isEqualTo(1);
        assertThat(JsonPath.<Integer>read(page.body(), "$[0].warehouse_id")).isEqualTo(2);
        assertThat(JsonPath.<Integer>read(get("/v1/inventory?cursor=101-2").body(), "$[0].product_id")).isEqualTo(102);
        assertThat(get("/v1/inventory?cursor=102-1").body()).isEqualTo("[]");
        assertThat(get("/v1/inventory?limit=101").statusCode()).isEqualTo(400);
        assertThat(get("/v1/inventory?cursor=101").statusCode()).isEqualTo(400);
    }

    @Test
    void stockIsReturnedPerWarehouseWithAvailableQuantity() throws Exception {
        var response = get("/v1/inventory?product_id=101");
        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(response.body(), "$.length()")).isEqualTo(2);
        assertThat(JsonPath.<Integer>read(response.body(), "$[0].product_id")).isEqualTo(101);
        assertThat(JsonPath.<Integer>read(response.body(), "$[0].warehouse_id")).isEqualTo(1);
        assertThat(JsonPath.<Integer>read(response.body(), "$[0].quantity")).isEqualTo(10);
        assertThat(JsonPath.<Integer>read(response.body(), "$[0].reserved_quantity")).isEqualTo(2);
        assertThat(JsonPath.<Integer>read(response.body(), "$[0].available_quantity")).isEqualTo(8);
        assertThat(JsonPath.<Integer>read(response.body(), "$[1].available_quantity")).isZero();
    }

    @Test
    void emptyStockIsDistinctFromMissingStock() throws Exception {
        var empty = get("/v1/inventory?product_id=102");
        assertThat(empty.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<Integer>read(empty.body(), "$[0].available_quantity")).isZero();
        var missing = get("/v1/inventory?product_id=999");
        assertThat(missing.statusCode()).isEqualTo(200);
        assertThat(missing.body()).isEqualTo("[]");
    }

    @Test
    void globalInventoryWithoutProductIdReturnsAllStock() throws Exception {
        var response = get("/v1/inventory");
        assertThat(response.statusCode()).isEqualTo(200);
        // Should return array (possibly empty)
        assertThat(response.body()).startsWith("[");
    }

    @ParameterizedTest
    @ValueSource(strings = {"?product_id=", "?product_id=0", "?product_id=-1", "?product_id=abc",
            "?product_id=1.5", "?product_id=2147483648", "?product_id=101%20OR%201=1"})
    void invalidProductIdIsRejected(String query) throws Exception {
        assertThat(get("/v1/inventory" + query).statusCode()).isEqualTo(400);
    }

    @Test
    void apiUsesServiceRoleAndReadOnlyReadTransactions() {
        assertThat(jdbc.queryForObject("SELECT current_user", String.class)).isEqualTo("inventory_service");
        var transaction = new TransactionTemplate(transactionManager);
        transaction.setReadOnly(true);
        transaction.executeWithoutResult(status -> {
            assertThat(jdbc.queryForObject("SHOW transaction_read_only", String.class)).isEqualTo("on");
            assertThatThrownBy(() -> jdbc.update("UPDATE inventory.stock SET quantity = quantity + 1"))
                    .hasRootCauseInstanceOf(SQLException.class)
                    .rootCause().hasMessageContaining("read-only transaction");
        });
        assertThatThrownBy(() -> jdbc.queryForList("SELECT * FROM payments.payments"))
                .hasRootCauseInstanceOf(SQLException.class)
                .rootCause().hasMessageContaining("permission denied for schema payments");
    }

    @Test
    void allocationServiceUsesRealWarehouseAndStockDataWithoutWriting() {
        var decision = allocationService.suggest(101, 5);

        assertThat(decision.strategy()).isEqualTo(AllocationStrategyType.SMARTSTOCK);
        assertThat(decision.requestedQuantity()).isEqualTo(5);
        assertThat(decision.selectedWarehouseId()).isEqualTo(1);
        assertThat(decision.selectedWarehouseName()).isEqualTo("Paris");
        assertThat(decision.selectedScore().doubleValue()).isCloseTo(0.82375, within(1e-9));
        assertThat(decision.candidates()).hasSize(2);

        var paris = decision.candidates().get(0);
        assertThat(paris.warehouseId()).isEqualTo(1);
        assertThat(paris.availableQuantity()).isEqualTo(8);
        assertThat(paris.freeCapacityUnits()).isEqualTo(90);
        assertThat(paris.criteria().availability()).isCloseTo(1.0, within(1e-9));
        assertThat(paris.criteria().capacityHeadroom()).isCloseTo(0.90, within(1e-9));
        assertThat(paris.criteria().unreservedRatio()).isCloseTo(0.80, within(1e-9));

        var lyon = decision.candidates().get(1);
        assertThat(lyon.warehouseId()).isEqualTo(2);
        assertThat(lyon.availableQuantity()).isZero();
        assertThat(lyon.eligible()).isFalse();
        assertThat(lyon.exclusionReason()).isEqualTo(AllocationExclusionReason.NO_AVAILABLE_STOCK);

        assertThat(jdbc.queryForObject("SELECT quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1", Integer.class)).isEqualTo(10);
        assertThat(jdbc.queryForObject("SELECT reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1", Integer.class)).isEqualTo(2);
        assertThat(jdbc.queryForObject("SELECT quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=2", Integer.class)).isEqualTo(5);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.outbox", Integer.class)).isZero();
    }

    @Test
    void allocationStrategiesAreSelectableAndConfiguredWeightsApply() {
        jdbc.update("UPDATE inventory.stock SET quantity=30, reserved_quantity=5 WHERE product_id=101 AND warehouse_id=2");

        var firstFit = allocationService.suggest(101, 5, AllocationStrategyType.FIRST_FIT);
        var maxAvailable = allocationService.suggest(101, 5, AllocationStrategyType.MAX_AVAILABLE);
        var smart = allocationService.suggest(101, 5);

        assertThat(firstFit.selectedWarehouseId()).isEqualTo(1);
        assertThat(maxAvailable.selectedWarehouseId()).isEqualTo(2);
        assertThat(smart.selectedWarehouseId()).isEqualTo(2);
        assertThat(smart.strategy()).isEqualTo(AllocationStrategyType.SMARTSTOCK);
        assertThat(smart.weights().availability()).isCloseTo(0.30, within(1e-9));
        assertThat(smart.weights().capacityHeadroom()).isCloseTo(0.15, within(1e-9));
        assertThat(smart.weights().unreservedRatio()).isCloseTo(0.15, within(1e-9));
        assertThat(smart.weights().remainingAfterReservation()).isCloseTo(0.15, within(1e-9));
        assertThat(smart.weights().interWarehouseBalance()).isCloseTo(0.10, within(1e-9));
        assertThat(smart.weights().stockoutResilience()).isCloseTo(0.15, within(1e-9));
        assertThat(smart.candidates()).extracting(CandidateEvaluation::warehouseId).containsExactly(2, 1);
        assertThat(jdbc.queryForObject("SELECT reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=2", Integer.class)).isEqualTo(5);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
    }

    @Test
    void recommendationEndpointReturnsRankedCandidatesAndBreakdown() throws Exception {
        var response = call("POST", "/v1/inventory/allocation/recommend", auth("analyst"),
                "{\"product_id\":101,\"quantity\":5}");

        assertThat(response.statusCode()).isEqualTo(200);
        var body = response.body();
        assertThat(JsonPath.<Integer>read(body, "$.recommended_warehouse_id")).isEqualTo(1);
        assertThat(JsonPath.<String>read(body, "$.strategy")).isEqualTo("SMARTSTOCK");
        assertThat(JsonPath.<Double>read(body, "$.score")).isCloseTo(0.82375, within(1e-9));
        assertThat(JsonPath.<Integer>read(body, "$.available_before")).isEqualTo(8);
        assertThat(JsonPath.<Integer>read(body, "$.available_after")).isEqualTo(3);
        assertThat(JsonPath.<String>read(body, "$.risk_level")).isEqualTo("HIGH");
        assertThat(JsonPath.<Double>read(body, "$.score_breakdown.availability")).isCloseTo(0.30, within(1e-9));
        assertThat(JsonPath.<Double>read(body, "$.score_breakdown.remaining_after_reservation"))
                .isCloseTo(0.15, within(1e-9));
        assertThat(JsonPath.<Integer>read(body, "$.candidates.length()")).isEqualTo(1);
        assertThat(JsonPath.<Integer>read(body, "$.candidates[0].warehouse_id")).isEqualTo(1);
        assertThat(JsonPath.<String>read(body, "$.candidates[0].risk_level")).isEqualTo("HIGH");
        assertThat(JsonPath.<Integer>read(body, "$.excluded_candidates.length()")).isEqualTo(1);
        assertThat(JsonPath.<Integer>read(body, "$.excluded_candidates[0].warehouse_id")).isEqualTo(2);
        assertThat(JsonPath.<String>read(body, "$.excluded_candidates[0].exclusion_reason"))
                .isEqualTo("NO_AVAILABLE_STOCK");
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.outbox", Integer.class)).isZero();
        assertStock(10, 2);
    }

    @Test
    void recommendationEndpointSupportsStrategiesAndNoSelection() throws Exception {
        var firstFit = call("POST", "/v1/inventory/allocation/recommend", auth("analyst"),
                "{\"product_id\":101,\"quantity\":5,\"strategy\":\"first_fit\"}");
        assertThat(firstFit.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<String>read(firstFit.body(), "$.strategy")).isEqualTo("FIRST_FIT");
        assertThat(JsonPath.<Integer>read(firstFit.body(), "$.recommended_warehouse_id")).isEqualTo(1);

        jdbc.update("UPDATE inventory.stock SET quantity=30, reserved_quantity=5 WHERE product_id=101 AND warehouse_id=2");
        var max = call("POST", "/v1/inventory/allocation/recommend", auth("analyst"),
                "{\"product_id\":101,\"quantity\":5,\"strategy\":\"MAX_AVAILABLE\"}");
        assertThat(max.statusCode()).isEqualTo(200);
        assertThat(JsonPath.<String>read(max.body(), "$.strategy")).isEqualTo("MAX_AVAILABLE");
        assertThat(JsonPath.<Integer>read(max.body(), "$.recommended_warehouse_id")).isEqualTo(2);

        var none = call("POST", "/v1/inventory/allocation/recommend", auth("analyst"),
                "{\"product_id\":101,\"quantity\":100}");
        assertThat(none.statusCode()).isEqualTo(200);
        assertThat((Object) JsonPath.read(none.body(), "$.recommended_warehouse_id")).isNull();
        assertThat((Object) JsonPath.read(none.body(), "$.score")).isNull();
        assertThat((Object) JsonPath.read(none.body(), "$.risk_level")).isNull();
        assertThat((Object) JsonPath.read(none.body(), "$.score_breakdown")).isNull();
        assertThat(JsonPath.<Integer>read(none.body(), "$.candidates.length()")).isZero();
        assertThat(JsonPath.<Integer>read(none.body(), "$.excluded_candidates.length()")).isEqualTo(2);
    }

    @ParameterizedTest
    @ValueSource(strings = {"{}", "{\"product_id\":0,\"quantity\":1}", "{\"product_id\":101,\"quantity\":0}",
            "{\"product_id\":101,\"quantity\":1.5}", "{\"product_id\":101,\"quantity\":\"1\"}",
            "{\"product_id\":101,\"quantity\":1,\"strategy\":\"UNKNOWN\"}",
            "{\"product_id\":101,\"quantity\":1,\"strategy\":\" \"}",
            "{\"product_id\":101,\"quantity\":1,\"extra\":true}"})
    void invalidRecommendationDoesNotWrite(String body) throws Exception {
        assertThat(call("POST", "/v1/inventory/allocation/recommend", auth("analyst"), body).statusCode())
                .isEqualTo(400);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
        assertStock(10, 2);
    }

    @Test
    void allocationServiceReportsExclusionsWhenNoStockCanFulfill() {
        var insufficient = allocationService.suggest(101, 30, AllocationStrategyType.SMARTSTOCK);

        assertThat(insufficient.selectedWarehouseId()).isNull();
        assertThat(insufficient.selectedScore()).isNull();
        assertThat(insufficient.candidates()).extracting(CandidateEvaluation::exclusionReason).containsExactly(
                AllocationExclusionReason.INSUFFICIENT_AVAILABLE,
                AllocationExclusionReason.NO_AVAILABLE_STOCK);
        assertThat(insufficient.candidates()).allSatisfy(candidate -> {
            assertThat(candidate.rank()).isNull();
            assertThat(candidate.score()).isNull();
        });

        var missing = allocationService.suggest(999, 1, AllocationStrategyType.MAX_AVAILABLE);
        assertThat(missing.selectedWarehouseId()).isNull();
        assertThat(missing.candidates()).extracting(CandidateEvaluation::warehouseId).containsExactly(1, 2);
        assertThat(missing.candidates()).extracting(CandidateEvaluation::availableQuantity).containsExactly(0L, 0L);
        assertThat(missing.candidates()).extracting(CandidateEvaluation::exclusionReason).containsExactly(
                AllocationExclusionReason.NO_AVAILABLE_STOCK,
                AllocationExclusionReason.NO_AVAILABLE_STOCK);
    }

    @Test
    void databaseErrorReturns503WithoutSqlDetails() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("REVOKE SELECT ON inventory.stock FROM inventory_service");
            try {
                var response = get("/v1/inventory?product_id=101");
                assertThat(response.statusCode()).isEqualTo(503);
                assertThat(JsonPath.<Integer>read(response.body(), "$.status")).isEqualTo(503);
                assertThat(response.body()).doesNotContain("SELECT", "inventory.stock", "PSQLException", servicePassword);
            } finally {
                statement.execute("GRANT SELECT ON inventory.stock TO inventory_service");
            }
        }
    }
}
