package fr.aquasave.inventory.repository;

import fr.aquasave.inventory.entity.AllocationWarehouseStock;
import fr.aquasave.inventory.entity.Stock;
import fr.aquasave.inventory.entity.Warehouse;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;

@Repository
public class InventoryRepository {
    private final JdbcTemplate jdbc;

    public InventoryRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    public Warehouse createWarehouse(String name, int capacityUnits) {
        return jdbc.queryForObject("""
                INSERT INTO inventory.warehouses(name, capacity_units) VALUES (?, ?)
                RETURNING id, name, capacity_units
                """, (rs, row) -> new Warehouse(rs.getInt("id"), rs.getString("name"), rs.getInt("capacity_units")),
                name, capacityUnits);
    }

    public Optional<Warehouse> lockWarehouse(int id) {
        return jdbc.query("SELECT id, name, capacity_units FROM inventory.warehouses WHERE id = ? FOR UPDATE",
                (rs, row) -> new Warehouse(rs.getInt("id"), rs.getString("name"), rs.getInt("capacity_units")), id)
                .stream().findFirst();
    }

    public long warehouseQuantity(int id) {
        return jdbc.queryForObject("SELECT COALESCE(SUM(quantity), 0) FROM inventory.stock WHERE warehouse_id = ?",
                Long.class, id);
    }

    public Optional<Stock> lockStock(int productId, int warehouseId) {
        return jdbc.query("""
                SELECT product_id, warehouse_id, quantity, reserved_quantity
                FROM inventory.stock WHERE product_id = ? AND warehouse_id = ? FOR NO KEY UPDATE
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), productId, warehouseId)
                .stream().findFirst();
    }

    public Stock setQuantity(int productId, int warehouseId, int quantity) {
        return jdbc.queryForObject("""
                UPDATE inventory.stock SET quantity = ? WHERE product_id = ? AND warehouse_id = ?
                RETURNING product_id, warehouse_id, quantity, reserved_quantity
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), quantity, productId, warehouseId);
    }

    public Stock createStock(int productId, int warehouseId, int quantity) {
        return jdbc.queryForObject("""
                INSERT INTO inventory.stock(product_id, warehouse_id, quantity, reserved_quantity)
                VALUES (?, ?, ?, 0) RETURNING product_id, warehouse_id, quantity, reserved_quantity
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), productId, warehouseId, quantity);
    }

    // Ligne à zéro dans le premier entrepôt ; rien si le produit a déjà une ligne (événement relu).
    public boolean createEmptyStock(int productId) {
        return jdbc.update("""
                INSERT INTO inventory.stock(product_id, warehouse_id, quantity, reserved_quantity)
                SELECT ?, min(id), 0, 0 FROM inventory.warehouses HAVING min(id) IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM inventory.stock WHERE product_id = ?)
                ON CONFLICT (product_id, warehouse_id) DO NOTHING
                """, productId, productId) == 1;
    }

    // Seules les lignes vides et sans réservation partent : un stock réel reste à traiter par la logistique.
    public int deleteEmptyStock(int productId) {
        return jdbc.update("""
                DELETE FROM inventory.stock s WHERE s.product_id = ? AND s.quantity = 0 AND s.reserved_quantity = 0
                  AND NOT EXISTS (SELECT 1 FROM inventory.stock_reservations r
                                  WHERE r.product_id = s.product_id AND r.warehouse_id = s.warehouse_id)
                """, productId);
    }

    public List<Warehouse> warehouses() {
        return jdbc.query("SELECT id, name, capacity_units FROM inventory.warehouses ORDER BY id",
                (rs, row) -> new Warehouse(rs.getInt("id"), rs.getString("name"), rs.getInt("capacity_units")));
    }

    public List<Stock> stock(int productId) {
        return jdbc.query("""
                SELECT product_id, warehouse_id, quantity, reserved_quantity
                FROM inventory.stock WHERE product_id = ? ORDER BY warehouse_id
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), productId);
    }

    public List<Stock> allStock(int product, int warehouse, Integer limit) {
        return jdbc.query("""
                SELECT product_id, warehouse_id, quantity, reserved_quantity
                FROM inventory.stock WHERE (product_id, warehouse_id) > (?, ?)
                ORDER BY product_id, warehouse_id LIMIT ?
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), product, warehouse, limit);
    }

    public List<AllocationWarehouseStock> allocationCandidates(int productId) {
        return jdbc.query("""
                SELECT w.id, w.name, w.capacity_units,
                       COALESCE(s.quantity, 0) AS product_quantity,
                       COALESCE(s.reserved_quantity, 0) AS product_reserved_quantity,
                       COALESCE(t.total_quantity, 0) AS warehouse_stock_units
                FROM inventory.warehouses w
                LEFT JOIN inventory.stock s ON s.warehouse_id = w.id AND s.product_id = ?
                LEFT JOIN (
                    SELECT warehouse_id, SUM(quantity) AS total_quantity
                    FROM inventory.stock GROUP BY warehouse_id
                ) t ON t.warehouse_id = w.id
                ORDER BY w.id
                """, (rs, row) -> new AllocationWarehouseStock(rs.getInt("id"), rs.getString("name"),
                rs.getLong("capacity_units"), rs.getLong("warehouse_stock_units"),
                rs.getLong("product_quantity"), rs.getLong("product_reserved_quantity")), productId);
    }

    public void emitWarehouse(Warehouse warehouse, UUID correlation) {
        long physical = warehouseQuantity(warehouse.id());
        writeOutbox("warehouse_stock_updated", Integer.toString(warehouse.id()), correlation,
                java.util.Map.of("warehouse_id", warehouse.id(), "stock_units", physical,
                        "stock_quantity", physical, "capacity_units", warehouse.capacityUnits()));
    }

    public void writeOutbox(String eventType, String aggregateId, UUID correlationId, Object payload) {
        var namedJdbc = new NamedParameterJdbcTemplate(jdbc);
        String jsonPayload;
        try {
            jsonPayload = new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString(payload);
        } catch (Exception e) {
            throw new RuntimeException("Failed to serialize payload", e);
        }
        var params = new MapSqlParameterSource()
                .addValue("event_id", java.util.UUID.randomUUID())
                .addValue("event_type", eventType)
                .addValue("aggregate_id", aggregateId)
                .addValue("correlation_id", correlationId)
                .addValue("payload", jsonPayload);
        namedJdbc.update("""
            INSERT INTO inventory.outbox (event_id, event_type, aggregate_id, correlation_id, payload)
            VALUES (:event_id, :event_type, :aggregate_id, :correlation_id, :payload::jsonb)
            """, params);
    }
}
