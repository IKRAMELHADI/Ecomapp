package fr.aquasave.inventory.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;
import jakarta.validation.constraints.PositiveOrZero;

public record UpdateStockRequest(
        @JsonProperty("warehouse_id") @NotNull @Positive Integer warehouseId,
        @NotNull @PositiveOrZero Integer quantity,
        @JsonProperty("expected_quantity") @NotNull @PositiveOrZero Integer expectedQuantity) {}
