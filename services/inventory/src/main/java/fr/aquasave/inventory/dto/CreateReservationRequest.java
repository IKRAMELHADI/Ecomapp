package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

public record CreateReservationRequest(@JsonProperty("order_id") @NotNull @Positive Integer orderId,
        @JsonProperty("product_id") @NotNull @Positive Integer productId,
        @JsonProperty("warehouse_id") @NotNull @Positive Integer warehouseId,
        @NotNull @Positive Integer quantity) {}
