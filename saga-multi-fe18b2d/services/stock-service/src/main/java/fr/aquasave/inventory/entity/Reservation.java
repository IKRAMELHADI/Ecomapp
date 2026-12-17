package fr.aquasave.inventory.entity;

import java.util.UUID;

/** Persistence model for inventory.stock_reservations, separate from the HTTP DTO. */
public record Reservation(UUID id, int orderId, int productId, int warehouseId,
                          int quantity, String status, String idempotencyKey, String allocationStrategy) {
    public int reservedQuantity() {
        return quantity;
    }
}
