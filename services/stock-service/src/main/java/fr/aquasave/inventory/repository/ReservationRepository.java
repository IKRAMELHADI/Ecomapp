package fr.aquasave.inventory.repository;

import fr.aquasave.inventory.entity.Reservation;
import fr.aquasave.inventory.entity.Stock;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;

@Repository
public class ReservationRepository {
    private final JdbcTemplate jdbc;

    public ReservationRepository(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    private static final RowMapper<Reservation> MAPPER = (rs, row) -> new Reservation(
            rs.getObject("id", UUID.class), rs.getInt("order_id"), rs.getInt("product_id"),
            rs.getInt("warehouse_id"), rs.getInt("quantity"), rs.getString("status"), rs.getString("idempotency_key"), rs.getString("allocation_strategy"));

    public Optional<Reservation> byKey(String key) {
        return jdbc.query("SELECT * FROM inventory.stock_reservations WHERE idempotency_key = ?", MAPPER, key)
                .stream().findFirst();
    }

    public List<Stock> lockProductStock(int productId) {
        return jdbc.query("""
                SELECT product_id, warehouse_id, quantity, reserved_quantity
                FROM inventory.stock WHERE product_id = ? ORDER BY warehouse_id FOR NO KEY UPDATE
                """, (rs, row) -> new Stock(rs.getInt("product_id"), rs.getInt("warehouse_id"),
                rs.getInt("quantity"), rs.getInt("reserved_quantity")), productId);
    }

    public Optional<Reservation> insert(UUID id, int orderId, int productId, int warehouseId, int quantity, String key, String strategy) {
        // The unique constraint serializes requests with the same key, even across instances.
        // A missing stock creates no row; ON CONFLICT keeps a concurrent winner intact.
        return jdbc.query("""
                INSERT INTO inventory.stock_reservations
                    (id, order_id, product_id, warehouse_id, quantity, idempotency_key, allocation_strategy)
                SELECT ?, ?, ?, ?, ?, ?, ?
                WHERE EXISTS (SELECT 1 FROM inventory.stock WHERE product_id = ? AND warehouse_id = ?)
                ON CONFLICT (idempotency_key) DO NOTHING RETURNING *
                """, MAPPER, id, orderId, productId, warehouseId, quantity, key, strategy, productId, warehouseId)
                .stream().findFirst();
    }

    public boolean reserveStock(Reservation reservation) {
        // PostgreSQL rechecks this condition after waiting for any concurrent stock update.
        return jdbc.update("""
                UPDATE inventory.stock SET reserved_quantity = reserved_quantity + ?
                WHERE product_id = ? AND warehouse_id = ? AND quantity - reserved_quantity >= ?
                """, reservation.quantity(), reservation.productId(), reservation.warehouseId(), reservation.quantity()) == 1;
    }

    public Optional<Reservation> lock(UUID id) {
        return jdbc.query("SELECT * FROM inventory.stock_reservations WHERE id = ? FOR UPDATE", MAPPER, id)
                .stream().findFirst();
    }

    public boolean finishStock(Reservation reservation, boolean confirm) {
        return jdbc.update("""
                UPDATE inventory.stock
                SET reserved_quantity = reserved_quantity - ?, quantity = quantity - ?
                WHERE product_id = ? AND warehouse_id = ? AND reserved_quantity >= ?
                """, reservation.quantity(), confirm ? reservation.quantity() : 0,
                reservation.productId(), reservation.warehouseId(), reservation.quantity()) == 1;
    }

    public Reservation setStatus(UUID id, String status) {
        return jdbc.queryForObject("UPDATE inventory.stock_reservations SET status = ? WHERE id = ? RETURNING *",
                MAPPER, status, id);
    }
}
