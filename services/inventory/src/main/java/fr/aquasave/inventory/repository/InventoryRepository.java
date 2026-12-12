package fr.aquasave.inventory.repository;

import fr.aquasave.inventory.entity.Stock;
import fr.aquasave.inventory.entity.Warehouse;
import java.util.List;
import java.util.Optional;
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
                FROM inventory.stock WHERE product_id = ? AND warehouse_id = ? FOR UPDATE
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

    public List<Stock> allStock() {
        return jdbc.query("""
                SELECT product_id, warehouse_id, quantity, reserved_quantity
                FROM inventory.stock ORDER BY product_id, warehouse_id
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")));
    }
}
