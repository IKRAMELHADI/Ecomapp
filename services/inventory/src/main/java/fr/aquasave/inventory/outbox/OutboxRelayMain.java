package fr.aquasave.inventory.outbox;

import com.zaxxer.hikari.HikariConfig;
import com.zaxxer.hikari.HikariDataSource;

public class OutboxRelayMain {
    public static void main(String[] args) throws InterruptedException {
        String jdbcUrl = System.getenv().getOrDefault("INVENTORY_DB_URL", "jdbc:postgresql://postgres:5432/aquasave");
        String jdbcUser = System.getenv().getOrDefault("INVENTORY_DB_USER", "inventory_service");
        String jdbcPassword = System.getenv().getOrDefault("INVENTORY_DB_PASSWORD", "");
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

        var relay = new OutboxRelay(dataSource);
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            relay.stop();
            dataSource.close();
        }));
        relay.start();
        new java.util.concurrent.CountDownLatch(1).await();
    }
}
