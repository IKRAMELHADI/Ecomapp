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
    final HttpClient http = HttpClient.newHttpClient();

    @BeforeEach
    void fixtures() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(), postgres.getPassword());
             var statement = connection.createStatement()) {
            statement.execute("""
                    TRUNCATE inventory.stock_reservations, inventory.stock, inventory.warehouses RESTART IDENTITY CASCADE;
                    INSERT INTO inventory.warehouses(id, name, capacity_units)
                    VALUES (1, 'Paris', 100), (2, 'Lyon', 200);
                    INSERT INTO inventory.stock(product_id, warehouse_id, quantity, reserved_quantity)
                    VALUES (101, 1, 10, 2), (101, 2, 5, 5), (102, 1, 0, 0);
                    """);
        }
    }

    HttpResponse<String> get(String path) throws Exception {
        return http.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path)).GET().build(),
                HttpResponse.BodyHandlers.ofString());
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
    void apiUsesServiceRoleAndReadOnlyConnections() {
        assertThat(jdbc.queryForObject("SELECT current_user", String.class)).isEqualTo("inventory_service");
        assertThat(jdbc.queryForObject("SHOW transaction_read_only", String.class)).isEqualTo("on");
        assertThatThrownBy(() -> jdbc.update("UPDATE inventory.stock SET quantity = quantity + 1"))
                .hasRootCauseInstanceOf(SQLException.class)
                .rootCause().hasMessageContaining("read-only transaction");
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
