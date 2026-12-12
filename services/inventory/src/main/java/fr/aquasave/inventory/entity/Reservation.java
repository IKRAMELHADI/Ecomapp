package fr.aquasave.inventory.entity;

import java.util.UUID;

/** Persistence model for inventory.stock_reservations, separate from the HTTP DTO. */
public record Reservation(UUID id, int orderId, int productId, int warehouseId,
                          int quantity, String status, String idempotencyKey) {
    public int reservedQuantity() {
        return quantity;
    }
}
