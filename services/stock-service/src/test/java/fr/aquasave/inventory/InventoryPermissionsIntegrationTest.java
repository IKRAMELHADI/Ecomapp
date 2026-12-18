package fr.aquasave.inventory;

import static org.assertj.core.api.Assertions.assertThat;

import com.nimbusds.jose.JWSAlgorithm;
import com.nimbusds.jose.JWSHeader;
import com.nimbusds.jose.crypto.MACSigner;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.DriverManager;
import java.time.Instant;
import java.util.Date;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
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
class InventoryPermissionsIntegrationTest {
    @Container
    static final PostgreSQLContainer postgres = new PostgreSQLContainer("postgres:16")
            .withDatabaseName("aquasave").withUsername("aquasave");
    static final String servicePassword = UUID.randomUUID().toString();
    static final String jwtSecret = UUID.randomUUID().toString();
    static final String issuer = "aquasave-auth";
    static final String audience = "aquasave-api";

    static String auth(String role) {
        return authorization(Map.of("roles", List.of(role)), Instant.now(), Instant.now().plusSeconds(600), null,
                jwtSecret);
    }

    static String authSubject(String subject, Map<String, Object> claims) {
        Instant now = Instant.now();
        try {
            var builder = new JWTClaimsSet.Builder().subject(subject).issuer(issuer).audience(audience)
                    .issueTime(Date.from(now)).expirationTime(Date.from(now.plusSeconds(600)));
            claims.forEach(builder::claim);
            var jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), builder.build());
            jwt.sign(new MACSigner(jwtSecret));
            return "Bearer " + jwt.serialize();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    static String authClaims(Map<String, Object> claims) {
        Instant now = Instant.now();
        return authorization(claims, now, now.plusSeconds(600), null, jwtSecret);
    }

    static String authorization(Map<String, Object> claims, Instant issued, Instant expires, Instant notBefore,
            String secret) {
        return authorizationFor(claims, issuer, audience, issued, expires, notBefore, secret);
    }

    static String authorizationFor(Map<String, Object> claims, String tokenIssuer, String tokenAudience,
            Instant issued, Instant expires, Instant notBefore, String secret) {
        try {
            var builder = new JWTClaimsSet.Builder().subject("test").issuer(tokenIssuer).audience(tokenAudience)
                    .issueTime(Date.from(issued)).expirationTime(Date.from(expires));
            if (notBefore != null) {
                builder.notBeforeTime(Date.from(notBefore));
            }
            claims.forEach(builder::claim);
            var jwt = new SignedJWT(new JWSHeader(JWSAlgorithm.HS256), builder.build());
            jwt.sign(new MACSigner(secret));
            return "Bearer " + jwt.serialize();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    @DynamicPropertySource
    static void database(DynamicPropertyRegistry properties) throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(),
                postgres.getPassword());
             var statement = connection.createStatement()) {
            var directory = Path.of(System.getProperty("aquasave.root"), "database", "postgres");
            for (String file : new String[]{"00_schema_snapshot.sql", "03_create_roles.sql", "05_partitioning.sql",
                    "10_inventory_outbox.sql", "12_inventory_delivery.sql", "15_smartstock.sql"}) {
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
    final HttpClient http = HttpClient.newHttpClient();

    @BeforeEach
    void fixtures() throws Exception {
        try (var connection = DriverManager.getConnection(postgres.getJdbcUrl(), postgres.getUsername(),
                postgres.getPassword());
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

    HttpResponse<String> call(String method, String path, String authorization, String body) throws Exception {
        var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + path));
        if (authorization != null) {
            builder.header("Authorization", authorization);
        }
        if (body != null) {
            builder.header("Content-Type", "application/json");
        }
        var publisher = body == null ? HttpRequest.BodyPublishers.noBody()
                : HttpRequest.BodyPublishers.ofString(body);
        return http.send(builder.method(method, publisher).build(), HttpResponse.BodyHandlers.ofString());
    }

    void assertStockUnchanged() {
        assertThat(jdbc.queryForObject(
                "SELECT reserved_quantity FROM inventory.stock WHERE product_id=101 AND warehouse_id=1",
                Integer.class)).isEqualTo(2);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM inventory.stock_reservations", Integer.class)).isZero();
    }

    @Test
    void rbacMatrixCoversOfficialRolesAndRouteFamilies() throws Exception {
        for (String role : List.of("admin", "analyst", "logistics")) {
            assertThat(call("GET", "/v1/inventory", auth(role), null).statusCode()).as(role).isEqualTo(200);
            assertThat(call("GET", "/v1/inventory?product_id=101", auth(role), null).statusCode()).as(role)
                    .isEqualTo(200);
            assertThat(call("GET", "/v1/warehouses", auth(role), null).statusCode()).as(role).isEqualTo(200);
        }
        assertThat(call("GET", "/v1/inventory", auth("catalog_manager"), null).statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/warehouses", auth("catalog_manager"), null).statusCode()).isEqualTo(403);
        assertThat(call("GET", "/v1/inventory", auth("customer"), null).statusCode()).isEqualTo(403);
        assertThat(call("GET", "/v1/warehouses", auth("customer"), null).statusCode()).isEqualTo(403);

        for (String role : List.of("admin", "logistics")) {
            assertThat(call("POST", "/v1/warehouses", auth(role), "{}").statusCode()).as(role).isEqualTo(400);
            assertThat(call("POST", "/v1/inventory", auth(role), "{}").statusCode()).as(role).isEqualTo(400);
            assertThat(call("PUT", "/v1/inventory/101", auth(role), "{}").statusCode()).as(role).isEqualTo(400);
        }
        for (String role : List.of("analyst", "catalog_manager", "customer")) {
            assertThat(call("POST", "/v1/warehouses", auth(role), "{}").statusCode()).as(role).isEqualTo(403);
            assertThat(call("POST", "/v1/inventory", auth(role), "{}").statusCode()).as(role).isEqualTo(403);
            assertThat(call("PUT", "/v1/inventory/101", auth(role), "{}").statusCode()).as(role).isEqualTo(403);
        }

        for (String role : List.of("admin", "logistics")) {
            assertThat(call("POST", "/v1/reservations", auth(role), "{}").statusCode()).as(role).isEqualTo(400);
            assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/confirm", auth(role), null)
                    .statusCode()).as(role).isEqualTo(404);
            assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/release", auth(role), null)
                    .statusCode()).as(role).isEqualTo(404);
        }
        for (String role : List.of("analyst", "catalog_manager", "customer")) {
            assertThat(call("POST", "/v1/reservations", auth(role), "{}").statusCode()).as(role).isEqualTo(403);
            assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/confirm", auth(role), null)
                    .statusCode()).as(role).isEqualTo(403);
            assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/release", auth(role), null)
                    .statusCode()).as(role).isEqualTo(403);
        }
        assertStockUnchanged();
    }

    @Test
    void technicalServiceAccountsAreRestrictedBySubject() throws Exception {
        String dashboard = authSubject("dashboard", Map.of("roles", List.of("service_account")));
        assertThat(call("GET", "/v1/inventory", dashboard, null).statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/inventory?product_id=101", dashboard, null).statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/warehouses", dashboard, null).statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/warehouses", dashboard, "{}").statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/inventory", dashboard, "{}").statusCode()).isEqualTo(403);
        assertThat(call("PUT", "/v1/inventory/101", dashboard, "{}").statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/reservations", dashboard, "{}").statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/confirm", dashboard, null)
                .statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/release", dashboard, null)
                .statusCode()).isEqualTo(403);

        String orders = authSubject("orders", Map.of("roles", List.of("service_account")));
        assertThat(call("GET", "/v1/inventory", orders, null).statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/inventory?product_id=101", orders, null).statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/warehouses", orders, null).statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/inventory", orders, "{}").statusCode()).isEqualTo(403);
        assertThat(call("PUT", "/v1/inventory/101", orders, "{}").statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/warehouses", orders, "{}").statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/reservations", orders, "{}").statusCode()).isEqualTo(400);
        assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/confirm", orders, null)
                .statusCode()).isEqualTo(404);
        assertThat(call("POST", "/v1/reservations/" + UUID.randomUUID() + "/release", orders, null)
                .statusCode()).isEqualTo(404);

        for (String token : List.of(orders, dashboard, auth("customer"))) {
            assertThat(call("POST", "/v1/inventory/allocation/compare", token, "{}").statusCode()).isEqualTo(403);
            assertThat(call("POST", "/v1/inventory/allocation/recommend", token, "{}").statusCode()).isEqualTo(403);
        }
        for (String role : List.of("admin", "logistics", "analyst")) {
            assertThat(call("POST", "/v1/inventory/allocation/compare", auth(role),
                    "{\"product_id\":101,\"quantity\":1}").statusCode()).isEqualTo(200);
        }
        String unknown = authSubject("random-service", Map.of("roles", List.of("service_account")));
        assertThat(call("GET", "/v1/inventory", unknown, null).statusCode()).isEqualTo(403);
        assertThat(call("POST", "/v1/reservations", unknown, "{}").statusCode()).isEqualTo(403);
        assertThat(call("GET", "/v1/inventory", authSubject("", Map.of("roles", List.of("service_account"))), null)
                .statusCode()).isEqualTo(401);
        assertStockUnchanged();
    }

    @Test
    void mixedRolesCannotExtendTechnicalAccounts() throws Exception {
        for (String subject : List.of("dashboard", "orders", "unknown")) {
            for (var roles : List.of(List.of("admin", "service_account"), List.of("service_account", "logistics"))) {
                String token = authSubject(subject, Map.of("roles", roles));
                assertThat(call("POST", "/v1/inventory", token, "{}").statusCode()).isEqualTo(403);
            }
        }
        for (String subject : List.of("dashboard", "orders")) {
            assertThat(call("GET", "/v1/warehouses", authSubject(subject, Map.of("roles", List.of("admin"))), null)
                    .statusCode()).isEqualTo(403);
        }
        assertThat(call("GET", "/v1/inventory", authClaims(Map.of("roles", List.of("analyst","logistics"))), null)
                .statusCode()).isEqualTo(200);
        assertThat(call("GET", "/v1/inventory", authClaims(Map.of("roles", List.of("invalid","admin"))), null)
                .statusCode()).isEqualTo(401);
    }

    @Test
    void legacyRolesAreRejectedWithoutAdminConversion() throws Exception {
        for (String role : List.of("viewer", "order_operator", "payment_operator", "logistics_operator",
                "orders_service", "data_service")) {
            assertThat(call("GET", "/v1/inventory", auth(role), null).statusCode()).as(role).isEqualTo(401);
            assertThat(call("GET", "/v1/warehouses", auth(role), null).statusCode()).as(role).isEqualTo(401);
            assertThat(call("POST", "/v1/reservations", auth(role), "{}").statusCode()).as(role).isEqualTo(401);
            assertThat(call("PUT", "/v1/inventory/101", auth(role), "{}").statusCode()).as(role).isEqualTo(401);
        }
        assertStockUnchanged();
    }

    @Test
    void requiredRegressionsAndTokenValidation() throws Exception {
        assertThat(call("GET", "/v1/inventory", auth("analyst"), null).statusCode()).isEqualTo(200);
        assertThat(call("POST", "/v1/inventory", auth("analyst"), "{}").statusCode()).isEqualTo(403);
        assertThat(call("PUT", "/v1/inventory/101", auth("analyst"), "{}").statusCode()).isEqualTo(403);
        assertThat(call("GET", "/v1/inventory", auth("customer"), null).statusCode()).isEqualTo(403);
        assertThat(call("GET", "/v1/warehouses", auth("customer"), null).statusCode()).isEqualTo(403);

        assertThat(call("GET", "/v1/inventory", null, null).statusCode()).isEqualTo(401);
        for (String authorization : List.of("Basic invalid", "Bearer not-a-jwt", auth("admin") + "tampered")) {
            assertThat(call("GET", "/v1/inventory", authorization, null).statusCode())
                    .as(authorization).isEqualTo(401);
        }
        assertThat(call("GET", "/v1/inventory", auth("unknown_role"), null).statusCode()).isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authClaims(Map.of()), null).statusCode()).isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authClaims(Map.of("roles", "admin")), null).statusCode())
                .isEqualTo(401);
        Instant now = Instant.now();
        assertThat(call("GET", "/v1/inventory", authorization(Map.of("roles", List.of("admin")),
                now.minusSeconds(600), now.minusSeconds(1), null, jwtSecret), null).statusCode()).isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authorization(Map.of("roles", List.of("admin")),
                now, now.plusSeconds(60), now.plusSeconds(30), jwtSecret), null).statusCode()).isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authorization(Map.of("roles", List.of("admin")),
                now, now.plusSeconds(600), null, UUID.randomUUID().toString()), null).statusCode()).isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authorizationFor(Map.of("roles", List.of("admin")),
                "wrong-issuer", audience, now, now.plusSeconds(600), null, jwtSecret), null).statusCode())
                .isEqualTo(401);
        assertThat(call("GET", "/v1/inventory", authorizationFor(Map.of("roles", List.of("admin")),
                issuer, "wrong-audience", now, now.plusSeconds(600), null, jwtSecret), null).statusCode())
                .isEqualTo(401);
        assertStockUnchanged();
    }
}
