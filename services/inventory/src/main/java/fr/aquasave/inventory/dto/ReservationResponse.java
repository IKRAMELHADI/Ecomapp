package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.UUID;

public record ReservationResponse(UUID id,
        @JsonProperty("order_id") int orderId,
        @JsonProperty("product_id") int productId,
        @JsonProperty("warehouse_id") int warehouseId,
        int quantity, String status, @JsonProperty("allocation_strategy") String allocationStrategy) {}
