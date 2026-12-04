package fr.aquasave.inventory;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.jayway.jsonpath.JsonPath;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.sql.SQLException;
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

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) throws Exception {
        // Reuse the repository's real schema and grants in the disposable database only.
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            var directory = Path.of(System.getProperty("aquasave.root"), "database", "postgres");
            for (String file : new String[]{"00_schema_snapshot.sql", "03_create_roles.sql", "05_partitioning.sql"}) {
                String sql = Files.readString(directory.resolve(file)).lines()
                        .filter(line -> !line.startsWith("\\"))
                        .collect(Collectors.joining("\n"));
                statement.execute(sql);
            }
            statement.execute("ALTER ROLE inventory_service PASSWORD '" + servicePassword + "'");
        }
        properties.add("spring.datasource.url", postgres::getJdbcUrl);
        properties.add("spring.datasource.username", () -> "inventory_service");
        properties.add("spring.datasource.password", () -> servicePassword);
    }

    @LocalServerPort int port;
    @Autowired JdbcTemplate jdbc;
    @Autowired PlatformTransactionManager transactionManager;
    final HttpClient http = HttpClient.newHttpClient();

    @BeforeEach
    void fixtures() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("""
                    TRUNCATE inventory.stock_reservations, inventory.stock, inventory.warehouses RESTART IDENTITY CASCADE;
                    INSERT INTO inventory.warehouses(id, name, capacity_units)
                    VALUES (1, 'Paris', 100), (2, 'Lyon', 200);
                    SELECT setval('inventory.warehouses_id_seq', 2);
                    INSERT INTO inventory.stock(product_id, warehouse_id, quantity, reserved_quantity)
                    VALUES (101, 1, 10, 2), (101, 2, 5, 5), (102, 1, 0, 0);
                    """);
        }
    }

    HttpResponse<String> get(String path) throws Exception {
        return http.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path)).GET().build(),
                HttpResponse.BodyHandlers.ofString());
    }

    HttpResponse<String> post(String path, String body) throws Exception {
        return http.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(body)).build(), HttpResponse.BodyHandlers.ofString());
    }

    CompletableFuture<Integer> concurrentStock(String body) {
        return http.sendAsync(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/v1/inventory"))
                .header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(body)).build(),
                HttpResponse.BodyHandlers.ofString()).thenApply(HttpResponse::statusCode);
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

    @ParameterizedTest
    @ValueSource(strings = {"", "?product_id=0", "?product_id=-1", "?product_id=abc",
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
